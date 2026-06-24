import json

import pytest
from harbor.environments.base import ExecResult
from harbor.models.agent.context import AgentContext

from harness.tracer import PersistentTracer


def test_tracer_writes_repo_local_records(tmp_path) -> None:
    tracer = PersistentTracer(run_id="run", task_name="task", trace_root=tmp_path)
    tracer.write_snapshot("[Environment Snapshot]\nsecret=not-an-api-key")
    tracer.write_prompts(system_prompt="Stable rules", user_prompt="Task Description:\nhello")
    tracer.write_trajectory(
        [
            {
                "step_id": 1,
                "timestamp": "now",
                "source": "agent",
                "message": "hello",
                "tool_calls": [
                    {
                        "tool_call_id": "1",
                        "function_name": "execute",
                        "arguments": {"command": "echo ok"},
                    }
                ],
            }
        ]
    )
    tracer.write_summary(status="completed", context=AgentContext())

    trace_path = tmp_path / "run" / "task" / "trace.jsonl"
    command_path = tmp_path / "run" / "task" / "commands.jsonl"
    prompts_dir = tmp_path / "run" / "task" / "prompts"
    assert trace_path.exists()
    assert command_path.exists()
    assert (prompts_dir / "system.md").read_text(encoding="utf-8") == "Stable rules\n"
    assert "Task Description:" in (prompts_dir / "user.md").read_text(encoding="utf-8")
    first = json.loads(trace_path.read_text(encoding="utf-8").splitlines()[0])
    assert first["source"] == "agent"
    assert "api_key" not in trace_path.read_text(encoding="utf-8").lower()


class FakeEnvironment:
    def exec(self, command: str, cwd: str | None = None, env=None, timeout_sec=None, user=None):
        return ExecResult(
            stdout=(
                "@@CWD@@\n/app/repo\n@@ROOT@@\n/app/repo\n@@GIT_STATUS@@\n## master\n"
                " M app.py\n@@RECENT_COMMITS@@\nabc123 change\n@@CHANGED_FILES@@\napp.py\n"
            ),
            stderr=None,
            return_code=0,
        )


@pytest.mark.asyncio
async def test_tracer_writes_workspace_manifest(tmp_path) -> None:
    tracer = PersistentTracer(run_id="run", task_name="task", trace_root=tmp_path)
    await tracer.write_workspace_manifest(FakeEnvironment())  # type: ignore[arg-type]

    root = tmp_path / "run" / "task"
    assert (root / "workspace_manifest.md").exists()
    assert (root / "files_changed.txt").read_text(encoding="utf-8") == "app.py\n"
    assert ".env" not in (root / "workspace_manifest.md").read_text(encoding="utf-8")
