#!/usr/bin/env python3
"""Print env lines for the admin login. Stdlib only.

usage: set_admin_password.py [--generate] [--totp]
"""
import base64, getpass, hashlib, secrets, sys

if "--generate" in sys.argv:
    password = secrets.token_urlsafe(18)
    print(f"# password: {password}", file=sys.stderr)
else:
    password = getpass.getpass("New admin password: ")
    if len(password) < 12 or password != getpass.getpass("Repeat: "):
        sys.exit("Passwords must match and be at least 12 characters.")
salt = secrets.token_bytes(16)
digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
print(f"ADMIN_PASSWORD_HASH=scrypt:{base64.b64encode(salt).decode()}:{base64.b64encode(digest).decode()}")
if "--totp" in sys.argv:
    secret = base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")
    codes = [secrets.token_hex(5) for _ in range(8)]
    print(f"ADMIN_TOTP_SECRET={secret}")
    print("ADMIN_RECOVERY_HASHES=" + ",".join(hashlib.sha256(c.encode()).hexdigest() for c in codes))
    print(f"# authenticator: otpauth://totp/GeminiBalance?secret={secret}", file=sys.stderr)
    print("# recovery codes (store offline): " + " ".join(codes), file=sys.stderr)
