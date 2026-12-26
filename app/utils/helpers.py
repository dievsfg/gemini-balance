"""
Common utility functions module
"""

import base64
import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

from app.config.config import Settings
from app.core.constants import DATA_URL_PATTERN, IMAGE_URL_PATTERN, VALID_IMAGE_RATIOS

helper_logger = logging.getLogger("app.utils")

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
VERSION_FILE_PATH = PROJECT_ROOT / "VERSION"


def extract_mime_type_and_data(base64_string: str) -> Tuple[Optional[str], str]:
    """
    Extract the MIME type and data from a base64 string

    Args:
        base64_string: a base64 string that may contain MIME type information

    Returns:
        tuple: (mime_type, encoded_data)
    """
    # Check whether the string starts with "data:"
    if base64_string.startswith("data:"):
        # Extract the MIME type and data
        pattern = DATA_URL_PATTERN
        match = re.match(pattern, base64_string)
        if match:
            mime_type = (
                "image/jpeg" if match.group(1) == "image/jpg" else match.group(1)
            )
            encoded_data = match.group(2)
            return mime_type, encoded_data

    # If it is not the expected format, assume it is just the data part
    return None, base64_string


def convert_image_to_base64(url: str) -> str:
    """
    Convert an image URL to base64 encoding

    Args:
        url: image URL

    Returns:
        str: base64-encoded image data

    Raises:
        Exception: if fetching the image fails
    """
    response = requests.get(url)
    if response.status_code == 200:
        # Convert the image content to base64
        img_data = base64.b64encode(response.content).decode("utf-8")
        return img_data
    else:
        raise Exception(f"Failed to fetch image: {response.status_code}")


def format_json_response(data: Dict[str, Any], indent: int = 2) -> str:
    """
    Format a JSON response

    Args:
        data: the data to format
        indent: number of indent spaces

    Returns:
        str: the formatted JSON string
    """
    return json.dumps(data, indent=indent, ensure_ascii=False)


def parse_prompt_parameters(
    prompt: str, default_ratio: str = "1:1"
) -> Tuple[str, int, str]:
    """
    Parse parameters from the prompt

    Supported formats:
    - {n:count} e.g. {n:2} generates 2 images
    - {ratio:ratio} e.g. {ratio:16:9} uses a 16:9 aspect ratio

    Args:
        prompt: prompt text
        default_ratio: default ratio

    Returns:
        tuple: (cleaned prompt text, image count, ratio)
    """
    # Default values
    n = 1
    aspect_ratio = default_ratio

    # Parse the n parameter
    n_match = re.search(r"{n:(\d+)}", prompt)
    if n_match:
        n = int(n_match.group(1))
        if n < 1 or n > 4:
            raise ValueError(f"Invalid n value: {n}. Must be between 1 and 4.")
        prompt = prompt.replace(n_match.group(0), "").strip()

    # Parse the ratio parameter
    ratio_match = re.search(r"{ratio:(\d+:\d+)}", prompt)
    if ratio_match:
        aspect_ratio = ratio_match.group(1)
        if aspect_ratio not in VALID_IMAGE_RATIOS:
            raise ValueError(
                f"Invalid ratio: {aspect_ratio}. Must be one of: {', '.join(VALID_IMAGE_RATIOS)}"
            )
        prompt = prompt.replace(ratio_match.group(0), "").strip()

    return prompt, n, aspect_ratio


def extract_image_urls_from_markdown(text: str) -> List[str]:
    """
    Extract image URLs from Markdown text

    Args:
        text: Markdown text

    Returns:
        List[str]: list of image URLs
    """
    pattern = IMAGE_URL_PATTERN
    matches = re.findall(pattern, text)
    return [match[1] for match in matches]


def is_valid_api_key(key: str) -> bool:
    """
    Check whether the API key format is valid

    Args:
        key: API key

    Returns:
        bool: True if the key format is valid
    """
    # Check the Gemini API key format (supports the old AIza and new AQ. formats)
    if key.startswith("AIza") or key.startswith("AQ."):
        return len(key) >= 30

    # Check the OpenAI API key format
    if key.startswith("sk-"):
        return len(key) >= 30

    return False


def redact_key_for_logging(key: str) -> str:
    """
    Redacts API key for secure logging by showing only first and last 6 characters.

    Args:
        key: API key to redact

    Returns:
        str: Redacted key in format "first6...last6" or descriptive placeholder for edge cases
    """
    if not isinstance(key, str) or not key.strip():
        return "[INVALID_KEY]"

    if len(key) <= 12:
        return "[SHORT_KEY]"
    else:
        return f"{key[:6]}...{key[-6:]}"


def get_current_version(default_version: str = "0.0.0") -> str:
    """Reads the current version from the VERSION file."""
    version_file = VERSION_FILE_PATH
    try:
        with version_file.open("r", encoding="utf-8") as f:
            version = f.read().strip()
        if not version:
            helper_logger.warning(
                f"VERSION file ('{version_file}') is empty. Using default version '{default_version}'."
            )
            return default_version
        return version
    except FileNotFoundError:
        helper_logger.warning(
            f"VERSION file not found at '{version_file}'. Using default version '{default_version}'."
        )
        return default_version
    except IOError as e:
        helper_logger.error(
            f"Error reading VERSION file ('{version_file}'): {e}. Using default version '{default_version}'."
        )
        return default_version


def is_image_upload_configured(settings: Settings) -> bool:
    """Return True only if a valid upload provider is selected and all required settings for that provider are present."""

    provider = (getattr(settings, "UPLOAD_PROVIDER", "") or "").strip().lower()
    if provider == "smms":
        return bool(getattr(settings, "SMMS_SECRET_TOKEN", ""))
    if provider == "picgo":
        return bool(getattr(settings, "PICGO_API_KEY", ""))
    if provider == "aliyun_oss":
        return all(
            [
                getattr(settings, "OSS_ACCESS_KEY", ""),
                getattr(settings, "OSS_ACCESS_KEY_SECRET", ""),
                getattr(settings, "OSS_BUCKET_NAME", ""),
                getattr(settings, "OSS_ENDPOINT", ""),
                getattr(settings, "OSS_REGION", "")
            ]
        )
    if provider == "cloudflare_imgbed":
        return all(
            [
                getattr(settings, "CLOUDFLARE_IMGBED_URL", ""),
                getattr(settings, "CLOUDFLARE_IMGBED_AUTH_CODE", ""),
            ]
        )
    return False


def calculate_retry_delay(
    retry_attempt: int, config_str: str, max_delay: float = 300.0
) -> float:
    """Calculate the wait interval (seconds) for the current retry attempt.

    Args:
        retry_attempt: which retry this is (1-based; pass 1 for the first retry, 2 for the second, ...)
        config_str: space-separated retry interval configuration string (e.g. "10 20 30" or "10 1.2x 2x" or "10 1.2x 2x 40")
        max_delay: upper limit for a single retry wait (seconds), default 300 seconds (5 minutes)

    Returns:
        float: number of seconds to wait for this retry (>= 0.0)
    """
    if retry_attempt <= 0 or not config_str or not isinstance(config_str, str):
        return 0.0

    tokens = config_str.strip().split()
    if not tokens:
        return 0.0

    current_delay = 0.0
    last_multiplier = None
    last_is_multiplier = False

    for i in range(1, retry_attempt + 1):
        if i - 1 < len(tokens):
            token = tokens[i - 1].strip()
            if token.lower().endswith("x"):
                mult_str = token[:-1].strip()
                try:
                    mult = float(mult_str)
                    current_delay = (current_delay if current_delay > 0 else 1.0) * mult
                    last_multiplier = mult
                    last_is_multiplier = True
                except ValueError:
                    helper_logger.warning(f"Invalid retry interval multiplier: {token}")
            else:
                try:
                    val = float(token)
                    current_delay = max(0.0, val)
                    last_is_multiplier = False
                except ValueError:
                    helper_logger.warning(f"Invalid retry interval value: {token}")
        else:
            if last_is_multiplier and last_multiplier is not None:
                current_delay = current_delay * last_multiplier

    return min(max(0.0, current_delay), max_delay)


def parse_upstream_error(
    raw_error: Any, default_status_code: int = 500
) -> Tuple[int, str, Optional[Dict[str, Any]]]:
    """
    Parse the raw error information returned by upstream (may be a JSON string, a dict or plain exception text).

    Returns:
        tuple: (status_code, clean_message, error_dict)
        - status_code: HTTP status code
        - clean_message: plain-text error description
        - error_dict: the standard error dict object if upstream returned one, otherwise None
    """
    status_code = default_status_code
    clean_message = ""
    error_dict = None

    if isinstance(raw_error, dict):
        parsed = raw_error
    elif isinstance(raw_error, str):
        trimmed = raw_error.strip()
        if trimmed[:1] + trimmed[-1:] in ("{}", "[]"):
            try:
                parsed = json.loads(trimmed)
            except Exception:
                parsed = None
        else:
            parsed = None
    else:
        parsed = None

    # the OpenAI-compatible endpoint wraps its errors in a list
    if isinstance(parsed, list) and parsed:
        parsed = parsed[0]

    if isinstance(parsed, dict):
        if "error" in parsed and isinstance(parsed["error"], dict):
            error_dict = parsed["error"]
        elif "code" in parsed or "message" in parsed or "status" in parsed:
            error_dict = parsed

    if error_dict is not None:
        if "code" in error_dict and isinstance(error_dict["code"], int):
            status_code = error_dict["code"]
        clean_message = str(error_dict.get("message", ""))
        if not clean_message and "status" in error_dict:
            clean_message = str(error_dict["status"])
    else:
        clean_message = str(raw_error)

    if not clean_message:
        clean_message = "Unknown upstream error"

    return status_code, clean_message, error_dict


SKIP_THOUGHT_SIGNATURE_VALUE = "skip_thought_signature_validator"


def patch_missing_thought_signatures(contents: Any) -> None:
    """
    Before sending contents to Google, iterate over all messages with role == "model":
    if the first part containing functionCall in a message has neither thoughtSignature nor thought_signature,
    automatically add Google's official skip-validation marker.
    """
    if not isinstance(contents, list):
        return

    for message in contents:
        if not isinstance(message, dict) or message.get("role") != "model":
            continue

        parts = message.get("parts")
        if not isinstance(parts, list):
            continue

        for part in parts:
            if not isinstance(part, dict) or "functionCall" not in part:
                continue

            has_camel = bool(part.get("thoughtSignature"))
            has_snake = bool(part.get("thought_signature"))
            if not has_camel and not has_snake:
                if "thought_signature" in part:
                    part.pop("thought_signature", None)
                part["thoughtSignature"] = SKIP_THOUGHT_SIGNATURE_VALUE

            # Google only requires the first functionCall part in a given model message to carry a signature
            break


def ensure_aware_local_datetime(dt: datetime) -> datetime:
    """Explicitly attach the system local time zone offset to a naive local datetime, avoiding cross-time-zone parsing ambiguity."""
    if dt.tzinfo is None:
        return dt.astimezone()
    return dt


def to_naive_local_datetime(dt: datetime) -> datetime:
    """Convert a time-zone-aware datetime to a server-local naive datetime, for querying and diff calculations against database DateTime fields."""
    if dt.tzinfo is not None:
        return dt.astimezone().replace(tzinfo=None)
    return dt


def format_local_iso(dt: Any) -> Any:
    """Format a datetime as an ISO8601 string with an explicit local time zone offset."""
    if isinstance(dt, datetime):
        return ensure_aware_local_datetime(dt).isoformat()
    return dt
