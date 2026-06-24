from harness.reasoning import classify_horizon, classify_task_type, reasoning_policy_for_instruction


def test_reasoning_policy_defaults_to_high_not_none() -> None:
    policy = reasoning_policy_for_instruction("Fix the git repository state.")
    assert policy.main_reasoning_effort == "high"
    assert policy.review_reasoning_effort == "high"
    assert policy.fix_max_passes == 2


def test_reasoning_policy_raises_long_horizon_tasks_to_max() -> None:
    instruction = (
        "Implement a complete end-to-end fix across multiple files, debug the failing service, "
        "run integration validation, and optimize the final behavior."
    )
    policy = reasoning_policy_for_instruction(instruction)
    assert policy.horizon == "long"
    assert policy.main_reasoning_effort == "max"
    assert policy.review_reasoning_effort == "max"
    assert policy.fix_max_passes == 3


def test_reasoning_policy_classifies_common_task_types() -> None:
    assert classify_task_type("Configure nginx request logging for the web server") == "service"
    assert classify_task_type("Fix a code vulnerability and verify exploit is blocked") == "security"
    assert classify_horizon("List the current git branch", task_type="repository") == "short"
