from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.config.config import settings
from app.core.constants import API_VERSION
from app.core.security import SecurityService
from app.domain.gemini_models import GeminiRequest
from app.handler.error_handler import handle_route_errors
from app.handler.retry_handler import RetryHandler
from app.log.logger import get_vertex_express_logger
from app.service.chat.vertex_express_chat_service import GeminiChatService
from app.service.key.key_manager import KeyManager, get_key_manager_instance
from app.service.model.model_service import ModelService
from app.utils.helpers import redact_key_for_logging

router = APIRouter(prefix=f"/vertex-express/{API_VERSION}")
logger = get_vertex_express_logger()

security_service = SecurityService()
model_service = ModelService()


async def get_key_manager():
    """Get the key manager instance"""
    return await get_key_manager_instance()


async def get_next_working_key(
    request: Request, key_manager: KeyManager = Depends(get_key_manager)
):
    """Get the next available Vertex API key"""
    model_name = request.path_params.get("model_name") or request.path_params.get("model")
    if not model_name:
        model_name = request.query_params.get("model")
    if not model_name:
        try:
            body_bytes = await request.body()
            if body_bytes:
                import json
                body_json = json.loads(body_bytes)
                if isinstance(body_json, dict):
                    model_name = body_json.get("model")
        except Exception:
            pass
    return await key_manager.get_next_working_vertex_key(model_name=model_name)


async def get_chat_service(key_manager: KeyManager = Depends(get_key_manager)):
    """Get the Gemini chat service instance"""
    return GeminiChatService(settings.VERTEX_EXPRESS_BASE_URL, key_manager)


@router.get("/models")
async def list_models(
    allowed_token=Depends(security_service.verify_key_or_goog_api_key),
    key_manager: KeyManager = Depends(get_key_manager),
):
    """Get the list of available Gemini models, adding derived models (search, image, non-thinking) according to the configuration."""
    operation_name = "list_gemini_models"
    logger.info("-" * 50 + operation_name + "-" * 50)
    logger.info("Handling Gemini models list request")

    try:
        api_key = await key_manager.get_random_valid_key()
        if not api_key:
            raise HTTPException(
                status_code=503, detail="No valid API keys available to fetch models."
            )
        logger.info(f"Using API key: {redact_key_for_logging(api_key)}")

        models_data = await model_service.get_gemini_models(api_key)
        if not models_data or "models" not in models_data:
            raise HTTPException(
                status_code=500, detail="Failed to fetch base models list."
            )

        models_json = model_service.build_gemini_models_response(models_data)

        logger.info("Gemini models list request successful")
        return models_json
    except HTTPException as http_exc:
        raise http_exc
    except Exception as e:
        logger.error(f"Error getting Gemini models list: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail="Internal server error while fetching Gemini models list",
        ) from e


@router.post("/models/{model_name}:generateContent")
@RetryHandler(key_arg="api_key")
async def generate_content(
    model_name: str,
    request: GeminiRequest,
    allowed_token=Depends(security_service.verify_key_or_goog_api_key),
    api_key: str = Depends(get_next_working_key),
    key_manager: KeyManager = Depends(get_key_manager),
    chat_service: GeminiChatService = Depends(get_chat_service),
):
    """Handle Gemini non-streaming content generation requests."""
    operation_name = "gemini_generate_content"
    async with handle_route_errors(
        logger, operation_name, failure_message="Content generation failed"
    ):
        logger.info(
            f"Handling Gemini content generation request for model: {model_name}"
        )
        logger.debug(f"Request: \n{request.model_dump_json(indent=2)}")
        logger.info(f"Using API key: {redact_key_for_logging(api_key)}")

        if not await model_service.check_model_support(model_name):
            raise HTTPException(
                status_code=400, detail=f"Model {model_name} is not supported"
            )

        response = await chat_service.generate_content(
            model=model_name, request=request, api_key=api_key
        )
        return response


@router.post("/models/{model_name}:streamGenerateContent")
@RetryHandler(key_arg="api_key")
async def stream_generate_content(
    model_name: str,
    request: GeminiRequest,
    allowed_token=Depends(security_service.verify_key_or_goog_api_key),
    api_key: str = Depends(get_next_working_key),
    key_manager: KeyManager = Depends(get_key_manager),
    chat_service: GeminiChatService = Depends(get_chat_service),
):
    """Handle Gemini streaming content generation requests."""
    operation_name = "gemini_stream_generate_content"
    async with handle_route_errors(
        logger, operation_name, failure_message="Streaming request initiation failed"
    ):
        logger.info(
            f"Handling Gemini streaming content generation for model: {model_name}"
        )
        logger.debug(f"Request: \n{request.model_dump_json(indent=2)}")
        logger.info(f"Using API key: {redact_key_for_logging(api_key)}")

        if not await model_service.check_model_support(model_name):
            raise HTTPException(
                status_code=400, detail=f"Model {model_name} is not supported"
            )

        raw_stream = chat_service.stream_generate_content(
            model=model_name, request=request, api_key=api_key
        )
        try:
            # Try to get the first chunk to determine whether it is normal SSE (data: prefix) or error JSON
            first_chunk = await raw_stream.__anext__()
        except StopAsyncIteration:
            # If the stream ends immediately, fall back to standard SSE output
            return StreamingResponse(raw_stream, media_type="text/event-stream")
        except Exception as e:
            # Stream initialization error; return a 500 error directly
            return JSONResponse(
                content={"error": {"code": e.args[0], "message": e.args[1]}},
                status_code=e.args[0],
            )

        # If it starts with "data:", it is normal SSE; send the first and subsequent chunks together
        if isinstance(first_chunk, str) and first_chunk.startswith("data:"):

            async def combined():
                yield first_chunk
                async for chunk in raw_stream:
                    yield chunk

            return StreamingResponse(combined(), media_type="text/event-stream")
