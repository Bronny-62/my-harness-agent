"""Persistent, non-intrusive tracing for Harbor trajectories."""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Awaitable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

from harness.text import truncate_text

SUMMARY_CHARS = 4_000
RAW_CHARS_THRESHOLD = 8_000


@dataclass(frozen=True)
class TracePaths:
    root: Path
    prompts: Path
    raw: Path
    turns_jsonl: Path
    runtime_events_jsonl: Path
    evidence_packet_json: Path
    evidence_packet_md: Path
    summary_md: Path
    workspace_manifest_json: Path


class PersistentTracer:
    """Mirror Harbor trajectory data into repo-local logs for review."""

    def __init__(self, *, run_id: str, task_name: str, trace_root: Path) -> None:
        root = trace_root / run_id / task_name
        self.run_id = run_id
        self.task_name = task_name
        self.paths = TracePaths(
            root=root,
            prompts=root / "prompts",
            raw=root / "raw",
            turns_jsonl=root / "turns.jsonl",
            runtime_events_jsonl=root / "runtime_events.jsonl",
            evidence_packet_json=root / "evidence_packet.json",
            evidence_packet_md=root / "evidence_packet.md",
            summary_md=root / "summary.md",
            workspace_manifest_json=root / "workspace_manifest.json",
        )
        self.paths.prompts.mkdir(parents=True, exist_ok=True)
        self.paths.raw.mkdir(parents=True, exist_ok=True)
        self.paths.runtime_events_jsonl.touch(exist_ok=True)

    @classmethod
    def from_env(cls, *, instruction: str) -> PersistentTracer:
        trace_root = Path(os.getenv("HARNESS_TRACE_DIR", "logs/tracer"))
        run_id = os.getenv("HARNESS_RUN_ID") or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        task_name = os.getenv("HARNESS_TASK_NAME") or _infer_task_name(instruction)
        return cls(run_id=run_id, task_name=task_name, trace_root=trace_root)

    def write_snapshot(self, enhanced_instruction: str) -> None:
        self.write_prompts(system_prompt="", user_prompt=enhanced_instruction)

    def write_prompts(self, *, system_prompt: str, user_prompt: str) -> None:
        self.paths.prompts.mkdir(parents=True, exist_ok=True)
        (self.paths.prompts / "system.md").write_text(system_prompt.rstrip() + "\n", encoding="utf-8")
        (self.paths.prompts / "user.md").write_text(user_prompt.rstrip() + "\n", encoding="utf-8")

    def write_trajectory(self, steps: list[Any]) -> None:
        self.paths.root.mkdir(parents=True, exist_ok=True)
        with self.paths.turns_jsonl.open("w", encoding="utf-8") as turns_fh:
            for index, step in enumerate(steps, start=1):
                record = self._step_record(step, index)
                turns_fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    def write_runtime_event(self, *, event_type: str, message: str, data: dict[str, Any] | None = None) -> None:
        self.paths.root.mkdir(parents=True, exist_ok=True)
        record = {
            "timestamp": datetime.now(UTC).isoformat(),
            "event_type": event_type,
            "message": message,
            "data": data or {},
        }
        with self.paths.runtime_events_jsonl.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    async def write_workspace_manifest(self, environment: BaseEnvironment) -> None:
        """Capture a best-effort final workspace state without reading secrets."""
        self.paths.root.mkdir(parents=True, exist_ok=True)
        command = r"""
set +e
start_dir="$(pwd)"
project_root="$start_dir"
if command -v git >/dev/null 2>&1 && git rev-parse --show-toplevel >/tmp/harness_manifest_git_root 2>/dev/null; then
  project_root="$(cat /tmp/harness_manifest_git_root)"
elif [ -d /app ]; then
  first_git="$(find /app -mindepth 2 -maxdepth 5 -type d -name .git 2>/dev/null | head -1)"
  [ -n "$first_git" ] && project_root="$(dirname "$first_git")" || project_root="/app"
fi
cd "$project_root" 2>/dev/null || cd "$start_dir"
printf '@@CWD@@\n'; printf '%s\n' "$start_dir"
printf '@@ROOT@@\n'; pwd 2>&1
if command -v git >/dev/null 2>&1 && git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  printf '@@GIT_STATUS@@\n'; git status --short --branch 2>&1
  printf '@@RECENT_COMMITS@@\n'; git log --oneline --decorate -n 5 2>&1
  printf '@@CHANGED_FILES@@\n'
  { git diff --name-only 2>/dev/null; git diff --cached --name-only 2>/dev/null; git show --name-only --format= --first-parent HEAD 2>/dev/null; } \
    | grep -Ev '(^|/)(\.env|\.git|__pycache__|node_modules|\.venv|target|dist|build)(/|$)' \
    | sort -u | head -200
else
  printf '@@GIT_STATUS@@\n(non-git workspace)\n'
  printf '@@RECENT_COMMITS@@\n(not available)\n'
  printf '@@CHANGED_FILES@@\n'
  find . -type f 2>/dev/null \
    | grep -Ev '(^|/)(\.env|\.git|__pycache__|node_modules|\.venv|target|dist|build)(/|$)' \
    | head -200
fi
"""
        try:
            result = await _exec_environment(environment, command, timeout_sec=20)
            combined = (result.stdout or "") + "\n" + (result.stderr or "")
        except Exception as exc:  # noqa: BLE001 - manifest must never block grading.
            combined = f"@@ERROR@@\n{exc}"

        sections = _parse_marker_sections(combined)
        manifest = _workspace_manifest_record(sections)
        self.paths.workspace_manifest_json.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def write_summary(
        self,
        *,
        status: str,
        context: AgentContext,
        error: str | None = None,
    ) -> None:
        lines = [
            f"# Trace Summary: {self.task_name}",
            "",
            f"- run_id: `{self.run_id}`",
            f"- status: `{status}`",
            f"- turns: `{self.paths.turns_jsonl}`",
            f"- workspace_manifest: `{self.paths.workspace_manifest_json}`",
            f"- evidence_packet: `{self.paths.evidence_packet_json}`",
            f"- runtime_events: `{self.paths.runtime_events_jsonl}`",
            f"- input_tokens: `{context.n_input_tokens}`",
            f"- output_tokens: `{context.n_output_tokens}`",
            f"- cache_tokens: `{context.n_cache_tokens}`",
            f"- cost_usd: `{context.cost_usd}`",
        ]
        if error:
            lines.append(f"- error: `{error}`")
        self.paths.summary_md.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def _step_record(self, step: Any, index: int) -> dict[str, Any]:
        dumped = _dump_model(step)
        message = dumped.get("message")
        observation = dumped.get("observation")
        raw_ref = self._write_raw_if_large(f"step_{index:04d}.json", dumped)
        return {
            "turn_index": index,
            "step_id": dumped.get("step_id", index),
            "timestamp": dumped.get("timestamp"),
            "source": dumped.get("source"),
            "model_name": dumped.get("model_name"),
            "message_summary": _summarize_value(message),
            "reasoning_summary": truncate_text(dumped.get("reasoning_content"), SUMMARY_CHARS),
            "commands": self._command_records(step, index),
            "task_complete": _has_task_complete(dumped),
            "observation_summary": _summarize_value(observation),
            "usage": dumped.get("metrics"),
            "latency_ms": None,
            "raw_path": str(raw_ref) if raw_ref else None,
        }

    def _command_records(self, step: Any, index: int) -> list[dict[str, Any]]:
        dumped = _dump_model(step)
        records: list[dict[str, Any]] = []
        for tool_call in dumped.get("tool_calls") or []:
            arguments = tool_call.get("arguments") or {}
            records.append(
                {
                    "turn_index": index,
                    "tool_call_id": tool_call.get("tool_call_id"),
                    "function_name": tool_call.get("function_name"),
                    "arguments_summary": _summarize_value(arguments),
                    "keystrokes": arguments.get("keystrokes"),
                    "duration": arguments.get("duration"),
                }
            )
        return records

    def _write_raw_if_large(self, filename: str, value: Any) -> Path | None:
        raw_text = json.dumps(value, ensure_ascii=False, indent=2, default=str)
        if len(raw_text) < RAW_CHARS_THRESHOLD:
            return None
        path = self.paths.raw / filename
        path.write_text(raw_text, encoding="utf-8")
        return path


def _dump_model(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if hasattr(value, "dict"):
        return value.dict()
    if isinstance(value, dict):
        return value
    return {"value": str(value)}


def _summarize_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return truncate_text(value, SUMMARY_CHARS, label="trace field")
    return truncate_text(json.dumps(value, ensure_ascii=False, default=str), SUMMARY_CHARS, label="trace field")


def _infer_task_name(instruction: str) -> str:
    digest = hashlib.sha1(instruction.encode("utf-8")).hexdigest()[:10]
    words = re.findall(r"[a-zA-Z0-9]+", instruction.lower())[:8]
    slug = "-".join(words)[:60].strip("-") or "task"
    return f"{slug}-{digest}"


def _has_task_complete(step: dict[str, Any]) -> bool:
    return any(
        str(tool_call.get("function_name")) == "mark_task_complete"
        for tool_call in step.get("tool_calls") or []
    )


async def _exec_environment(environment: BaseEnvironment, command: str, *, timeout_sec: int):
    result = environment.exec(command, timeout_sec=timeout_sec)
    if isinstance(result, Awaitable):
        return await result
    return result


def _parse_marker_sections(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    marker_re = re.compile(r"^@@([A-Z0-9_]+)@@$")
    for line in text.splitlines():
        marker = marker_re.match(line.strip())
        if marker:
            current = marker.group(1)
            sections.setdefault(current, [])
            continue
        if current is not None:
            sections.setdefault(current, []).append(line)
    return {key: "\n".join(value).strip() for key, value in sections.items()}


def _workspace_manifest_record(sections: dict[str, str]) -> dict[str, Any]:
    changed_files = [
        line.strip()
        for line in (sections.get("CHANGED_FILES") or "").splitlines()
        if line.strip() and not _is_sensitive_path(line)
    ]
    return {
        "schema_version": "2.0",
        "generated_at": datetime.now(UTC).isoformat(),
        "cwd": _redact(sections.get("CWD", "")),
        "project_root": _redact(sections.get("ROOT", "")),
        "git_status": _redact(sections.get("GIT_STATUS", "")),
        "recent_commits": _redact(sections.get("RECENT_COMMITS", "")),
        "changed_files": changed_files[:200],
        "capture_error": _redact(sections.get("ERROR", "")),
    }


def _is_sensitive_path(path: str) -> bool:
    return bool(re.search(r"(^|/)(\.env|\.git|__pycache__|node_modules|\.venv)(/|$)", path))


def _redact(text: str) -> str:
    redacted = re.sub(r"(?i)(api[_-]?key|token|secret|password)=\S+", r"\1=[REDACTED]", text)
    return redacted.replace(os.getenv("ZAI_API_KEY", "\0"), "[REDACTED]") if os.getenv("ZAI_API_KEY") else redacted
