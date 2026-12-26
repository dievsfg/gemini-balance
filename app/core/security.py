from typing import Optional

from fastapi import Header, HTTPException

from app.core.auth import check_client_token
from app.log.logger import get_security_logger

logger = get_security_logger()


class SecurityService:
    """API-key checks. Admin login lives in app.core.auth and is separate."""

    async def verify_key(self, key: str):
        if not await check_client_token(key):
            logger.error("Invalid key")
            raise HTTPException(status_code=401, detail="Invalid key")
        return key

    async def verify_authorization(self, authorization: Optional[str] = Header(None)) -> str:
        if not authorization:
            logger.error("Missing Authorization header")
            raise HTTPException(status_code=401, detail="Missing Authorization header")
        if not authorization.startswith("Bearer "):
            logger.error("Invalid Authorization header format")
            raise HTTPException(status_code=401, detail="Invalid Authorization header format")
        token = authorization[len("Bearer "):]
        if not await check_client_token(token):
            logger.error("Invalid token")
            raise HTTPException(status_code=401, detail="Invalid token")
        return token

    async def verify_goog_api_key(self, x_goog_api_key: Optional[str] = Header(None)) -> str:
        """Verify the Google API key"""
        if not await check_client_token(x_goog_api_key):
            logger.error("Invalid or missing x-goog-api-key")
            raise HTTPException(status_code=401, detail="Invalid x-goog-api-key")
        return x_goog_api_key

    async def verify_key_or_goog_api_key(
        self, key: Optional[str] = None, x_goog_api_key: Optional[str] = Header(None)
    ) -> str:
        """Verify the key in the URL or the x-goog-api-key request header"""
        for candidate in (x_goog_api_key, key):
            if await check_client_token(candidate):
                return candidate
        logger.error("Missing or invalid API key")
        raise HTTPException(status_code=401, detail="Missing or invalid API key")
