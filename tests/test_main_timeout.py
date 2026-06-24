import asyncio

import pytest

from agent import AgentHarness


class HangingChat:
    total_input_tokens = 0
    total_output_tokens = 0
    total_cache_tokens = 0

    async def chat(self, prompt, **kwargs):  # noqa: ANN001, ANN201
        await asyncio.sleep(1)


class EmptyUsageChat:
    total_input_tokens = 0
    total_output_tokens = 0
    total_cache_tokens = 0


@pytest.mark.asyncio
async def test_main_llm_timeout_records_fallback_event(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HARNESS_MAIN_LLM_TIMEOUT_SEC", "0.001")
    agent = AgentHarness(logs_dir=tmp_path, model_name="zai/glm-5.2")

    with pytest.raises(TimeoutError):
        await agent._query_llm(HangingChat(), "prompt")  # noqa: SLF001

    event_types = [event["event_type"] for event in agent._harness_runtime_events]  # noqa: SLF001
    assert event_types == ["main_llm_timeout", "main_llm_timeout_fallback"]
    assert agent._harness_runtime_events[1]["data"]["to_reasoning_effort"] == "medium"  # noqa: SLF001


@pytest.mark.asyncio
async def test_first_turn_skips_proactive_summarization_token_counter(tmp_path) -> None:
    agent = AgentHarness(logs_dir=tmp_path, model_name="zai/glm-5.2")
    result = await agent._check_proactive_summarization(  # noqa: SLF001
        EmptyUsageChat(),  # type: ignore[arg-type]
        "task",
        object(),
    )
    assert result is None
