"""Model names come from API clients and end up in logs and the admin UI."""

import re

from sqlalchemy.types import String, TypeDecorator

MODEL_RE = re.compile(r"^[A-Za-z0-9._:/\-]{1,100}$")
_BAD = re.compile(r"[^A-Za-z0-9._:/\-]")


def check_model_name(value: str) -> str:
    if not MODEL_RE.match(value or ""):
        raise ValueError("invalid model name")
    return value


class SafeModelName(TypeDecorator):
    """Last line of defence: nothing but model-name characters is ever stored."""

    impl = String(100)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else _BAD.sub("_", str(value))[:100]
