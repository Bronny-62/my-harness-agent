"""Adaptive long-horizon policy for GLM-5.2 harness runs."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

TaskType = Literal["code", "service", "security", "data", "media", "repository", "unknown"]
Horizon = Literal["short", "medium", "long"]


@dataclass(frozen=True)
class ReasoningPolicy:
    """Runtime policy derived from the task, not from benchmark-specific rules."""

    task_type: TaskType
    horizon: Horizon
    main_reasoning_effort: str
    review_reasoning_effort: str
    fix_reasoning_effort: str
    fix_max_passes: int
    snapshot_chars: int
    detailed_lsp_guidance: bool

    @property
    def is_long_horizon(self) -> bool:
        return self.horizon == "long"


def reasoning_policy_for_instruction(instruction: str | None = None) -> ReasoningPolicy:
    """Return conservative GLM-5.2 settings for the task shape."""
    text = _normalize(instruction or "")
    task_type = classify_task_type(text)
    horizon = classify_horizon(text, task_type=task_type)
    high_risk = task_type in {"security", "service"} or _has(
        text,
        "permission",
        "credential",
        "secret",
        "database",
        "migration",
        "production",
        "race condition",
        "deadlock",
        "concurrent",
    )

    main_effort = "max" if horizon == "long" or high_risk else "high"
    review_effort = "max" if horizon == "long" or high_risk else "high"
    fix_effort = "high" if high_risk or horizon == "long" else "medium"
    snapshot_chars = {"short": 6_000, "medium": 8_000, "long": 12_000}[horizon]

    return ReasoningPolicy(
        task_type=task_type,
        horizon=horizon,
        main_reasoning_effort=main_effort,
        review_reasoning_effort=review_effort,
        fix_reasoning_effort=fix_effort,
        fix_max_passes=3 if horizon == "long" or high_risk else 2,
        snapshot_chars=snapshot_chars,
        detailed_lsp_guidance=task_type == "code" and horizon in {"medium", "long"},
    )


def classify_horizon(text: str, *, task_type: TaskType | None = None) -> Horizon:
    """Classify expected task horizon from generic signals only."""
    normalized = _normalize(text)
    words = re.findall(r"[a-z0-9_./-]+", normalized)
    long_terms = [
        "implement",
        "develop",
        "full",
        "complete",
        "end-to-end",
        "integration",
        "multiple",
        "across",
        "debug",
        "refactor",
        "migrate",
        "performance",
        "optimize",
        "long-horizon",
    ]
    medium_terms = [
        "fix",
        "test",
        "build",
        "compile",
        "service",
        "server",
        "database",
        "repository",
        "security",
        "vulnerability",
    ]
    if len(words) >= 160 or sum(_has(normalized, term) for term in long_terms) >= 2:
        return "long"
    if task_type in {"security", "service"} and _has(normalized, "fix", "configure", "debug"):
        return "long"
    if len(words) >= 70 or _has(normalized, *medium_terms):
        return "medium"
    return "short"


def classify_task_type(text: str) -> TaskType:
    """Keep task routing small and shared by prompts, reasoning, and precheck."""
    normalized = _normalize(text)
    if _has(normalized, "server", "nginx", "http", "port", "service", "daemon", "ssh", "qemu"):
        return "service"
    if _has(normalized, "vulnerab", "security", "exploit", "secret", "password", "hash", "crypto"):
        return "security"
    if _has(normalized, "csv", "json", "sqlite", "database", "dataset", "data", "log", "token"):
        return "data"
    if _has(normalized, "compile", "build", "test", "bug", "fix", "code", "python", "rust", "go", "c++"):
        return "code"
    if _has(normalized, "image", "video", "audio", "pdf", "render", "plot"):
        return "media"
    if _has(normalized, "git", "repository", "branch", "commit"):
        return "repository"
    return "unknown"


def _normalize(text: str) -> str:
    return " ".join(text.lower().split())


def _has(text: str, *needles: str) -> bool:
    return any(re.search(re.escape(needle), text) for needle in needles)
