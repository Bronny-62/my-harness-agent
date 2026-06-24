import asyncio

import pytest

from agent import AgentHarness


class HangingChat:
    async def chat(self, prompt, **kwargs):  # noqa: ANN001, ANN201
        await asyncio.sleep(1)


@pytest.mark.asyncio
async def test_main_llm_timeout_records_fallback_event(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HARNESS_MAIN_LLM_TIMEOUT_SEC", "0.001")
    agent = AgentHarness(logs_dir=tmp_path, model_name="zai/glm-5.2")

    with pytest.raises(TimeoutError):
        await agent._query_llm(HangingChat(), "prompt")  # noqa: SLF001

    event_types = [event["event_type"] for event in agent._harness_runtime_events]  # noqa: SLF001
    assert event_types == ["main_llm_timeout", "main_llm_timeout_fallback"]
    assert agent._harness_runtime_events[1]["data"]["to_reasoning_effort"] == "medium"  # noqa: SLF001
