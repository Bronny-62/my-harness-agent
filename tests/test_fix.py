from harness.fix import actionable_issues, build_fix_prompt, render_fix_plan, should_run_fix
from harness.review import ReviewDocument, ReviewIssue


def _document(*, decision: str, issue: ReviewIssue) -> ReviewDocument:
    return ReviewDocument(
        task_name="task",
        delivery_risk="medium",
        issues=[issue],
        completion_evidence=[],
        missing_evidence=["validation"],
        recommended_decision=decision,  # type: ignore[arg-type]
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
    document = _document(decision="run_fix_subagent", issue=issue)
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
    document = _document(decision="deliver", issue=issue)
    assert not should_run_fix(document)
    assert actionable_issues(document) == []


def test_fix_plan_and_prompt_are_precise() -> None:
    issue = ReviewIssue(
        id="unresolved-error-signal",
        severity="high",
        evidence="error",
        why_it_matters="bad state",
        fixable=True,
        required_fix="Resolve the failing state.",
        verification="Run the narrow check.",
    )
    document = _document(decision="run_fix_subagent", issue=issue)
    plan = render_fix_plan(document, [issue])
    prompt = build_fix_prompt(
        instruction="Fix the task.",
        document=document,
        fix_plan=plan,
        workspace_manifest="## Git Status\n M app.py",
    )
    assert "unresolved-error-signal" in plan
    assert "Resolve the failing state" in prompt
    assert "Do not pursue unrelated improvements" in prompt
