from contextlib import asynccontextmanager
from fastapi import HTTPException
import httpx
import logging

from app.utils.helpers import parse_upstream_error


@asynccontextmanager
async def handle_route_errors(logger: logging.Logger, operation_name: str, success_message: str = None, failure_message: str = None):
    """
    An async context manager for uniformly handling common errors and logging in FastAPI routes.

    Args:
        logger: Logger instance used for logging.
        operation_name: name of the operation, used in logs and error details.
        success_message: custom message logged on success (optional).
        failure_message: custom message logged on failure (optional).
    """
    default_success_msg = f"{operation_name} request successful"
    default_failure_msg = f"{operation_name} request failed"

    logger.info("-" * 50 + operation_name + "-" * 50)
    try:
        yield
        logger.info(success_message or default_success_msg)
    except HTTPException as http_exc:
        # If it is already an HTTPException, re-raise it, keeping the original status code and detail
        logger.error(f"{failure_message or default_failure_msg}: {http_exc.detail} (Status: {http_exc.status_code})")
        raise http_exc
    except Exception as e:
        logger.error(f"{failure_message or default_failure_msg}: {str(e)}")
        code = e.args[0] if len(e.args) > 1 and isinstance(e.args[0], int) else None
        if code and 400 <= code < 600:
            _, message, _ = parse_upstream_error(e.args[1], default_status_code=code)
            raise HTTPException(status_code=code, detail=message) from e
        error = HTTPException(status_code=500, detail=f"Internal server error during {operation_name}")
        # our own bug, not a key's fault; network errors still rotate keys
        error.local = not isinstance(e, httpx.HTTPError)
        raise error from e
