
import asyncio
from functools import wraps
from typing import Callable, TypeVar

from fastapi import HTTPException

from app.config.config import settings
from app.log.logger import get_retry_logger
from app.utils.helpers import calculate_retry_delay, redact_key_for_logging

T = TypeVar("T")
logger = get_retry_logger()


class RetryHandler:
    """Retry handling decorator"""

    def __init__(self, key_arg: str = "api_key"):
        self.key_arg = key_arg

    def __call__(self, func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        async def wrapper(*args, **kwargs) -> T:
            last_exception = None

            for attempt in range(settings.MAX_RETRIES):
                retries = attempt + 1
                try:
                    return await func(*args, **kwargs)
                except Exception as e:
                    last_exception = e
                    if getattr(e, "local", False):
                        break
                    logger.warning(
                        f"API call failed with error: {str(e)}. Attempt {retries} of {settings.MAX_RETRIES}"
                    )

                    # Get key_manager from the function arguments
                    key_manager = kwargs.get("key_manager")
                    if key_manager:
                        old_key = kwargs.get(self.key_arg)
                        model_name = kwargs.get("model") or kwargs.get("model_name")
                        if not model_name and "request" in kwargs:
                            req_obj = kwargs["request"]
                            if hasattr(req_obj, "model") and getattr(req_obj, "model", None):
                                model_name = req_obj.model
                            elif hasattr(req_obj, "model_name") and getattr(req_obj, "model_name", None):
                                model_name = req_obj.model_name
                        status_code = getattr(e, "status_code", None) or (
                            e.args[0] if e.args and isinstance(e.args[0], int) else None
                        )
                        error_msg = str(e)
                        new_key = await key_manager.handle_api_failure(
                            old_key,
                            retries,
                            model_name=model_name,
                            status_code=status_code,
                            error_msg=error_msg,
                        )
                        if new_key:
                            kwargs[self.key_arg] = new_key
                            logger.info(f"Switched to new API key: {redact_key_for_logging(new_key)}")
                            if retries < settings.MAX_RETRIES:
                                delay = calculate_retry_delay(retries, settings.RETRY_INTERVALS)
                                if delay > 0:
                                    logger.info(f"Waiting {delay:.2f}s before retry attempt {retries + 1}...")
                                    await asyncio.sleep(delay)
                        else:
                            logger.error(f"Not retrying after attempt {retries}.")
                            break

            logger.error(
                f"All retry attempts failed, raising final exception: {str(last_exception)}"
            )
            if getattr(last_exception, "status_code", None) in (401, 403):
                # Google refused our key: the caller's own key is fine
                raise HTTPException(status_code=502, detail="Upstream rejected the request")
            raise last_exception

        return wrapper
