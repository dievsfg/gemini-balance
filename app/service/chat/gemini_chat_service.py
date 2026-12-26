# app/services/chat_service.py

import asyncio
import datetime
import json
import re
import time
from typing import Any, AsyncGenerator, Dict, List

from app.config.config import settings
from app.core.constants import GEMINI_2_FLASH_EXP_SAFETY_SETTINGS
from app.database.services import add_error_log, add_request_log, get_file_api_key
from app.domain.gemini_models import GeminiRequest
from app.handler.response_handler import GeminiResponseHandler
from app.handler.stream_optimizer import gemini_optimizer
from app.log.logger import get_gemini_logger
from app.service.client.api_client import GeminiApiClient
from app.service.key.key_manager import KeyManager
from app.utils.helpers import (
    calculate_retry_delay,
    parse_upstream_error,
    redact_key_for_logging,
)

logger = get_gemini_logger()


def _has_image_parts(contents: List[Dict[str, Any]]) -> bool:
    """Determine whether a message contains image parts"""
    for content in contents:
        if "parts" in content:
            for part in content["parts"]:
                if "image_url" in part or "inline_data" in part:
                    return True
    return False


def _extract_file_references(contents: List[Dict[str, Any]]) -> List[str]:
    """Extract file references from the content"""
    file_names = []
    for content in contents:
        if "parts" in content:
            for part in content["parts"]:
                if not isinstance(part, dict) or "fileData" not in part:
                    continue
                file_data = part["fileData"]
                if "fileUri" not in file_data:
                    continue
                file_uri = file_data["fileUri"]
                # Extract the file name from the URI
                # 1. https://generativelanguage.googleapis.com/v1beta/files/{file_id}
                match = re.match(
                    rf"{re.escape(settings.BASE_URL)}/(files/.*)", file_uri
                )
                if not match:
                    logger.warning(f"Invalid file URI: {file_uri}")
                    continue
                file_id = match.group(1)
                file_names.append(file_id)
                logger.info(f"Found file reference: {file_id}")
    return file_names


def _clean_json_schema_properties(obj: Any) -> Any:
    """Remove JSON Schema fields not supported by the Gemini API"""
    if not isinstance(obj, dict):
        return obj

    # JSON Schema fields not supported by the Gemini API
    unsupported_fields = {
        "exclusiveMaximum",
        "exclusiveMinimum",
        "const",
        "examples",
        "contentEncoding",
        "contentMediaType",
        "if",
        "then",
        "else",
        "allOf",
        "anyOf",
        "oneOf",
        "not",
        "definitions",
        "$schema",
        "$id",
        "$ref",
        "$comment",
        "readOnly",
        "writeOnly",
    }

    cleaned = {}
    for key, value in obj.items():
        if key in unsupported_fields:
            continue
        if isinstance(value, dict):
            cleaned[key] = _clean_json_schema_properties(value)
        elif isinstance(value, list):
            cleaned[key] = [_clean_json_schema_properties(item) for item in value]
        else:
            cleaned[key] = value

    return cleaned


def _build_tools(model: str, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Build tools"""

    def _has_function_call(contents: List[Dict[str, Any]]) -> bool:
        """Check whether the content contains functionCall"""
        if not contents or not isinstance(contents, list):
            return False
        for content in contents:
            if not content or not isinstance(content, dict) or "parts" not in content:
                continue
            parts = content.get("parts", [])
            if not parts or not isinstance(parts, list):
                continue
            for part in parts:
                if isinstance(part, dict) and "functionCall" in part:
                    return True
        return False

    def _merge_tools(tools: List[Dict[str, Any]]) -> Dict[str, Any]:
        record = dict()
        for item in tools:
            if not item or not isinstance(item, dict):
                continue

            for k, v in item.items():
                if k == "functionDeclarations" and v and isinstance(v, list):
                    functions = record.get("functionDeclarations", [])
                    # Remove unsupported fields from each function declaration
                    cleaned_functions = []
                    for func in v:
                        if isinstance(func, dict):
                            cleaned_func = _clean_json_schema_properties(func)
                            cleaned_functions.append(cleaned_func)
                        else:
                            cleaned_functions.append(func)
                    functions.extend(cleaned_functions)
                    record["functionDeclarations"] = functions
                else:
                    record[k] = v
        return record

    def _is_structured_output_request(payload: Dict[str, Any]) -> bool:
        """Check whether the request asks for structured JSON output"""
        try:
            generation_config = payload.get("generationConfig", {})
            return generation_config.get("responseMimeType") == "application/json"
        except (AttributeError, TypeError):
            return False

    tool = dict()
    if payload and isinstance(payload, dict) and "tools" in payload:
        if payload.get("tools") and isinstance(payload.get("tools"), dict):
            payload["tools"] = [payload.get("tools")]
        items = payload.get("tools", [])
        if items and isinstance(items, list):
            tool.update(_merge_tools(items))

    # "Tool use with a response mime type: 'application/json' is unsupported"
    # Gemini API limitation: tools cannot be used together with structured output (response_mime_type='application/json')
    # When the request specifies a JSON response format, skip adding all tools to avoid API errors
    has_structured_output = _is_structured_output_request(payload)
    if not has_structured_output:
        if (
            settings.TOOLS_CODE_EXECUTION_ENABLED
            and not (model.endswith("-search") or "-thinking" in model)
            and not _has_image_parts(payload.get("contents", []))
        ):
            tool["codeExecution"] = {}

        if model.endswith("-search"):
            tool["googleSearch"] = {}

        real_model = _get_real_model(model)
        if real_model in settings.URL_CONTEXT_MODELS and settings.URL_CONTEXT_ENABLED:
            tool["urlContext"] = {}

    # Fixes the "Tool use with function calling is unsupported" problem
    if tool.get("functionDeclarations") or _has_function_call(
        payload.get("contents", [])
    ):
        tool.pop("googleSearch", None)
        tool.pop("codeExecution", None)
        tool.pop("urlContext", None)

    return [tool] if tool else []


def _get_real_model(model: str) -> str:
    if model.endswith("-search"):
        model = model[:-7]
    if model.endswith("-image"):
        model = model[:-6]
    if model.endswith("-non-thinking"):
        model = model[:-13]
    if "-search" in model and "-non-thinking" in model:
        model = model[:-20]
    return model


def _get_safety_settings(model: str) -> List[Dict[str, str]]:
    """Get safety settings"""
    if model == "gemini-2.0-flash-exp":
        return GEMINI_2_FLASH_EXP_SAFETY_SETTINGS
    return settings.SAFETY_SETTINGS


def _filter_empty_parts(contents: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Filters out contents with empty or invalid parts."""
    if not contents:
        return []

    filtered_contents = []
    for content in contents:
        if (
            not content
            or "parts" not in content
            or not isinstance(content.get("parts"), list)
        ):
            continue

        valid_parts = [
            part for part in content["parts"] if isinstance(part, dict) and part
        ]

        if valid_parts:
            new_content = content.copy()
            new_content["parts"] = valid_parts
            filtered_contents.append(new_content)

    return filtered_contents


def _build_payload(model: str, request: GeminiRequest) -> Dict[str, Any]:
    """Build the request payload"""
    request_dict = request.model_dump(exclude_none=False)
    if request.generationConfig:
        if request.generationConfig.maxOutputTokens is None:
            # If no max output length is specified, omit the field, fixing the truncation problem
            if "maxOutputTokens" in request_dict["generationConfig"]:
                request_dict["generationConfig"].pop("maxOutputTokens")

    # Check whether this is a TTS model
    is_tts_model = "tts" in model.lower()

    if is_tts_model:
        # TTS models use a simplified payload without tools and safetySettings
        payload = {
            "contents": _filter_empty_parts(request_dict.get("contents", [])),
            "generationConfig": request_dict.get("generationConfig"),
        }

        # Add only when systemInstruction is present
        if request_dict.get("systemInstruction"):
            payload["systemInstruction"] = request_dict.get("systemInstruction")
    else:
        # Non-TTS models use the full payload
        payload = {
            "contents": _filter_empty_parts(request_dict.get("contents", [])),
            "tools": _build_tools(model, request_dict),
            "safetySettings": _get_safety_settings(model),
            "generationConfig": request_dict.get("generationConfig"),
            "systemInstruction": request_dict.get("systemInstruction"),
        }

    # Make sure generationConfig is not None
    if payload["generationConfig"] is None:
        payload["generationConfig"] = {}

    if model.endswith("-image") or model.endswith("-image-generation"):
        payload.pop("systemInstruction")
        payload["generationConfig"]["responseModalities"] = ["Text", "Image"]

    # Thinking configuration: prefer the client-provided config, otherwise use the default
    client_thinking_config = None
    if request.generationConfig and request.generationConfig.thinkingConfig:
        client_thinking_config = request.generationConfig.thinkingConfig

    if client_thinking_config is not None:
        # The client provided a thinking configuration
        if isinstance(client_thinking_config, dict) and client_thinking_config.get("thinkingBudget") == 0:
            payload["generationConfig"].pop("thinkingConfig", None)
        else:
            payload["generationConfig"]["thinkingConfig"] = client_thinking_config
    else:
        # The client provided no thinking configuration; use the default
        if model.endswith("-non-thinking"):
            if "gemini-2.5-pro" in model:
                payload["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 128}
            else:
                payload["generationConfig"].pop("thinkingConfig", None)
        elif _get_real_model(model) in settings.THINKING_BUDGET_MAP:
            if settings.SHOW_THINKING_PROCESS:
                payload["generationConfig"]["thinkingConfig"] = {
                    "thinkingBudget": settings.THINKING_BUDGET_MAP.get(model, 1000),
                    "includeThoughts": True,
                }
            else:
                payload["generationConfig"]["thinkingConfig"] = {
                    "thinkingBudget": settings.THINKING_BUDGET_MAP.get(model, 1000)
                }

    # Defensive check: if thinkingConfig has an invalid or 0 thinkingBudget, drop the thinkingConfig field
    tc = payload["generationConfig"].get("thinkingConfig")
    if isinstance(tc, dict) and tc.get("thinkingBudget") == 0:
        payload["generationConfig"].pop("thinkingConfig", None)

    return payload


class GeminiChatService:
    """Chat service"""

    def __init__(self, base_url: str, key_manager: KeyManager):
        self.api_client = GeminiApiClient(base_url, settings.TIME_OUT)
        self.key_manager = key_manager
        self.response_handler = GeminiResponseHandler()

    def _extract_text_from_response(self, response: Dict[str, Any]) -> str:
        """Extract text content from the response"""
        if not response.get("candidates"):
            return ""

        candidate = response["candidates"][0]
        content = candidate.get("content", {})
        parts = content.get("parts", [])

        if parts and "text" in parts[0]:
            return parts[0].get("text", "")
        return ""

    def _create_char_response(
        self, original_response: Dict[str, Any], text: str
    ) -> Dict[str, Any]:
        """Create a response containing the given text"""
        response_copy = json.loads(json.dumps(original_response))
        if response_copy.get("candidates") and response_copy["candidates"][0].get(
            "content", {}
        ).get("parts"):
            response_copy["candidates"][0]["content"]["parts"][0]["text"] = text
        return response_copy

    async def generate_content(
        self, model: str, request: GeminiRequest, api_key: str
    ) -> Dict[str, Any]:
        """Generate content"""
        # Check for and get the file-specific API key (if there are files)
        file_names = _extract_file_references(request.model_dump().get("contents", []))
        if file_names:
            logger.info(f"Request contains file references: {file_names}")
            file_api_key = await get_file_api_key(file_names[0])
            if file_api_key:
                logger.info(
                    f"Found API key for file {file_names[0]}: {redact_key_for_logging(file_api_key)}"
                )
                api_key = file_api_key  # Use the file's API key
            else:
                logger.warning(
                    f"No API key found for file {file_names[0]}, using default key: {redact_key_for_logging(api_key)}"
                )

        payload = _build_payload(model, request)
        start_time = time.perf_counter()
        request_datetime = datetime.datetime.now()
        is_success = False
        status_code = None
        response = None
        saved_response = None

        try:
            response = await self.api_client.generate_content(payload, model, api_key)
            is_success = True
            status_code = 200
            res = self.response_handler.handle_response(response, model, stream=False)
            saved_response = res
            return res
        except Exception as e:
            is_success = False
            status_code = e.args[0] if len(e.args) > 0 and isinstance(e.args[0], int) else 500
            error_log_msg = e.args[1] if len(e.args) > 1 else str(e)
            logger.error(f"Normal API call failed with error: {error_log_msg}")

            await add_error_log(
                gemini_key=api_key,
                model_name=model,
                error_type="gemini-chat-non-stream",
                error_log=error_log_msg,
                error_code=status_code,
                request_msg=payload if settings.ERROR_LOG_RECORD_REQUEST_BODY else None,
                request_datetime=request_datetime,
            )
            raise e
        finally:
            end_time = time.perf_counter()
            latency_ms = int((end_time - start_time) * 1000)
            await add_request_log(
                model_name=model,
                api_key=api_key,
                is_success=is_success,
                status_code=status_code,
                latency_ms=latency_ms,
                request_time=request_datetime,
                request_body=payload,
                response_body=saved_response if is_success else None,
            )

    async def count_tokens(
        self, model: str, request: GeminiRequest, api_key: str
    ) -> Dict[str, Any]:
        """Count tokens"""
        # The countTokens API only needs contents
        payload = {
            "contents": _filter_empty_parts(request.model_dump().get("contents", []))
        }
        start_time = time.perf_counter()
        request_datetime = datetime.datetime.now()
        is_success = False
        status_code = None
        response = None

        try:
            response = await self.api_client.count_tokens(payload, model, api_key)
            is_success = True
            status_code = 200
            return response
        except Exception as e:
            is_success = False
            status_code = e.args[0] if len(e.args) > 0 and isinstance(e.args[0], int) else 500
            error_log_msg = e.args[1] if len(e.args) > 1 else str(e)
            logger.error(f"Count tokens API call failed with error: {error_log_msg}")

            await add_error_log(
                gemini_key=api_key,
                model_name=model,
                error_type="gemini-count-tokens",
                error_log=error_log_msg,
                error_code=status_code,
                request_msg=payload if settings.ERROR_LOG_RECORD_REQUEST_BODY else None,
            )
            raise e
        finally:
            end_time = time.perf_counter()
            latency_ms = int((end_time - start_time) * 1000)
            await add_request_log(
                model_name=model,
                api_key=api_key,
                is_success=is_success,
                status_code=status_code,
                latency_ms=latency_ms,
                request_time=request_datetime,
            )

    async def _fake_stream_logic_impl(
        self, model: str, payload: Dict[str, Any], api_key: str
    ) -> AsyncGenerator[str, None]:
        """Core logic for handling Gemini fake streaming (fake stream)"""
        if settings.FAKE_STREAM_UPSTREAM_STREAMING:
            logger.info(
                f"Fake streaming enabled for Gemini model: {model} with upstream streaming. Calling stream endpoint."
            )
            api_response_task = asyncio.create_task(
                self.api_client.stream_generate_content_as_response(
                    payload,
                    model,
                    api_key,
                    timeout=settings.FAKE_STREAM_STREAMING_TIMEOUT_SECONDS,
                )
            )
        else:
            logger.info(
                f"Fake streaming enabled for Gemini model: {model}. Calling non-streaming endpoint."
            )
            api_response_task = asyncio.create_task(
                self.api_client.generate_content(payload, model, api_key)
            )

        has_yielded_heartbeat = False
        heartbeat_interval = max(1, settings.FAKE_STREAM_EMPTY_DATA_INTERVAL_SECONDS)

        try:
            if settings.FAKE_STREAM_WAIT_UPSTREAM_ENABLED:
                max_wait_seconds = max(1, settings.FAKE_STREAM_MAX_WAIT_SECONDS)
                waited = 0
                while not api_response_task.done() and waited < max_wait_seconds:
                    await asyncio.sleep(1)
                    waited += 1

                if not api_response_task.done():
                    # Maximum wait time exceeded; send the first heartbeat and enter the heartbeat loop
                    empty_chunk = {
                        "candidates": [
                            {"content": {"parts": [], "role": "model"}, "index": 0}
                        ]
                    }
                    yield f"data: {json.dumps(empty_chunk)}\n\n"
                    has_yielded_heartbeat = True
                    logger.debug(
                        "Initial wait timed out. Sent first empty data chunk for Gemini fake stream heartbeat."
                    )

                    i = 0
                    while not api_response_task.done():
                        await asyncio.sleep(1)
                        if not api_response_task.done():
                            i += 1
                            if i >= heartbeat_interval:
                                i = 0
                                empty_chunk = {
                                    "candidates": [
                                        {
                                            "content": {
                                                "parts": [],
                                                "role": "model",
                                            },
                                            "index": 0,
                                        }
                                    ]
                                }
                                yield f"data: {json.dumps(empty_chunk)}\n\n"
                                logger.debug(
                                    "Sent empty data chunk for Gemini fake stream heartbeat."
                                )
            else:
                i = 0
                while not api_response_task.done():
                    await asyncio.sleep(1)
                    if not api_response_task.done():
                        i += 1
                        if i >= heartbeat_interval:
                            i = 0
                            empty_chunk = {
                                "candidates": [
                                    {
                                        "content": {
                                            "parts": [],
                                            "role": "model",
                                        },
                                        "index": 0,
                                    }
                                ]
                            }
                            yield f"data: {json.dumps(empty_chunk)}\n\n"
                            has_yielded_heartbeat = True
                            logger.debug(
                                "Sent empty data chunk for Gemini fake stream heartbeat."
                            )
        finally:
            pass

        response = None
        upstream_error = None
        try:
            response = await api_response_task
        except Exception as e:
            upstream_error = e

        candidates = (
            response.get("candidates", []) if isinstance(response, dict) else []
        )
        candidate = candidates[0] if candidates else {}
        finish_reason = candidate.get("finishReason")

        is_abnormal = False
        error_msg = ""
        error_code = 400

        if upstream_error is not None:
            is_abnormal = True
            raw_err = (
                upstream_error.args[1]
                if len(upstream_error.args) >= 2
                else (
                    upstream_error.args[0]
                    if len(upstream_error.args) == 1 and not isinstance(upstream_error.args[0], int)
                    else str(upstream_error)
                )
            )
            code_hint = (
                upstream_error.args[0]
                if len(upstream_error.args) >= 1 and isinstance(upstream_error.args[0], int)
                else 500
            )
            error_code, error_msg, _ = parse_upstream_error(raw_err, default_status_code=code_hint)
        elif isinstance(response, dict) and response.get("error"):
            is_abnormal = True
            error_code, error_msg, _ = parse_upstream_error(response.get("error"), default_status_code=500)
        elif not response or not candidates:
            is_abnormal = True
            error_msg = "No candidates returned from model"
            if isinstance(response, dict) and response.get("promptFeedback"):
                error_msg = f"Prompt blocked: {response.get('promptFeedback')}"
        elif isinstance(response, dict) and response.get("promptFeedback"):
            is_abnormal = True
            error_msg = f"Prompt blocked: {response.get('promptFeedback')}"
        elif settings.FAKE_STREAM_CHECK_FINISH_REASON:
            if not finish_reason:
                is_abnormal = True
                error_msg = "Stream generation finished abnormally without finishReason (incomplete response)"
            elif finish_reason != "STOP":
                is_abnormal = True
                error_msg = (
                    f"Stream generation finished with abnormal finishReason: {finish_reason}"
                )

        if is_abnormal:
            logger.error(
                f"Fake stream abnormal response for Gemini model {model} (has_yielded_heartbeat={has_yielded_heartbeat}): {error_msg}"
            )
            # Raise so the outer retry loop takes over, allowing retry with another key
            raise Exception(error_code, error_msg)

        response_data = self.response_handler.handle_response(
            response, model, stream=True
        )
        text = self._extract_text_from_response(response_data)
        if text and settings.STREAM_OPTIMIZER_ENABLED:
            async for (
                optimized_chunk
            ) in gemini_optimizer.optimize_stream_output(
                text,
                lambda t: self._create_char_response(response_data, t),
                lambda c: "data: " + json.dumps(c) + "\n\n",
            ):
                yield optimized_chunk
        else:
            yield "data: " + json.dumps(response_data) + "\n\n"

    async def _real_stream_logic_impl(
        self, model: str, payload: Dict[str, Any], api_key: str
    ) -> AsyncGenerator[str, None]:
        """Core logic for handling Gemini real streaming (real stream)"""
        async for line in self.api_client.stream_generate_content(
            payload, model, api_key
        ):
            if line.startswith("data:"):
                line_content = line[6:]
                response_data = self.response_handler.handle_response(
                    json.loads(line_content), model, stream=True
                )
                text = self._extract_text_from_response(response_data)
                if text and settings.STREAM_OPTIMIZER_ENABLED:
                    async for (
                        optimized_chunk
                    ) in gemini_optimizer.optimize_stream_output(
                        text,
                        lambda t: self._create_char_response(response_data, t),
                        lambda c: "data: " + json.dumps(c) + "\n\n",
                    ):
                        yield optimized_chunk
                else:
                    yield "data: " + json.dumps(response_data) + "\n\n"

    async def stream_generate_content(
        self, model: str, request: GeminiRequest, api_key: str
    ) -> AsyncGenerator[str, None]:
        """Stream generated content"""
        # Check for and get the file-specific API key (if there are files)
        file_names = _extract_file_references(request.model_dump().get("contents", []))
        if file_names:
            logger.info(f"Request contains file references: {file_names}")
            file_api_key = await get_file_api_key(file_names[0])
            if file_api_key:
                logger.info(
                    f"Found API key for file {file_names[0]}: {redact_key_for_logging(file_api_key)}"
                )
                api_key = file_api_key  # Use the file's API key
            else:
                logger.warning(
                    f"No API key found for file {file_names[0]}, using default key: {redact_key_for_logging(api_key)}"
                )

        retries = 0
        max_retries = settings.MAX_RETRIES
        payload = _build_payload(model, request)
        is_success = False
        status_code = None
        final_api_key = api_key
        has_yielded_data = False

        while retries < max_retries:
            if retries > 0:
                delay = calculate_retry_delay(retries, settings.RETRY_INTERVALS)
                if delay > 0:
                    logger.info(
                        f"Waiting {delay:.2f}s before streaming retry attempt {retries + 1} for Gemini model: {model}..."
                    )
                    await asyncio.sleep(delay)

            request_datetime = datetime.datetime.now()
            start_time = time.perf_counter()
            current_attempt_key = api_key
            final_api_key = current_attempt_key
            try:
                stream_generator = None
                if settings.GEMINI_FAKE_STREAM_ENABLED:
                    logger.info(
                        f"Using fake stream logic for Gemini model: {model}, Attempt: {retries + 1}"
                    )
                    stream_generator = self._fake_stream_logic_impl(
                        model, payload, current_attempt_key
                    )
                else:
                    logger.info(
                        f"Using real stream logic for Gemini model: {model}, Attempt: {retries + 1}"
                    )
                    stream_generator = self._real_stream_logic_impl(
                        model, payload, current_attempt_key
                    )

                accumulated_parts = []
                final_usage_metadata = None
                final_finish_reason = None
                model_version = None
                saved_response = None
                async for chunk_data in stream_generator:
                    has_yielded_data = True
                    yield chunk_data
                    if chunk_data.startswith("data:"):
                        chunk_str = chunk_data[5:].strip()
                        if chunk_str:
                            try:
                                c = json.loads(chunk_str)
                                if "usageMetadata" in c and c["usageMetadata"]:
                                    final_usage_metadata = c["usageMetadata"]
                                if "modelVersion" in c and c["modelVersion"]:
                                    model_version = c["modelVersion"]
                                candidates = c.get("candidates", [])
                                if candidates:
                                    if candidates[0].get("finishReason"):
                                        final_finish_reason = candidates[0]["finishReason"]
                                    parts = candidates[0].get("content", {}).get("parts", [])
                                    for p in parts:
                                        if isinstance(p, dict):
                                            accumulated_parts.append(p)
                            except Exception:
                                pass

                logger.info("Streaming completed successfully")
                is_success = True
                status_code = 200
                if accumulated_parts:
                    cand_obj = {"content": {"parts": accumulated_parts, "role": "model"}}
                    if final_finish_reason:
                        cand_obj["finishReason"] = final_finish_reason
                    saved_response = {
                        "candidates": [cand_obj]
                    }
                    if final_usage_metadata:
                        saved_response["usageMetadata"] = final_usage_metadata
                    if model_version:
                        saved_response["modelVersion"] = model_version
                break
            except Exception as e:
                retries += 1
                is_success = False
                code_hint = (
                    e.args[0]
                    if len(e.args) > 0 and isinstance(e.args[0], int)
                    else 500
                )
                raw_err = e.args[1] if len(e.args) > 1 else str(e)
                status_code, error_log_msg, error_dict = parse_upstream_error(
                    raw_err, default_status_code=code_hint
                )
                logger.warning(
                    f"Streaming API call failed with error: {error_log_msg}. Attempt {retries} of {max_retries}"
                )

                await add_error_log(
                    gemini_key=current_attempt_key,
                    model_name=model,
                    error_type="gemini-chat-stream",
                    error_log=error_log_msg,
                    error_code=status_code,
                    request_msg=(
                        payload if settings.ERROR_LOG_RECORD_REQUEST_BODY else None
                    ),
                    request_datetime=request_datetime,
                )

                api_key = await self.key_manager.handle_api_failure(
                    current_attempt_key,
                    retries,
                    model_name=model,
                    status_code=status_code,
                    error_msg=error_log_msg,
                )
                if api_key:
                    logger.info(
                        f"Switched to new API key: {redact_key_for_logging(api_key)}"
                    )
                else:
                    logger.error(f"No valid API key available after {retries} retries.")
                    if has_yielded_data:
                        if error_dict is not None:
                            error_chunk = {"error": error_dict}
                        else:
                            error_chunk = {
                                "error": {
                                    "code": status_code,
                                    "message": error_log_msg,
                                    "status": "API_ERROR",
                                }
                            }
                        yield f"data: {json.dumps(error_chunk)}\n\n"
                        return
                    else:
                        raise

                if retries >= max_retries:
                    logger.error(f"Max retries ({max_retries}) reached for streaming.")
                    if has_yielded_data:
                        if error_dict is not None:
                            error_chunk = {"error": error_dict}
                        else:
                            error_chunk = {
                                "error": {
                                    "code": status_code,
                                    "message": error_log_msg,
                                    "status": "API_ERROR",
                                }
                            }
                        yield f"data: {json.dumps(error_chunk)}\n\n"
                        return
                    else:
                        raise
            finally:
                end_time = time.perf_counter()
                latency_ms = int((end_time - start_time) * 1000)
                await add_request_log(
                    model_name=model,
                    api_key=final_api_key,
                    is_success=is_success,
                    status_code=status_code,
                    latency_ms=latency_ms,
                    request_time=request_datetime,
                    request_body=payload,
                    response_body=saved_response if is_success else None,
                )
