"""Model metadata used by the harness runtime."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

GLM_5_2_MODEL_NAMES = {"zai/glm-5.2", "glm-5.2"}

GLM_5_2_MODEL_INFO: dict[str, Any] = {
    "max_input_tokens": 1_000_000,
    "max_output_tokens": 131_072,
    "input_cost_per_token": 1.4 / 1_000_000,
    "cache_read_input_token_cost": 0.26 / 1_000_000,
    "output_cost_per_token": 4.4 / 1_000_000,
}


def default_model_info(model_name: str | None) -> dict[str, Any] | None:
    """Return provider metadata for models that LiteLLM does not map yet."""
    if model_name in GLM_5_2_MODEL_NAMES:
        return deepcopy(GLM_5_2_MODEL_INFO)
    return None
