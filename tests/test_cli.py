from harness.cli import LIGHTWEIGHT_TASKS, MIXED10_TASKS, _build_command, _select_tasks


def test_mixed10_preset_has_ten_tasks() -> None:
    assert len(MIXED10_TASKS) == 10
    assert _select_tasks(preset="mixed10", task_name=None, all_tasks=False) == MIXED10_TASKS


def test_light2_preset_has_lightweight_validation_tasks() -> None:
    assert LIGHTWEIGHT_TASKS == ["polyglot-rust-c", "write-compressor"]
    assert _select_tasks(preset="light2", task_name=None, all_tasks=False) == LIGHTWEIGHT_TASKS


def test_single_task_overrides_preset() -> None:
    assert _select_tasks(preset="mixed10", task_name="polyglot-rust-c", all_tasks=False) == [
        "polyglot-rust-c"
    ]


def test_build_command_uses_harbor_import_path(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HARBOR_MODEL", "zai/glm-5.2")
    command = _build_command(task="polyglot-rust-c", env_file=tmp_path / ".env")
    assert "--agent-import-path" in command
    assert "agent:AgentHarness" in command
    assert "--include-task-name" in command
