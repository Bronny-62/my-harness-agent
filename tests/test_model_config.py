from agent import AgentHarness
from harness.model_config import GLM_5_2_MODEL_INFO, default_model_info


def test_glm_model_info_is_available() -> None:
    info = default_model_info("zai/glm-5.2")
    assert info == GLM_5_2_MODEL_INFO
    assert info is not GLM_5_2_MODEL_INFO


def test_agent_injects_glm_model_info(tmp_path) -> None:
    agent = AgentHarness(logs_dir=tmp_path, model_name="zai/glm-5.2")
    assert agent._llm.get_model_context_limit() == 1_000_000  # noqa: SLF001
    assert agent._llm.get_model_output_limit() == 131_072  # noqa: SLF001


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
