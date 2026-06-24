"""Model metadata used by the harness runtime."""

from __future__ import annotations

import os
import time
from copy import deepcopy
from typing import Any

from harness.reasoning import reasoning_policy_for_instruction

GLM_5_2_MODEL_NAMES = {"zai/glm-5.2", "glm-5.2"}
DEFAULT_ZAI_API_BASE = "https://open.bigmodel.cn/api/coding/paas/v4"
DEFAULT_GLM_5_2_CALL_MAX_TOKENS = 65_536
DEFAULT_GLM_5_2_REASONING_EFFORT = "none"
DEFAULT_REVIEW_REASONING_EFFORT = "high"
DEFAULT_FIX_REASONING_EFFORT = "medium"
DEFAULT_MAIN_LLM_TIMEOUT_SEC = 180.0
DEFAULT_AGENT_BUDGET_SEC = 750.0
DEFAULT_AGENT_DEADLINE_RESERVE_SEC = 90.0
REASONING_EFFORT_VALUES = {"max", "xhigh", "high", "medium", "low", "minimal", "none"}
REASONING_FALLBACK_ORDER = ["none", "minimal", "low", "medium", "high", "xhigh", "max"]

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


def default_llm_call_kwargs(model_name: str | None, *, instruction: str | None = None) -> dict[str, Any]:
    """Return safe default per-call limits without changing provider metadata."""
    if model_name not in GLM_5_2_MODEL_NAMES:
        return {}
    return {
        "max_tokens": _positive_int_env("HARNESS_LLM_MAX_TOKENS", DEFAULT_GLM_5_2_CALL_MAX_TOKENS),
        "reasoning_effort": default_reasoning_effort(model_name),
        "timeout": main_llm_timeout_sec(),
        "allowed_openai_params": ["reasoning_effort"],
    }


def review_llm_call_kwargs(model_name: str | None, *, instruction: str | None = None) -> dict[str, Any]:
    """Return a slightly deeper reasoning profile for self-review."""
    kwargs = default_llm_call_kwargs(model_name, instruction=instruction)
    if model_name in GLM_5_2_MODEL_NAMES:
        policy = reasoning_policy_for_instruction(instruction)
        kwargs["reasoning_effort"] = _reasoning_env(
            "HARNESS_REVIEW_REASONING_EFFORT",
            policy.review_reasoning_effort or DEFAULT_REVIEW_REASONING_EFFORT,
        )
    return kwargs


def fix_llm_call_kwargs(
    model_name: str | None,
    *,
    severity: str = "medium",
    instruction: str | None = None,
) -> dict[str, Any]:
    """Return fix-agent call kwargs tuned to the review issue severity."""
    kwargs = default_llm_call_kwargs(model_name, instruction=instruction)
    if model_name in GLM_5_2_MODEL_NAMES:
        policy = reasoning_policy_for_instruction(instruction)
        default = "high" if severity == "high" else policy.fix_reasoning_effort
        kwargs["reasoning_effort"] = _reasoning_env("HARNESS_FIX_REASONING_EFFORT", default)
    return kwargs


def default_reasoning_effort(
    model_name: str | None,
    *,
    default: str = DEFAULT_GLM_5_2_REASONING_EFFORT,
) -> str | None:
    """Return a runtime reasoning effort tuned for benchmark agent loops."""
    if model_name not in GLM_5_2_MODEL_NAMES:
        return None
    return _reasoning_env("HARNESS_REASONING_EFFORT", default)


def main_llm_timeout_sec() -> float:
    """Return the per-interaction main agent timeout."""
    return _positive_float_env("HARNESS_MAIN_LLM_TIMEOUT_SEC", DEFAULT_MAIN_LLM_TIMEOUT_SEC)


def agent_budget_sec() -> float:
    """Return the conservative outer agent budget used for deadline guards."""
    return _positive_float_env("HARNESS_AGENT_BUDGET_SEC", DEFAULT_AGENT_BUDGET_SEC)


def agent_deadline_reserve_sec() -> float:
    """Return the time reserve kept before Harbor's outer timeout can fire."""
    return _positive_float_env(
        "HARNESS_AGENT_DEADLINE_RESERVE_SEC",
        DEFAULT_AGENT_DEADLINE_RESERVE_SEC,
    )


def remaining_call_timeout(started_at: float | None) -> float:
    """Return a main LLM timeout capped by the remaining agent deadline."""
    configured_timeout = main_llm_timeout_sec()
    if started_at is None:
        return configured_timeout
    remaining_budget = agent_budget_sec() - (time.monotonic() - started_at)
    safe_remaining = remaining_budget - agent_deadline_reserve_sec()
    return max(0.0, min(configured_timeout, safe_remaining))


def timeout_fallback_llm_call_kwargs(model_name: str | None, current: dict[str, Any]) -> dict[str, Any]:
    """Return a bounded fallback profile for a timed-out main LLM call."""
    fallback = dict(current)
    if model_name in GLM_5_2_MODEL_NAMES:
        current_effort = str(current.get("reasoning_effort") or DEFAULT_GLM_5_2_REASONING_EFFORT)
        fallback["reasoning_effort"] = _reasoning_env(
            "HARNESS_TIMEOUT_FALLBACK_REASONING_EFFORT",
            _lower_reasoning_effort(current_effort),
        )
        fallback["timeout"] = main_llm_timeout_sec()
    return fallback


def resolved_zai_api_base(api_base: str | None = None) -> str:
    """Resolve the single supported Z.AI endpoint knob for the harness."""
    return api_base or os.getenv("ZAI_API_BASE") or DEFAULT_ZAI_API_BASE


def safe_model_config_summary(model_name: str | None, *, api_base: str | None = None) -> dict[str, Any]:
    """Return non-secret runtime model settings for logs or CLI display."""
    call_kwargs = default_llm_call_kwargs(model_name)
    return {
        "model": model_name,
        "endpoint": resolved_zai_api_base(api_base) if model_name in GLM_5_2_MODEL_NAMES else api_base,
        "endpoint_type": _endpoint_type(resolved_zai_api_base(api_base)),
        "max_tokens": call_kwargs.get("max_tokens"),
        "reasoning_effort": call_kwargs.get("reasoning_effort"),
        "timeout": call_kwargs.get("timeout"),
        "agent_budget_sec": agent_budget_sec(),
        "agent_deadline_reserve_sec": agent_deadline_reserve_sec(),
        "model_info": default_model_info(model_name),
    }


def _positive_int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    if not value:
        return default
    try:
        parsed = int(value)
    except ValueError:
        return default
    return parsed if parsed > 0 else default


def _positive_float_env(name: str, default: float) -> float:
    value = os.getenv(name)
    if not value:
        return default
    try:
        parsed = float(value)
    except ValueError:
        return default
    return parsed if parsed > 0 else default


def _reasoning_env(name: str, default: str) -> str:
    configured = os.getenv(name, default)
    return configured if configured in REASONING_EFFORT_VALUES else default


def _lower_reasoning_effort(current: str) -> str:
    if current not in REASONING_FALLBACK_ORDER:
        return DEFAULT_GLM_5_2_REASONING_EFFORT
    index = REASONING_FALLBACK_ORDER.index(current)
    if index == 0:
        return current
    return REASONING_FALLBACK_ORDER[index - 1]


def _endpoint_type(api_base: str | None) -> str:
    if not api_base:
        return "unset"
    if "/coding/" in api_base:
        return "zai-coding"
    if "bigmodel.cn" in api_base:
        return "zai-general"
    return "custom"
