import asyncio
from pathlib import Path

import pytest

from harness.report import write_json
from harness.review import (
    _build_llm_review_prompt,
    build_review_document,
    review_task_trace,
    review_task_trace_with_agent,
)


def test_review_document_records_risk_for_missing_validation_without_auto_fix() -> None:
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
    assert document.review_status == "deliver_with_risk"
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
    assert document.review_status == "passed"


def test_review_task_trace_writes_structured_outputs(tmp_path: Path) -> None:
    task_dir = tmp_path / "tracer" / "run" / "task"
    task_dir.mkdir(parents=True)
    write_json(
        task_dir / "turns.jsonl",
        {"message_summary": "done", "observation_summary": "pytest passed"},
    )
    (task_dir / "turns.jsonl").write_text(
        '{"message_summary":"done","observation_summary":"pytest passed",'
        '"commands":[{"function_name":"bash_command","arguments_summary":"pytest tests"},'
        '{"function_name":"mark_task_complete","arguments_summary":"{}"}]}\n',
        encoding="utf-8",
    )
    (task_dir / "workspace_manifest.json").write_text(
        '{"git_status":"## master","changed_files":["app.py"]}\n',
        encoding="utf-8",
    )
    result = review_task_trace(task_dir=task_dir, review_root=tmp_path / "review")
    assert result.markdown_path.name == "review.md"
    assert result.json_path.name == "review.json"
    assert result.document.review_status == "passed"
    assert (task_dir / "evidence_packet.json").exists()


def test_llm_review_prompt_uses_compact_evidence_packet(tmp_path: Path) -> None:
    task_dir = tmp_path / "tracer" / "run" / "task"
    task_dir.mkdir(parents=True)
    (task_dir / "prompts").mkdir()
    (task_dir / "prompts" / "user.md").write_text("Fix Python bug\n\n[Task Contract]\n", encoding="utf-8")
    (task_dir / "turns.jsonl").write_text(
        '{"message_summary":"done","observation_summary":"pytest passed",'
        '"commands":[{"function_name":"bash_command","arguments_summary":"pytest tests"},'
        '{"function_name":"mark_task_complete","arguments_summary":"{}"}]}\n',
        encoding="utf-8",
    )
    (task_dir / "workspace_manifest.json").write_text(
        '{"git_status":"## master","changed_files":["app.py"]}\n',
        encoding="utf-8",
    )
    document = build_review_document(
        task_name="task",
        trace_records=[],
        command_records=[],
    )
    prompt = _build_llm_review_prompt(document, task_dir)
    assert "evidence_packet" in prompt
    assert "recent_turns" not in prompt


def test_review_task_trace_keeps_fix_pass_under_same_run_and_task(tmp_path: Path) -> None:
    task_dir = tmp_path / "tracer" / "run" / "task" / "fix_pass_1"
    task_dir.mkdir(parents=True)
    (task_dir / "turns.jsonl").write_text(
        '{"message_summary":"done","observation_summary":"pytest passed",'
        '"commands":[{"function_name":"bash_command","arguments_summary":"pytest tests"},'
        '{"function_name":"mark_task_complete","arguments_summary":"{}"}]}\n',
        encoding="utf-8",
    )
    (task_dir / "workspace_manifest.json").write_text(
        '{"git_status":"## master","changed_files":["app.py"]}\n',
        encoding="utf-8",
    )

    result = review_task_trace(task_dir=task_dir, review_root=tmp_path / "review")

    assert result.task_name == "task/fix_pass_1"
    assert result.markdown_path == tmp_path / "review" / "run" / "task" / "fix_pass_1" / "review.md"
    assert result.document.task_name == "task/fix_pass_1"
    assert not (tmp_path / "review" / "task" / "fix_pass_1" / "review.md").exists()


@pytest.mark.asyncio
async def test_review_agent_can_refine_review_json(tmp_path: Path, monkeypatch) -> None:
    task_dir = tmp_path / "tracer" / "run" / "task"
    task_dir.mkdir(parents=True)
    (task_dir / "turns.jsonl").write_text(
        '{"message_summary":"done","observation_summary":"pytest passed",'
        '"commands":[{"function_name":"mark_task_complete","arguments_summary":"{}"}]}\n',
        encoding="utf-8",
    )
    (task_dir / "workspace_manifest.json").write_text(
        '{"git_status":"## master","changed_files":["app.py"]}\n',
        encoding="utf-8",
    )

    class FakeResponse:
        content = '{"review_status":"passed","delivery_risk":"low","issues":[]}'

    captured = {}

    class FakeLiteLLM:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            captured.update(kwargs)

        async def call(self, **kwargs):
            return FakeResponse()

    monkeypatch.setattr("harness.review.LiteLLM", FakeLiteLLM)
    result = await review_task_trace_with_agent(
        task_dir=task_dir,
        review_root=tmp_path / "review",
        model_name="zai/glm-5.2",
        message_history=[],
        session_id="harness:run:task:review",
    )

    assert result.document.review_status == "passed"
    assert captured["session_id"] == "harness:run:task:review"
    assert (tmp_path / "review" / "run" / "task" / "review_agent.json").exists()


@pytest.mark.asyncio
async def test_review_agent_is_final_gate_for_cleanup_issue(
    tmp_path: Path,
    monkeypatch,
) -> None:
    task_dir = tmp_path / "tracer" / "run" / "task"
    task_dir.mkdir(parents=True)
    (task_dir / "turns.jsonl").write_text(
        '{"message_summary":"done","observation_summary":"pytest passed",'
        '"commands":[{"function_name":"bash_command","arguments_summary":"pytest tests"},'
        '{"function_name":"mark_task_complete","arguments_summary":"{}"}]}\n',
        encoding="utf-8",
    )
    (task_dir / "workspace_manifest.json").write_text(
        '{"git_status":"(non-git workspace)",'
        '"changed_files":["./polyglot/main","./polyglot/main.rs","./polyglot/rmain"]}\n',
        encoding="utf-8",
    )

    class FakeResponse:
        content = """
        {
          "review_status": "passed",
          "delivery_risk": "low",
          "issues": [
            {
              "id": "extra-compiled-artifacts",
              "severity": "low",
              "evidence": "Workspace manifest lists ./polyglot/main and ./polyglot/rmain as compiled binaries alongside the source file.",
              "root_cause": "Agent compiled test binaries during validation and did not clean them all up.",
              "why_it_matters": "Extra binaries can interfere with a verifier that checks directory contents.",
              "fixable": true,
              "required_fix": "Optionally remove compiled test artifacts if a minimal workspace is desired.",
              "allowed_scope": "rm /app/polyglot/rmain if cleanup is desired",
              "verification": "Ensure /app/polyglot/main.rs remains and recompiles."
            }
          ]
        }
        """

    class FakeLiteLLM:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        async def call(self, **kwargs):
            return FakeResponse()

    monkeypatch.setattr("harness.review.LiteLLM", FakeLiteLLM)
    result = await review_task_trace_with_agent(
        task_dir=task_dir,
        review_root=tmp_path / "review",
        model_name="zai/glm-5.2",
        message_history=[],
    )

    assert result.document.review_status == "passed"
    assert result.document.delivery_risk == "low"
    assert result.document.issues[0].severity == "low"
    assert "Optionally remove" in result.document.issues[0].required_fix


@pytest.mark.asyncio
async def test_review_agent_timeout_falls_back_to_deterministic_review(
    tmp_path: Path,
    monkeypatch,
) -> None:
    task_dir = tmp_path / "tracer" / "run" / "task"
    task_dir.mkdir(parents=True)
    (task_dir / "turns.jsonl").write_text(
        '{"message_summary":"done","observation_summary":"pytest passed",'
        '"commands":[{"function_name":"bash_command","arguments_summary":"pytest tests"},'
        '{"function_name":"mark_task_complete","arguments_summary":"{}"}]}\n',
        encoding="utf-8",
    )
    (task_dir / "workspace_manifest.json").write_text(
        '{"git_status":"## master","changed_files":["app.py"]}\n',
        encoding="utf-8",
    )

    class SlowLiteLLM:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        async def call(self, **kwargs):
            await asyncio.sleep(0.05)
            raise AssertionError("should be cancelled by timeout")

    monkeypatch.setenv("HARNESS_REVIEW_TIMEOUT_SEC", "0.001")
    monkeypatch.setattr("harness.review.LiteLLM", SlowLiteLLM)

    result = await review_task_trace_with_agent(
        task_dir=task_dir,
        review_root=tmp_path / "review",
        model_name="zai/glm-5.2",
        message_history=[],
    )

    assert result.document.review_status == "passed"
    assert (tmp_path / "review" / "run" / "task" / "review_agent_error.txt").exists()
