"""
Route configuration module, responsible for setting up and configuring the application's routes
"""

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.config.config import settings
from app.core import auth
from app.core.auth import is_admin
from app.log.logger import get_routes_logger
from app.router import (
    config_routes,
    error_log_routes,
    files_routes,
    gemini_routes,
    key_routes,
    openai_compatiable_routes,
    openai_routes,
    scheduler_routes,
    security_routes,
    stats_routes,
    version_routes,
    vertex_express_routes,
)
from app.service.key.key_manager import get_key_manager_instance
from app.service.stats.stats_service import StatsService
from app.utils.static_version import get_static_url

logger = get_routes_logger()

templates = Jinja2Templates(directory="app/templates")
# Set template global variables
templates.env.globals["static_url"] = get_static_url


def setup_routers(app: FastAPI) -> None:
    """
    Set up the application's routes

    Args:
        app: FastAPI application instance
    """
    app.include_router(openai_routes.router)
    app.include_router(gemini_routes.router)
    app.include_router(gemini_routes.router_v1beta)
    app.include_router(config_routes.router)
    app.include_router(error_log_routes.router)
    app.include_router(scheduler_routes.router)
    app.include_router(stats_routes.router)
    app.include_router(version_routes.router)
    app.include_router(openai_compatiable_routes.router)
    app.include_router(vertex_express_routes.router)
    app.include_router(files_routes.router)
    app.include_router(key_routes.router)
    app.include_router(security_routes.router)

    setup_page_routes(app)

    setup_health_routes(app)
    setup_api_stats_routes(app)


def setup_page_routes(app: FastAPI) -> None:
    """
    Set up page-related routes

    Args:
        app: FastAPI application instance
    """

    @app.get("/", response_class=HTMLResponse)
    async def auth_page(request: Request):
        """Authentication page"""
        return templates.TemplateResponse(request=request, name="auth.html")

    @app.post("/auth")
    async def authenticate(request: Request):
        """Handle authentication requests"""
        ip = auth.client_ip(request)
        form = await request.form()
        # no await between the check and the record, or parallel requests slip past
        wait = auth.login_throttle.retry_after(ip)
        if wait:
            return JSONResponse(status_code=429, content={"error": "Too many attempts"},
                                headers={"Retry-After": str(wait)})
        auth.login_throttle.fail(ip)
        password = str(form.get("password") or "")
        if not (password and auth.verify_password(password)
                and await auth.verify_second_factor(str(form.get("otp") or ""))):
            logger.warning(f"Failed login from {ip}")
            await auth.audit(request, "login.failure")
            return RedirectResponse(url="/", status_code=302)
        auth.login_throttle.reset(ip)
        await auth.audit(request, "login.success")
        response = RedirectResponse(url="/keys", status_code=302)
        response.set_cookie(
            key=auth.SESSION_COOKIE, value=await auth.create_session(), httponly=True,
            secure=True, samesite="strict", max_age=auth.ABSOLUTE_SECONDS, path="/",
        )
        return response

    @app.get("/keys", response_class=HTMLResponse)
    async def keys_page(request: Request):
        """Key management page"""
        try:
            if not is_admin(request):
                logger.warning("Unauthorized access attempt to keys page")
                return RedirectResponse(url="/", status_code=302)

            key_manager = await get_key_manager_instance()
            keys_status = await key_manager.get_keys_by_status()
            total_keys = len(keys_status["valid_keys"]) + len(
                keys_status["invalid_keys"]
            )
            valid_key_count = len(keys_status["valid_keys"])
            invalid_key_count = len(keys_status["invalid_keys"])

            stats_service = StatsService()
            api_stats = await stats_service.get_api_usage_stats()
            logger.info(f"API stats retrieved: {api_stats}")

            logger.info(f"Keys status retrieved successfully. Total keys: {total_keys}")
            return templates.TemplateResponse(
                request=request,
                name="keys_status.html",
                context={
                    "valid_keys": {},
                    "invalid_keys": {},
                    "total_keys": total_keys,
                    "valid_key_count": valid_key_count,
                    "invalid_key_count": invalid_key_count,
                    "api_stats": api_stats,
                },
            )
        except Exception as e:
            logger.error(f"Error retrieving keys status or API stats: {str(e)}")
            # Even if there's an error, render the page with whatever data is available
            # or with empty/default values, so the frontend can still load.
            return templates.TemplateResponse(
                request=request,
                name="keys_status.html",
                context={
                    "valid_keys": {},
                    "invalid_keys": {},
                    "total_keys": 0,
                    "valid_key_count": 0,
                    "invalid_key_count": 0,
                    "api_stats": {  # Provide a default structure for api_stats
                        "calls_1m": {"total": 0, "success": 0, "failure": 0},
                        "calls_1h": {"total": 0, "success": 0, "failure": 0},
                        "calls_24h": {"total": 0, "success": 0, "failure": 0},
                        "calls_today": {"total": 0, "success": 0, "failure": 0},
                        "calls_month": {"total": 0, "success": 0, "failure": 0},
                    },
                },
            )

    @app.get("/config", response_class=HTMLResponse)
    async def config_page(request: Request):
        """Configuration editor page"""
        try:
            if not is_admin(request):
                logger.warning("Unauthorized access attempt to config page")
                return RedirectResponse(url="/", status_code=302)

            logger.info("Config page accessed successfully")
            return templates.TemplateResponse(
                request=request, name="config_editor.html"
            )
        except Exception as e:
            logger.error(f"Error accessing config page: {str(e)}")
            raise

    @app.get("/logs", response_class=HTMLResponse)
    async def logs_page(request: Request):
        """Error log page"""
        try:
            if not is_admin(request):
                logger.warning("Unauthorized access attempt to logs page")
                return RedirectResponse(url="/", status_code=302)

            logger.info("Logs page accessed successfully")
            return templates.TemplateResponse(request=request, name="error_logs.html")
        except Exception as e:
            logger.error(f"Error accessing logs page: {str(e)}")
            raise


def setup_health_routes(app: FastAPI) -> None:
    """
    Set up health check routes

    Args:
        app: FastAPI application instance
    """

    @app.get("/health")
    async def health_check(request: Request):
        """Health check endpoint"""
        logger.info("Health check endpoint called")
        return {"status": "healthy"}


def setup_api_stats_routes(app: FastAPI) -> None:
    """
    Set up API statistics routes

    Args:
        app: FastAPI application instance
    """

    @app.get("/api/stats/summary")
    async def api_stats_summary(request: Request):
        """Get the key statistics and API call summary shown at the top of the dashboard (for partial refresh by the frontend)"""
        try:
            if not is_admin(request):
                logger.warning("Unauthorized access attempt to API stats summary")
                return JSONResponse(status_code=401, content={"error": "Unauthorized"})

            key_manager = await get_key_manager_instance()
            keys_status = await key_manager.get_keys_by_status()
            valid_key_count = len(keys_status.get("valid_keys", []))
            invalid_key_count = len(keys_status.get("invalid_keys", []))
            total_keys = valid_key_count + invalid_key_count

            stats_service = StatsService()
            api_stats = await stats_service.get_api_usage_stats()

            return {
                "total_keys": total_keys,
                "valid_key_count": valid_key_count,
                "invalid_key_count": invalid_key_count,
                "api_stats": api_stats,
            }
        except Exception as e:
            logger.error(f"Error fetching API stats summary: {str(e)}")
            return JSONResponse(
                status_code=500, content={"error": "Internal server error"}
            )

    @app.get("/api/stats/details")
    async def api_stats_details(request: Request, period: str):
        """Get API call details for the given time period"""
        try:
            if not is_admin(request):
                logger.warning("Unauthorized access attempt to API stats details")
                return {"error": "Unauthorized"}, 401

            logger.info(f"Fetching API call details for period: {period}")
            stats_service = StatsService()
            details = await stats_service.get_api_call_details(period)
            return details
        except ValueError as e:
            logger.warning(
                f"Invalid period requested for API stats details: {period} - {str(e)}"
            )
            return {"error": str(e)}, 400
        except Exception as e:
            logger.error(
                f"Error fetching API stats details for period {period}: {str(e)}"
            )
            return {"error": "Internal server error"}, 500

    @app.get("/api/stats/attention-keys")
    async def api_stats_attention_keys(
        request: Request, limit: int = 20, status_code: int = 429
    ):
        """Return the keys with the most occurrences of a given error code in the last 24 hours (only those in the in-memory key list). Default error code 429."""
        try:
            if not is_admin(request):
                logger.warning("Unauthorized access attempt to attention-keys")
                return {"error": "Unauthorized"}, 401

            # Support the full range of standard HTTP status codes
            # if not isinstance(status_code, int) or status_code < 100 or status_code > 599:
            #     return {"error": f"Unsupported status_code: {status_code}"}, 400

            key_manager = await get_key_manager_instance()
            keys_status = await key_manager.get_keys_by_status()
            in_memory_keys = set(keys_status.get("valid_keys", [])) | set(
                keys_status.get("invalid_keys", [])
            )
            stats_service = StatsService()
            data = await stats_service.get_attention_keys_last_24h(
                in_memory_keys, limit, status_code
            )
            return data
        except Exception as e:
            logger.error(f"Error fetching attention keys: {e}")
            return {"error": "Internal server error"}, 500

    @app.get("/api/stats/key-details")
    async def api_stats_key_details(request: Request, key: str, period: str):
        """Get call details of the specified key within the given time period"""
        try:
            if not is_admin(request):
                logger.warning("Unauthorized access attempt to API key stats details")
                return {"error": "Unauthorized"}, 401

            logger.info(
                f"Fetching key call details for key=...{key[-4:] if key else ''}, period: {period}"
            )
            stats_service = StatsService()
            details = await stats_service.get_key_call_details(key, period)
            return details
        except ValueError as e:
            logger.warning(
                f"Invalid period requested for key stats details: {period} - {str(e)}"
            )
            return {"error": str(e)}, 400
        except Exception as e:
            logger.error(
                f"Error fetching key stats details for period {period}: {str(e)}"
            )
            return {"error": "Internal server error"}, 500
