"""Completion and recovery policy text for the harness prompt."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class CompletionPolicy:
    """Prompt-ready task completion guidance."""

    text: str
    task_type: str


def build_completion_policy(instruction: str) -> CompletionPolicy:
    """Build a verification checklist and recovery policy for the task."""
    task_type = classify_task_type(instruction)
    checklist = CHECKLISTS.get(task_type, CHECKLISTS["unknown"])
    lines = [
        "[Completion Policy]",
        f"Task type hint: {task_type}",
        "Before declaring the task complete:",
        "- Decide the acceptance evidence before editing: required artifact, state, service behavior, or repository change.",
        *[f"- {item}" for item in checklist],
        "- Confirm both artifact/state evidence and task-matched validation evidence.",
        "Recovery policy:",
        "- If a command fails, inspect stderr/logs and change strategy instead of repeating it.",
        "- If the same command or error appears twice, summarize the stuck state and try a narrower diagnostic.",
        "- Combine quick diagnostic commands with clear markers and enough wait time to avoid shell queueing ambiguity.",
        "- Prefer non-interactive commands: disable pagers/editors with `PAGER=cat`, `GIT_PAGER=cat`, `git --no-pager`, `--no-color`, or bounded output.",
        "- If a command opens a pager, prompt, or editor, exit it immediately and rerun a non-interactive equivalent.",
        "- If output is huge, switch to targeted `rg`, `head`, `tail`, `wc`, or log filtering.",
        "- If a service/background process is involved, verify process, port, and logs before completion.",
        "- If validation is impossible, state exactly what was checked and why no stronger check is available.",
        "Double confirmation discipline:",
        "- First decide what evidence is required; then gather it.",
        "- Only finish after the evidence supports the original task requirements.",
    ]
    return CompletionPolicy(text="\n".join(lines), task_type=task_type)


def classify_task_type(instruction: str) -> str:
    """Cheap lexical routing for completion checklists."""
    text = instruction.lower()
    if _has(text, "server", "nginx", "http", "port", "service", "daemon", "ssh", "qemu"):
        return "service"
    if _has(text, "vulnerab", "security", "exploit", "secret", "password", "hash", "crypto"):
        return "security"
    if _has(text, "csv", "json", "sqlite", "database", "dataset", "data", "log", "token"):
        return "data"
    if _has(text, "compile", "build", "test", "bug", "fix", "code", "python", "rust", "go", "c++"):
        return "code"
    if _has(text, "image", "video", "audio", "pdf", "render", "plot"):
        return "media"
    if _has(text, "git", "repository", "branch", "commit"):
        return "repository"
    return "unknown"


def _has(text: str, *needles: str) -> bool:
    return any(re.search(re.escape(needle), text) for needle in needles)


CHECKLISTS: dict[str, list[str]] = {
    "code": [
        "Run the narrowest relevant test, compiler, or import check after edits.",
        "Verify edited files are saved and no syntax/type errors remain in touched paths.",
        "Inspect failure output before broad rebuilds or repeated retries.",
    ],
    "service": [
        "Confirm the service starts or reloads without errors.",
        "Check the expected port/socket/process/log entry when applicable.",
        "Use a local request or health check that matches the task requirement.",
    ],
    "security": [
        "Verify the vulnerability, secret, hash, or exploit condition is actually addressed.",
        "Avoid weakening security controls just to satisfy a superficial check.",
        "Run the closest available regression or proof command.",
    ],
    "data": [
        "Check output file existence, row counts, schema, and representative records.",
        "Use deterministic spot checks for transformed values.",
        "Avoid loading huge files into context; use summaries and targeted queries.",
    ],
    "media": [
        "Confirm generated or transformed media exists and has plausible size/metadata.",
        "Use programmatic inspection tools instead of relying on visual assumptions.",
        "For render tasks, verify output path and non-empty content.",
    ],
    "repository": [
        "Inspect git status, branches, and relevant file contents after changes.",
        "Avoid destructive git commands unless the task explicitly requires them.",
        "Verify the requested repository state rather than only command success.",
    ],
    "unknown": [
        "Re-read the original instruction and identify concrete acceptance evidence.",
        "Run the most direct bounded command that proves the requested artifact or state exists.",
        "Leave a clear trail of what was changed and what was verified.",
    ],
}
