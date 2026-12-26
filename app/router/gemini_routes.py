import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.config.config import settings
from app.core.auth import require_admin
from app.core.validation import MODEL_RE
from app.core.constants import API_VERSION
from app.core.security import SecurityService
from app.domain.gemini_models import (
    GeminiBatchEmbedRequest,
    GeminiContent,
    GeminiEmbedRequest,
    GeminiRequest,
    ResetSelectedKeysRequest,
    VerifySelectedKeysRequest,
)
from app.handler.error_handler import handle_route_errors
from app.handler.retry_handler import RetryHandler
from app.log.logger import get_gemini_logger
from app.service.chat.gemini_chat_service import GeminiChatService
from app.service.embedding.gemini_embedding_service import GeminiEmbeddingService
from app.service.key.key_manager import KeyManager, get_key_manager_instance
from app.service.model.model_service import ModelService
from app.service.tts.native.tts_routes import get_tts_chat_service
from app.utils.helpers import redact_key_for_logging

router = APIRouter(prefix=f"/gemini/{API_VERSION}")
router_v1beta = APIRouter(prefix=f"/{API_VERSION}")
logger = get_gemini_logger()

security_service = SecurityService()
model_service = ModelService()


async def get_key_manager():
    """Get the key manager instance"""
    return await get_key_manager_instance()


async def get_next_working_key(
    request: Request, key_manager: KeyManager = Depends(get_key_manager)
):
    """Get the next available API key (model name extracted automatically from the request)"""
    model_name = request.path_params.get("model_name") or request.path_params.get("model")
    if model_name and not MODEL_RE.match(model_name):
        raise HTTPException(status_code=400, detail="Invalid model name")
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

    return await key_manager.get_next_working_key(model_name=model_name)


async def get_chat_service(key_manager: KeyManager = Depends(get_key_manager)):
    """Get the Gemini chat service instance"""
    return GeminiChatService(settings.BASE_URL, key_manager)


async def get_embedding_service(key_manager: KeyManager = Depends(get_key_manager)):
    """Get the Gemini embedding service instance"""
    return GeminiEmbeddingService(settings.BASE_URL, key_manager)


@router.get("/models")
@router_v1beta.get("/models")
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
@router_v1beta.post("/models/{model_name}:generateContent")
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

        # Detect whether this is a native Gemini TTS request
        is_native_tts = False
        if "tts" in model_name.lower() and request.generationConfig:
            # Get the TTS configuration directly from the parsed request object
            response_modalities = request.generationConfig.responseModalities or []
            speech_config = request.generationConfig.speechConfig or {}

            # If it includes the AUDIO modality and a speech config, treat it as a native TTS request
            if "AUDIO" in response_modalities and speech_config:
                is_native_tts = True
                logger.info("Detected native Gemini TTS request")
                logger.info(f"TTS responseModalities: {response_modalities}")
                logger.info(f"TTS speechConfig: {speech_config}")

        logger.info(f"Using API key: {redact_key_for_logging(api_key)}")

        if not await model_service.check_model_support(model_name):
            raise HTTPException(
                status_code=400, detail=f"Model {model_name} is not supported"
            )

        # All native TTS requests use the TTS enhanced service
        if is_native_tts:
            try:
                logger.info("Using native TTS enhanced service")
                tts_service = await get_tts_chat_service(key_manager)
                response = await tts_service.generate_content(
                    model=model_name, request=request, api_key=api_key
                )
                return response
            except Exception as e:
                logger.warning(
                    f"Native TTS processing failed, falling back to standard service: {e}"
                )

        # Use the standard service for all other (non-TTS) requests
        response = await chat_service.generate_content(
            model=model_name, request=request, api_key=api_key
        )
        return response


@router.post("/models/{model_name}:streamGenerateContent")
@router_v1beta.post("/models/{model_name}:streamGenerateContent")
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


@router.post("/models/{model_name}:countTokens")
@router_v1beta.post("/models/{model_name}:countTokens")
@RetryHandler(key_arg="api_key")
async def count_tokens(
    model_name: str,
    request: GeminiRequest,
    allowed_token=Depends(security_service.verify_key_or_goog_api_key),
    api_key: str = Depends(get_next_working_key),
    key_manager: KeyManager = Depends(get_key_manager),
    chat_service: GeminiChatService = Depends(get_chat_service),
):
    """Handle Gemini token counting requests."""
    operation_name = "gemini_count_tokens"
    async with handle_route_errors(
        logger, operation_name, failure_message="Token counting failed"
    ):
        logger.info(f"Handling Gemini token count request for model: {model_name}")
        logger.debug(f"Request: \n{request.model_dump_json(indent=2)}")
        logger.info(f"Using API key: {redact_key_for_logging(api_key)}")

        if not await model_service.check_model_support(model_name):
            raise HTTPException(
                status_code=400, detail=f"Model {model_name} is not supported"
            )

        response = await chat_service.count_tokens(
            model=model_name, request=request, api_key=api_key
        )
        return response


@router.post("/models/{model_name}:embedContent")
@router_v1beta.post("/models/{model_name}:embedContent")
@RetryHandler(key_arg="api_key")
async def embed_content(
    model_name: str,
    request: GeminiEmbedRequest,
    allowed_token=Depends(security_service.verify_key_or_goog_api_key),
    api_key: str = Depends(get_next_working_key),
    key_manager: KeyManager = Depends(get_key_manager),
    embedding_service: GeminiEmbeddingService = Depends(get_embedding_service),
):
    """Handle Gemini single embedding requests"""
    operation_name = "gemini_embed_content"
    async with handle_route_errors(
        logger, operation_name, failure_message="Embedding content generation failed"
    ):
        logger.info(f"Handling Gemini embedding request for model: {model_name}")
        logger.debug(f"Request: \n{request.model_dump_json(indent=2)}")
        logger.info(f"Using API key: {redact_key_for_logging(api_key)}")

        if not await model_service.check_model_support(model_name):
            raise HTTPException(
                status_code=400, detail=f"Model {model_name} is not supported"
            )

        response = await embedding_service.embed_content(
            model=model_name, request=request, api_key=api_key
        )
        return response


@router.post("/models/{model_name}:batchEmbedContents")
@router_v1beta.post("/models/{model_name}:batchEmbedContents")
@RetryHandler(key_arg="api_key")
async def batch_embed_contents(
    model_name: str,
    request: GeminiBatchEmbedRequest,
    allowed_token=Depends(security_service.verify_key_or_goog_api_key),
    api_key: str = Depends(get_next_working_key),
    key_manager: KeyManager = Depends(get_key_manager),
    embedding_service: GeminiEmbeddingService = Depends(get_embedding_service),
):
    """Handle Gemini batch embedding requests"""
    operation_name = "gemini_batch_embed_contents"
    async with handle_route_errors(
        logger,
        operation_name,
        failure_message="Batch embedding content generation failed",
    ):
        logger.info(f"Handling Gemini batch embedding request for model: {model_name}")
        logger.debug(f"Request: \n{request.model_dump_json(indent=2)}")
        logger.info(f"Using API key: {redact_key_for_logging(api_key)}")

        if not await model_service.check_model_support(model_name):
            raise HTTPException(
                status_code=400, detail=f"Model {model_name} is not supported"
            )

        response = await embedding_service.batch_embed_contents(
            model=model_name, request=request, api_key=api_key
        )
        return response


@router.post("/reset-all-fail-counts", dependencies=[Depends(require_admin)])
async def reset_all_key_fail_counts(
    key_type: str = None, key_manager: KeyManager = Depends(get_key_manager)
):
    """Bulk reset failure counts of Gemini API keys, optionally only valid or invalid keys"""
    logger.info("-" * 50 + "reset_all_gemini_key_fail_counts" + "-" * 50)
    logger.info(f"Received reset request with key_type: {key_type}")

    try:
        # Get the categorized keys
        keys_by_status = await key_manager.get_keys_by_status()
        valid_keys = keys_by_status.get("valid_keys", {})
        invalid_keys = keys_by_status.get("invalid_keys", {})

        # Select the keys to reset according to the type
        keys_to_reset = []
        if key_type == "valid":
            keys_to_reset = list(valid_keys.keys())
            logger.info(f"Resetting only valid keys, count: {len(keys_to_reset)}")
        elif key_type == "invalid":
            keys_to_reset = list(invalid_keys.keys())
            logger.info(f"Resetting only invalid keys, count: {len(keys_to_reset)}")
        else:
            # Reset all keys
            await key_manager.reset_failure_counts()
            return JSONResponse(
                {"success": True, "message": "Failure counts of all keys have been reset"}
            )

        # Bulk reset keys of the specified type
        for key in keys_to_reset:
            await key_manager.reset_key_failure_count(key)

        return JSONResponse(
            {
                "success": True,
                "message": f"Failure counts of {key_type} keys have been reset",
                "reset_count": len(keys_to_reset),
            }
        )
    except Exception as e:
        logger.error(f"Failed to reset key failure counts: {str(e)}")
        return JSONResponse(
            {"success": False, "message": f"Bulk reset failed: {str(e)}"}, status_code=500
        )


@router.post("/reset-selected-fail-counts", dependencies=[Depends(require_admin)])
async def reset_selected_key_fail_counts(
    request: ResetSelectedKeysRequest,
    key_manager: KeyManager = Depends(get_key_manager),
):
    """Bulk reset failure counts of the selected Gemini API keys"""
    logger.info("-" * 50 + "reset_selected_gemini_key_fail_counts" + "-" * 50)
    keys_to_reset = request.keys
    key_type = request.key_type
    logger.info(
        f"Received reset request for {len(keys_to_reset)} selected {key_type} keys."
    )

    if not keys_to_reset:
        return JSONResponse(
            {"success": False, "message": "No keys provided to reset"}, status_code=400
        )

    reset_count = 0
    errors = []

    try:
        for key in keys_to_reset:
            try:
                result = await key_manager.reset_key_failure_count(key)
                if result:
                    reset_count += 1
                else:
                    logger.warning(
                        f"Key not found during selective reset: {redact_key_for_logging(key)}"
                    )
            except Exception as key_error:
                logger.error(
                    f"Error resetting key {redact_key_for_logging(key)}: {str(key_error)}"
                )
                errors.append(f"Key {key}: {str(key_error)}")

        if errors:
            error_message = f"Bulk reset completed with errors: {'; '.join(errors)}"
            final_success = reset_count > 0
            status_code = 207 if final_success and errors else 500
            return JSONResponse(
                {
                    "success": final_success,
                    "message": error_message,
                    "reset_count": reset_count,
                },
                status_code=status_code,
            )

        return JSONResponse(
            {
                "success": True,
                "message": f"Successfully reset failure counts of {reset_count} selected {key_type} keys",
                "reset_count": reset_count,
            }
        )
    except Exception as e:
        logger.error(
            f"Failed to process reset selected key failure counts request: {str(e)}"
        )
        return JSONResponse(
            {"success": False, "message": f"Bulk reset processing failed: {str(e)}"},
            status_code=500,
        )


@router.post("/reset-fail-count/{api_key}", dependencies=[Depends(require_admin)])
async def reset_key_fail_count(
    api_key: str, key_manager: KeyManager = Depends(get_key_manager)
):
    """Reset the failure count of the specified Gemini API key"""
    logger.info("-" * 50 + "reset_gemini_key_fail_count" + "-" * 50)
    logger.info(
        f"Resetting failure count for API key: {redact_key_for_logging(api_key)}"
    )

    try:
        result = await key_manager.reset_key_failure_count(api_key)
        if result:
            return JSONResponse({"success": True, "message": "Failure count has been reset"})
        return JSONResponse(
            {"success": False, "message": "Specified key not found"}, status_code=404
        )
    except Exception as e:
        logger.error(f"Failed to reset key failure count: {str(e)}")
        return JSONResponse(
            {"success": False, "message": f"Reset failed: {str(e)}"}, status_code=500
        )


@router.post("/verify-key/{api_key}", dependencies=[Depends(require_admin)])
async def verify_key(
    api_key: str,
    chat_service: GeminiChatService = Depends(get_chat_service),
    key_manager: KeyManager = Depends(get_key_manager),
):
    """Verify the validity of a Gemini API key"""
    logger.info("-" * 50 + "verify_gemini_key" + "-" * 50)
    logger.info("Verifying API key validity")

    try:
        gemini_request = GeminiRequest(
            contents=[
                GeminiContent(
                    role="user",
                    parts=[{"text": "hi"}],
                )
            ],
            generation_config={"temperature": 0.7, "topP": 1.0, "maxOutputTokens": 10},
        )

        response = await chat_service.generate_content(
            settings.TEST_MODEL, gemini_request, api_key
        )

        if response:
            # If the key verifies successfully, reset its failure count
            await key_manager.reset_key_failure_count(api_key)
            return JSONResponse({"status": "valid"})
    except Exception as e:
        logger.error(f"Key verification failed: {str(e)}")

        async with key_manager.failure_count_lock:
            if api_key in key_manager.key_failure_counts:
                key_manager.key_failure_counts[api_key] += 1
                logger.warning(
                    f"Verification exception for key: {redact_key_for_logging(api_key)}, incrementing failure count"
                )

        return JSONResponse({"status": "invalid", "error": e.args[1]})


@router.post("/verify-selected-keys", dependencies=[Depends(require_admin)])
async def verify_selected_keys(
    request: VerifySelectedKeysRequest,
    chat_service: GeminiChatService = Depends(get_chat_service),
    key_manager: KeyManager = Depends(get_key_manager),
):
    """Bulk verify the validity of the selected Gemini API keys"""
    logger.info("-" * 50 + "verify_selected_gemini_keys" + "-" * 50)
    keys_to_verify = request.keys
    logger.info(
        f"Received verification request for {len(keys_to_verify)} selected keys."
    )

    if not keys_to_verify:
        return JSONResponse(
            {"success": False, "message": "No keys provided to verify"}, status_code=400
        )

    successful_keys = []
    failed_keys = {}

    async def _verify_single_key(api_key: str):
        """Internal function to verify a single key and handle exceptions"""
        nonlocal successful_keys, failed_keys
        try:
            gemini_request = GeminiRequest(
                contents=[GeminiContent(role="user", parts=[{"text": "hi"}])],
                generation_config={
                    "temperature": 0.7,
                    "topP": 1.0,
                    "maxOutputTokens": 10,
                },
            )
            await chat_service.generate_content(
                settings.TEST_MODEL, gemini_request, api_key
            )
            successful_keys.append(api_key)
            # If the key verifies successfully, reset its failure count
            await key_manager.reset_key_failure_count(api_key)
            return api_key, "valid", None
        except Exception as e:
            error_message = e.args[1]
            logger.warning(
                f"Key verification failed for {redact_key_for_logging(api_key)}: {error_message}"
            )
            async with key_manager.failure_count_lock:
                if api_key in key_manager.key_failure_counts:
                    key_manager.key_failure_counts[api_key] += 1
                    logger.warning(
                        f"Bulk verification exception for key: {redact_key_for_logging(api_key)}, incrementing failure count"
                    )
                else:
                    key_manager.key_failure_counts[api_key] = 1
                    logger.warning(
                        f"Bulk verification exception for key: {redact_key_for_logging(api_key)}, initializing failure count to 1"
                    )
            failed_keys[api_key] = {"error_message": e.args[1], "error_code": e.args[0]}
            return api_key, "invalid", error_message

    tasks = [_verify_single_key(key) for key in keys_to_verify]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    for result in results:
        if isinstance(result, Exception):
            logger.error(
                f"An unexpected error occurred during bulk verification task: {result}"
            )

    valid_count = len(successful_keys)
    invalid_count = len(failed_keys)
    logger.info(
        f"Bulk verification finished. Valid: {valid_count}, Invalid: {invalid_count}"
    )

    if failed_keys:
        message = f"Bulk verification completed. Succeeded: {valid_count}, failed: {invalid_count}."
        return JSONResponse(
            {
                "success": True,
                "message": message,
                "successful_keys": successful_keys,
                "failed_keys": failed_keys,
                "valid_count": valid_count,
                "invalid_count": invalid_count,
            }
        )
    else:
        message = f"Bulk verification completed successfully. All {valid_count} keys are valid."
        return JSONResponse(
            {
                "success": True,
                "message": message,
                "successful_keys": successful_keys,
                "failed_keys": {},
                "valid_count": valid_count,
                "invalid_count": 0,
            }
        )
