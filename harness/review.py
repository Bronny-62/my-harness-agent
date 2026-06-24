"""Offline review generation from persistent tracer logs."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from harness.report import collect_task_trace_dirs, read_jsonl, write_json, write_markdown


@dataclass(frozen=True)
class ReviewResult:
    task_name: str
    markdown_path: Path
    categories: list[str]
    recommendations: list[str]


def review_all_traces(
    *,
    trace_root: Path | None = None,
    review_root: Path | None = None,
    run_id: str | None = None,
) -> list[ReviewResult]:
    trace_root = trace_root or Path(os.getenv("HARNESS_TRACE_DIR", "logs/tracer"))
    review_root = review_root or Path(os.getenv("HARNESS_REVIEW_DIR", "logs/review"))

    results: list[ReviewResult] = []
    changes: list[dict[str, Any]] = []
    for task_dir in collect_task_trace_dirs(trace_root, run_id=run_id):
        result = review_task_trace(task_dir=task_dir, review_root=review_root)
        results.append(result)
        changes.append(_manifest_change(result))

    if results:
        manifest = {
            "manifest_version": "1.0",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "source": "deterministic-trace-review",
            "changes": changes,
        }
        write_json(review_root / (run_id or "latest") / "change_manifest.json", manifest)
    return results


def review_task_trace(*, task_dir: Path, review_root: Path) -> ReviewResult:
    task_name = task_dir.name
    trace_records = read_jsonl(task_dir / "trace.jsonl")
    command_records = read_jsonl(task_dir / "commands.jsonl")
    categories = classify_failure_patterns(trace_records, command_records)
    recommendations = recommendations_for(categories)
    markdown = render_review_markdown(
        task_name=task_name,
        task_dir=task_dir,
        trace_records=trace_records,
        command_records=command_records,
        categories=categories,
        recommendations=recommendations,
    )
    run_id = task_dir.parent.name
    path = write_markdown(review_root / run_id / f"{task_name}.md", markdown)
    return ReviewResult(
        task_name=task_name,
        markdown_path=path,
        categories=categories,
        recommendations=recommendations,
    )


def classify_failure_patterns(
    trace_records: list[dict[str, Any]],
    command_records: list[dict[str, Any]],
) -> list[str]:
    text = "\n".join(
        [
            *(str(record.get("message_summary", "")) for record in trace_records),
            *(str(record.get("observation_summary", "")) for record in trace_records),
            *(str(record.get("arguments_summary", "")) for record in command_records),
        ]
    ).lower()

    categories: list[str] = []
    if any(token in text for token in ["traceback", "exception", "error:", "failed", "failure"]):
        categories.append("command_or_test_failure")
    if any(token in text for token in ["permission denied", "operation not permitted", "access denied"]):
        categories.append("permission_or_user_issue")
    if any(token in text for token in ["no such file", "not found", "cannot find"]):
        categories.append("path_or_dependency_issue")
    if any(token in text for token in ["timeout", "timed out", "killed"]):
        categories.append("timeout_or_long_running_command")
    if _has_repeated_commands(command_records):
        categories.append("repeated_command_loop")
    if any(len(str(record.get("observation_summary", ""))) > 3500 for record in trace_records):
        categories.append("large_output_context_risk")
    if not categories:
        categories.append("needs_manual_review")
    return categories


def recommendations_for(categories: list[str]) -> list[str]:
    mapping = {
        "command_or_test_failure": "Add sharper recovery guidance around reading stderr and running targeted validation.",
        "permission_or_user_issue": "Add a permission-aware fallback path before retrying privileged commands.",
        "path_or_dependency_issue": "Strengthen environment/project snapshot and require path verification before edits.",
        "timeout_or_long_running_command": "Prefer bounded commands, background log checks, and narrower tests.",
        "repeated_command_loop": "Trigger a no-progress summary after repeated commands and force a changed strategy.",
        "large_output_context_risk": "Use head/tail/rg filters and avoid injecting full logs into model context.",
        "needs_manual_review": "Inspect raw trace and verifier output to identify a more specific failure class.",
    }
    return [mapping[category] for category in categories]


def render_review_markdown(
    *,
    task_name: str,
    task_dir: Path,
    trace_records: list[dict[str, Any]],
    command_records: list[dict[str, Any]],
    categories: list[str],
    recommendations: list[str],
) -> str:
    lines = [
        f"# Review: {task_name}",
        "",
        f"- trace_dir: `{task_dir}`",
        f"- steps: `{len(trace_records)}`",
        f"- tool_calls: `{len(command_records)}`",
        "",
        "## Failure Pattern Candidates",
        *[f"- {category}" for category in categories],
        "",
        "## Recommendations",
        *[f"- {item}" for item in recommendations],
        "",
        "## Last Observations",
    ]
    for record in trace_records[-3:]:
        source = record.get("source", "unknown")
        summary = str(record.get("observation_summary") or record.get("message_summary") or "")
        if summary:
            lines.append(f"- **{source}**: {summary[:500]}")
    return "\n".join(lines)


def _manifest_change(result: ReviewResult) -> dict[str, Any]:
    return {
        "change_id": f"review-{result.task_name}",
        "component": "harness-policy",
        "subtype": "proposal",
        "file_path": str(result.markdown_path),
        "summary": f"Review-derived proposal for {result.task_name}",
        "failure_evidence": ", ".join(result.categories),
        "root_cause": "Requires human confirmation from trace and verifier logs.",
        "targeted_fix": "See review recommendations.",
        "predicted_impact": {
            "expected_fixes": [result.task_name],
            "at_risk_regressions": [],
            "rationale": "Generated from deterministic trace review.",
        },
    }


def _has_repeated_commands(command_records: list[dict[str, Any]]) -> bool:
    seen: dict[str, int] = {}
    for record in command_records:
        key = str(record.get("arguments_summary", ""))[:300]
        if not key:
            continue
        seen[key] = seen.get(key, 0) + 1
        if seen[key] >= 2:
            return True
    return False
