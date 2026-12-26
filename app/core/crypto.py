"""Encryption at rest for key columns.

AES-SIV is deterministic, so equality filters and GROUP BY keep working.
Values without the prefix are read as legacy plaintext.
"""

import base64
import hashlib
import json
import os

from cryptography.hazmat.primitives.ciphers.aead import AESSIV
from sqlalchemy.types import Text, TypeDecorator

PREFIX = "enc1:"


def _cipher():
    master = os.environ.get("MASTER_KEY", "")
    if not master:
        return None
    if len(master) < 32:
        raise RuntimeError("MASTER_KEY must be at least 32 characters")
    return AESSIV(hashlib.sha512(b"gb-at-rest:" + master.encode()).digest())


def encrypt(value):
    cipher = _cipher()
    if value is None or cipher is None:
        return value
    return PREFIX + base64.b64encode(cipher.encrypt(value.encode(), None)).decode()


def decrypt(value):
    if value is None or not str(value).startswith(PREFIX):
        return value
    cipher = _cipher()
    if cipher is None:
        raise RuntimeError("Database holds encrypted values but MASTER_KEY is not set")
    return cipher.decrypt(base64.b64decode(value[len(PREFIX):]), None).decode()


class EncryptedText(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return encrypt(value)

    def process_result_value(self, value, dialect):
        return decrypt(value)


class EncryptedJSON(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return encrypt(json.dumps(value, ensure_ascii=False))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return json.loads(decrypt(value))


class ScrubbedText(TypeDecorator):
    """Free text from upstream errors: never store one of our keys in it."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        from app.core.redact import redact
        from app.middleware.key_mask import scrub

        return redact(scrub(str(value)))
