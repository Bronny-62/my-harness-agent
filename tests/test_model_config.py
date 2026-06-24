from agent import AgentHarness
from harness.model_config import (
    DEFAULT_GLM_5_2_CALL_MAX_TOKENS,
    DEFAULT_GLM_5_2_REASONING_EFFORT,
    GLM_5_2_MODEL_INFO,
    default_llm_call_kwargs,
    default_model_info,
    default_reasoning_effort,
)


def test_glm_model_info_is_available() -> None:
    info = default_model_info("zai/glm-5.2")
    assert info == GLM_5_2_MODEL_INFO
    assert info is not GLM_5_2_MODEL_INFO


def test_agent_injects_glm_model_info(tmp_path) -> None:
    agent = AgentHarness(logs_dir=tmp_path, model_name="zai/glm-5.2")
    assert agent._llm.get_model_context_limit() == 1_000_000  # noqa: SLF001
    assert agent._llm.get_model_output_limit() == 131_072  # noqa: SLF001
    assert agent._llm_call_kwargs["max_tokens"] == DEFAULT_GLM_5_2_CALL_MAX_TOKENS  # noqa: SLF001
    assert agent._reasoning_effort == DEFAULT_GLM_5_2_REASONING_EFFORT  # noqa: SLF001


def test_agent_preserves_explicit_model_info(tmp_path) -> None:
    agent = AgentHarness(
        logs_dir=tmp_path,
        model_name="zai/glm-5.2",
        model_info={
            "max_input_tokens": 123,
            "max_output_tokens": 45,
            "input_cost_per_token": 0,
            "output_cost_per_token": 0,
        },
    )
    assert agent._llm.get_model_context_limit() == 123  # noqa: SLF001
    assert agent._llm.get_model_output_limit() == 45  # noqa: SLF001


def test_glm_call_limit_is_available_and_configurable(monkeypatch) -> None:
    assert default_llm_call_kwargs("zai/glm-5.2") == {
        "max_tokens": DEFAULT_GLM_5_2_CALL_MAX_TOKENS
    }
    monkeypatch.setenv("HARNESS_LLM_MAX_TOKENS", "4096")
    assert default_llm_call_kwargs("zai/glm-5.2") == {"max_tokens": 4096}
    assert default_llm_call_kwargs("openai/gpt-5") == {}


def test_agent_preserves_explicit_llm_call_kwargs(tmp_path) -> None:
    agent = AgentHarness(
        logs_dir=tmp_path,
        model_name="zai/glm-5.2",
        llm_call_kwargs={"max_tokens": 1234, "extra_body": {"demo": True}},
    )
    assert agent._llm_call_kwargs == {"max_tokens": 1234, "extra_body": {"demo": True}}  # noqa: SLF001


def test_glm_reasoning_effort_is_configurable(monkeypatch) -> None:
    assert default_reasoning_effort("zai/glm-5.2") == DEFAULT_GLM_5_2_REASONING_EFFORT
    monkeypatch.setenv("HARNESS_REASONING_EFFORT", "high")
    assert default_reasoning_effort("zai/glm-5.2") == "high"
    monkeypatch.setenv("HARNESS_REASONING_EFFORT", "invalid")
    assert default_reasoning_effort("zai/glm-5.2") == DEFAULT_GLM_5_2_REASONING_EFFORT
    assert default_reasoning_effort("openai/gpt-5") is None


def test_agent_preserves_explicit_reasoning_effort(tmp_path) -> None:
    agent = AgentHarness(
        logs_dir=tmp_path,
        model_name="zai/glm-5.2",
        reasoning_effort="max",
    )
    assert agent._reasoning_effort == "max"  # noqa: SLF001
