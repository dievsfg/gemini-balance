"""Admin-only: client keys, key reveal, sessions, audit log."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from app.core import auth
from app.middleware.key_mask import lookup
from app.utils.static_version import get_static_url

router = APIRouter(dependencies=[Depends(auth.require_admin)])
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["static_url"] = get_static_url


class NewKey(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    rpm: int = Field(0, ge=0, le=10000)


class Reveal(BaseModel):
    key_id: str
    password: str


class KeyList(BaseModel):
    keys: List[str]


@router.get("/security", response_class=HTMLResponse)
async def security_page(request: Request):
    return templates.TemplateResponse(request=request, name="security.html")


@router.get("/api/security/client-keys")
async def get_client_keys():
    return await auth.list_client_keys()


@router.post("/api/security/client-keys")
async def add_client_key(data: NewKey, request: Request):
    key_id, token = await auth.create_client_key(data.name, data.rpm)
    await auth.audit(request, "client_key.create", f"{key_id}:{data.name}")
    return {"id": key_id, "token": token}


@router.delete("/api/security/client-keys/{key_id}")
async def delete_client_key(key_id: int, request: Request):
    await auth.revoke_client_key(key_id)
    await auth.audit(request, "client_key.revoke", str(key_id))
    return {"success": True}


@router.post("/api/security/key-ids")
async def key_ids(data: KeyList):
    """Echo: the response mask turns real keys into ids (used by bulk delete)."""
    return {"keys": data.keys}


@router.post("/api/security/reveal")
async def reveal(data: Reveal, request: Request):
    ip = auth.client_ip(request)
    if auth.login_throttle.retry_after(ip):
        raise HTTPException(status_code=429, detail="Too many attempts")
    if not auth.verify_password(data.password):
        auth.login_throttle.fail(ip)
        await auth.audit(request, "key.reveal.denied", data.key_id)
        raise HTTPException(status_code=403, detail="Wrong password")
    key = lookup(data.key_id.strip())
    if not key:
        raise HTTPException(status_code=404, detail="Unknown key id")
    await auth.audit(request, "key.reveal", data.key_id)
    return {"key": key}


@router.get("/api/security/audit")
async def audit_log():
    return await auth.read_audit()


@router.post("/api/security/logout")
async def logout(request: Request):
    await auth.end_session(request.cookies.get(auth.SESSION_COOKIE, ""))
    response = JSONResponse({"success": True})
    response.delete_cookie(auth.SESSION_COOKIE, path="/", secure=True, httponly=True)
    return response


@router.post("/api/security/logout-all")
async def logout_all(request: Request):
    await auth.end_all_sessions()
    await auth.audit(request, "session.logout_all")
    response = JSONResponse({"success": True})
    response.delete_cookie(auth.SESSION_COOKIE, path="/", secure=True, httponly=True)
    return response
