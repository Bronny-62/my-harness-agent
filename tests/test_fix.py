import pytest
from harbor.models.agent.context import AgentContext

from harness.fix import (
    FIX_MAX_PASSES,
    FixSubagentRunner,
    _fix_session_name,
    actionable_issues,
    build_fix_prompt,
    build_fix_system_prompt,
    should_run_fix,
)
from harness.review import ReviewDocument, ReviewIssue, ReviewResult
from harness.tracer import PersistentTracer


def _document(*, decision: str, issue: ReviewIssue) -> ReviewDocument:
    return ReviewDocument(
        task_name="task",
        delivery_risk="medium",
        issues=[issue],
        completion_evidence=[],
        missing_evidence=["validation"],
        review_status=decision,  # type: ignore[arg-type]
        generated_at="now",
    )


def test_fix_subagent_triggers_only_for_actionable_review_issue() -> None:
    issue = ReviewIssue(
        id="missing-validation-evidence",
        severity="medium",
        evidence="No validation",
        why_it_matters="Need evidence",
        fixable=True,
        required_fix="Run a narrow validation.",
        verification="Capture validation output.",
    )
    document = _document(decision="fix_required", issue=issue)
    assert should_run_fix(document)
    assert actionable_issues(document) == [issue]


def test_fix_subagent_does_not_trigger_for_nonfixable_issue() -> None:
    issue = ReviewIssue(
        id="large-output-context-risk",
        severity="low",
        evidence="Large output",
        why_it_matters="Review raw logs",
        fixable=False,
        required_fix="No workspace fix.",
        verification="Inspect raw logs.",
    )
    document = _document(decision="passed", issue=issue)
    assert not should_run_fix(document)
    assert actionable_issues(document) == []


def test_fix_subagent_accepts_precise_delivery_hygiene_issue() -> None:
    issue = ReviewIssue(
        id="extra-compiled-artifacts",
        severity="low",
        evidence="Workspace contains leftover compiled binaries that may interfere with directory contents.",
        why_it_matters="The verifier may require a clean delivery workspace.",
        fixable=True,
        required_fix="Remove the leftover generated artifacts only.",
        verification="Confirm required source files remain.",
    )
    document = _document(decision="fix_required", issue=issue)
    assert should_run_fix(document)
    assert actionable_issues(document) == [issue]


def test_fix_prompt_is_directly_derived_from_review_issues() -> None:
    issue = ReviewIssue(
        id="unresolved-error-signal",
        severity="high",
        evidence="error",
        why_it_matters="bad state",
        fixable=True,
        required_fix="Resolve the failing state.",
        verification="Run the narrow check.",
    )
    document = _document(decision="fix_required", issue=issue)
    prompt = build_fix_prompt(document=document)
    system_prompt = build_fix_system_prompt()
    assert "unresolved-error-signal" in prompt
    assert "Resolve the failing state" in prompt
    assert "Fix the task" not in prompt
    assert "[Fix Plan]" not in prompt
    assert "bounded fix subagent" in system_prompt
    assert "Do not pursue unrelated improvements" in prompt


def test_fix_loop_is_capped_at_two_passes_and_sessions_are_unique() -> None:
    assert FIX_MAX_PASSES == 2
    assert _fix_session_name("run", "task", 1) != _fix_session_name("run", "task", 2)


def test_fix_runner_accepts_adaptive_max_passes(tmp_path) -> None:
    runner = FixSubagentRunner(
        run_id="run",
        task_name="task",
        model_name="zai/glm-5.2",
        trace_root=tmp_path / "tracer",
        review_root=tmp_path / "review",
        max_passes=3,
    )
    assert runner.max_passes == 3


@pytest.mark.asyncio
async def test_fix_loop_reviews_again_after_fix(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HARNESS_DISABLE_LLM_REVIEW", "1")
    issue = ReviewIssue(
        id="missing-validation-evidence",
        severity="medium",
        evidence="No validation",
        why_it_matters="Need evidence",
        fixable=True,
        required_fix="Run a narrow validation.",
        verification="Capture validation output.",
    )
    document = _document(decision="fix_required", issue=issue)
    review_result = ReviewResult(
        task_name="task",
        markdown_path=tmp_path / "review.md",
        json_path=tmp_path / "review.json",
        document=document,
    )
    runner = FixSubagentRunner(
        run_id="run",
        task_name="task",
        model_name="zai/glm-5.2",
        trace_root=tmp_path / "tracer",
        review_root=tmp_path / "review",
    )

    async def fake_fix_pass(*, pass_index, document, instruction, environment):
        tracer = PersistentTracer(
            run_id="run",
            task_name=f"task/fix_pass_{pass_index}",
            trace_root=tmp_path / "tracer",
        )
        tracer.write_trajectory(
            [
                {
                    "message": "Plan: validate",
                    "observation": "pytest passed",
                    "tool_calls": [
                        {
                            "function_name": "bash_command",
                            "arguments": {"keystrokes": "pytest tests\n"},
                        },
                        {"function_name": "mark_task_complete", "arguments": {}},
                    ],
                }
            ]
        )
        tracer.paths.workspace_manifest_json.write_text(
            '{"git_status":"## master","changed_files":["app.py"]}\n',
            encoding="utf-8",
        )
        return AgentContext(), tracer

    monkeypatch.setattr(runner, "_run_fix_pass", fake_fix_pass)

    result = await runner.run_if_needed(
        review_result=review_result,
        instruction="original task should not be passed to fix prompt",
        environment=object(),  # type: ignore[arg-type]
    )

    assert result.ran
    assert result.passes == 1
    assert result.final_status == "passed"
    assert (tmp_path / "review" / "run" / "task" / "review_fix_loop.jsonl").exists()
