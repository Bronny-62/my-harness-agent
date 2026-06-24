"""Compact evidence packets for review and fix decisions."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from harness.guard import GuardFinding, scan_guard_findings
from harness.precheck import PrecheckSuggestion, build_precheck_suggestions
from harness.reasoning import TaskType, classify_task_type
from harness.report import read_jsonl, write_json, write_markdown
from harness.text import truncate_text


@dataclass(frozen=True)
class EvidencePaths:
    json_path: Path
    markdown_path: Path


def write_evidence_packet(task_dir: Path) -> EvidencePaths:
    """Build and persist compact review evidence beside the trace."""
    packet = build_evidence_packet(task_dir)
    json_path = write_json(task_dir / "evidence_packet.json", packet)
    markdown_path = write_markdown(task_dir / "evidence_packet.md", render_evidence_markdown(packet))
    return EvidencePaths(json_path=json_path, markdown_path=markdown_path)


def build_evidence_packet(task_dir: Path) -> dict[str, Any]:
    """Return model-facing evidence with raw trace kept out of the review prompt."""
    turns = read_jsonl(task_dir / "turns.jsonl") or read_jsonl(task_dir / "trace.jsonl")
    commands = command_records_from_turns(turns)
    runtime_events = read_jsonl(task_dir / "runtime_events.jsonl")
    workspace_manifest = read_workspace_manifest(task_dir)
    user_prompt = _read_text(task_dir / "prompts" / "user.md") or _read_text(task_dir / "snapshot.md")
    task_summary = _task_summary(user_prompt)
    task_type = classify_task_type(task_summary)
    changed_files = _changed_files(workspace_manifest)
    guard_findings = scan_guard_findings(
        command_records=commands,
        trace_records=turns,
        workspace_manifest=workspace_manifest,
    )
    prechecks = build_precheck_suggestions(
        task_type=task_type,
        changed_files=changed_files,
        command_records=commands,
    )
    validation = validation_evidence(commands, turns)
    completion = completion_evidence(commands, validation, changed_files)
    packet = {
        "schema_version": "1.0",
        "generated_at": datetime.now(UTC).isoformat(),
        "task_name": task_dir.name,
        "task_type": task_type,
        "task_summary": task_summary,
        "completion_state": completion,
        "changed_files": changed_files,
        "validation_evidence": validation,
        "guard_findings": [finding.to_dict() for finding in guard_findings],
        "precheck_suggestions": [suggestion.to_dict() for suggestion in prechecks],
        "runtime_events": runtime_events[:20],
        "subtraces": compact_subtraces(turns),
        "open_risks": open_risks(
            guard_findings=guard_findings,
            validation=validation,
            commands=commands,
            runtime_events=runtime_events,
        ),
    }
    return _redact_packet(packet)


def render_evidence_markdown(packet: dict[str, Any]) -> str:
    lines = [
        f"# Evidence Packet: {packet.get('task_name')}",
        "",
        f"- task_type: `{packet.get('task_type')}`",
        f"- completion_state: `{packet.get('completion_state')}`",
        "",
        "## Validation Evidence",
        *[f"- {item}" for item in packet.get("validation_evidence", []) or ["(none)"]],
        "",
        "## Changed Files",
        *[f"- {item}" for item in packet.get("changed_files", []) or ["(none detected)"]],
        "",
        "## Guard Findings",
    ]
    findings = packet.get("guard_findings", [])
    if not findings:
        lines.append("- (none)")
    for finding in findings:
        lines.append(f"- `{finding.get('id')}` ({finding.get('severity')}): {finding.get('evidence')}")
    lines.extend(["", "## Precheck Suggestions"])
    for suggestion in packet.get("precheck_suggestions", []) or []:
        lines.append(f"- `{suggestion.get('id')}`: `{suggestion.get('command')}`")
    lines.extend(["", "## Open Risks"])
    for risk in packet.get("open_risks", []) or ["(none)"]:
        lines.append(f"- {risk}")
    return "\n".join(lines)


def command_records_from_turns(turn_records: list[dict[str, object]]) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for turn in turn_records:
        commands = turn.get("commands")
        if isinstance(commands, list):
            records.extend(command for command in commands if isinstance(command, dict))
        if turn.get("task_complete") and not any(
            record.get("function_name") == "mark_task_complete" for record in records
        ):
            records.append(
                {
                    "turn_index": turn.get("turn_index") or turn.get("index"),
                    "function_name": "mark_task_complete",
                    "arguments_summary": "{}",
                }
            )
    return records


def compact_subtraces(turns: list[dict[str, object]]) -> list[dict[str, object]]:
    """Summarize trajectory phases for long review contexts."""
    buckets: dict[str, list[str]] = {"exploration": [], "edit": [], "validation": [], "completion": []}
    for turn in turns:
        phase = _phase(turn)
        summary = _turn_summary(turn)
        if summary:
            buckets[phase].append(summary)
    return [
        {"phase": phase, "items": items[:12], "omitted": max(len(items) - 12, 0)}
        for phase, items in buckets.items()
        if items
    ]


def validation_evidence(
    command_records: list[dict[str, object]],
    turns: list[dict[str, object]],
) -> list[str]:
    evidence: list[str] = []
    command_text = "\n".join(str(record.get("arguments_summary") or "") for record in command_records)
    observation_text = "\n".join(str(turn.get("observation_summary") or "") for turn in turns)
    for term in ["pytest", "test", "check", "compile", "build", "status", "diff", "curl", "health"]:
        if term in command_text.lower():
            evidence.append(f"command evidence: {term}")
    for term in ["passed", "success", "working tree clean", "## master", "no errors"]:
        if term in observation_text.lower():
            evidence.append(f"observation evidence: {term}")
    return list(dict.fromkeys(evidence))


def completion_evidence(
    command_records: list[dict[str, object]],
    validation: list[str],
    changed_files: list[str],
) -> str:
    completed = any(str(record.get("function_name")) == "mark_task_complete" for record in command_records)
    if completed and validation and changed_files:
        return "closed_loop"
    if completed and validation:
        return "validated_no_changed_files_detected"
    if completed:
        return "completed_without_validation"
    return "not_confirmed"


def open_risks(
    *,
    guard_findings: list[GuardFinding],
    validation: list[str],
    commands: list[dict[str, object]],
    runtime_events: list[dict[str, object]],
) -> list[str]:
    risks: list[str] = []
    risks.extend(f"guard:{finding.id}:{finding.severity}" for finding in guard_findings)
    if not validation:
        risks.append("missing validation evidence")
    if not commands:
        risks.append("missing command trajectory")
    risks.extend(
        f"runtime:{event.get('event_type')}"
        for event in runtime_events
        if str(event.get("event_type") or "").endswith("error")
    )
    return risks


def read_workspace_manifest(task_dir: Path) -> dict[str, object]:
    path = task_dir / "workspace_manifest.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"malformed": path.read_text(encoding="utf-8")}
    return data if isinstance(data, dict) else {}


def _task_summary(user_prompt: str) -> str:
    text = user_prompt.split("[Task Contract]", 1)[0]
    return truncate_text(" ".join(text.split()), 1_200, label="task summary")


def _changed_files(workspace_manifest: dict[str, object]) -> list[str]:
    changed = workspace_manifest.get("changed_files")
    if not isinstance(changed, list):
        return []
    return [str(item) for item in changed if isinstance(item, str)][:200]


def _phase(turn: dict[str, object]) -> str:
    text = _turn_summary(turn).lower()
    if turn.get("task_complete") or "mark_task_complete" in text:
        return "completion"
    if any(term in text for term in ["pytest", "test", "check", "compile", "build", "status", "diff", "curl"]):
        return "validation"
    if any(term in text for term in ["sed ", "apply_patch", "write", "edit", "mv ", "cp ", "rm "]):
        return "edit"
    return "exploration"


def _turn_summary(turn: dict[str, object]) -> str:
    parts = [
        str(turn.get("message_summary") or ""),
        str(turn.get("observation_summary") or ""),
    ]
    for command in turn.get("commands") or []:
        if isinstance(command, dict):
            parts.append(str(command.get("arguments_summary") or command.get("keystrokes") or ""))
    return truncate_text(" ".join(" ".join(parts).split()), 800, label="subtrace item")


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _redact_packet(packet: dict[str, Any]) -> dict[str, Any]:
    text = json.dumps(packet, ensure_ascii=False)
    text = re.sub(r"(?i)(api[_-]?key|token|secret|password)=\S+", r"\1=[REDACTED]", text)
    return json.loads(text)
