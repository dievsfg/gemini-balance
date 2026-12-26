import logging
import re
import sqlite3
import time

import pytest
from fastapi.routing import APIRoute

from app.core import auth
from app.core.redact import redact
from app.main import app
from tests.conftest import ADMIN_PASSWORD, CLIENT, GKEY

PUBLIC = {("GET", "/"), ("POST", "/auth"), ("GET", "/health")}
BEARER = {"Authorization": f"Bearer {CLIENT}"}
EVIL = "<img src=x onerror=alert(1)>"


def routes():
    seen = []

    def walk(items):
        for route in items:
            if isinstance(route, APIRoute):
                seen.extend((m, route.path) for m in route.methods)
            elif hasattr(route, "original_router"):
                walk(route.original_router.routes)

    walk(app.routes)
    return sorted(set(seen))


def test_route_enumeration_is_not_empty():
    assert len(routes()) > 50


@pytest.mark.parametrize("method,path", routes())
def test_no_anonymous_access(client, method, path):
    if (method, path) in PUBLIC:
        pytest.skip("public by design")
    url = re.sub(r"\{[^}]+\}", "x", path)
    r = client.request(method, url, json={}, follow_redirects=False)
    assert r.status_code in (401, 403, 302, 307), f"{method} {path} -> {r.status_code} {r.text[:200]}"
    if r.status_code in (302, 307):
        assert r.headers["location"] == "/"


@pytest.mark.parametrize("method,path", [r for r in routes() if r[1].startswith(("/api/", "/security", "/keys", "/config", "/logs")) or "reset" in r[1] or "verify" in r[1]])
def test_client_key_never_opens_admin(client, method, path):
    url = re.sub(r"\{[^}]+\}", "x", path)
    r = client.request(method, url, json={}, headers={**BEARER, "x-goog-api-key": CLIENT},
                       cookies={auth.SESSION_COOKIE: CLIENT}, follow_redirects=False)
    assert r.status_code in (401, 302), f"{method} {path} -> {r.status_code}"


def test_cors_headers_are_never_sent(admin):
    r = admin.get("/api/config", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_cross_origin_write_refused(admin):
    r = admin.put("/api/config", json={}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    assert admin.put("/api/config", json={}, headers={"Origin": "https://testserver"}).status_code == 200


def test_login_cookie_and_logout(admin):
    cookie = admin.cookies.get(auth.SESSION_COOKIE)
    assert cookie and ADMIN_PASSWORD not in cookie
    assert admin.post("/api/security/logout").status_code == 200
    r = admin.get("/api/config", cookies={auth.SESSION_COOKIE: cookie}, follow_redirects=False)
    assert r.status_code == 401


def test_throttle_is_per_ip_and_returns_429(client):
    codes = [client.post("/auth", data={"password": "nope"}, follow_redirects=False).status_code for _ in range(7)]
    assert codes == [302] * 5 + [429] * 2
    assert auth.login_throttle.retry_after("10.9.9.9") == 0


def test_totp_rfc_vectors():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert auth.totp_at(secret, 59, 8) == "94287082"
    assert auth.totp_at(secret, 1111111109, 8) == "07081804"


def test_totp_required_when_configured(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOTP_SECRET", "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ")
    r = client.post("/auth", data={"password": ADMIN_PASSWORD}, follow_redirects=False)
    assert r.headers["location"] == "/"
    code = auth.totp_at("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", time.time())
    r = client.post("/auth", data={"password": ADMIN_PASSWORD, "otp": code}, follow_redirects=False)
    assert r.headers["location"] == "/keys"
    r = client.post("/auth", data={"password": ADMIN_PASSWORD, "otp": code}, follow_redirects=False)
    assert r.headers["location"] == "/", "a code must not be replayable"


def test_named_client_key_lifecycle(admin):
    made = admin.post("/api/security/client-keys", json={"name": "t"}).json()
    token = made["token"]
    admin.cookies.clear()
    assert admin.get(f"/v1beta/files?key={token}").status_code == 200
    assert admin.get("/v1beta/files", headers={"x-goog-api-key": token}).status_code == 200
    assert admin.get("/api/security/client-keys", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    admin.post("/auth", data={"password": ADMIN_PASSWORD})
    admin.delete(f"/api/security/client-keys/{made['id']}")
    admin.cookies.clear()
    assert admin.get(f"/v1beta/files?key={token}").status_code == 401


def test_config_never_contains_full_key_and_ids_round_trip(admin):
    r = admin.get("/api/config")
    assert GKEY not in r.text and "AUTH_TOKEN" not in r.json()
    ids = r.json()["API_KEYS"]
    assert all(i.startswith("AQ.id_") for i in ids)
    assert GKEY not in admin.get("/api/keys/all").text
    assert GKEY not in admin.get("/api/keys?limit=50").text
    assert admin.put("/api/config", json={"API_KEYS": ids}).status_code == 200
    from app.config.config import settings
    assert GKEY in settings.API_KEYS and len(settings.API_KEYS) == 2
    r = admin.post(f"/gemini/v1beta/reset-fail-count/{ids[0]}")
    assert r.status_code == 200 and r.json()["success"]


def test_reveal_needs_password(admin):
    ident = admin.get("/api/config").json()["API_KEYS"][0]
    assert admin.post("/api/security/reveal", json={"key_id": ident, "password": "x"}).status_code == 403
    r = admin.post("/api/security/reveal", json={"key_id": ident, "password": ADMIN_PASSWORD})
    assert r.json()["key"].startswith("AIza")
    assert "key.reveal" in admin.get("/api/security/audit").text


def test_web_ui_cannot_move_base_url(admin):
    from app.config.config import settings
    before = settings.BASE_URL
    admin.put("/api/config", json={"BASE_URL": "https://evil.example", "AUTH_TOKEN": "x"})
    assert settings.BASE_URL == before


def test_prompt_logging_off_by_default():
    from app.config.config import settings
    assert settings.RECORD_SUCCESS_LOG_DETAIL_ENABLED is False


@pytest.mark.parametrize("path", ["/v1/chat/completions", "/openai/v1/chat/completions", "/hf/v1/chat/completions"])
def test_markup_model_name_rejected(client, path):
    r = client.post(path, headers=BEARER, json={"model": EVIL, "messages": []})
    assert r.status_code in (400, 422)


def test_markup_model_name_in_gemini_path_rejected(client):
    r = client.post("/v1beta/models/%3Cimg%3E:generateContent", headers={"x-goog-api-key": CLIENT}, json={"contents": []})
    assert r.status_code == 400


def test_database_holds_no_plaintext_keys(admin):
    admin.put("/api/config", json={"LOG_LEVEL": "INFO"})
    import asyncio
    from app.database.services import add_request_log
    admin.portal.call(add_request_log, EVIL, GKEY, False, 500, 1)
    dump = "\n".join(sqlite3.connect("data/test.db").iterdump())
    assert "AIza" not in dump and "enc1:" in dump and "<img" not in dump


def test_stats_still_group_by_key(admin):
    from app.database.services import add_request_log
    admin.portal.call(add_request_log, "gemini-test", GKEY, True, 200, 1)
    admin.portal.call(add_request_log, "gemini-test", GKEY, True, 200, 1)
    ident = next(i for i in admin.get("/api/config").json()["API_KEYS"] if i.endswith("AAAA"))
    r = admin.get(f"/api/key-usage-details/{ident}")
    assert r.status_code == 200 and r.json().get("gemini-test", 0) >= 2, r.text


def test_error_log_search_by_partial_key(admin):
    from app.database.services import add_error_log
    admin.portal.call(add_error_log, GKEY, "gemini-test", "t", "boom", 500, None)
    r = admin.get("/api/logs/errors?key_search=AAAA")
    assert r.status_code == 200 and r.json()["total"] >= 1 and GKEY not in r.text


def test_unhandled_error_and_logs_hide_secrets(capsys):
    text = redact(f"GET https://x/models?key={GKEY}&a=1 Bearer {CLIENT} {GKEY}")
    assert GKEY not in text and CLIENT not in text


def test_upload_init_logs_no_secrets_and_url_has_client_token(client, monkeypatch, capsys):
    import httpx
    from app.service.files import files_service

    class Fake(httpx.AsyncClient):
        def __init__(self, *a, **k):
            def handler(request):
                assert "key=" not in str(request.url)
                assert request.headers["x-goog-api-key"].startswith("AIza")
                return httpx.Response(200, json={}, headers={
                    "x-goog-upload-url": "https://generativelanguage.googleapis.com/upload/v1beta/files?upload_id=abc"})
            super().__init__(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(files_service, "AsyncClient", Fake)
    for logger in logging.Logger.manager.loggerDict.values():
        if isinstance(logger, logging.Logger):
            for h in logger.handlers:
                if isinstance(h, logging.StreamHandler):
                    monkeypatch.setattr(h, "stream", __import__("sys").stdout)
    r = client.post("/upload/v1beta/files", headers={"x-goog-api-key": CLIENT}, json={"file": {"displayName": "a"}})
    assert r.status_code == 200, r.text
    assert r.headers["x-goog-upload-url"].endswith(f"key={CLIENT}")
    out = capsys.readouterr().out
    assert GKEY not in out and CLIENT not in out
    assert client.post("/upload/v1beta/files?upload_id=abc", headers={"x-goog-api-key": "sk-other-000000000"}).status_code == 401


def test_pages_load_nothing_from_other_hosts(admin):
    for path in ("/", "/keys", "/config", "/logs", "/security"):
        r = admin.get(path)
        assert r.status_code == 200, path
        assert not re.findall(r'<(?:script|link|img)[^>]+(?:src|href)="https?://(?!testserver)', r.text), path
        assert "default-src 'self'" in r.headers["content-security-policy"]


def test_service_worker_only_caches_static():
    source = open("/app/app/static/service-worker.js").read()
    assert "startsWith('/static/')" in source


def test_placeholder_text_is_never_saved_as_a_key(admin):
    from app.config.config import settings
    ids = admin.get("/api/config").json()["API_KEYS"]
    before = list(settings.API_KEYS)
    admin.put("/api/config", json={"API_KEYS": ids + ["Enter an API key here", ""]})
    assert settings.API_KEYS == before
