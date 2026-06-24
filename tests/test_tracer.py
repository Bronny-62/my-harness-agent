import json

from harbor.models.agent.context import AgentContext

from harness.tracer import PersistentTracer


def test_tracer_writes_repo_local_records(tmp_path) -> None:
    tracer = PersistentTracer(run_id="run", task_name="task", trace_root=tmp_path)
    tracer.write_snapshot("[Environment Snapshot]\nsecret=not-an-api-key")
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
    assert trace_path.exists()
    assert command_path.exists()
    first = json.loads(trace_path.read_text(encoding="utf-8").splitlines()[0])
    assert first["source"] == "agent"
    assert "api_key" not in trace_path.read_text(encoding="utf-8").lower()
