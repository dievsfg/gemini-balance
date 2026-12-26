"""One boundary that keeps full Gemini keys out of the admin UI and its URLs.

Responses: every key becomes an opaque id (AQ.id_<hmac>_<last4>).
Requests: ids in the path, query and body are turned back into keys.
"""

import hashlib
import hmac
import os
import re
import secrets
from urllib.parse import quote, unquote

from app.config.config import settings
from app.core.redact import KEY_PATTERN

ID_PATTERN = re.compile(r"AQ\.id_[0-9a-f]{24}_[0-9A-Za-z_\-]{4}")
_PROCESS_SECRET = secrets.token_bytes(32)
_known: dict = {}
REVEAL_PATH = "/api/security/reveal"


def key_id(key: str) -> str:
    secret = os.environ.get("MASTER_KEY", "").encode() or _PROCESS_SECRET
    digest = hmac.new(secret, key.encode(), hashlib.sha256).hexdigest()[:24]
    ident = f"AQ.id_{digest}_{key[-4:]}"
    _known[ident] = key
    return ident


def configured_keys() -> list:
    keys = list(settings.API_KEYS or []) + list(settings.VERTEX_API_KEYS or []) + [settings.PAID_KEY]
    return [k for k in keys if k and len(k) >= 8]


def mask(text: str) -> str:
    text = KEY_PATTERN.sub(lambda m: key_id(m.group(0)), text)
    for key in sorted(configured_keys(), key=len, reverse=True):
        if key in text:
            text = text.replace(key, key_id(key))
    return text


def lookup(ident: str):
    if ident not in _known:
        for key in configured_keys():
            key_id(key)
    return _known.get(ident)


def unmask(text: str) -> str:
    return ID_PATTERN.sub(lambda m: lookup(m.group(0)) or m.group(0), text)


def scrub(text: str) -> str:
    """For API clients: remove only our own keys, so model output is never altered."""
    for key in sorted(configured_keys(), key=len, reverse=True):
        if key in text:
            text = text.replace(key, "[REDACTED_KEY]")
    return text


def rewriting_send(send, transform):
    """Wrap an ASGI send so textual response bodies pass through transform."""
    start, buffer, kind = None, b"", None

    async def wrapped(message):
        nonlocal start, buffer, kind
        if message["type"] == "http.response.start":
            content_type = dict(message["headers"]).get(b"content-type", b"")
            if b"event-stream" in content_type or b"ndjson" in content_type:
                kind = "stream"
            elif any(t in content_type for t in (b"json", b"html", b"text/plain")):
                kind = "whole"
            if kind is None:
                return await send(message)
            start = message
            if kind == "stream":
                start["headers"] = [(k, v) for k, v in start["headers"] if k != b"content-length"]
                await send(start)
            return
        if message["type"] != "http.response.body" or kind is None:
            return await send(message)
        buffer += message.get("body", b"")
        more_body = message.get("more_body", False)
        if kind == "stream":
            cut = buffer.rfind(b"\n") + 1 if more_body else len(buffer)
            out, buffer = buffer[:cut], buffer[cut:]
            await send({"type": "http.response.body", "more_body": more_body,
                        "body": transform(out.decode("utf-8", "replace")).encode()})
        elif not more_body:
            out = transform(buffer.decode("utf-8", "replace")).encode()
            start["headers"] = [(k, v) for k, v in start["headers"] if k != b"content-length"]
            start["headers"].append((b"content-length", str(len(out)).encode()))
            await send(start)
            await send({"type": "http.response.body", "body": out})

    return wrapped


class KeyMaskMiddleware:
    """Pure ASGI so it can rewrite bodies and streams.

    Admin requests get reversible ids; everyone else gets our keys removed.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] == REVEAL_PATH or scope["path"].startswith("/static/"):
            return await self.app(scope, receive, send)
        if not scope.get("state", {}).get("admin"):
            return await self.app(scope, receive, rewriting_send(send, scrub))

        scope["path"] = unmask(scope["path"])
        scope["raw_path"] = quote(scope["path"]).encode()
        query = scope.get("query_string", b"").decode()
        if query:
            scope["query_string"] = ID_PATTERN.sub(
                lambda m: quote(lookup(m.group(0)) or m.group(0)), unquote(query) if "%" in query and "AQ.id_" in unquote(query) else query
            ).encode()

        chunks, more = [], True
        while more:
            message = await receive()
            if message["type"] != "http.request":
                break
            chunks.append(message.get("body", b""))
            more = message.get("more_body", False)
        body = unmask(b"".join(chunks).decode("utf-8", "surrogateescape")).encode("utf-8", "surrogateescape")
        headers = [(k, v) for k, v in scope["headers"] if k != b"content-length"]
        headers.append((b"content-length", str(len(body)).encode()))
        scope["headers"] = headers
        sent_body = False

        async def replay():
            nonlocal sent_body
            if not sent_body:
                sent_body = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, rewriting_send(send, mask))
