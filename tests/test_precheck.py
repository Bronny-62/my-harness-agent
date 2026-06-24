from harness.precheck import build_precheck_suggestions


def test_precheck_suggests_python_validation_for_changed_python_files() -> None:
    suggestions = build_precheck_suggestions(
        task_type="code",
        changed_files=["app.py"],
        command_records=[],
    )
    ids = {suggestion.id for suggestion in suggestions}
    assert "python-compile" in ids
    assert "pytest-targeted" in ids
    assert "missing-validation" in ids


def test_precheck_suggests_git_state_for_repository_tasks() -> None:
    suggestions = build_precheck_suggestions(
        task_type="repository",
        changed_files=[],
        command_records=[],
    )
    assert [suggestion.id for suggestion in suggestions] == ["git-status", "git-diff"]
