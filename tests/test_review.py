"""Regressions for the independent review of the hardening commit."""

import asyncio
import datetime
import logging
import sys

import httpx
import pytest

from app.core import auth
from app.main import app
from tests.conftest import CLIENT, GKEY

BEARER = {"Authorization": f"Bearer {CLIENT}"}
GEMINI = {"x-goog-api-key": CLIENT}
CONTENTS = {"contents": [{"role": "user", "parts": [{"text": "hi"}]}]}
CHAT = {"model": "gemini-2.5-flash", "messages": [{"role": "user", "content": "hi"}]}


@pytest.mark.parametrize("path,headers,body", [
    ("/v1beta/models/gemini-2.5-flash:streamGenerateContent", GEMINI, CONTENTS),
    ("/v1beta/models/gemini-2.5-flash:generateContent", GEMINI, CONTENTS),
    ("/v1/chat/completions", BEARER, {**CHAT, "stream": True}),
    ("/openai/v1/chat/completions", BEARER, CHAT),
])
def test_upstream_errors_never_carry_a_gemini_key_to_clients(client, monkeypatch, path, headers, body):
    from app.service.client import api_client

    from app.service.key.key_manager import get_key_manager_instance

    async def revive_keys():
        manager = await get_key_manager_instance()
        await manager.reset_failure_counts()

    client.portal.call(revive_keys)
    real = httpx.AsyncClient

    def upstream(request):
        key = request.headers.get("x-goog-api-key") or request.headers["authorization"].split()[-1]
        message = f"Consumer 'api_key:{key}' has been suspended"
        return httpx.Response(403, json={"error": {"code": 403, "message": message}})

    def fake(*args, **kwargs):
        kwargs.pop("proxy", None)
        return real(*args, transport=httpx.MockTransport(upstream), **kwargs)

    monkeypatch.setattr(api_client.httpx, "AsyncClient", fake)
    r = client.post(path, headers=headers, json=body)
    assert "AIza" not in r.text, r.text[:300]


def test_model_output_that_merely_looks_like_a_key_is_untouched():
    from app.middleware.key_mask import scrub

    example = "AIza" + "Z" * 35
    assert scrub(f"example {example}") == f"example {example}"
    assert GKEY not in scrub(f"oops {GKEY}")


def test_concurrent_logins_cannot_outrun_the_throttle(client):
    async def burst():
        gate = asyncio.Event()

        async def body():
            await gate.wait()
            yield b"password=wrong"

        transport = httpx.ASGITransport(app=app, client=("10.1.2.3", 1))
        async with httpx.AsyncClient(transport=transport, base_url="https://testserver") as c:
            headers = {"content-type": "application/x-www-form-urlencoded"}
            tasks = [asyncio.create_task(c.post("/auth", content=body(), headers=headers)) for _ in range(20)]
            await asyncio.sleep(0.3)
            gate.set()
            return [r.status_code for r in await asyncio.gather(*tasks)]

    codes = client.portal.call(burst)
    assert codes.count(302) == 5 and codes.count(429) == 15, codes


@pytest.mark.parametrize("method", ["get", "delete"])
def test_a_client_cannot_touch_another_clients_file(admin, method):
    from app.database.models import FileState
    from app.database.services import create_file_record

    now = datetime.datetime.now(datetime.timezone.utc)
    name = f"files/victim-{method}"

    async def seed():
        await create_file_record(
            name=name, mime_type="text/plain", size_bytes=1, api_key=GKEY, uri="u", create_time=now,
            update_time=now, expiration_time=now + datetime.timedelta(hours=1), state=FileState.ACTIVE,
            display_name="v", user_token=auth.sha256("sk-someone-else-000000"))

    admin.portal.call(seed)
    r = getattr(admin, method)(f"/v1beta/{name}", headers=GEMINI)
    assert r.status_code == 404, f"{r.status_code} {r.text}"


def test_custom_client_tokens_are_not_logged(client, monkeypatch, capsys):
    from app.config.config import settings

    token = "plaincustomtoken-A1b2c3d4e5"
    monkeypatch.setattr(settings, "ALLOWED_TOKENS", [token])
    for logger in logging.Logger.manager.loggerDict.values():
        if isinstance(logger, logging.Logger):
            for handler in logger.handlers:
                if isinstance(handler, logging.StreamHandler):
                    monkeypatch.setattr(handler, "stream", sys.stdout)
    client.get("/v1beta/models", headers={"x-goog-api-key": token})
    assert token not in capsys.readouterr().out
