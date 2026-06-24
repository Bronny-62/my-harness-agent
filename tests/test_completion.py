from harness.completion import classify_task_type


def test_completion_classifies_service_before_data() -> None:
    assert classify_task_type("Configure nginx request logging for the web server") == "service"


def test_completion_classifies_security() -> None:
    assert classify_task_type("Fix the code vulnerability and verify the exploit is blocked") == "security"
