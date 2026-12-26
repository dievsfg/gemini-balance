"""
Middleware configuration module, responsible for setting up and configuring the application's middleware
"""

import os
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.auth import SESSION_COOKIE, validate_session
from app.core.constants import API_VERSION
from app.log.logger import get_middleware_logger
from app.middleware.key_mask import KeyMaskMiddleware
from app.middleware.smart_routing_middleware import SmartRoutingMiddleware

logger = get_middleware_logger()

# Default deny. Anything not listed here needs an admin session.
PUBLIC = {("GET", "/"), ("HEAD", "/"), ("POST", "/auth"), ("GET", "/health")}
# Authenticated per route with a client API key.
API_PREFIXES = (
    "/v1/", f"/{API_VERSION}/", "/openai/v1/", "/hf/v1/",
    f"/gemini/{API_VERSION}/models", f"/gemini/{API_VERSION}/files", "/gemini/upload/", "/upload/",
    f"/vertex-express/{API_VERSION}/", "/vertex-express/v1/",
)
CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; object-src 'none'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)


def same_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    if origin is None:
        return True
    expected = os.environ.get("PUBLIC_ORIGIN", "").rstrip("/")
    if expected:
        return origin == expected
    return urlsplit(origin).netloc == request.headers.get("host")


class AuthMiddleware(BaseHTTPMiddleware):
    """Authentication middleware: deny by default"""

    async def dispatch(self, request: Request, call_next):
        path, method = request.url.path, request.method
        is_static = path.startswith("/static/")
        is_api = path.startswith(API_PREFIXES)
        request.state.admin = False

        if not is_static and not is_api:
            if method not in ("GET", "HEAD", "OPTIONS") and not same_origin(request):
                return JSONResponse(status_code=403, content={"error": "Cross-origin request refused"})
            request.state.admin = await validate_session(request.cookies.get(SESSION_COOKIE))
            if not request.state.admin and (method, path) not in PUBLIC:
                logger.warning(f"Unauthorized access attempt to {path}")
                if method == "GET" and not path.startswith("/api/"):
                    return RedirectResponse(url="/", status_code=302)
                return JSONResponse(status_code=401, content={"error": "Not authenticated"})

        response = await call_next(request)
        if not is_api:
            response.headers["Content-Security-Policy"] = CSP
            response.headers["X-Frame-Options"] = "DENY"
            if not is_static:
                response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        return response


def setup_middlewares(app: FastAPI) -> None:
    """
    Set up the application's middleware (those added later are outermost). No CORS: browsers on other origins get nothing.
    """
    app.add_middleware(KeyMaskMiddleware)
    app.add_middleware(SmartRoutingMiddleware)
    app.add_middleware(AuthMiddleware)
