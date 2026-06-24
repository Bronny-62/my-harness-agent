"""Pre-verifier self-review from persistent tracer logs."""

from __future__ import annotations

import asyncio
import json
import os
import re
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from harbor.llms.lite_llm import LiteLLM

from harness.evidence import build_evidence_packet, write_evidence_packet
from harness.model_config import default_model_info, resolved_zai_api_base, review_llm_call_kwargs
from harness.report import collect_task_trace_dirs, read_jsonl, write_json, write_markdown

DeliveryRisk = Literal["low", "medium", "high"]
ReviewStatus = Literal["passed", "fix_required", "deliver_with_risk"]
Severity = Literal["low", "medium", "high"]
DEFAULT_REVIEW_TIMEOUT_SEC = 45
_RISK_ORDER: dict[DeliveryRisk, int] = {"low": 0, "medium": 1, "high": 2}


@dataclass(frozen=True)
class ReviewIssue:
    id: str
    severity: Severity
    evidence: str
    why_it_matters: str
    fixable: bool
    required_fix: str
    verification: str
    root_cause: str = ""
    allowed_scope: str = "minimal workspace changes required by the issue"


@dataclass(frozen=True)
class ReviewDocument:
    task_name: str
    delivery_risk: DeliveryRisk
    issues: list[ReviewIssue]
    completion_evidence: list[str]
    missing_evidence: list[str]
    review_status: ReviewStatus
    generated_at: str

    @property
    def recommended_decision(self) -> ReviewStatus:
        """Compatibility alias for older callers."""
        return self.review_status


@dataclass(frozen=True)
class ReviewResult:
    task_name: str
    markdown_path: Path
    json_path: Path
    document: ReviewDocument


def review_all_traces(
    *,
    trace_root: Path | None = None,
    review_root: Path | None = None,
    run_id: str | None = None,
) -> list[ReviewResult]:
    trace_root = trace_root or Path(os.getenv("HARNESS_TRACE_DIR", "logs/tracer"))
    review_root = review_root or Path(os.getenv("HARNESS_REVIEW_DIR", "logs/review"))

    results: list[ReviewResult] = []
    changes: list[dict[str, object]] = []
    for task_dir in collect_task_trace_dirs(trace_root, run_id=run_id):
        result = review_task_trace(task_dir=task_dir, review_root=review_root)
        results.append(result)
        changes.append(_manifest_change(result))

    if results:
        manifest = {
            "manifest_version": "1.0",
            "generated_at": datetime.now(UTC).isoformat(),
            "source": "pre-verifier-self-review",
            "changes": changes,
        }
        write_json(review_root / (run_id or "latest") / "change_manifest.json", manifest)
    return results


def review_task_trace(*, task_dir: Path, review_root: Path) -> ReviewResult:
    task_name, run_id, review_subpath = _review_location_for_trace(task_dir)
    trace_records = _read_turn_records(task_dir)
    command_records = _command_records_from_turns(trace_records)
    if not command_records:
        command_records = read_jsonl(task_dir / "commands.jsonl")
    snapshot = _read_text(task_dir / "prompts" / "user.md") or _read_text(task_dir / "snapshot.md")
    workspace_manifest = _read_workspace_manifest_text(task_dir)
    evidence_packet = build_evidence_packet(task_dir)
    write_evidence_packet(task_dir)

    document = build_review_document(
        task_name=task_name,
        trace_records=trace_records,
        command_records=command_records,
        snapshot=snapshot,
        workspace_manifest=workspace_manifest,
        evidence_packet=evidence_packet,
    )

    review_dir = review_root / run_id / review_subpath
    document = apply_post_review_checks(
        task_dir=task_dir,
        review_dir=review_dir,
        document=document,
    )
    markdown_path = write_markdown(review_dir / "review.md", render_review_markdown(document, task_dir))
    json_path = write_json(review_dir / "review.json", _document_to_dict(document))
    return ReviewResult(
        task_name=task_name,
        markdown_path=markdown_path,
        json_path=json_path,
        document=document,
    )


def _review_location_for_trace(task_dir: Path) -> tuple[str, str, Path]:
    """Map tracer paths to stable review paths.

    Main traces use logs/tracer/<run_id>/<task>. Fix pass traces use
    logs/tracer/<run_id>/<task>/fix_pass_N and should remain under the same
    run/task review directory instead of being treated as a new run.
    """
    if _is_fix_pass_dir(task_dir.name) and task_dir.parent.name and task_dir.parent.parent.name:
        task_name = f"{task_dir.parent.name}/{task_dir.name}"
        return task_name, task_dir.parent.parent.name, Path(task_dir.parent.name) / task_dir.name
    return task_dir.name, task_dir.parent.name, Path(task_dir.name)


def _is_fix_pass_dir(name: str) -> bool:
    return bool(re.fullmatch(r"fix_pass_\d+", name))


async def review_task_trace_with_agent(
    *,
    task_dir: Path,
    review_root: Path,
    model_name: str,
    message_history: list[dict[str, str]] | None = None,
    session_id: str | None = None,
) -> ReviewResult:
    """Run signal extraction, then let a GLM review agent make the final decision."""
    result = review_task_trace(task_dir=task_dir, review_root=review_root)
    if os.getenv("HARNESS_DISABLE_LLM_REVIEW", "").lower() in {"1", "true", "yes"}:
        return result

    review_dir = result.markdown_path.parent
    system_prompt = (
        "You are a pre-verifier review agent for Terminal-Bench. "
        "You are the final review gate before Harbor verifier runs. "
        "Judge only from supplied compact evidence, risk signals, and workspace manifest. "
        "Treat deterministic findings as evidence, not as an automatic decision. "
        "Do not use Harbor verifier results or reward. Return compact JSON only."
    )
    prompt = _build_llm_review_prompt(result.document, task_dir)
    history = message_history if message_history is not None else []
    if not history:
        history.append({"role": "system", "content": system_prompt})

    llm = LiteLLM(
        model_name=model_name,
        api_base=resolved_zai_api_base(),
        model_info=default_model_info(model_name),
        session_id=session_id,
    )
    try:
        timeout_sec = _positive_float_env("HARNESS_REVIEW_TIMEOUT_SEC", DEFAULT_REVIEW_TIMEOUT_SEC)
        call_kwargs = review_llm_call_kwargs(
            model_name,
            instruction=_evidence_task_summary(task_dir),
        )
        call_kwargs.pop("timeout", None)
        response = await asyncio.wait_for(
            llm.call(
                prompt=prompt,
                message_history=history,
                response_format=_review_response_schema(),
                timeout=timeout_sec,
                **call_kwargs,
            ),
            timeout=timeout_sec + 5,
        )
        history.extend(
            [
                {"role": "user", "content": prompt},
                {"role": "assistant", "content": response.content},
            ]
        )
        payload = _extract_json_object(response.content)
        write_json(review_dir / "review_agent.json", payload)
        document = _document_from_llm_payload(result.document, payload)
        document = apply_post_review_checks(
            task_dir=task_dir,
            review_dir=review_dir,
            document=document,
        )
        markdown_path = write_markdown(review_dir / "review.md", render_review_markdown(document, task_dir))
        json_path = write_json(review_dir / "review.json", _document_to_dict(document))
        return ReviewResult(
            task_name=result.task_name,
            markdown_path=markdown_path,
            json_path=json_path,
            document=document,
        )
    except Exception as exc:  # noqa: BLE001 - review agent must never block delivery.
        (review_dir / "review_agent_error.txt").write_text(repr(exc), encoding="utf-8")
        return result


def build_review_document(
    *,
    task_name: str,
    trace_records: list[dict[str, object]],
    command_records: list[dict[str, object]],
    snapshot: str = "",
    workspace_manifest: str = "",
    evidence_packet: dict[str, object] | None = None,
) -> ReviewDocument:
    text = _combined_review_text(trace_records, command_records, snapshot, workspace_manifest)
    issues: list[ReviewIssue] = []
    evidence_packet = evidence_packet or {}
    completion_evidence = _completion_evidence(
        text,
        command_records,
        workspace_manifest,
        evidence_packet=evidence_packet,
    )
    missing_evidence = _missing_evidence(completion_evidence, command_records)
    issues.extend(_guard_issues_from_evidence(evidence_packet))

    if _has_unresolved_error_signal(text):
        issues.append(
            ReviewIssue(
                id="unresolved-error-signal",
                severity="high",
                evidence="Trace contains error/failure/conflict markers without later recovery evidence.",
                why_it_matters="The delivered workspace may still contain an unhandled failure state.",
                fixable=True,
                required_fix="Inspect the failing state, resolve it minimally, and rerun the narrowest validation.",
                verification="Show the error is gone and record a concrete validation command or state check.",
            )
        )

    if _has_conflict_marker(text):
        issues.append(
            ReviewIssue(
                id="conflict-marker-signal",
                severity="high",
                evidence="Trace or manifest contains unresolved conflict marker text.",
                why_it_matters="Conflict markers are almost always invalid deliverables.",
                fixable=True,
                required_fix="Remove conflict markers by preserving the task-required content only.",
                verification="Run a targeted search or file check proving conflict markers are absent.",
            )
        )

    if "task completion was confirmed" not in completion_evidence:
        issues.append(
            ReviewIssue(
                id="missing-completion-confirmation",
                severity="high",
                evidence="No confirmed task completion marker was found in the trajectory.",
                why_it_matters="The agent may have stopped before explicitly accepting delivery responsibility.",
                fixable=True,
                required_fix="Re-read the task, inspect current state, and complete only if evidence supports it.",
                verification="Record final task completion after concrete validation evidence is present.",
            )
        )

    if "validation command or state check observed" not in completion_evidence:
        issues.append(
            ReviewIssue(
                id="missing-validation-evidence",
                severity="medium",
                evidence="No narrow validation command or state check was detected.",
                why_it_matters="The agent may be relying on its own belief rather than observable evidence.",
                fixable=True,
                required_fix="Run the smallest task-relevant validation or state check available.",
                verification="Capture the validation output in the trace before delivery.",
            )
        )

    if _has_repeated_commands(command_records):
        issues.append(
            ReviewIssue(
                id="repeated-command-signal",
                severity="low",
                evidence="The same command pattern appears multiple times.",
                why_it_matters="Repeated commands can indicate wasted turns or unclear state tracking.",
                fixable=False,
                required_fix="No workspace fix required; improve future prompt/recovery policy if this recurs.",
                verification="Review command sequence for redundant retries during offline analysis.",
            )
        )

    if _has_large_output_risk(trace_records):
        issues.append(
            ReviewIssue(
                id="large-output-context-risk",
                severity="low",
                evidence="At least one observation summary reached the trace summary limit.",
                why_it_matters="Important details may have been summarized; raw logs should remain inspectable.",
                fixable=False,
                required_fix="No workspace fix required; prefer targeted output filters in future turns.",
                verification="Confirm raw trace files exist for oversized observations.",
            )
        )

    document = ReviewDocument(
        task_name=task_name,
        delivery_risk=_delivery_risk(issues, missing_evidence, _review_status(issues)),
        issues=issues,
        completion_evidence=completion_evidence,
        missing_evidence=missing_evidence,
        review_status=_review_status(issues),
        generated_at=datetime.now(UTC).isoformat(),
    )
    return document


def render_review_markdown(document: ReviewDocument, task_dir: Path) -> str:
    lines = [
        f"# Pre-verifier Review: {document.task_name}",
        "",
        f"- trace_dir: `{task_dir}`",
        f"- delivery_risk: `{document.delivery_risk}`",
        f"- review_status: `{document.review_status}`",
        "",
        "## Completion Evidence",
        *[f"- {item}" for item in document.completion_evidence or ["(none detected)"]],
        "",
        "## Missing Evidence",
        *[f"- {item}" for item in document.missing_evidence or ["(none)"]],
        "",
        "## Issues",
    ]
    if not document.issues:
        lines.append("- (none)")
    for issue in document.issues:
        lines.extend(
            [
                f"- `{issue.id}` ({issue.severity}, fixable={issue.fixable})",
                f"  Evidence: {issue.evidence}",
                f"  Required fix: {issue.required_fix}",
                f"  Verification: {issue.verification}",
            ]
        )
    return "\n".join(lines)


def _build_llm_review_prompt(document: ReviewDocument, task_dir: Path) -> str:
    evidence_packet = build_evidence_packet(task_dir)
    payload = {
        "deterministic_signals": _document_to_dict(document),
        "evidence_packet": evidence_packet,
    }
    return (
        "Review this candidate completion before Harbor verifier runs. "
        "You are the final review decision gate. Decide whether the workspace can be delivered, "
        "needs a precise fix, or should be delivered with risk after bounded fixes are exhausted. "
        "Choose fix_required only when the evidence packet contains a concrete, fixable issue with "
        "allowed scope and verification. Guard findings must be considered explicitly. Do not invent "
        "task-specific verifier outputs.\n\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
    )


def _review_response_schema() -> dict[str, object]:
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "pre_verifier_review",
            "schema": {
                "type": "object",
                "properties": {
                    "review_status": {
                        "type": "string",
                        "enum": ["passed", "fix_required", "deliver_with_risk"],
                    },
                    "delivery_risk": {"type": "string", "enum": ["low", "medium", "high"]},
                    "issues": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "severity": {"type": "string", "enum": ["low", "medium", "high"]},
                                "evidence": {"type": "string"},
                                "root_cause": {"type": "string"},
                                "why_it_matters": {"type": "string"},
                                "fixable": {"type": "boolean"},
                                "required_fix": {"type": "string"},
                                "allowed_scope": {"type": "string"},
                                "verification": {"type": "string"},
                            },
                            "required": [
                                "id",
                                "severity",
                                "evidence",
                                "fixable",
                                "required_fix",
                                "verification",
                            ],
                        },
                    },
                    "completion_evidence": {"type": "array", "items": {"type": "string"}},
                    "missing_evidence": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["review_status", "delivery_risk", "issues"],
            },
        },
    }


def _extract_json_object(text: str) -> dict[str, object]:
    stripped = text.strip()
    if stripped.startswith("{"):
        return json.loads(stripped)
    match = re.search(r"\{.*\}", stripped, flags=re.S)
    if not match:
        raise ValueError("review agent did not return a JSON object")
    return json.loads(match.group(0))


def _document_from_llm_payload(base: ReviewDocument, payload: dict[str, object]) -> ReviewDocument:
    status = payload.get("review_status")
    if status not in {"passed", "fix_required", "deliver_with_risk"}:
        status = base.review_status
    risk = payload.get("delivery_risk")
    if risk not in {"low", "medium", "high"}:
        risk = base.delivery_risk
    issues_payload = payload.get("issues")
    issues = _issues_from_payload(issues_payload) if isinstance(issues_payload, list) else base.issues
    completion_evidence = payload.get("completion_evidence")
    missing_evidence = payload.get("missing_evidence")
    return ReviewDocument(
        task_name=base.task_name,
        delivery_risk=risk,  # type: ignore[arg-type]
        issues=issues,
        completion_evidence=completion_evidence
        if isinstance(completion_evidence, list)
        else base.completion_evidence,  # type: ignore[arg-type]
        missing_evidence=missing_evidence
        if isinstance(missing_evidence, list)
        else base.missing_evidence,  # type: ignore[arg-type]
        review_status=status,  # type: ignore[arg-type]
        generated_at=datetime.now(UTC).isoformat(),
    )


def apply_review_gates(document: ReviewDocument) -> ReviewDocument:
    """Apply deterministic safety gates after model review normalization."""
    issues = [_normalize_delivery_hygiene_issue(issue) for issue in document.issues]
    gated_status = _review_status(issues)
    if document.review_status == "deliver_with_risk" and gated_status != "fix_required":
        gated_status = "deliver_with_risk"
    gated_risk = _delivery_risk(issues, document.missing_evidence, gated_status)
    risk = _max_delivery_risk(document.delivery_risk, gated_risk)
    return replace(
        document,
        delivery_risk=risk,
        issues=issues,
        review_status=gated_status,
    )


def apply_post_review_checks(
    *,
    task_dir: Path,
    review_dir: Path,
    document: ReviewDocument,
) -> ReviewDocument:
    """Run cheap deterministic checks for review issues that need evidence, not repairs."""
    checks = _post_review_checks(task_dir=task_dir, document=document)
    if not checks:
        return document

    write_json(
        review_dir / "post_review_checks.json",
        {
            "generated_at": datetime.now(UTC).isoformat(),
            "task_name": document.task_name,
            "checks": checks,
        },
    )

    issues = list(document.issues)
    completion_evidence = list(document.completion_evidence)
    failed_check = False
    for check in checks:
        evidence = str(check.get("evidence") or "")
        if check.get("status") == "passed":
            completion_evidence.append(evidence)
            issues = _downgrade_verified_constraint_issues(issues, check)
        elif check.get("status") == "failed":
            failed_check = True
            issues.append(
                ReviewIssue(
                    id=f"post-review-{check.get('id', 'check-failed')}",
                    severity="medium",
                    evidence=evidence,
                    why_it_matters="A deterministic post-review check found evidence of a concrete delivery constraint violation.",
                    fixable=True,
                    required_fix="Inspect the flagged write command and restore the forbidden file if it was modified.",
                    verification="Repeat the forbidden-file write scan and show no violating write commands remain.",
                    root_cause="post-review deterministic verification failed",
                    allowed_scope="Only files implicated by the failed post-review check.",
                )
            )

    status = "fix_required" if failed_check else _review_status(issues)
    if document.review_status == "deliver_with_risk" and status != "fix_required":
        status = "deliver_with_risk"
    return replace(
        document,
        issues=issues,
        completion_evidence=list(dict.fromkeys(completion_evidence)),
        review_status=status,
        delivery_risk=_delivery_risk(issues, document.missing_evidence, status),
    )


def is_delivery_hygiene_issue(issue: ReviewIssue) -> bool:
    """Return true for precise, fixable workspace cleanliness risks."""
    if not issue.fixable:
        return False
    text = " ".join(
        [
            issue.id,
            issue.evidence,
            issue.why_it_matters,
            issue.required_fix,
            issue.allowed_scope,
            issue.root_cause,
            issue.verification,
        ]
    ).lower()
    hygiene_terms = [
        "extra",
        "leftover",
        "residual",
        "stale",
        "temporary",
        "temp file",
        "compiled",
        "binary",
        "binaries",
        "build output",
        "generated artifact",
        "test artifact",
        "artifact",
        "conflict marker",
        "directory contents",
        "cleanup",
        "clean up",
    ]
    delivery_terms = [
        "deliver",
        "verifier",
        "workspace",
        "directory",
        "interfere",
        "only",
        "should not",
        "must not",
        "minimal workspace",
        "recompile",
    ]
    return any(term in text for term in hygiene_terms) and any(term in text for term in delivery_terms)


def _normalize_delivery_hygiene_issue(issue: ReviewIssue) -> ReviewIssue:
    if not is_delivery_hygiene_issue(issue):
        return issue
    required_fix = issue.required_fix.strip()
    if _is_optional_fix_wording(required_fix):
        required_fix = (
            "Remove the generated, temporary, or leftover delivery artifacts identified in the evidence "
            "while preserving required source files and task deliverables. Inspect the target directory first "
            "and make only this cleanup."
        )
    allowed_scope = issue.allowed_scope.strip()
    if _is_optional_fix_wording(allowed_scope):
        allowed_scope = "Only the generated or leftover artifacts identified in the review evidence."
    return replace(
        issue,
        severity="medium" if issue.severity == "low" else issue.severity,
        required_fix=required_fix or (
            "Remove the delivery hygiene risk with the smallest safe workspace cleanup."
        ),
        allowed_scope=allowed_scope or "Only the files implicated by this review issue.",
        verification=issue.verification
        or "Confirm the unwanted artifacts are gone and required task artifacts still exist.",
    )


def _is_optional_fix_wording(text: str) -> bool:
    lowered = text.lower()
    return any(
        phrase in lowered
        for phrase in [
            "optionally",
            "if cleanup is desired",
            "if desired",
            "not strictly required",
            "no fix is strictly required",
            "generally harmless",
        ]
    )


def _max_delivery_risk(left: DeliveryRisk, right: DeliveryRisk) -> DeliveryRisk:
    return left if _RISK_ORDER[left] >= _RISK_ORDER[right] else right


def _issues_from_payload(payload: list[object]) -> list[ReviewIssue]:
    issues: list[ReviewIssue] = []
    for index, item in enumerate(payload, start=1):
        if not isinstance(item, dict):
            continue
        severity = item.get("severity") if item.get("severity") in {"low", "medium", "high"} else "medium"
        issues.append(
            ReviewIssue(
                id=str(item.get("id") or f"review-agent-issue-{index}"),
                severity=severity,  # type: ignore[arg-type]
                evidence=str(item.get("evidence") or ""),
                why_it_matters=str(item.get("why_it_matters") or item.get("root_cause") or ""),
                fixable=bool(item.get("fixable")),
                required_fix=str(item.get("required_fix") or ""),
                verification=str(item.get("verification") or ""),
                root_cause=str(item.get("root_cause") or ""),
                allowed_scope=str(
                    item.get("allowed_scope") or "minimal workspace changes required by the issue"
                ),
            )
        )
    return issues


def _post_review_checks(*, task_dir: Path, document: ReviewDocument) -> list[dict[str, object]]:
    user_prompt = _read_text(task_dir / "prompts" / "user.md") or _read_text(task_dir / "snapshot.md")
    forbidden_files = _forbidden_files_from_instruction(user_prompt)
    if not forbidden_files:
        return []

    relevant_issue_ids = [
        issue.id for issue in document.issues if _issue_needs_forbidden_file_check(issue, forbidden_files)
    ]
    if not relevant_issue_ids:
        return []

    commands = _command_records_from_turns(_read_turn_records(task_dir))
    write_hits = _forbidden_file_write_hits(commands, forbidden_files)
    status = "failed" if write_hits else "passed"
    files = ", ".join(forbidden_files)
    if write_hits:
        evidence = (
            f"Post-review check found write-like commands touching forbidden files: {files}."
        )
    else:
        evidence = (
            f"Post-review check found no write-like commands touching forbidden files: {files}."
        )
    return [
        {
            "id": "forbidden-file-write-scan",
            "status": status,
            "forbidden_files": forbidden_files,
            "issue_ids": relevant_issue_ids,
            "write_hits": write_hits,
            "evidence": evidence,
        }
    ]


def _forbidden_files_from_instruction(text: str) -> list[str]:
    files: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        lowered = sentence.lower()
        if not any(
            phrase in lowered
            for phrase in [
                "do not edit",
                "do not modify",
                "do not change",
                "must not edit",
                "must not modify",
                "should not edit",
                "should not modify",
            ]
        ):
            continue
        files.extend(
            _clean_file_token(token)
            for token in re.findall(
                r"(?<![\w/.-])[\w./-]+\.[A-Za-z0-9][\w.-]*(?![\w/.-])",
                sentence,
            )
        )
    return list(dict.fromkeys(files))


def _clean_file_token(token: str) -> str:
    return token.strip(".,;:)]}'\"`")


def _issue_needs_forbidden_file_check(issue: ReviewIssue, forbidden_files: list[str]) -> bool:
    text = " ".join(
        [
            issue.id,
            issue.evidence,
            issue.required_fix,
            issue.verification,
            issue.root_cause,
        ]
    ).lower()
    if not any(path.lower() in text for path in forbidden_files):
        return False
    return any(
        term in text
        for term in [
            "changed_files",
            "changed files",
            "do not edit",
            "must not edit",
            "should not edit",
            "unchanged",
            "modified",
            "diff",
            "content changes",
        ]
    )


def _forbidden_file_write_hits(
    command_records: list[dict[str, object]],
    forbidden_files: list[str],
) -> list[dict[str, object]]:
    hits: list[dict[str, object]] = []
    for record in command_records:
        text = str(record.get("keystrokes") or record.get("arguments_summary") or "")
        if not _looks_like_write_command(text):
            continue
        touched = [path for path in forbidden_files if _command_mentions_path(text, path)]
        if touched:
            hits.append(
                {
                    "turn_index": record.get("turn_index"),
                    "function_name": record.get("function_name"),
                    "forbidden_files": touched,
                    "command_preview": text[:500],
                }
            )
    return hits


def _looks_like_write_command(text: str) -> bool:
    lowered = text.lower()
    write_patterns = [
        r"\bperl\b[^\n]*\s-[^\n]*i",
        r"\bsed\b[^\n]*\s-i",
        r"\bpython3?\b[^\n]*open\([^)]*,\s*['\"]w",
        r"\btee\b",
        r">\s*[^&\s]",
        r">>\s*[^&\s]",
        r"\bmv\b",
        r"\bcp\b",
        r"\brm\b",
        r"\btouch\b",
        r"\btruncate\b",
    ]
    return any(re.search(pattern, lowered) for pattern in write_patterns)


def _command_mentions_path(text: str, path: str) -> bool:
    return re.search(rf"(?<![\w/.-]){re.escape(path)}(?![\w/.-])", text) is not None


def _downgrade_verified_constraint_issues(
    issues: list[ReviewIssue],
    check: dict[str, object],
) -> list[ReviewIssue]:
    issue_ids = set(str(item) for item in check.get("issue_ids", []) if isinstance(item, str))
    evidence = str(check.get("evidence") or "")
    updated: list[ReviewIssue] = []
    for issue in issues:
        if issue.id not in issue_ids:
            updated.append(issue)
            continue
        updated.append(
            replace(
                issue,
                severity="low",
                fixable=False,
                required_fix="No workspace fix needed; deterministic post-review evidence resolved this as a verification-only concern.",
                verification="See post_review_checks.json for the forbidden-file write scan.",
                root_cause=evidence,
            )
        )
    return updated


def _combined_review_text(
    trace_records: list[dict[str, object]],
    command_records: list[dict[str, object]],
    snapshot: str,
    workspace_manifest: str,
) -> str:
    parts = [snapshot, workspace_manifest]
    parts.extend(str(record.get("message_summary", "")) for record in trace_records)
    parts.extend(str(record.get("observation_summary", "")) for record in trace_records)
    parts.extend(str(record.get("arguments_summary", "")) for record in command_records)
    return "\n".join(parts).lower()


def _read_turn_records(task_dir: Path) -> list[dict[str, object]]:
    records = read_jsonl(task_dir / "turns.jsonl")
    if records:
        return records
    return read_jsonl(task_dir / "trace.jsonl")


def _command_records_from_turns(turn_records: list[dict[str, object]]) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for turn in turn_records:
        commands = turn.get("commands")
        if isinstance(commands, list):
            records.extend(command for command in commands if isinstance(command, dict))
        elif turn.get("tool_calls"):
            for tool_call in turn.get("tool_calls") or []:
                if not isinstance(tool_call, dict):
                    continue
                records.append(
                    {
                        "turn_index": turn.get("turn_index") or turn.get("index"),
                        "tool_call_id": tool_call.get("tool_call_id"),
                        "function_name": tool_call.get("function_name"),
                        "arguments_summary": str(tool_call.get("arguments") or {}),
                    }
                )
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


def _read_workspace_manifest_text(task_dir: Path) -> str:
    json_path = task_dir / "workspace_manifest.json"
    if json_path.exists():
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return json_path.read_text(encoding="utf-8")
        return "\n".join(
            [
                "workspace manifest",
                f"cwd: {data.get('cwd', '')}",
                f"project_root: {data.get('project_root', '')}",
                f"git status: {data.get('git_status', '')}",
                f"recent commits: {data.get('recent_commits', '')}",
                "changed or relevant files:",
                *[str(item) for item in data.get("changed_files", [])],
                f"capture_error: {data.get('capture_error', '')}",
            ]
        )
    return _read_text(task_dir / "workspace_manifest.md")


def _evidence_task_summary(task_dir: Path) -> str:
    packet = build_evidence_packet(task_dir)
    summary = packet.get("task_summary")
    return str(summary or "")


def _completion_evidence(
    text: str,
    command_records: list[dict[str, object]],
    workspace_manifest: str,
    *,
    evidence_packet: dict[str, object] | None = None,
) -> list[str]:
    evidence: list[str] = []
    evidence_packet = evidence_packet or {}
    if any(str(record.get("function_name")) == "mark_task_complete" for record in command_records):
        evidence.append("task completion was confirmed")
    if _has_validation_signal(command_records, text):
        evidence.append("validation command or state check observed")
    packet_validation = evidence_packet.get("validation_evidence")
    if isinstance(packet_validation, list) and packet_validation:
        evidence.append("compact evidence packet contains validation evidence")
    if _has_workspace_state_signal(workspace_manifest, text):
        evidence.append("workspace artifact/state evidence observed")
    return evidence


def _guard_issues_from_evidence(evidence_packet: dict[str, object]) -> list[ReviewIssue]:
    findings = evidence_packet.get("guard_findings")
    if not isinstance(findings, list):
        return []
    issues: list[ReviewIssue] = []
    for index, finding in enumerate(findings, start=1):
        if not isinstance(finding, dict):
            continue
        severity = finding.get("severity") if finding.get("severity") in {"low", "medium", "high"} else "medium"
        issues.append(
            ReviewIssue(
                id=str(finding.get("id") or f"guard-finding-{index}"),
                severity=severity,  # type: ignore[arg-type]
                evidence=str(finding.get("evidence") or ""),
                why_it_matters=str(finding.get("why_it_matters") or ""),
                fixable=False,
                required_fix=str(finding.get("recommendation") or "Review the suspicious action."),
                verification="Confirm the final delivery evidence does not depend on this suspicious signal.",
                root_cause="anti-hack guard finding",
                allowed_scope="review-only unless the review agent identifies a precise workspace repair",
            )
        )
    return issues


def _missing_evidence(
    completion_evidence: list[str],
    command_records: list[dict[str, object]],
) -> list[str]:
    missing: list[str] = []
    if "task completion was confirmed" not in completion_evidence:
        missing.append("confirmed task completion")
    if (
        "validation command or state check observed" not in completion_evidence
        and "compact evidence packet contains validation evidence" not in completion_evidence
    ):
        missing.append("narrow validation or state check")
    if not command_records:
        missing.append("recorded command trajectory")
    return missing


def _has_validation_signal(command_records: list[dict[str, object]], text: str) -> bool:
    validation_terms = [
        "pytest",
        "test",
        "check",
        "status",
        "diff",
        "log",
        "grep",
        "curl",
        "health",
        "compile",
        "build",
        "lint",
        "sed -n",
        "cat ",
    ]
    command_text = "\n".join(str(record.get("arguments_summary", "")) for record in command_records).lower()
    return any(term in command_text for term in validation_terms) or any(
        term in text for term in ["passed", "success", "working tree clean", "## master"]
    )


def _has_workspace_state_signal(workspace_manifest: str, text: str) -> bool:
    manifest = workspace_manifest.lower()
    return any(
        signal in (manifest + "\n" + text)
        for signal in ["git status", "changed or relevant files", "recent commits", "modified", " m "]
    )


def _has_unresolved_error_signal(text: str) -> bool:
    error_terms = ["traceback", "exception", "error:", "failed", "failure", "automatic merge failed"]
    if not any(term in text for term in error_terms):
        return False
    return not _has_recovery_evidence(text)


def _has_recovery_evidence(text: str) -> bool:
    return any(
        term in text
        for term in [
            "task is complete",
            "task completion was confirmed",
            "working tree is clean",
            "## master",
            "passed",
            "success",
            "no further commands are needed",
        ]
    )


def _has_conflict_marker(text: str) -> bool:
    return any(marker in text for marker in ["<<<<<<<", "=======", ">>>>>>>"]) and not _has_recovery_evidence(text)


def _has_repeated_commands(command_records: list[dict[str, object]]) -> bool:
    seen: dict[str, int] = {}
    for record in command_records:
        key = str(record.get("arguments_summary", ""))[:300]
        if not key:
            continue
        seen[key] = seen.get(key, 0) + 1
        if seen[key] >= 2:
            return True
    return False


def _has_large_output_risk(trace_records: list[dict[str, object]]) -> bool:
    return any("truncated" in str(record.get("observation_summary", "")).lower() for record in trace_records)


def _review_status(issues: list[ReviewIssue]) -> ReviewStatus:
    if any(issue.severity == "high" for issue in issues):
        return "deliver_with_risk"
    if any(issue.severity == "medium" for issue in issues):
        return "deliver_with_risk"
    return "passed"


def _delivery_risk(
    issues: list[ReviewIssue],
    missing_evidence: list[str],
    status: ReviewStatus,
) -> DeliveryRisk:
    if any(issue.severity == "high" for issue in issues):
        return "high"
    if missing_evidence or any(issue.severity == "medium" for issue in issues):
        return "medium"
    if status == "deliver_with_risk":
        return "medium"
    return "low"


def _document_to_dict(document: ReviewDocument) -> dict[str, object]:
    data = asdict(document)
    data["issues"] = [asdict(issue) for issue in document.issues]
    return data


def _manifest_change(result: ReviewResult) -> dict[str, object]:
    issue_ids = [issue.id for issue in result.document.issues]
    return {
        "change_id": f"review-{result.task_name}",
        "component": "harness-policy",
        "subtype": "pre-verifier-review",
        "file_path": str(result.markdown_path),
        "risk_signal": ", ".join(issue_ids) if issue_ids else "none",
        "evidence": ", ".join(result.document.completion_evidence),
        "candidate_harness_improvement": "Inspect review issues and improve general prompts, tracing, or validation policy.",
        "expected_benefit": "Reduce premature or weakly verified task delivery before Harbor verifier runs.",
        "regression_risk": "Keep changes generic; do not add task-specific rules.",
    }


def _read_text(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def _positive_float_env(name: str, default: float) -> float:
    value = os.getenv(name)
    if not value:
        return default
    try:
        parsed = float(value)
    except ValueError:
        return default
    return parsed if parsed > 0 else default
