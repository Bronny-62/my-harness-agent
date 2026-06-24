import pytest

from agent import AgentHarness
from harness.prompts import render_user_prompt, split_terminus_prompt_template


def test_split_terminus_prompt_template_keeps_task_out_of_system() -> None:
    template = "Stable rules.\n\nTask Description:\n{instruction}\n\nCurrent terminal state:\n{terminal_state}"

    system_prompt, user_template = split_terminus_prompt_template(template)
    user_prompt = render_user_prompt(
        user_template,
        instruction="Fix the repo.",
        terminal_state="root@box:/app#",
    )

    assert system_prompt == "Stable rules."
    assert "Fix the repo" not in system_prompt
    assert "Task Description:" in user_prompt
    assert "Fix the repo." in user_prompt
    assert "root@box:/app#" in user_prompt


@pytest.mark.asyncio
async def test_agent_seeds_system_message_before_user_prompt(tmp_path, monkeypatch) -> None:
    agent = AgentHarness(logs_dir=tmp_path, model_name="zai/glm-5.2")
    agent._session = object()  # noqa: SLF001
    seen: dict[str, object] = {}

    async def fake_loop(*, initial_prompt, chat, original_instruction):
        seen["initial_prompt"] = initial_prompt
        seen["messages"] = list(chat.messages)
        seen["original_instruction"] = original_instruction

    monkeypatch.setattr(agent, "_run_agent_loop", fake_loop)

    await agent._run_with_split_prompts(  # noqa: SLF001
        system_prompt="Stable rules",
        user_prompt="Task Description:\nFix it.",
        original_instruction="Fix it.",
        context=object(),  # type: ignore[arg-type]
    )

    assert seen["initial_prompt"] == "Task Description:\nFix it."
    assert seen["messages"] == [{"role": "system", "content": "Stable rules"}]
