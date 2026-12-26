"""Secret redaction, applied to every log line."""

import os
import re

KEY_PATTERN = re.compile(r"AIza[0-9A-Za-z_\-]{35}|AQ\.(?!id_)[0-9A-Za-z_\-]{20,}")
TOKEN_PATTERN = re.compile(r"\b(?:sk|gbk)[-_][0-9A-Za-z_\-]{8,}")
QUERY_KEY = re.compile(r"([?&]key=)([^&\s'\"]+)")
_ENV_SECRETS = ("AUTH_TOKEN", "MASTER_KEY", "ADMIN_PASSWORD_HASH", "ADMIN_TOTP_SECRET")


def _short(value: str) -> str:
    if value.startswith("AQ.id_") or "..." in value or "[" in value:
        return value
    return f"{value[:6]}...{value[-6:]}" if len(value) > 12 else "[SHORT_KEY]"


def redact(text: str) -> str:
    text = QUERY_KEY.sub(lambda m: m.group(1) + _short(m.group(2)), text)
    text = KEY_PATTERN.sub(lambda m: _short(m.group(0)), text)
    text = TOKEN_PATTERN.sub(lambda m: _short(m.group(0)), text)
    for name in _ENV_SECRETS:
        value = os.environ.get(name)
        if value and len(value) >= 8:
            text = text.replace(value, f"[{name}]")
    return text
