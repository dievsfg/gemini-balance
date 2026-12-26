"""Models differ in which thinking levels they accept; adapt instead of failing."""

import copy
import re
from typing import Any, Dict, Optional

_THINKING_ERROR = re.compile(r"thinking|reasoning.?effort", re.IGNORECASE)


def relax_thinking(payload: Dict[str, Any], status: int, body: str) -> Optional[Dict[str, Any]]:
    """Return a weaker request to retry with, or None if thinking is not the problem.

    minimal -> low -> not specified (the model's own default).
    """
    if status != 400 or not _THINKING_ERROR.search(body):
        return None
    new = copy.copy(payload)
    if "reasoning_effort" in new:
        if str(new["reasoning_effort"]).lower() == "minimal":
            new["reasoning_effort"] = "low"
        else:
            del new["reasoning_effort"]
        return new
    if "extra_body" in new:
        del new["extra_body"]
        return new
    config = new.get("generationConfig") or {}
    thinking = config.get("thinkingConfig")
    if thinking is None:
        return None
    config = dict(config)
    if str(thinking.get("thinkingLevel", "")).upper() == "MINIMAL":
        config["thinkingConfig"] = {**thinking, "thinkingLevel": "LOW"}
    else:
        del config["thinkingConfig"]
    new["generationConfig"] = config
    return new
