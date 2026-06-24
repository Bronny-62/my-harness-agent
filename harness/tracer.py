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
    trace_jsonl: Path
    commands_jsonl: Path
    snapshot_md: Path
    summary_md: Path
    files_changed_txt: Path
    workspace_manifest_md: Path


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
            trace_jsonl=root / "trace.jsonl",
            commands_jsonl=root / "commands.jsonl",
            snapshot_md=root / "snapshot.md",
            summary_md=root / "summary.md",
            files_changed_txt=root / "files_changed.txt",
            workspace_manifest_md=root / "workspace_manifest.md",
        )
        self.paths.prompts.mkdir(parents=True, exist_ok=True)
        self.paths.raw.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(cls, *, instruction: str) -> PersistentTracer:
        trace_root = Path(os.getenv("HARNESS_TRACE_DIR", "logs/tracer"))
        run_id = os.getenv("HARNESS_RUN_ID") or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        task_name = os.getenv("HARNESS_TASK_NAME") or _infer_task_name(instruction)
        return cls(run_id=run_id, task_name=task_name, trace_root=trace_root)

    def write_snapshot(self, enhanced_instruction: str) -> None:
        self.paths.root.mkdir(parents=True, exist_ok=True)
        self.paths.snapshot_md.write_text(enhanced_instruction, encoding="utf-8")

    def write_prompts(self, *, system_prompt: str, user_prompt: str) -> None:
        self.paths.prompts.mkdir(parents=True, exist_ok=True)
        (self.paths.prompts / "system.md").write_text(system_prompt.rstrip() + "\n", encoding="utf-8")
        (self.paths.prompts / "user.md").write_text(user_prompt.rstrip() + "\n", encoding="utf-8")
        # Compatibility for the current review reader; trace v2 treats prompts/user.md as canonical.
        self.paths.snapshot_md.write_text(user_prompt.rstrip() + "\n", encoding="utf-8")

    def write_trajectory(self, steps: list[Any]) -> None:
        self.paths.root.mkdir(parents=True, exist_ok=True)
        with self.paths.trace_jsonl.open("w", encoding="utf-8") as trace_fh, self.paths.commands_jsonl.open(
            "w", encoding="utf-8"
        ) as commands_fh:
            for index, step in enumerate(steps, start=1):
                record = self._step_record(step, index)
                trace_fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                for command_record in self._command_records(step, index):
                    commands_fh.write(json.dumps(command_record, ensure_ascii=False) + "\n")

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
        manifest = _render_workspace_manifest(sections)
        self.paths.workspace_manifest_md.write_text(manifest, encoding="utf-8")
        self.paths.files_changed_txt.write_text(
            (sections.get("CHANGED_FILES") or "(no changed files detected)").strip() + "\n",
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
            f"- trace: `{self.paths.trace_jsonl}`",
            f"- commands: `{self.paths.commands_jsonl}`",
            f"- snapshot: `{self.paths.snapshot_md}`",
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
            "index": index,
            "step_id": dumped.get("step_id", index),
            "timestamp": dumped.get("timestamp"),
            "source": dumped.get("source"),
            "model_name": dumped.get("model_name"),
            "message_summary": _summarize_value(message),
            "reasoning_summary": truncate_text(dumped.get("reasoning_content"), SUMMARY_CHARS),
            "tool_calls": dumped.get("tool_calls") or [],
            "observation_summary": _summarize_value(observation),
            "metrics": dumped.get("metrics"),
            "raw_path": str(raw_ref) if raw_ref else None,
        }

    def _command_records(self, step: Any, index: int) -> list[dict[str, Any]]:
        dumped = _dump_model(step)
        records: list[dict[str, Any]] = []
        for tool_call in dumped.get("tool_calls") or []:
            arguments = tool_call.get("arguments") or {}
            records.append(
                {
                    "step_index": index,
                    "tool_call_id": tool_call.get("tool_call_id"),
                    "function_name": tool_call.get("function_name"),
                    "arguments_summary": _summarize_value(arguments),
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


def _render_workspace_manifest(sections: dict[str, str]) -> str:
    lines = [
        "# Workspace Manifest",
        "",
        "## Current Directory",
        sections.get("CWD", "(not available)"),
        "",
        "## Project Root",
        sections.get("ROOT", "(not available)"),
        "",
        "## Git Status",
        sections.get("GIT_STATUS", "(not available)"),
        "",
        "## Recent Commits",
        sections.get("RECENT_COMMITS", "(not available)"),
        "",
        "## Changed or Relevant Files",
        sections.get("CHANGED_FILES", "(not available)"),
    ]
    if "ERROR" in sections:
        lines.extend(["", "## Capture Error", sections["ERROR"]])
    return "\n".join(lines).rstrip() + "\n"
