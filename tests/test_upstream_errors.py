"""Client mistakes must not cost keys; thinking levels adapt; requests pass through intact."""

import json
import time

import httpx
import pytest

from app.service.key.key_manager import get_key_manager_instance
from tests.conftest import CLIENT, GKEY

BEARER = {"Authorization": f"Bearer {CLIENT}"}
MODEL = "gemini-flash-latest"
CHAT = {"model": MODEL, "messages": [{"role": "user", "content": "hi"}]}
OK_OPENAI = {"choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}]}
OK_GEMINI = {"candidates": [{"content": {"parts": [{"text": "ok"}], "role": "model"}, "finishReason": "STOP"}]}
THINKING = "Thinking level MINIMAL is not supported for this model. Please retry with other thinking level."


def err(code, message, status="INVALID_ARGUMENT"):
    return httpx.Response(code, json=[{"error": {"code": code, "message": message, "status": status}}])


@pytest.fixture
def upstream(client, monkeypatch):
    """Install a fake Google; returns the list of (url, json body) it received."""
    from app.service.client import api_client

    async def reset():
        await (await get_key_manager_instance()).reset_failure_counts()

    client.portal.call(reset)
    seen, real = [], httpx.AsyncClient

    def install(reply):
        def handler(request):
            body = json.loads(request.content or b"{}")
            seen.append((str(request.url), body))
            return reply(str(request.url), body)

        def fake(*args, **kwargs):
            kwargs.pop("proxy", None)
            return real(*args, transport=httpx.MockTransport(handler), **kwargs)

        monkeypatch.setattr(api_client.httpx, "AsyncClient", fake)
        return seen

    yield install
    client.portal.call(reset)


def healthy(client):
    async def check():
        manager = await get_key_manager_instance()
        return (max(manager.key_failure_counts.values()),
                sum(sum(c.values()) for c in manager.model_key_failure_counts.values()))

    return client.portal.call(check)


@pytest.mark.parametrize("path", ["/openai/v1/chat/completions", "/v1/chat/completions"])
@pytest.mark.parametrize("stream", [False, True])
def test_bad_request_returns_googles_error_and_costs_no_key(client, upstream, path, stream):
    seen = upstream(lambda url, body: err(400, "Invalid value at 'contents'"))
    for _ in range(5):
        r = client.post(path, headers=BEARER, json={**CHAT, "stream": stream})
        assert r.status_code == 400, f"{r.status_code} {r.text[:200]}"
        assert "Invalid value" in r.text
    assert len(seen) == 5, "a bad request must not be retried on other keys"
    assert healthy(client) == (0, 0)


def test_bad_native_request_costs_no_key(client, upstream):
    upstream(lambda url, body: err(400, "Invalid value at 'contents'"))
    r = client.post(f"/v1beta/models/{MODEL}:generateContent", headers={"x-goog-api-key": CLIENT},
                    json={"contents": [{"role": "user", "parts": [{"text": "hi"}]}]})
    assert r.status_code == 400 and healthy(client) == (0, 0)


def test_a_really_invalid_key_is_still_counted(client, upstream):
    upstream(lambda url, body: err(400, "API key not valid. Please pass a valid API key."))
    client.post("/openai/v1/chat/completions", headers=BEARER, json=CHAT)
    assert healthy(client)[0] >= 1


def test_upstream_auth_failure_is_not_reported_as_the_callers(client, upstream):
    upstream(lambda url, body: err(403, "Permission denied", "PERMISSION_DENIED"))
    r = client.post("/openai/v1/chat/completions", headers=BEARER, json=CHAT)
    assert r.status_code == 502, r.text


@pytest.mark.parametrize("stream", [False, True])
def test_unsupported_thinking_level_is_adapted(client, upstream, stream):
    def reply(url, body):
        if body.get("reasoning_effort") == "minimal":
            return err(400, THINKING)
        if body.get("stream"):
            chunk = {"choices": [{"index": 0, "delta": {"content": "ok"}}]}
            return httpx.Response(200, text=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n")
        return httpx.Response(200, json=OK_OPENAI)

    seen = upstream(reply)
    r = client.post("/openai/v1/chat/completions", headers=BEARER,
                    json={**CHAT, "stream": stream, "reasoning_effort": "minimal"})
    assert r.status_code == 200 and "ok" in r.text, r.text[:300]
    assert [b.get("reasoning_effort") for _, b in seen] == ["minimal", "low"]
    assert healthy(client) == (0, 0)


def test_native_thinking_level_is_adapted_then_dropped(client, upstream):
    def reply(url, body):
        if "thinkingConfig" in body.get("generationConfig", {}):
            return err(400, THINKING)
        return httpx.Response(200, json=OK_GEMINI)

    seen = upstream(reply)
    r = client.post(f"/v1beta/models/{MODEL}:generateContent", headers={"x-goog-api-key": CLIENT},
                    json={"contents": [{"role": "user", "parts": [{"text": "hi"}]}],
                          "generationConfig": {"thinkingConfig": {"thinkingLevel": "MINIMAL"}}})
    assert r.status_code == 200, r.text
    levels = [b["generationConfig"].get("thinkingConfig", {}).get("thinkingLevel") for _, b in seen]
    assert levels == ["MINIMAL", "LOW", None]


@pytest.mark.parametrize("code", [500, 503])
def test_google_overload_does_not_disable_keys(client, upstream, code):
    upstream(lambda url, body: err(code, "The model is overloaded", "UNAVAILABLE"))
    for _ in range(6):
        client.post("/openai/v1/chat/completions", headers=BEARER, json=CHAT)
    assert healthy(client) == (0, 0)


def test_rate_limited_keys_recover_after_a_cooldown(client, upstream, monkeypatch):
    upstream(lambda url, body: err(429, "Resource has been exhausted (quota)", "RESOURCE_EXHAUSTED"))
    for _ in range(4):
        client.post("/openai/v1/chat/completions", headers=BEARER, json=CHAT)
    r = client.post("/openai/v1/chat/completions", headers=BEARER, json=CHAT)
    assert r.status_code == 429
    upstream(lambda url, body: httpx.Response(200, json=OK_OPENAI))
    later = time.monotonic() + 3600
    monkeypatch.setattr(time, "monotonic", lambda: later)
    assert client.post("/openai/v1/chat/completions", headers=BEARER, json=CHAT).status_code == 200


def test_openai_route_forwards_what_was_sent_and_nothing_else(client, upstream):
    seen = upstream(lambda url, body: httpx.Response(200, json=OK_OPENAI))
    sent = {**CHAT, "max_completion_tokens": 50, "tool_choice": {"type": "function", "function": {"name": "f"}},
            "stream_options": {"include_usage": True}}
    r = client.post("/openai/v1/chat/completions", headers=BEARER, json=sent)
    assert r.status_code == 200, r.text
    assert seen[0][1] == sent


def test_v1_route_marks_tool_calls_and_honours_max_completion_tokens(client, upstream):
    reply = {"candidates": [{"content": {"parts": [{"functionCall": {"name": "f", "args": {}}}]},
                             "finishReason": "STOP"}]}
    seen = upstream(lambda url, body: httpx.Response(200, json=reply))
    r = client.post("/v1/chat/completions", headers=BEARER, json={**CHAT, "max_completion_tokens": 50})
    assert r.json()["choices"][0]["finish_reason"] == "tool_calls", r.text
    assert seen[0][1]["generationConfig"]["maxOutputTokens"] == 50


def test_a_streamed_request_is_counted_once(client, upstream):
    from app.database.connection import database

    async def rows():
        return (await database.fetch_one("select count(*) as n from t_request_log"))["n"]

    upstream(lambda url, body: httpx.Response(200, text="data: {\"choices\":[]}\n\ndata: [DONE]\n\n"))
    before = client.portal.call(rows)
    client.post("/openai/v1/chat/completions", headers=BEARER, json={**CHAT, "stream": True})
    assert client.portal.call(rows) == before + 1


def test_googles_list_shaped_errors_become_a_plain_message(client, upstream):
    upstream(lambda url, body: err(400, "Invalid value at 'contents'"))
    r = client.post("/openai/v1/chat/completions", headers=BEARER, json=CHAT)
    assert r.json()["error"]["message"] == "Invalid value at 'contents'", r.text
