from pathlib import Path

from harness.report import write_json
from harness.review import build_review_document, review_task_trace


def test_review_document_recommends_fix_for_missing_validation() -> None:
    document = build_review_document(
        task_name="task",
        trace_records=[
            {"message_summary": "Analysis: changed files", "observation_summary": "done"},
        ],
        command_records=[
            {"function_name": "mark_task_complete", "arguments_summary": "{}"},
        ],
        workspace_manifest="## Changed or Relevant Files\napp.py\n",
    )
    assert document.delivery_risk == "medium"
    assert document.recommended_decision == "run_fix_subagent"
    assert document.issues[0].id == "missing-validation-evidence"


def test_review_document_delivers_when_evidence_is_closed_loop() -> None:
    document = build_review_document(
        task_name="task",
        trace_records=[
            {"message_summary": "Plan: verify", "observation_summary": "pytest passed"},
        ],
        command_records=[
            {"function_name": "bash_command", "arguments_summary": "pytest tests/test_app.py"},
            {"function_name": "mark_task_complete", "arguments_summary": "{}"},
        ],
        workspace_manifest="## Git Status\n## master\n## Changed or Relevant Files\napp.py\n",
    )
    assert document.delivery_risk == "low"
    assert document.recommended_decision == "deliver"


def test_review_task_trace_writes_structured_outputs(tmp_path: Path) -> None:
    task_dir = tmp_path / "tracer" / "run" / "task"
    task_dir.mkdir(parents=True)
    write_json(
        task_dir / "trace.jsonl",
        {"message_summary": "done", "observation_summary": "pytest passed"},
    )
    (task_dir / "trace.jsonl").write_text(
        '{"message_summary":"done","observation_summary":"pytest passed"}\n',
        encoding="utf-8",
    )
    (task_dir / "commands.jsonl").write_text(
        '{"function_name":"bash_command","arguments_summary":"pytest tests"}\n'
        '{"function_name":"mark_task_complete","arguments_summary":"{}"}\n',
        encoding="utf-8",
    )
    (task_dir / "workspace_manifest.md").write_text(
        "## Git Status\n## master\n## Changed or Relevant Files\napp.py\n",
        encoding="utf-8",
    )
    result = review_task_trace(task_dir=task_dir, review_root=tmp_path / "review")
    assert result.markdown_path.name == "review.md"
    assert result.json_path.name == "review.json"
    assert result.document.recommended_decision == "deliver"
