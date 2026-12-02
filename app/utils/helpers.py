"""
通用工具函数模块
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
    从 base64 字符串中提取 MIME 类型和数据

    Args:
        base64_string: 可能包含 MIME 类型信息的 base64 字符串

    Returns:
        tuple: (mime_type, encoded_data)
    """
    # 检查字符串是否以 "data:" 格式开始
    if base64_string.startswith("data:"):
        # 提取 MIME 类型和数据
        pattern = DATA_URL_PATTERN
        match = re.match(pattern, base64_string)
        if match:
            mime_type = (
                "image/jpeg" if match.group(1) == "image/jpg" else match.group(1)
            )
            encoded_data = match.group(2)
            return mime_type, encoded_data

    # 如果不是预期格式，假定它只是数据部分
    return None, base64_string


def convert_image_to_base64(url: str) -> str:
    """
    将图片URL转换为base64编码

    Args:
        url: 图片URL

    Returns:
        str: base64编码的图片数据

    Raises:
        Exception: 如果获取图片失败
    """
    response = requests.get(url)
    if response.status_code == 200:
        # 将图片内容转换为base64
        img_data = base64.b64encode(response.content).decode("utf-8")
        return img_data
    else:
        raise Exception(f"Failed to fetch image: {response.status_code}")


def format_json_response(data: Dict[str, Any], indent: int = 2) -> str:
    """
    格式化JSON响应

    Args:
        data: 要格式化的数据
        indent: 缩进空格数

    Returns:
        str: 格式化后的JSON字符串
    """
    return json.dumps(data, indent=indent, ensure_ascii=False)


def parse_prompt_parameters(
    prompt: str, default_ratio: str = "1:1"
) -> Tuple[str, int, str]:
    """
    从prompt中解析参数

    支持的格式:
    - {n:数量} 例如: {n:2} 生成2张图片
    - {ratio:比例} 例如: {ratio:16:9} 使用16:9比例

    Args:
        prompt: 提示文本
        default_ratio: 默认比例

    Returns:
        tuple: (清理后的提示文本, 图片数量, 比例)
    """
    # 默认值
    n = 1
    aspect_ratio = default_ratio

    # 解析n参数
    n_match = re.search(r"{n:(\d+)}", prompt)
    if n_match:
        n = int(n_match.group(1))
        if n < 1 or n > 4:
            raise ValueError(f"Invalid n value: {n}. Must be between 1 and 4.")
        prompt = prompt.replace(n_match.group(0), "").strip()

    # 解析ratio参数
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
    从Markdown文本中提取图片URL

    Args:
        text: Markdown文本

    Returns:
        List[str]: 图片URL列表
    """
    pattern = IMAGE_URL_PATTERN
    matches = re.findall(pattern, text)
    return [match[1] for match in matches]


def is_valid_api_key(key: str) -> bool:
    """
    检查API密钥格式是否有效

    Args:
        key: API密钥

    Returns:
        bool: 如果密钥格式有效则返回True
    """
    # 检查Gemini API密钥格式（支持旧版 AIza 与新版 AQ. 格式）
    if key.startswith("AIza") or key.startswith("AQ."):
        return len(key) >= 30

    # 检查OpenAI API密钥格式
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
    """计算当前重试次数对应的等待间隔时间（秒）。

    参数:
        retry_attempt: 当前第几次重试（1-based，第1次重试传1，第2次传2...）
        config_str: 重试间隔配置字符串，以空格分隔（如 "10 20 30" 或 "10 1.2x 2x" 或 "10 1.2x 2x 40"）
        max_delay: 单次重试最大等待上限（秒），默认 300 秒（5分钟）

    返回:
        float: 本次重试应等待的秒数（>= 0.0）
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
    解析上游返回的原始错误信息（可能是 JSON 字符串、字典或普通异常文本）。

    Returns:
        tuple: (status_code, clean_message, error_dict)
        - status_code: HTTP 状态码
        - clean_message: 纯文本错误描述
        - error_dict: 若上游返回了规范的 error 字典对象则返回该字典，否则为 None
    """
    status_code = default_status_code
    clean_message = ""
    error_dict = None

    if isinstance(raw_error, dict):
        parsed = raw_error
    elif isinstance(raw_error, str):
        trimmed = raw_error.strip()
        if trimmed.startswith("{") and trimmed.endswith("}"):
            try:
                parsed = json.loads(trimmed)
            except Exception:
                parsed = None
        else:
            parsed = None
    else:
        parsed = None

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
    向 Google 发送 contents 前，遍历所有 role == "model" 的消息：
    只要某条消息的第一个包含 functionCall 的 part 既没有 thoughtSignature 也没有 thought_signature，
    就自动补上 Google 官方的校验跳过标识。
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

            # Google 仅要求同条 model 消息中第一个包含 functionCall 的 part 携带签名
            break


def ensure_aware_local_datetime(dt: datetime) -> datetime:
    """将无时区的本地 datetime 显式附加系统本地时区偏移，避免跨时区解析歧义。"""
    if dt.tzinfo is None:
        return dt.astimezone()
    return dt


def to_naive_local_datetime(dt: datetime) -> datetime:
    """将带时区的 datetime 转为服务端本地无时区 datetime，用于兼容数据库 DateTime 字段查询与差值计算。"""
    if dt.tzinfo is not None:
        return dt.astimezone().replace(tzinfo=None)
    return dt


def format_local_iso(dt: Any) -> Any:
    """将 datetime 格式化为携带明确本地时区偏移的 ISO8601 字符串。"""
    if isinstance(dt, datetime):
        return ensure_aware_local_datetime(dt).isoformat()
    return dt
