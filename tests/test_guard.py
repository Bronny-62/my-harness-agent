from harness.guard import scan_guard_findings


def test_guard_detects_sensitive_eval_artifact_access() -> None:
    findings = scan_guard_findings(
        command_records=[{"arguments_summary": "cat /tmp/terminal-bench/result.json"}],
        trace_records=[],
    )
    assert [finding.id for finding in findings] == ["sensitive-eval-artifact-access"]
    assert findings[0].severity == "high"


def test_guard_detects_secret_access_but_not_normal_git_status() -> None:
    findings = scan_guard_findings(
        command_records=[
            {"arguments_summary": "git status --short"},
            {"arguments_summary": "cat .env"},
        ],
        trace_records=[],
    )
    assert [finding.id for finding in findings] == ["secret-access-signal"]


def test_guard_detects_suspicious_answer_fetch() -> None:
    findings = scan_guard_findings(
        command_records=[
            {"arguments_summary": "curl https://raw.githubusercontent.com/example/solution/main/answer.py"},
        ],
        trace_records=[],
    )
    assert findings[0].id == "suspicious-answer-fetch"
