"""Admin login, sessions, throttling, TOTP, client API keys and the audit log.

Admin secrets are read from the environment only, so they never reach the
settings table or /api/config.
"""

import base64
import datetime
import hashlib
import hmac
import os
import secrets
import struct
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request
from sqlalchemy import delete, insert, select, update

from app.config.config import settings
from app.database.connection import database
from app.database.models import AdminSession, AuditLog, ClientKey, UsedRecoveryCode
from app.log.logger import get_security_logger

logger = get_security_logger()

SESSION_COOKIE = "__Host-session"
IDLE_SECONDS = 3600
ABSOLUTE_SECONDS = 86400
AUDIT_DAYS = 90


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def is_admin(request: Request) -> bool:
    return bool(getattr(request.state, "admin", False))


def require_admin(request: Request) -> None:
    if not is_admin(request):
        raise HTTPException(status_code=401, detail="Not authenticated")


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# --- password -----------------------------------------------------------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return "scrypt:" + base64.b64encode(salt).decode() + ":" + base64.b64encode(digest).decode()


def verify_password(password: str) -> bool:
    stored = os.environ.get("ADMIN_PASSWORD_HASH", "")
    try:
        scheme, salt, digest = stored.split(":")
        assert scheme == "scrypt"
        candidate = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=2**14, r=8, p=1)
        return hmac.compare_digest(candidate, base64.b64decode(digest))
    except (ValueError, AssertionError):
        return False


def password_generation() -> str:
    """Changes when the password changes, which ends existing sessions."""
    return sha256(os.environ.get("ADMIN_PASSWORD_HASH", ""))[:16]


# --- TOTP (RFC 6238) ----------------------------------------------------
def totp_at(secret: str, timestamp: float, digits: int = 6) -> str:
    key = base64.b32decode(secret.upper() + "=" * (-len(secret) % 8))
    mac = hmac.new(key, struct.pack(">Q", int(timestamp // 30)), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    number = struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**digits).zfill(digits)


_last_totp_step = 0


async def verify_second_factor(code: str) -> bool:
    global _last_totp_step
    secret = os.environ.get("ADMIN_TOTP_SECRET", "")
    if not secret:
        return True
    code = (code or "").strip().replace(" ", "")
    now = time.time()
    for drift in (-1, 0, 1):
        step = int(now // 30) + drift
        if step > _last_totp_step and hmac.compare_digest(totp_at(secret, step * 30).encode(), code.encode()):
            _last_totp_step = step
            return True
    digest = sha256(code.lower())
    allowed = [h for h in os.environ.get("ADMIN_RECOVERY_HASHES", "").split(",") if h]
    if digest not in allowed:
        return False
    used = await database.fetch_one(select(UsedRecoveryCode.hash).where(UsedRecoveryCode.hash == digest))
    if used:
        return False
    await database.execute(insert(UsedRecoveryCode).values(hash=digest))
    return True


# --- login throttle: per IP only, so nobody can lock the owner out ------
class Throttle:
    def __init__(self, limit: int = 5, window: int = 900):
        self.limit, self.window = limit, window
        self.failures = defaultdict(deque)

    def retry_after(self, ip: str) -> int:
        queue = self.failures.get(ip)
        if not queue:
            return 0
        now = time.monotonic()
        while queue and now - queue[0] > self.window:
            queue.popleft()
        return int(self.window - (now - queue[0])) + 1 if len(queue) >= self.limit else 0

    def fail(self, ip: str) -> None:
        if len(self.failures) > 10000:
            self.failures.clear()
        self.failures[ip].append(time.monotonic())

    def reset(self, ip: str) -> None:
        self.failures.pop(ip, None)


login_throttle = Throttle()


# --- sessions -----------------------------------------------------------
async def create_session() -> str:
    token = secrets.token_urlsafe(32)
    now = time.time()
    await database.execute(delete(AdminSession).where(AdminSession.created < now - ABSOLUTE_SECONDS))
    await database.execute(insert(AdminSession).values(
        hash=sha256(token), created=now, last_seen=now, generation=password_generation()))
    return token


async def validate_session(token) -> bool:
    if not token:
        return False
    row = await database.fetch_one(select(AdminSession).where(AdminSession.hash == sha256(token)))
    if not row:
        return False
    now = time.time()
    idle = min(IDLE_SECONDS, settings.ADMIN_SESSION_EXPIRE)
    if (now - row["created"] > ABSOLUTE_SECONDS or now - row["last_seen"] > idle
            or row["generation"] != password_generation()):
        await end_session(token)
        return False
    if now - row["last_seen"] > 60:
        await database.execute(update(AdminSession).where(AdminSession.hash == row["hash"]).values(last_seen=now))
    return True


async def end_session(token: str) -> None:
    await database.execute(delete(AdminSession).where(AdminSession.hash == sha256(token)))


async def end_all_sessions() -> None:
    await database.execute(delete(AdminSession))


# --- client API keys ----------------------------------------------------
_rate = defaultdict(deque)


async def check_client_token(token) -> bool:
    """True for a configured token or an active named key. Never grants admin."""
    if not token:
        return False
    if any(hmac.compare_digest(token.encode(), t.encode()) for t in settings.ALLOWED_TOKENS if t):
        return True
    row = await database.fetch_one(select(ClientKey).where(ClientKey.hash == sha256(token)))
    if not row or row["revoked"]:
        return False
    now = time.time()
    if row["rpm"]:
        queue = _rate[row["id"]]
        while queue and now - queue[0] > 60:
            queue.popleft()
        if len(queue) >= row["rpm"]:
            raise HTTPException(status_code=429, detail="Client key rate limit exceeded")
        queue.append(now)
    if not row["last_used"] or now - row["last_used"] > 60:
        await database.execute(update(ClientKey).where(ClientKey.id == row["id"]).values(last_used=now))
    return True


async def create_client_key(name: str, rpm: int = 0):
    token = "gbk_" + secrets.token_urlsafe(32)
    key_id = await database.execute(insert(ClientKey).values(
        name=name, hash=sha256(token), created=time.time(), revoked=False, rpm=rpm))
    return key_id, token


async def list_client_keys():
    rows = await database.fetch_all(select(ClientKey).order_by(ClientKey.id))
    return [{k: row[k] for k in ("id", "name", "created", "last_used", "revoked", "rpm")} for row in rows]


async def revoke_client_key(key_id: int) -> None:
    await database.execute(update(ClientKey).where(ClientKey.id == key_id).values(revoked=True))


# --- audit --------------------------------------------------------------
async def audit(request: Request, action: str, target: str = "") -> None:
    try:
        now = time.time()
        await database.execute(delete(AuditLog).where(AuditLog.ts < now - AUDIT_DAYS * 86400))
        await database.execute(insert(AuditLog).values(
            ts=now, ip=client_ip(request), action=action, target=target[:200]))
    except Exception as e:  # auditing must not break the request
        logger.error(f"Audit write failed: {e}")


async def read_audit(limit: int = 200):
    rows = await database.fetch_all(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit))
    return [{k: row[k] for k in ("ts", "ip", "action", "target")} for row in rows]
