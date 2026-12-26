#!/usr/bin/env python3
"""Create stack/.env and the secrets file once. Never prints a secret.

usage: init_stack.py PUBLIC_ORIGIN SECRETS_DIR [TRUSTED_PROXIES]
"""
import base64, hashlib, os, pathlib, secrets, sys

origin, secrets_dir = sys.argv[1], pathlib.Path(sys.argv[2]).expanduser()
trusted = sys.argv[3] if len(sys.argv) > 3 else "172.18.0.0/16"
env_path = pathlib.Path(__file__).resolve().parent.parent / "stack" / ".env"
if env_path.exists():
    sys.exit("stack/.env already exists; not overwriting")
password, proxy_password = secrets.token_urlsafe(18), secrets.token_urlsafe(18)
salt = secrets.token_bytes(16)
digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
env = {
    "DATABASE_TYPE": "sqlite", "SQLITE_DATABASE": "gemini-balance.db",
    "API_KEYS": "[]", "ALLOWED_TOKENS": "[]", "TIMEZONE": "Asia/Dhaka",
    "PUBLIC_ORIGIN": origin, "TRUSTED_PROXIES": trusted,
    "MASTER_KEY": secrets.token_urlsafe(48),
    "ADMIN_PASSWORD_HASH": f"scrypt:{base64.b64encode(salt).decode()}:{base64.b64encode(digest).decode()}",
}
os.umask(0o077)
secrets_dir.mkdir(exist_ok=True)
env_path.write_text("".join(f"{k}={v}\n" for k, v in env.items()))
(secrets_dir / "admin.txt").write_text(
    f"{origin}\nnginx user: maruf\nnginx password: {proxy_password}\napp password: {password}\n"
    f"MASTER_KEY backup: {env['MASTER_KEY']}\n")
