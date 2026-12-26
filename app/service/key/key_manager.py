import time
import asyncio
import json
import random
import re
from itertools import cycle
from typing import Any, Dict, List, Optional, Union

from app.config.config import settings
from app.exception.exceptions import NoValidKeyError
from app.log.logger import get_key_manager_logger
from app.utils.helpers import redact_key_for_logging

logger = get_key_manager_logger()


# rate limits are usually per minute, so a benched key gets another chance soon
MODEL_COOLDOWN_SECONDS = 120


class KeyManager:
    def __init__(self, api_keys: list, vertex_api_keys: list):
        self._model_failed_at = {}
        self.api_keys = api_keys
        self.vertex_api_keys = vertex_api_keys
        self.key_cycle = cycle(api_keys)
        self.vertex_key_cycle = cycle(vertex_api_keys)
        self.key_cycle_lock = asyncio.Lock()
        self.vertex_key_cycle_lock = asyncio.Lock()
        self.failure_count_lock = asyncio.Lock()
        self.vertex_failure_count_lock = asyncio.Lock()
        self.key_failure_counts: Dict[str, int] = {key: 0 for key in api_keys}
        self.vertex_key_failure_counts: Dict[str, int] = {
            key: 0 for key in vertex_api_keys
        }
        # Independent per-model failure counts and rotation sequences
        self.model_failure_count_lock = asyncio.Lock()
        self.vertex_model_failure_count_lock = asyncio.Lock()
        self.model_key_failure_counts: Dict[str, Dict[str, int]] = {}
        self.vertex_model_key_failure_counts: Dict[str, Dict[str, int]] = {}
        self.model_key_cycles: Dict[str, cycle] = {}
        self.vertex_model_key_cycles: Dict[str, cycle] = {}

        self.MAX_FAILURES = settings.MAX_FAILURES
        self.paid_key = settings.PAID_KEY

    @staticmethod
    def match_error_rule(
        rule: Dict[str, Any], status_code: Optional[int], error_msg: str
    ) -> bool:
        """
        Match a single error classification rule.
        Supported fields:
          - status_code: status code (number or numeric string; empty/0/"*" matches all)
          - contains: keywords to include (string or list; any occurrence matches; spaces and special characters supported)
          - not_contains: keywords to exclude (string or list; if present, no match)
          - regex: regular expression (optional)
        """
        # 1. Match status_code
        rule_code = rule.get("status_code")
        if rule_code not in (None, "", "*", 0):
            try:
                if int(rule_code) != int(status_code or 0):
                    return False
            except (ValueError, TypeError):
                return False

        err_lower = (error_msg or "").lower()

        # 2. Match contains: any keyword in the list matching is enough
        contains = rule.get("contains")
        if contains:
            if isinstance(contains, str):
                contains_list = [contains]
            elif isinstance(contains, list):
                contains_list = contains
            else:
                contains_list = [str(contains)]

            # Filter out empty keywords; containing any one of them is enough
            non_empty_kws = [str(kw).lower() for kw in contains_list if kw]
            if non_empty_kws and not any(kw in err_lower for kw in non_empty_kws):
                return False

        # 3. Match not_contains: any excluded word in the list appearing means no match
        not_contains = rule.get("not_contains")
        if not_contains:
            if isinstance(not_contains, str):
                not_contains_list = [not_contains]
            elif isinstance(not_contains, list):
                not_contains_list = not_contains
            else:
                not_contains_list = [str(not_contains)]

            for kw in not_contains_list:
                if kw and str(kw).lower() in err_lower:
                    return False

        # 4. Match regex
        pattern = rule.get("regex")
        if pattern:
            try:
                if not re.search(str(pattern), error_msg or "", re.IGNORECASE):
                    return False
            except re.error as e:
                logger.warning(f"Invalid regex in error rule '{pattern}': {e}")
                return False

        return True

    def classify_error(
        self, status_code: Optional[int] = None, error_msg: str = ""
    ) -> str:
        """
        Decide the error classification according to rule priority:
        1. Whitelist (whitelist) -> ignore, do not add to any failure count
        2. Model level (model) -> only add to the current model's failure count
        3. Global level (global) -> add to the global failure count
        4. If unmatched, fall back to ERROR_RULES_FALLBACK_STRATEGY (default global)
        """
        # Priority 1: whitelisted errors
        whitelist_rules = getattr(settings, "ERROR_RULES_WHITELIST", []) or []
        for rule in whitelist_rules:
            if isinstance(rule, dict) and self.match_error_rule(rule, status_code, error_msg):
                return "whitelist"

        # Priority 2: model-level errors
        model_rules = getattr(settings, "ERROR_RULES_MODEL_LEVEL", []) or []
        for rule in model_rules:
            if isinstance(rule, dict) and self.match_error_rule(rule, status_code, error_msg):
                return "model"

        # Priority 3: global errors
        global_rules = getattr(settings, "ERROR_RULES_GLOBAL_LEVEL", []) or []
        for rule in global_rules:
            if isinstance(rule, dict) and self.match_error_rule(rule, status_code, error_msg):
                return "global"

        # The caller's request is at fault, not the key
        if status_code in (400, 404, 413, 422) and "failed_precondition" not in (error_msg or "").lower():
            return "request"

        # Fallback strategy
        fallback = getattr(settings, "ERROR_RULES_FALLBACK_STRATEGY", "global")
        if fallback in ("whitelist", "model", "global"):
            return fallback
        return "global"

    def _is_model_specific_error(
        self, status_code: int = None, error_msg: str = ""
    ) -> bool:
        """Backward compatibility: determine whether it is classified as a model-level error"""
        return self.classify_error(status_code, error_msg) == "model"

    async def get_paid_key(self) -> str:
        return self.paid_key

    async def get_next_key(self, model_name: str = None) -> str:
        """Get the next API key (supports independent per-model rotation)"""
        if not self.api_keys:
            return ""
        if not model_name:
            async with self.key_cycle_lock:
                return next(self.key_cycle)

        async with self.key_cycle_lock:
            if model_name not in self.model_key_cycles:
                self.model_key_cycles[model_name] = cycle(self.api_keys)
            return next(self.model_key_cycles[model_name])

    async def get_next_vertex_key(self, model_name: str = None) -> str:
        """Get the next Vertex Express API key (supports independent per-model rotation)"""
        if not self.vertex_api_keys:
            return ""
        if not model_name:
            async with self.vertex_key_cycle_lock:
                return next(self.vertex_key_cycle)

        async with self.vertex_key_cycle_lock:
            if model_name not in self.vertex_model_key_cycles:
                self.vertex_model_key_cycles[model_name] = cycle(self.vertex_api_keys)
            return next(self.vertex_model_key_cycles[model_name])

    async def is_key_valid(self, key: str, model_name: str = None) -> bool:
        """Check whether the key is valid (combining global and per-model checks)"""
        async with self.failure_count_lock:
            if self.key_failure_counts.get(key, 0) >= self.MAX_FAILURES:
                return False

        if model_name:
            async with self.model_failure_count_lock:
                model_counts = self.model_key_failure_counts.get(model_name, {})
                if time.monotonic() - self._model_failed_at.get((model_name, key), 0) > MODEL_COOLDOWN_SECONDS:
                    model_counts.pop(key, None)
                if model_counts.get(key, 0) >= self.MAX_FAILURES:
                    return False
        return True

    async def is_vertex_key_valid(self, key: str, model_name: str = None) -> bool:
        """Check whether the Vertex key is valid (combining global and per-model checks)"""
        async with self.vertex_failure_count_lock:
            if self.vertex_key_failure_counts.get(key, 0) >= self.MAX_FAILURES:
                return False

        if model_name:
            async with self.vertex_model_failure_count_lock:
                model_counts = self.vertex_model_key_failure_counts.get(model_name, {})
                if time.monotonic() - self._model_failed_at.get((model_name, key), 0) > MODEL_COOLDOWN_SECONDS:
                    model_counts.pop(key, None)
                if model_counts.get(key, 0) >= self.MAX_FAILURES:
                    return False
        return True

    async def reset_failure_counts(self):
        """Reset failure counts of all keys (including per-model)"""
        async with self.failure_count_lock:
            for key in self.key_failure_counts:
                self.key_failure_counts[key] = 0
        async with self.model_failure_count_lock:
            self.model_key_failure_counts.clear()

    async def reset_vertex_failure_counts(self):
        """Reset failure counts of all Vertex keys (including per-model)"""
        async with self.vertex_failure_count_lock:
            for key in self.vertex_key_failure_counts:
                self.vertex_key_failure_counts[key] = 0
        async with self.vertex_model_failure_count_lock:
            self.vertex_model_key_failure_counts.clear()

    async def reset_key_failure_count(self, key: str) -> bool:
        """Reset the global and all model failure counts of the specified key"""
        reset_performed = False
        async with self.failure_count_lock:
            if key in self.key_failure_counts:
                self.key_failure_counts[key] = 0
                reset_performed = True

        async with self.model_failure_count_lock:
            for model_name, counts in self.model_key_failure_counts.items():
                if key in counts:
                    counts[key] = 0
                    reset_performed = True

        if reset_performed:
            logger.info(f"Reset failure count for key: {redact_key_for_logging(key)}")
            return True
        logger.warning(
            f"Attempt to reset failure count for non-existent key: {key}"
        )
        return False

    async def reset_model_key_failure_count(self, key: str, model_name: str) -> bool:
        """Reset the failure count of the specified key on a specific model"""
        async with self.model_failure_count_lock:
            if model_name in self.model_key_failure_counts and key in self.model_key_failure_counts[model_name]:
                self.model_key_failure_counts[model_name][key] = 0
                logger.info(f"Reset failure count for key {redact_key_for_logging(key)} on model '{model_name}'")
                return True
        return False

    async def reset_vertex_key_failure_count(self, key: str) -> bool:
        """Reset the failure count of the specified Vertex key"""
        reset_performed = False
        async with self.vertex_failure_count_lock:
            if key in self.vertex_key_failure_counts:
                self.vertex_key_failure_counts[key] = 0
                reset_performed = True

        async with self.vertex_model_failure_count_lock:
            for model_name, counts in self.vertex_model_key_failure_counts.items():
                if key in counts:
                    counts[key] = 0
                    reset_performed = True

        if reset_performed:
            logger.info(f"Reset failure count for Vertex key: {redact_key_for_logging(key)}")
            return True
        logger.warning(
            f"Attempt to reset failure count for non-existent Vertex key: {key}"
        )
        return False

    async def get_next_working_key(self, model_name: str = None) -> str:
        """Get the next available API key (supports filtering by model)"""
        if not self.api_keys:
            raise NoValidKeyError("API key list is empty.")

        initial_key = await self.get_next_key(model_name=model_name)
        current_key = initial_key

        while True:
            if await self.is_key_valid(current_key, model_name=model_name):
                return current_key

            current_key = await self.get_next_key(model_name=model_name)
            if current_key == initial_key:
                logger.error(
                    f"No valid API key available for model '{model_name or 'default'}' (all keys rate-limited or disabled)."
                )
                raise NoValidKeyError(
                    f"No valid API key available for model '{model_name or 'default'}'. All keys are rate-limited or disabled."
                )

    async def get_next_working_vertex_key(self, model_name: str = None) -> str:
        """Get the next available Vertex Express API key (supports filtering by model)"""
        if not self.vertex_api_keys:
            raise NoValidKeyError("Vertex Express API key list is empty.")

        initial_key = await self.get_next_vertex_key(model_name=model_name)
        current_key = initial_key

        while True:
            if await self.is_vertex_key_valid(current_key, model_name=model_name):
                return current_key

            current_key = await self.get_next_vertex_key(model_name=model_name)
            if current_key == initial_key:
                logger.error(
                    f"No valid Vertex API key available for model '{model_name or 'default'}' (all keys rate-limited or disabled)."
                )
                raise NoValidKeyError(
                    f"No valid Vertex Express API key available for model '{model_name or 'default'}'. All keys are rate-limited or disabled."
                )

    async def handle_api_failure(
        self,
        api_key: str,
        retries: int,
        model_name: str = None,
        status_code: int = None,
        error_msg: str = "",
    ) -> str:
        """Handle API call failure, with multi-level handling: whitelist exemption, model-level isolation and global invalidation"""
        error_type = self.classify_error(status_code, error_msg)

        if error_type == "whitelist":
            logger.info(
                f"API key {redact_key_for_logging(api_key)} encountered transient error (Status: {status_code}, Msg: '{error_msg}'). "
                f"Matched whitelist rules - failure count ignored."
            )
        elif error_type == "request":
            # 404 can differ between keys, so try another; other request errors are final
            if status_code == 404 and retries < settings.MAX_RETRIES:
                try:
                    return await self.get_next_working_key(model_name=model_name)
                except NoValidKeyError:
                    return ""
            return ""
        elif error_type == "model" and model_name:
            self._model_failed_at[(model_name, api_key)] = time.monotonic()
            async with self.model_failure_count_lock:
                if model_name not in self.model_key_failure_counts:
                    self.model_key_failure_counts[model_name] = {}
                count = self.model_key_failure_counts[model_name].get(api_key, 0) + 1
                self.model_key_failure_counts[model_name][api_key] = count
                logger.warning(
                    f"API key {redact_key_for_logging(api_key)} failed for model '{model_name}' ({count} times, model-scoped failure)"
                )
        else:
            async with self.failure_count_lock:
                self.key_failure_counts[api_key] = (
                    self.key_failure_counts.get(api_key, 0) + 1
                )
                if self.key_failure_counts[api_key] >= self.MAX_FAILURES:
                    logger.warning(
                        f"API key {redact_key_for_logging(api_key)} has failed {self.MAX_FAILURES} times globally"
                    )

        if retries < settings.MAX_RETRIES:
            try:
                return await self.get_next_working_key(model_name=model_name)
            except NoValidKeyError:
                return ""
        else:
            return ""

    async def handle_vertex_api_failure(
        self,
        api_key: str,
        retries: int,
        model_name: str = None,
        status_code: int = None,
        error_msg: str = "",
    ) -> str:
        """Handle Vertex Express API call failure, with multi-level handling: whitelist exemption, model-level isolation and global invalidation"""
        error_type = self.classify_error(status_code, error_msg)

        if error_type == "whitelist":
            logger.info(
                f"Vertex Express API key {redact_key_for_logging(api_key)} encountered transient error (Status: {status_code}, Msg: '{error_msg}'). "
                f"Matched whitelist rules - failure count ignored."
            )
        elif error_type == "request":
            # 404 can differ between keys, so try another; other request errors are final
            if status_code == 404 and retries < settings.MAX_RETRIES:
                try:
                    return await self.get_next_working_vertex_key(model_name=model_name)
                except NoValidKeyError:
                    return ""
            return ""
        elif error_type == "model" and model_name:
            self._model_failed_at[(model_name, api_key)] = time.monotonic()
            async with self.vertex_model_failure_count_lock:
                if model_name not in self.vertex_model_key_failure_counts:
                    self.vertex_model_key_failure_counts[model_name] = {}
                count = self.vertex_model_key_failure_counts[model_name].get(api_key, 0) + 1
                self.vertex_model_key_failure_counts[model_name][api_key] = count
                logger.warning(
                    f"Vertex Express API key {redact_key_for_logging(api_key)} failed for model '{model_name}' ({count} times, model-scoped failure)"
                )
        else:
            async with self.vertex_failure_count_lock:
                self.vertex_key_failure_counts[api_key] = (
                    self.vertex_key_failure_counts.get(api_key, 0) + 1
                )
                if self.vertex_key_failure_counts[api_key] >= self.MAX_FAILURES:
                    logger.warning(
                        f"Vertex Express API key {redact_key_for_logging(api_key)} has failed {self.MAX_FAILURES} times globally"
                    )

        if retries < settings.MAX_RETRIES:
            try:
                return await self.get_next_working_vertex_key(model_name=model_name)
            except NoValidKeyError:
                return ""
        else:
            return ""

    def get_fail_count(self, key: str) -> int:
        """Get the failure count of the specified key"""
        return self.key_failure_counts.get(key, 0)

    def get_vertex_fail_count(self, key: str) -> int:
        """Get the failure count of the specified Vertex key"""
        return self.vertex_key_failure_counts.get(key, 0)

    async def get_all_keys_with_fail_count(self) -> dict:
        """Get all API keys and their failure counts"""
        all_keys = {}
        async with self.failure_count_lock:
            for key in self.api_keys:
                all_keys[key] = self.key_failure_counts.get(key, 0)
        
        valid_keys = {k: v for k, v in all_keys.items() if v < self.MAX_FAILURES}
        invalid_keys = {k: v for k, v in all_keys.items() if v >= self.MAX_FAILURES}
        
        return {"valid_keys": valid_keys, "invalid_keys": invalid_keys, "all_keys": all_keys}

    async def get_keys_by_status(self) -> dict:
        """Get the categorized list of API keys, including failure counts"""
        valid_keys = {}
        invalid_keys = {}

        async with self.failure_count_lock:
            for key in self.api_keys:
                fail_count = self.key_failure_counts[key]
                if fail_count < self.MAX_FAILURES:
                    valid_keys[key] = fail_count
                else:
                    invalid_keys[key] = fail_count

        return {"valid_keys": valid_keys, "invalid_keys": invalid_keys}

    async def get_vertex_keys_by_status(self) -> dict:
        """Get the categorized list of Vertex Express API keys, including failure counts"""
        valid_keys = {}
        invalid_keys = {}

        async with self.vertex_failure_count_lock:
            for key in self.vertex_api_keys:
                fail_count = self.vertex_key_failure_counts[key]
                if fail_count < self.MAX_FAILURES:
                    valid_keys[key] = fail_count
                else:
                    invalid_keys[key] = fail_count
        return {"valid_keys": valid_keys, "invalid_keys": invalid_keys}

    async def get_first_valid_key(self) -> str:
        """Get the first valid API key"""
        async with self.failure_count_lock:
            for key in self.key_failure_counts:
                if self.key_failure_counts[key] < self.MAX_FAILURES:
                    return key
        if self.api_keys:
            return self.api_keys[0]
        if not self.api_keys:
            logger.warning("API key list is empty, cannot get first valid key.")
            return ""
        return self.api_keys[0]

    async def get_random_valid_key(self) -> str:
        """Get a random valid API key"""
        valid_keys = []
        async with self.failure_count_lock:
            for key in self.key_failure_counts:
                if self.key_failure_counts[key] < self.MAX_FAILURES:
                    valid_keys.append(key)
        
        if valid_keys:
            return random.choice(valid_keys)
        
        # If there is no valid key, return the first key as a fallback
        if self.api_keys:
            logger.warning("No valid keys available, returning first key as fallback.")
            return self.api_keys[0]
        
        logger.warning("API key list is empty, cannot get random valid key.")
        return ""


_singleton_instance = None
_singleton_lock = asyncio.Lock()
_preserved_failure_counts: Union[Dict[str, int], None] = None
_preserved_vertex_failure_counts: Union[Dict[str, int], None] = None
_preserved_model_failure_counts: Union[Dict[str, Dict[str, int]], None] = None
_preserved_vertex_model_failure_counts: Union[Dict[str, Dict[str, int]], None] = None
_preserved_old_api_keys_for_reset: Union[list, None] = None
_preserved_vertex_old_api_keys_for_reset: Union[list, None] = None
_preserved_next_key_in_cycle: Union[str, None] = None
_preserved_vertex_next_key_in_cycle: Union[str, None] = None


async def get_key_manager_instance(
    api_keys: list = None, vertex_api_keys: list = None
) -> KeyManager:
    """
    Get the KeyManager singleton instance.

    If no instance exists yet, initialize KeyManager with the provided api_keys,vertex_api_keys.
    If an instance already exists, ignore the api_keys arguments and return the existing singleton.
    If called after a reset, try to restore the previous state (failure counts, cycle position).
    """
    global _singleton_instance, _preserved_failure_counts, _preserved_vertex_failure_counts, _preserved_model_failure_counts, _preserved_vertex_model_failure_counts, _preserved_old_api_keys_for_reset, _preserved_vertex_old_api_keys_for_reset, _preserved_next_key_in_cycle, _preserved_vertex_next_key_in_cycle

    async with _singleton_lock:
        if _singleton_instance is None:
            if api_keys is None:
                raise ValueError(
                    "API keys are required to initialize or re-initialize the KeyManager instance."
                )
            if vertex_api_keys is None:
                raise ValueError(
                    "Vertex Express API keys are required to initialize or re-initialize the KeyManager instance."
                )

            if not api_keys:
                logger.warning(
                    "Initializing KeyManager with an empty list of API keys."
                )
            if not vertex_api_keys:
                logger.warning(
                    "Initializing KeyManager with an empty list of Vertex Express API keys."
                )

            _singleton_instance = KeyManager(api_keys, vertex_api_keys)
            logger.info(
                f"KeyManager instance created/re-created with {len(api_keys)} API keys and {len(vertex_api_keys)} Vertex Express API keys."
            )

            # 1. Restore failure counts
            if _preserved_failure_counts:
                current_failure_counts = {
                    key: 0 for key in _singleton_instance.api_keys
                }
                for key, count in _preserved_failure_counts.items():
                    if key in current_failure_counts:
                        current_failure_counts[key] = count
                _singleton_instance.key_failure_counts = current_failure_counts
                logger.info("Inherited failure counts for applicable keys.")
            _preserved_failure_counts = None

            if _preserved_vertex_failure_counts:
                current_vertex_failure_counts = {
                    key: 0 for key in _singleton_instance.vertex_api_keys
                }
                for key, count in _preserved_vertex_failure_counts.items():
                    if key in current_vertex_failure_counts:
                        current_vertex_failure_counts[key] = count
                _singleton_instance.vertex_key_failure_counts = (
                    current_vertex_failure_counts
                )
                logger.info("Inherited failure counts for applicable Vertex keys.")
            _preserved_vertex_failure_counts = None

            if _preserved_model_failure_counts:
                _singleton_instance.model_key_failure_counts = _preserved_model_failure_counts.copy()
                logger.info("Inherited model-scoped failure counts.")
            _preserved_model_failure_counts = None

            if _preserved_vertex_model_failure_counts:
                _singleton_instance.vertex_model_key_failure_counts = _preserved_vertex_model_failure_counts.copy()
                logger.info("Inherited Vertex model-scoped failure counts.")
            _preserved_vertex_model_failure_counts = None

            # 2. Adjust the starting point of key_cycle
            start_key_for_new_cycle = None
            if (
                _preserved_old_api_keys_for_reset
                and _preserved_next_key_in_cycle
                and _singleton_instance.api_keys
            ):
                try:
                    start_idx_in_old = _preserved_old_api_keys_for_reset.index(
                        _preserved_next_key_in_cycle
                    )

                    for i in range(len(_preserved_old_api_keys_for_reset)):
                        current_old_key_idx = (start_idx_in_old + i) % len(
                            _preserved_old_api_keys_for_reset
                        )
                        key_candidate = _preserved_old_api_keys_for_reset[
                            current_old_key_idx
                        ]
                        if key_candidate in _singleton_instance.api_keys:
                            start_key_for_new_cycle = key_candidate
                            break
                except ValueError:
                    logger.warning(
                        f"Preserved next key '{_preserved_next_key_in_cycle}' not found in preserved old API keys. "
                        "New cycle will start from the beginning of the new list."
                    )
                except Exception as e:
                    logger.error(
                        f"Error determining start key for new cycle from preserved state: {e}. "
                        "New cycle will start from the beginning."
                    )

            if start_key_for_new_cycle and _singleton_instance.api_keys:
                try:
                    target_idx = _singleton_instance.api_keys.index(
                        start_key_for_new_cycle
                    )
                    for _ in range(target_idx):
                        next(_singleton_instance.key_cycle)
                    logger.info(
                        f"Key cycle in new instance advanced. Next call to get_next_key() will yield: {start_key_for_new_cycle}"
                    )
                except ValueError:
                    logger.warning(
                        f"Determined start key '{start_key_for_new_cycle}' not found in new API keys during cycle advancement. "
                        "New cycle will start from the beginning."
                    )
                except StopIteration:
                    logger.error(
                        "StopIteration while advancing key cycle, implies empty new API key list previously missed."
                    )
                except Exception as e:
                    logger.error(
                        f"Error advancing new key cycle: {e}. Cycle will start from beginning."
                    )
            else:
                if _singleton_instance.api_keys:
                    logger.info(
                        "New key cycle will start from the beginning of the new API key list (no specific start key determined or needed)."
                    )
                else:
                    logger.info(
                        "New key cycle not applicable as the new API key list is empty."
                    )

            # Clear all saved state
            _preserved_old_api_keys_for_reset = None
            _preserved_next_key_in_cycle = None

            # 3. Adjust the starting point of vertex_key_cycle
            start_key_for_new_vertex_cycle = None
            if (
                _preserved_vertex_old_api_keys_for_reset
                and _preserved_vertex_next_key_in_cycle
                and _singleton_instance.vertex_api_keys
            ):
                try:
                    start_idx_in_old = _preserved_vertex_old_api_keys_for_reset.index(
                        _preserved_vertex_next_key_in_cycle
                    )

                    for i in range(len(_preserved_vertex_old_api_keys_for_reset)):
                        current_old_key_idx = (start_idx_in_old + i) % len(
                            _preserved_vertex_old_api_keys_for_reset
                        )
                        key_candidate = _preserved_vertex_old_api_keys_for_reset[
                            current_old_key_idx
                        ]
                        if key_candidate in _singleton_instance.vertex_api_keys:
                            start_key_for_new_vertex_cycle = key_candidate
                            break
                except ValueError:
                    logger.warning(
                        f"Preserved next key '{_preserved_vertex_next_key_in_cycle}' not found in preserved old Vertex Express API keys. "
                        "New cycle will start from the beginning of the new list."
                    )
                except Exception as e:
                    logger.error(
                        f"Error determining start key for new Vertex key cycle from preserved state: {e}. "
                        "New cycle will start from the beginning."
                    )

            if start_key_for_new_vertex_cycle and _singleton_instance.vertex_api_keys:
                try:
                    target_idx = _singleton_instance.vertex_api_keys.index(
                        start_key_for_new_vertex_cycle
                    )
                    for _ in range(target_idx):
                        next(_singleton_instance.vertex_key_cycle)
                    logger.info(
                        f"Vertex key cycle in new instance advanced. Next call to get_next_vertex_key() will yield: {start_key_for_new_vertex_cycle}"
                    )
                except ValueError:
                    logger.warning(
                        f"Determined start key '{start_key_for_new_vertex_cycle}' not found in new Vertex Express API keys during cycle advancement. "
                        "New cycle will start from the beginning."
                    )
                except StopIteration:
                    logger.error(
                        "StopIteration while advancing Vertex key cycle, implies empty new Vertex Express API key list previously missed."
                    )
                except Exception as e:
                    logger.error(
                        f"Error advancing new Vertex key cycle: {e}. Cycle will start from beginning."
                    )
            else:
                if _singleton_instance.vertex_api_keys:
                    logger.info(
                        "New Vertex key cycle will start from the beginning of the new Vertex Express API key list (no specific start key determined or needed)."
                    )
                else:
                    logger.info(
                        "New Vertex key cycle not applicable as the new Vertex Express API key list is empty."
                    )

            # Clear all saved state
            _preserved_vertex_old_api_keys_for_reset = None
            _preserved_vertex_next_key_in_cycle = None

        return _singleton_instance


async def reset_key_manager_instance():
    """
    Reset the KeyManager singleton instance.
    Saves the current instance's state (failure counts, old API keys, next key hint)
    to be restored on the next get_key_manager_instance call.
    """
    global _singleton_instance, _preserved_failure_counts, _preserved_vertex_failure_counts, _preserved_model_failure_counts, _preserved_vertex_model_failure_counts, _preserved_old_api_keys_for_reset, _preserved_vertex_old_api_keys_for_reset, _preserved_next_key_in_cycle, _preserved_vertex_next_key_in_cycle
    async with _singleton_lock:
        if _singleton_instance:
            # 1. Save failure counts
            _preserved_failure_counts = _singleton_instance.key_failure_counts.copy()
            _preserved_vertex_failure_counts = (
                _singleton_instance.vertex_key_failure_counts.copy()
            )
            _preserved_model_failure_counts = (
                _singleton_instance.model_key_failure_counts.copy()
            )
            _preserved_vertex_model_failure_counts = (
                _singleton_instance.vertex_model_key_failure_counts.copy()
            )

            # 2. Save the old API key list
            _preserved_old_api_keys_for_reset = _singleton_instance.api_keys.copy()
            _preserved_vertex_old_api_keys_for_reset = (
                _singleton_instance.vertex_api_keys.copy()
            )

            # 3. Save the next key hint of key_cycle
            try:
                if _singleton_instance.api_keys:
                    _preserved_next_key_in_cycle = (
                        await _singleton_instance.get_next_key()
                    )
                else:
                    _preserved_next_key_in_cycle = None
            except StopIteration:
                logger.warning(
                    "Could not preserve next key hint: key cycle was empty or exhausted in old instance."
                )
                _preserved_next_key_in_cycle = None
            except Exception as e:
                logger.error(f"Error preserving next key hint during reset: {e}")
                _preserved_next_key_in_cycle = None

            # 4. Save the next key hint of vertex_key_cycle
            try:
                if _singleton_instance.vertex_api_keys:
                    _preserved_vertex_next_key_in_cycle = (
                        await _singleton_instance.get_next_vertex_key()
                    )
                else:
                    _preserved_vertex_next_key_in_cycle = None
            except StopIteration:
                logger.warning(
                    "Could not preserve next key hint: Vertex key cycle was empty or exhausted in old instance."
                )
                _preserved_vertex_next_key_in_cycle = None
            except Exception as e:
                logger.error(f"Error preserving next key hint during reset: {e}")
                _preserved_vertex_next_key_in_cycle = None

            _singleton_instance = None
            logger.info(
                "KeyManager instance has been reset. State (failure counts, old keys, next key hint) preserved for next instantiation."
            )
        else:
            logger.info(
                "KeyManager instance was not set (or already reset), no reset action performed."
            )
