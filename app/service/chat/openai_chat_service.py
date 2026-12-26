# app/services/chat_service.py

import asyncio
import datetime
import json
import time
from copy import deepcopy
from typing import Any, AsyncGenerator, Dict, List, Optional, Union

from app.config.config import settings
from app.core.constants import GEMINI_2_FLASH_EXP_SAFETY_SETTINGS
from app.database.services import (
    add_error_log,
    add_request_log,
)
from app.domain.openai_models import ChatRequest, ImageGenerationRequest
from app.handler.message_converter import OpenAIMessageConverter
from app.handler.response_handler import OpenAIResponseHandler
from app.handler.stream_optimizer import openai_optimizer
from app.log.logger import get_openai_logger
from app.service.client.api_client import GeminiApiClient
from app.service.image.image_create_service import ImageCreateService
from app.service.key.key_manager import KeyManager
from app.utils.helpers import calculate_retry_delay, parse_upstream_error

logger = get_openai_logger()


def _has_media_parts(messages: List[Dict[str, Any]]) -> bool:
    """Determine whether a message contains multimedia parts"""
    for message in messages:
        if "parts" in message:
            for part in message["parts"]:
                if "image_url" in part or "inline_data" in part:
                    return True
    return False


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


def _build_tools(
    request: ChatRequest, messages: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """Build tools"""
    tool = dict()
    model = request.model

    if (
        settings.TOOLS_CODE_EXECUTION_ENABLED
        and not (
            model.endswith("-search")
            or "-thinking" in model
            or model.endswith("-image")
            or model.endswith("-image-generation")
        )
        and not _has_media_parts(messages)
    ):
        tool["codeExecution"] = {}
        logger.debug("Code execution tool enabled.")
    elif _has_media_parts(messages):
        logger.debug("Code execution tool disabled due to media parts presence.")

    if model.endswith("-search"):
        tool["googleSearch"] = {}

    real_model = _get_real_model(model)
    if real_model in settings.URL_CONTEXT_MODELS and settings.URL_CONTEXT_ENABLED:
        tool["urlContext"] = {}

    # Merge the request's tools into tools
    if request.tools:
        function_declarations = []
        for item in request.tools:
            if not item or not isinstance(item, dict):
                continue

            if item.get("type", "") == "function" and item.get("function"):
                function = deepcopy(item.get("function"))
                parameters = function.get("parameters", {})
                if parameters.get("type") == "object" and not parameters.get(
                    "properties", {}
                ):
                    function.pop("parameters", None)

                # Remove unsupported fields from functions
                function = _clean_json_schema_properties(function)
                function_declarations.append(function)

        if function_declarations:
            # Deduplicate by function name
            names, functions = set(), []
            for fc in function_declarations:
                if fc.get("name") not in names:
                    if fc.get("name") == "googleSearch":
                        # Add the googleSearch tool when Cherry's built-in search is enabled
                        tool["googleSearch"] = {}
                    else:
                        # Add other functions to functionDeclarations
                        names.add(fc.get("name"))
                        functions.append(fc)

            tool["functionDeclarations"] = functions

    # Fixes the "Tool use with function calling is unsupported" problem
    if tool.get("functionDeclarations"):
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
    # if (
    #     "2.0" in model
    #     and "gemini-2.0-flash-thinking-exp" not in model
    #     and "gemini-2.0-pro-exp" not in model
    # ):
    if model == "gemini-2.0-flash-exp":
        return GEMINI_2_FLASH_EXP_SAFETY_SETTINGS
    return settings.SAFETY_SETTINGS


def _validate_and_set_max_tokens(
    payload: Dict[str, Any], max_tokens: Optional[int], logger_instance
) -> None:
    """Validate and set the max_tokens parameter"""
    if max_tokens is None:
        return

    # Parameter validation and handling
    if max_tokens <= 0:
        logger_instance.warning(
            f"Invalid max_tokens value: {max_tokens}, will not set maxOutputTokens"
        )
        # Do not set maxOutputTokens; let the Gemini API use its default
    else:
        payload["generationConfig"]["maxOutputTokens"] = max_tokens


def _build_payload(
    request: ChatRequest,
    messages: List[Dict[str, Any]],
    instruction: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build the request payload"""
    payload = {
        "contents": messages,
        "generationConfig": {
            "temperature": request.temperature,
            "stopSequences": request.stop,
            "topP": request.top_p,
            "topK": request.top_k,
        },
        "tools": _build_tools(request, messages),
        "safetySettings": _get_safety_settings(request.model),
    }

    # Handle the max_tokens parameter
    _validate_and_set_max_tokens(payload, request.max_completion_tokens or request.max_tokens, logger)

    # Handle the n parameter
    if request.n is not None and request.n > 0:
        payload["generationConfig"]["candidateCount"] = request.n

    if request.model.endswith("-image") or request.model.endswith("-image-generation"):
        payload["generationConfig"]["responseModalities"] = ["Text", "Image"]

    if request.model.endswith("-non-thinking"):
        if "gemini-2.5-pro" in request.model:
            payload["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 128}
        else:
            payload["generationConfig"].pop("thinkingConfig", None)

    elif _get_real_model(request.model) in settings.THINKING_BUDGET_MAP:
        if settings.SHOW_THINKING_PROCESS:
            payload["generationConfig"]["thinkingConfig"] = {
                "thinkingBudget": settings.THINKING_BUDGET_MAP.get(request.model, 1000),
                "includeThoughts": True,
            }
        else:
            payload["generationConfig"]["thinkingConfig"] = {
                "thinkingBudget": settings.THINKING_BUDGET_MAP.get(request.model, 1000)
            }

    # Defensive check: if thinkingConfig has an invalid or 0 thinkingBudget, drop the thinkingConfig field
    tc = payload["generationConfig"].get("thinkingConfig")
    if isinstance(tc, dict) and tc.get("thinkingBudget") == 0:
        payload["generationConfig"].pop("thinkingConfig", None)

    if (
        instruction
        and isinstance(instruction, dict)
        and instruction.get("role") == "system"
        and instruction.get("parts")
        and not request.model.endswith("-image")
        and not request.model.endswith("-image-generation")
    ):
        payload["systemInstruction"] = instruction

    return payload


class OpenAIChatService:
    """Chat service"""

    def __init__(self, base_url: str, key_manager: KeyManager = None):
        self.message_converter = OpenAIMessageConverter()
        self.response_handler = OpenAIResponseHandler(config=None)
        self.api_client = GeminiApiClient(base_url, settings.TIME_OUT)
        self.key_manager = key_manager
        self.image_create_service = ImageCreateService()

    def _extract_text_from_openai_chunk(self, chunk: Dict[str, Any]) -> str:
        """Extract text content from an OpenAI response chunk"""
        if not chunk.get("choices"):
            return ""

        choice = chunk["choices"][0]
        if "delta" in choice and "content" in choice["delta"]:
            return choice["delta"]["content"]
        return ""

    def _create_char_openai_chunk(
        self, original_chunk: Dict[str, Any], text: str
    ) -> Dict[str, Any]:
        """Create an OpenAI response chunk containing the given text"""
        chunk_copy = json.loads(json.dumps(original_chunk))
        if chunk_copy.get("choices") and "delta" in chunk_copy["choices"][0]:
            chunk_copy["choices"][0]["delta"]["content"] = text
        return chunk_copy

    async def create_chat_completion(
        self,
        request: ChatRequest,
        api_key: str,
    ) -> Union[Dict[str, Any], AsyncGenerator[str, None]]:
        """Create a chat completion"""
        messages, instruction = self.message_converter.convert(
            request.messages, request.model
        )

        payload = _build_payload(request, messages, instruction)

        if request.stream:
            return self._handle_stream_completion(request.model, payload, api_key)
        return await self._handle_normal_completion(request.model, payload, api_key)

    async def _handle_normal_completion(
        self, model: str, payload: Dict[str, Any], api_key: str
    ) -> Dict[str, Any]:
        """Handle a normal chat completion"""
        start_time = time.perf_counter()
        request_datetime = datetime.datetime.now()
        is_success = False
        status_code = None
        response = None
        saved_response = None

        try:
            response = await self.api_client.generate_content(payload, model, api_key)
            usage_metadata = response.get("usageMetadata", {})
            is_success = True
            status_code = 200

            # Try to process the response, catching possible response handling exceptions
            try:
                result = self.response_handler.handle_response(
                    response,
                    model,
                    stream=False,
                    finish_reason="stop",
                    usage_metadata=usage_metadata,
                )
                saved_response = result
                return result
            except Exception as response_error:
                logger.error(
                    f"Response processing failed for model {model}: {str(response_error)}"
                )

                # Log detailed error information
                if "parts" in str(response_error):
                    logger.error("Response structure issue - missing or invalid parts")
                    if response.get("candidates"):
                        candidate = response["candidates"][0]
                        content = candidate.get("content", {})
                        logger.error(f"Content structure: {content}")

                # Re-raise the exception
                raise response_error

        except Exception as e:
            is_success = False
            status_code = e.args[0] if len(e.args) > 0 and isinstance(e.args[0], int) else 500
            error_log_msg = e.args[1] if len(e.args) > 1 else str(e)
            logger.error(f"API call failed for model {model}: {error_log_msg}")

            # Specifically log max_tokens-related errors
            gen_config = payload.get("generationConfig", {})
            if "maxOutputTokens" in gen_config:
                logger.error(
                    f"Request had maxOutputTokens: {gen_config['maxOutputTokens']}"
                )

            # If it is a response handling error, log more information
            if "parts" in error_log_msg:
                logger.error("This is likely a response processing error")

            await add_error_log(
                gemini_key=api_key,
                model_name=model,
                error_type="openai-chat-non-stream",
                error_log=error_log_msg,
                error_code=status_code,
                request_msg=payload if settings.ERROR_LOG_RECORD_REQUEST_BODY else None,
                request_datetime=request_datetime,
            )
            raise e
        finally:
            end_time = time.perf_counter()
            latency_ms = int((end_time - start_time) * 1000)
            logger.info(
                f"Normal completion finished - Success: {is_success}, Latency: {latency_ms}ms"
            )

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
        """Core logic for handling fake streaming (fake stream)"""
        if settings.FAKE_STREAM_UPSTREAM_STREAMING:
            logger.info(
                f"Fake streaming enabled for model: {model} with upstream streaming. Calling stream endpoint."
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
                f"Fake streaming enabled for model: {model}. Calling non-streaming endpoint."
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
                    empty_chunk = self.response_handler.handle_response(
                        {},
                        model,
                        stream=True,
                        finish_reason="stop",
                        usage_metadata=None,
                    )
                    yield f"data: {json.dumps(empty_chunk)}\n\n"
                    has_yielded_heartbeat = True
                    logger.debug(
                        "Initial wait timed out. Sent first empty data chunk for fake stream heartbeat."
                    )

                    i = 0
                    while not api_response_task.done():
                        await asyncio.sleep(1)
                        if not api_response_task.done():
                            i += 1
                            if i >= heartbeat_interval:
                                i = 0
                                empty_chunk = self.response_handler.handle_response(
                                    {},
                                    model,
                                    stream=True,
                                    finish_reason="stop",
                                    usage_metadata=None,
                                )
                                yield f"data: {json.dumps(empty_chunk)}\n\n"
                                logger.debug(
                                    "Sent empty data chunk for fake stream heartbeat."
                                )
            else:
                i = 0
                while not api_response_task.done():
                    await asyncio.sleep(1)
                    if not api_response_task.done():
                        i += 1
                        if i >= heartbeat_interval:
                            i = 0
                            empty_chunk = self.response_handler.handle_response(
                                {},
                                model,
                                stream=True,
                                finish_reason="stop",
                                usage_metadata=None,
                            )
                            yield f"data: {json.dumps(empty_chunk)}\n\n"
                            has_yielded_heartbeat = True
                            logger.debug(
                                "Sent empty data chunk for fake stream heartbeat."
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
                f"Fake stream abnormal response for model {model} (has_yielded_heartbeat={has_yielded_heartbeat}): {error_msg}"
            )
            # Raise so the outer retry loop takes over, allowing retry with another key
            raise Exception(error_code, error_msg)

        openai_response = self.response_handler.handle_response(
            response,
            model,
            stream=True,
            finish_reason="stop",
            usage_metadata=response.get("usageMetadata", {}),
        )
        if openai_response:
            text = self._extract_text_from_openai_chunk(openai_response)
            if text and settings.STREAM_OPTIMIZER_ENABLED:
                async for (
                    optimized_chunk_data
                ) in openai_optimizer.optimize_stream_output(
                    text,
                    lambda t: self._create_char_openai_chunk(openai_response, t),
                    lambda c: f"data: {json.dumps(c)}\n\n",
                ):
                    yield optimized_chunk_data
                yield f"data: {json.dumps(self.response_handler.handle_response({}, model, stream=True, finish_reason='stop', usage_metadata=response.get('usageMetadata', {})))}\n\n"
            else:
                yield f"data: {json.dumps(openai_response)}\n\n"
                logger.info(f"Sent full response content for fake stream: {model}")

    async def _real_stream_logic_impl(
        self, model: str, payload: Dict[str, Any], api_key: str
    ) -> AsyncGenerator[str, None]:
        """Core logic for handling real streaming (real stream)"""
        tool_call_flag = False
        usage_metadata = None
        async for line in self.api_client.stream_generate_content(
            payload, model, api_key
        ):
            if line.startswith("data:"):
                chunk_str = line[6:]
                if not chunk_str or chunk_str.isspace():
                    logger.debug(
                        f"Received empty data line for model {model}, skipping."
                    )
                    continue
                try:
                    chunk = json.loads(chunk_str)
                    usage_metadata = chunk.get("usageMetadata", {})
                except json.JSONDecodeError:
                    logger.error(
                        f"Failed to decode JSON from stream for model {model}: {chunk_str}"
                    )
                    continue
                openai_chunk = self.response_handler.handle_response(
                    chunk,
                    model,
                    stream=True,
                    finish_reason=None,
                    usage_metadata=usage_metadata,
                )
                if openai_chunk:
                    text = self._extract_text_from_openai_chunk(openai_chunk)
                    if text and settings.STREAM_OPTIMIZER_ENABLED:
                        async for (
                            optimized_chunk_data
                        ) in openai_optimizer.optimize_stream_output(
                            text,
                            lambda t: self._create_char_openai_chunk(openai_chunk, t),
                            lambda c: f"data: {json.dumps(c)}\n\n",
                        ):
                            yield optimized_chunk_data
                    else:
                        if openai_chunk.get("choices") and openai_chunk["choices"][
                            0
                        ].get("delta", {}).get("tool_calls"):
                            tool_call_flag = True

                        yield f"data: {json.dumps(openai_chunk)}\n\n"

        if tool_call_flag:
            yield f"data: {json.dumps(self.response_handler.handle_response({}, model, stream=True, finish_reason='tool_calls', usage_metadata=usage_metadata))}\n\n"
        else:
            yield f"data: {json.dumps(self.response_handler.handle_response({}, model, stream=True, finish_reason='stop', usage_metadata=usage_metadata))}\n\n"

    async def _handle_stream_completion(
        self, model: str, payload: Dict[str, Any], api_key: str
    ) -> AsyncGenerator[str, None]:
        """Handle streaming chat completion, with retry logic and fake streaming support"""
        retries = 0
        max_retries = settings.MAX_RETRIES
        is_success = False
        status_code = None
        final_api_key = api_key
        has_yielded_data = False

        while retries < max_retries:
            if retries > 0:
                delay = calculate_retry_delay(retries, settings.RETRY_INTERVALS)
                if delay > 0:
                    logger.info(
                        f"Waiting {delay:.2f}s before streaming retry attempt {retries + 1} for model: {model}..."
                    )
                    await asyncio.sleep(delay)

            start_time = time.perf_counter()
            request_datetime = datetime.datetime.now()
            current_attempt_key = final_api_key

            try:
                stream_generator = None
                if settings.FAKE_STREAM_ENABLED:
                    logger.info(
                        f"Using fake stream logic for model: {model}, Attempt: {retries + 1}"
                    )
                    stream_generator = self._fake_stream_logic_impl(
                        model, payload, current_attempt_key
                    )
                else:
                    logger.info(
                        f"Using real stream logic for model: {model}, Attempt: {retries + 1}"
                    )
                    stream_generator = self._real_stream_logic_impl(
                        model, payload, current_attempt_key
                    )

                accumulated_content = []
                accumulated_reasoning = []
                final_usage = None
                final_finish_reason = None
                saved_response = None
                async for chunk_data in stream_generator:
                    has_yielded_data = True
                    yield chunk_data
                    if chunk_data.startswith("data:"):
                        chunk_str = chunk_data[5:].strip()
                        if chunk_str and chunk_str != "[DONE]":
                            try:
                                c = json.loads(chunk_str)
                                if "usage" in c and c["usage"]:
                                    final_usage = c["usage"]
                                choices = c.get("choices", [])
                                if choices:
                                    if choices[0].get("finish_reason"):
                                        final_finish_reason = choices[0]["finish_reason"]
                                    delta = choices[0].get("delta", {})
                                    if "content" in delta and delta["content"]:
                                        accumulated_content.append(delta["content"])
                                    if "reasoning_content" in delta and delta["reasoning_content"]:
                                        accumulated_reasoning.append(delta["reasoning_content"])
                            except Exception:
                                pass

                yield "data: [DONE]\n\n"
                logger.info(
                    f"Streaming completed successfully for model: {model}, FakeStream: {settings.FAKE_STREAM_ENABLED}, Attempt: {retries + 1}"
                )
                is_success = True
                status_code = 200
                choice_obj = {
                    "message": {
                        "role": "model",
                        "content": "".join(accumulated_content),
                    }
                }
                if accumulated_reasoning:
                    choice_obj["message"]["reasoning_content"] = "".join(accumulated_reasoning)
                if final_finish_reason:
                    choice_obj["finish_reason"] = final_finish_reason

                saved_response = {
                    "model": model,
                    "choices": [choice_obj],
                }
                if final_usage:
                    saved_response["usage"] = final_usage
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
                status_code, error_log_msg, _ = parse_upstream_error(
                    raw_err, default_status_code=code_hint
                )
                logger.warning(
                    f"Streaming API call failed with error: {error_log_msg}. Attempt {retries} of {max_retries} with key {current_attempt_key}"
                )

                await add_error_log(
                    gemini_key=current_attempt_key,
                    model_name=model,
                    error_type="openai-chat-stream",
                    error_log=error_log_msg,
                    error_code=status_code,
                    request_msg=(
                        payload if settings.ERROR_LOG_RECORD_REQUEST_BODY else None
                    ),
                    request_datetime=request_datetime,
                )

                if self.key_manager:
                    new_api_key = await self.key_manager.handle_api_failure(
                        current_attempt_key,
                        retries,
                        model_name=model,
                        status_code=status_code,
                        error_msg=error_log_msg,
                    )
                    if new_api_key and new_api_key != current_attempt_key:
                        final_api_key = new_api_key
                        logger.info(
                            f"Switched to new API key for next attempt: {final_api_key}"
                        )
                    elif not new_api_key:
                        logger.error(
                            f"No valid API key available after {retries} retries, ceasing attempts for this request."
                        )
                        if has_yielded_data:
                            error_chunk = {
                                "error": {
                                    "message": error_log_msg,
                                    "type": "api_error",
                                    "code": status_code,
                                }
                            }
                            yield f"data: {json.dumps(error_chunk)}\n\n"
                            return
                        else:
                            raise
                else:
                    logger.error(
                        "KeyManager not available, cannot switch API key. Ceasing attempts for this request."
                    )
                    if has_yielded_data:
                        error_chunk = {
                            "error": {
                                "message": error_log_msg,
                                "type": "api_error",
                                "code": status_code,
                            }
                        }
                        yield f"data: {json.dumps(error_chunk)}\n\n"
                        return
                    else:
                        break

                if retries >= max_retries:
                    logger.error(
                        f"Max retries ({max_retries}) reached for streaming model {model}."
                    )
                    if has_yielded_data:
                        error_chunk = {
                            "error": {
                                "message": error_log_msg,
                                "type": "api_error",
                                "code": status_code,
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
                    api_key=current_attempt_key,
                    is_success=is_success,
                    status_code=status_code,
                    latency_ms=latency_ms,
                    request_time=request_datetime,
                    request_body=payload,
                    response_body=saved_response if is_success else None,
                )

    async def create_image_chat_completion(
        self, request: ChatRequest, api_key: str
    ) -> Union[Dict[str, Any], AsyncGenerator[str, None]]:

        image_generate_request = ImageGenerationRequest()
        image_generate_request.prompt = request.messages[-1]["content"]
        image_res = self.image_create_service.generate_images_chat(
            image_generate_request
        )

        if request.stream:
            return self._handle_stream_image_completion(
                request.model, image_res, api_key
            )
        else:
            return await self._handle_normal_image_completion(
                request.model, image_res, api_key
            )

    async def _handle_stream_image_completion(
        self, model: str, image_data: str, api_key: str
    ) -> AsyncGenerator[str, None]:
        logger.info(f"Starting stream image completion for model: {model}")
        start_time = time.perf_counter()
        request_datetime = datetime.datetime.now()
        is_success = False
        status_code = None

        try:
            if image_data:
                openai_chunk = self.response_handler.handle_image_chat_response(
                    image_data, model, stream=True, finish_reason=None
                )
                if openai_chunk:
                    # Extract text content
                    text = self._extract_text_from_openai_chunk(openai_chunk)
                    if text:
                        # Use the stream output optimizer for text output
                        async for (
                            optimized_chunk
                        ) in openai_optimizer.optimize_stream_output(
                            text,
                            lambda t: self._create_char_openai_chunk(openai_chunk, t),
                            lambda c: f"data: {json.dumps(c)}\n\n",
                        ):
                            yield optimized_chunk
                    else:
                        # If there is no text content (e.g. image URLs), output the whole chunk
                        yield f"data: {json.dumps(openai_chunk)}\n\n"
            yield f"data: {json.dumps(self.response_handler.handle_response({}, model, stream=True, finish_reason='stop'))}\n\n"
            logger.info(
                f"Stream image completion finished successfully for model: {model}"
            )
            is_success = True
            status_code = 200
            yield "data: [DONE]\n\n"
        except Exception as e:
            is_success = False
            status_code = e.args[0] if len(e.args) > 0 and isinstance(e.args[0], int) else 500
            error_log_msg = e.args[1] if len(e.args) > 1 else str(e)
            logger.error(error_log_msg)
            await add_error_log(
                gemini_key=api_key,
                model_name=model,
                error_type="openai-image-stream",
                error_log=error_log_msg,
                error_code=status_code,
                request_msg=(
                    {"image_data_truncated": image_data[:1000]}
                    if settings.ERROR_LOG_RECORD_REQUEST_BODY
                    else None
                ),
                request_datetime=request_datetime,
            )
            raise
        finally:
            end_time = time.perf_counter()
            latency_ms = int((end_time - start_time) * 1000)
            logger.info(
                f"Stream image completion for model {model} took {latency_ms} ms. Success: {is_success}"
            )
            await add_request_log(
                model_name=model,
                api_key=api_key,
                is_success=is_success,
                status_code=status_code,
                latency_ms=latency_ms,
                request_time=request_datetime,
            )

    async def _handle_normal_image_completion(
        self, model: str, image_data: str, api_key: str
    ) -> Dict[str, Any]:
        logger.info(f"Starting normal image completion for model: {model}")
        start_time = time.perf_counter()
        request_datetime = datetime.datetime.now()
        is_success = False
        status_code = None
        result = None

        try:
            result = self.response_handler.handle_image_chat_response(
                image_data, model, stream=False, finish_reason="stop"
            )
            logger.info(
                f"Normal image completion finished successfully for model: {model}"
            )
            is_success = True
            status_code = 200
            return result
        except Exception as e:
            is_success = False
            status_code = e.args[0] if len(e.args) > 0 and isinstance(e.args[0], int) else 500
            error_log_msg = e.args[1] if len(e.args) > 1 else str(e)
            logger.error(error_log_msg)
            await add_error_log(
                gemini_key=api_key,
                model_name=model,
                error_type="openai-image-non-stream",
                error_log=error_log_msg,
                error_code=status_code,
                request_msg=(
                    {"image_data_truncated": image_data[:1000]}
                    if settings.ERROR_LOG_RECORD_REQUEST_BODY
                    else None
                ),
                request_datetime=request_datetime,
            )
            raise
        finally:
            end_time = time.perf_counter()
            latency_ms = int((end_time - start_time) * 1000)
            logger.info(
                f"Normal image completion for model {model} took {latency_ms} ms. Success: {is_success}"
            )
            await add_request_log(
                model_name=model,
                api_key=api_key,
                is_success=is_success,
                status_code=status_code,
                latency_ms=latency_ms,
                request_time=request_datetime,
            )
