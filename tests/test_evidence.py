from pathlib import Path

from harness.evidence import build_evidence_packet, compact_subtraces, write_evidence_packet


def _write_trace(task_dir: Path) -> None:
    task_dir.mkdir(parents=True)
    (task_dir / "prompts").mkdir()
    (task_dir / "prompts" / "user.md").write_text(
        "Fix the Python bug and run tests.\n\n[Task Contract]\n- demo",
        encoding="utf-8",
    )
    (task_dir / "turns.jsonl").write_text(
        '{"message_summary":"inspect","observation_summary":"files",'
        '"commands":[{"function_name":"bash_command","arguments_summary":"rg bug app.py"}]}\n'
        '{"message_summary":"validate","observation_summary":"pytest passed",'
        '"commands":[{"function_name":"bash_command","arguments_summary":"pytest tests"},'
        '{"function_name":"mark_task_complete","arguments_summary":"{}"}],"task_complete":true}\n',
        encoding="utf-8",
    )
    (task_dir / "workspace_manifest.json").write_text(
        '{"changed_files":["app.py"],"git_status":"## master"}',
        encoding="utf-8",
    )
    (task_dir / "runtime_events.jsonl").write_text("", encoding="utf-8")


def test_evidence_packet_extracts_core_review_inputs(tmp_path: Path) -> None:
    task_dir = tmp_path / "tracer" / "run" / "task"
    _write_trace(task_dir)
    packet = build_evidence_packet(task_dir)
    assert packet["task_type"] == "code"
    assert packet["completion_state"] == "closed_loop"
    assert packet["changed_files"] == ["app.py"]
    assert "command evidence: pytest" in packet["validation_evidence"]
    assert packet["guard_findings"] == []
    assert packet["subtraces"]


def test_write_evidence_packet_persists_json_and_markdown(tmp_path: Path) -> None:
    task_dir = tmp_path / "tracer" / "run" / "task"
    _write_trace(task_dir)
    paths = write_evidence_packet(task_dir)
    assert paths.json_path.exists()
    assert paths.markdown_path.exists()


def test_compact_subtraces_groups_validation_and_completion() -> None:
    subtraces = compact_subtraces(
        [
            {"message_summary": "read files", "observation_summary": "ok"},
            {
                "message_summary": "validate",
                "observation_summary": "pytest passed",
                "commands": [{"arguments_summary": "pytest tests"}],
            },
            {"task_complete": True, "message_summary": "complete"},
        ]
    )
    phases = [item["phase"] for item in subtraces]
    assert "exploration" in phases
    assert "validation" in phases
    assert "completion" in phases
