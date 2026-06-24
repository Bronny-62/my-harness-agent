import asyncio
import json
import time

import pytest

from agent import AgentHarness


class HangingChat:
    total_input_tokens = 0
    total_output_tokens = 0
    total_cache_tokens = 0
    calls = 0

    async def chat(self, prompt, **kwargs):  # noqa: ANN001, ANN201
        self.calls += 1
        await asyncio.sleep(1)


class EmptyUsageChat:
    total_input_tokens = 0
    total_output_tokens = 0
    total_cache_tokens = 0


@pytest.mark.asyncio
async def test_main_llm_timeout_records_fallback_event(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HARNESS_MAIN_LLM_TIMEOUT_SEC", "0.001")
    agent = AgentHarness(logs_dir=tmp_path, model_name="zai/glm-5.2")
    chat = HangingChat()

    response = await agent._query_llm(chat, "prompt")  # noqa: SLF001

    assert json.loads(response.content)["task_complete"] is True
    assert chat.calls == 2
    event_types = [event["event_type"] for event in agent._harness_runtime_events]  # noqa: SLF001
    assert event_types == [
        "main_llm_timeout",
        "main_llm_timeout_fallback",
        "main_llm_timeout_fallback_failed",
    ]
    assert agent._harness_runtime_events[1]["data"]["to_reasoning_effort"] == "none"  # noqa: SLF001


@pytest.mark.asyncio
async def test_repeated_prompt_does_not_repeat_failed_fallback(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HARNESS_MAIN_LLM_TIMEOUT_SEC", "0.001")
    agent = AgentHarness(logs_dir=tmp_path, model_name="zai/glm-5.2")
    chat = HangingChat()

    await agent._query_llm(chat, "same prompt", "same instruction")  # noqa: SLF001
    await agent._query_llm(chat, "same prompt", "same instruction")  # noqa: SLF001

    assert chat.calls == 2
    event_types = [event["event_type"] for event in agent._harness_runtime_events]  # noqa: SLF001
    assert event_types[-1] == "main_llm_timeout_fallback_repeated"


@pytest.mark.asyncio
async def test_budget_exhaustion_returns_early_finalize_without_llm_call(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("HARNESS_AGENT_BUDGET_SEC", "1")
    monkeypatch.setenv("HARNESS_AGENT_DEADLINE_RESERVE_SEC", "90")
    agent = AgentHarness(logs_dir=tmp_path, model_name="zai/glm-5.2")
    agent._harness_run_started_at = time.monotonic()  # noqa: SLF001
    chat = HangingChat()

    response = await agent._query_llm(chat, "prompt")  # noqa: SLF001

    assert json.loads(response.content)["task_complete"] is True
    assert chat.calls == 0
    assert agent._harness_runtime_events[0]["event_type"] == "main_llm_deadline_exhausted"  # noqa: SLF001


@pytest.mark.asyncio
async def test_first_turn_skips_proactive_summarization_token_counter(tmp_path) -> None:
    agent = AgentHarness(logs_dir=tmp_path, model_name="zai/glm-5.2")
    result = await agent._check_proactive_summarization(  # noqa: SLF001
        EmptyUsageChat(),  # type: ignore[arg-type]
        "task",
        object(),
    )
    assert result is None
