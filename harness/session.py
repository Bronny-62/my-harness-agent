"""Stable session affinity helpers for model-side caching/routing."""

from __future__ import annotations

import re
from typing import Literal

SessionRole = Literal["main", "review", "fix"]


def harness_session_id(
    *,
    run_id: str,
    task_name: str,
    role: SessionRole,
    pass_index: int | None = None,
) -> str:
    """Return a stable, provider-safe session id for one logical task role."""
    suffix = f":{pass_index}" if role == "fix" and pass_index is not None else ""
    return f"harness:{_segment(run_id)}:{_segment(task_name)}:{role}{suffix}"


def apply_litellm_session_id(agent: object, session_id: str) -> None:
    """Set Terminus-2 and its LiteLLM backend to the same session id when possible."""
    if hasattr(agent, "_session_id"):
        agent._session_id = session_id  # type: ignore[attr-defined]
    llm = getattr(agent, "_llm", None)
    if llm is not None and hasattr(llm, "_session_id"):
        llm._session_id = session_id  # type: ignore[attr-defined]


def _segment(value: str) -> str:
    safe = re.sub(r"[^a-zA-Z0-9_.-]+", "-", value).strip("-")
    return safe[:80] or "unknown"
