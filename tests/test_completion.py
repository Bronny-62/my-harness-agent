from harness.completion import build_completion_policy, classify_task_type


def test_completion_classifies_service_before_data() -> None:
    assert classify_task_type("Configure nginx request logging for the web server") == "service"


def test_completion_classifies_security() -> None:
    assert classify_task_type("Fix the code vulnerability and verify the exploit is blocked") == "security"


def test_completion_policy_requires_evidence_and_batched_diagnostics() -> None:
    policy = build_completion_policy("Fix the bug and run the smallest validation")
    assert "acceptance evidence before editing" in policy.text
    assert "artifact/state evidence" in policy.text
    assert "Combine quick diagnostic commands" in policy.text


def test_completion_policy_discourages_interactive_pagers() -> None:
    policy = build_completion_policy("Fix the repository state")
    assert "git --no-pager" in policy.text
    assert "exit it immediately" in policy.text
