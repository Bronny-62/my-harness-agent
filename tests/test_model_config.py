from agent import AgentHarness
from harness.model_config import (
    DEFAULT_GLM_5_2_CALL_MAX_TOKENS,
    DEFAULT_GLM_5_2_REASONING_EFFORT,
    DEFAULT_MAIN_LLM_TIMEOUT_SEC,
    DEFAULT_ZAI_API_BASE,
    GLM_5_2_MODEL_INFO,
    agent_budget_sec,
    agent_deadline_reserve_sec,
    default_llm_call_kwargs,
    default_model_info,
    default_reasoning_effort,
    fix_llm_call_kwargs,
    remaining_call_timeout,
    resolved_zai_api_base,
    review_llm_call_kwargs,
    safe_model_config_summary,
    timeout_fallback_llm_call_kwargs,
)


def test_glm_model_info_is_available() -> None:
    info = default_model_info("zai/glm-5.2")
    assert info == GLM_5_2_MODEL_INFO
    assert info is not GLM_5_2_MODEL_INFO


def test_agent_injects_glm_model_info(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("HARNESS_LLM_MAX_TOKENS", raising=False)
    monkeypatch.delenv("HARNESS_REASONING_EFFORT", raising=False)
    agent = AgentHarness(logs_dir=tmp_path, model_name="zai/glm-5.2")
    assert agent._llm.get_model_context_limit() == 1_000_000  # noqa: SLF001
    assert agent._llm.get_model_output_limit() == 131_072  # noqa: SLF001
    assert agent._llm_call_kwargs["max_tokens"] == DEFAULT_GLM_5_2_CALL_MAX_TOKENS  # noqa: SLF001
    assert agent._llm_call_kwargs["reasoning_effort"] == DEFAULT_GLM_5_2_REASONING_EFFORT  # noqa: SLF001
    assert agent._llm_call_kwargs["timeout"] == DEFAULT_MAIN_LLM_TIMEOUT_SEC  # noqa: SLF001
    assert agent._llm_call_kwargs["allowed_openai_params"] == ["reasoning_effort"]  # noqa: SLF001
    assert DEFAULT_GLM_5_2_REASONING_EFFORT == "none"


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
    monkeypatch.delenv("HARNESS_LLM_MAX_TOKENS", raising=False)
    assert DEFAULT_GLM_5_2_CALL_MAX_TOKENS == 65_536
    assert default_llm_call_kwargs("zai/glm-5.2")["max_tokens"] == DEFAULT_GLM_5_2_CALL_MAX_TOKENS
    monkeypatch.setenv("HARNESS_LLM_MAX_TOKENS", "8192")
    assert default_llm_call_kwargs("zai/glm-5.2")["max_tokens"] == 8192
    assert default_llm_call_kwargs("openai/gpt-5") == {}


def test_glm_long_horizon_does_not_escalate_main_reasoning(monkeypatch) -> None:
    monkeypatch.delenv("HARNESS_REASONING_EFFORT", raising=False)
    kwargs = default_llm_call_kwargs(
        "zai/glm-5.2",
        instruction="Implement a complete end-to-end fix across multiple files and integration tests.",
    )
    assert kwargs["max_tokens"] == DEFAULT_GLM_5_2_CALL_MAX_TOKENS
    assert kwargs["reasoning_effort"] == "none"


def test_glm_main_timeout_is_configurable(monkeypatch) -> None:
    monkeypatch.setenv("HARNESS_MAIN_LLM_TIMEOUT_SEC", "12.5")
    assert default_llm_call_kwargs("zai/glm-5.2")["timeout"] == 12.5


def test_timeout_fallback_lowers_reasoning(monkeypatch) -> None:
    monkeypatch.delenv("HARNESS_TIMEOUT_FALLBACK_REASONING_EFFORT", raising=False)
    high_fallback = timeout_fallback_llm_call_kwargs(
        "zai/glm-5.2",
        {"max_tokens": 65536, "reasoning_effort": "high", "timeout": 180.0},
    )
    none_fallback = timeout_fallback_llm_call_kwargs(
        "zai/glm-5.2",
        {"max_tokens": 65536, "reasoning_effort": "none", "timeout": 180.0},
    )
    assert high_fallback["reasoning_effort"] == "medium"
    assert high_fallback["max_tokens"] == 65536
    assert none_fallback["reasoning_effort"] == "none"


def test_agent_preserves_explicit_llm_call_kwargs(tmp_path) -> None:
    agent = AgentHarness(
        logs_dir=tmp_path,
        model_name="zai/glm-5.2",
        llm_call_kwargs={"max_tokens": 1234, "extra_body": {"demo": True}},
    )
    assert agent._llm_call_kwargs == {"max_tokens": 1234, "extra_body": {"demo": True}}  # noqa: SLF001


def test_glm_reasoning_effort_is_configurable(monkeypatch) -> None:
    monkeypatch.delenv("HARNESS_REASONING_EFFORT", raising=False)
    assert default_reasoning_effort("zai/glm-5.2") == DEFAULT_GLM_5_2_REASONING_EFFORT
    monkeypatch.setenv("HARNESS_REASONING_EFFORT", "high")
    assert default_reasoning_effort("zai/glm-5.2") == "high"
    monkeypatch.setenv("HARNESS_REASONING_EFFORT", "invalid")
    assert default_reasoning_effort("zai/glm-5.2") == DEFAULT_GLM_5_2_REASONING_EFFORT
    assert default_reasoning_effort("openai/gpt-5") is None


def test_zai_api_base_uses_single_coding_endpoint_knob(monkeypatch) -> None:
    monkeypatch.delenv("ZAI_API_BASE", raising=False)
    monkeypatch.setenv("ZAI_CODING_API_BASE", "https://example.invalid/old")
    assert resolved_zai_api_base() == DEFAULT_ZAI_API_BASE

    monkeypatch.setenv("ZAI_API_BASE", "https://example.invalid/custom")
    assert resolved_zai_api_base() == "https://example.invalid/custom"


def test_safe_model_config_summary_is_non_secret(monkeypatch) -> None:
    monkeypatch.setenv("ZAI_API_KEY", "secret-value")
    monkeypatch.delenv("HARNESS_LLM_MAX_TOKENS", raising=False)
    summary = safe_model_config_summary("zai/glm-5.2")
    assert summary["endpoint_type"] == "zai-coding"
    assert summary["max_tokens"] == DEFAULT_GLM_5_2_CALL_MAX_TOKENS
    assert "secret-value" not in str(summary)


def test_review_reasoning_uses_deeper_default() -> None:
    assert review_llm_call_kwargs("zai/glm-5.2")["reasoning_effort"] == "high"


def test_review_and_fix_reasoning_are_separate_from_main(monkeypatch) -> None:
    monkeypatch.delenv("HARNESS_REASONING_EFFORT", raising=False)
    monkeypatch.delenv("HARNESS_REVIEW_REASONING_EFFORT", raising=False)
    monkeypatch.delenv("HARNESS_FIX_REASONING_EFFORT", raising=False)
    assert default_llm_call_kwargs("zai/glm-5.2")["reasoning_effort"] == "none"
    assert review_llm_call_kwargs("zai/glm-5.2")["reasoning_effort"] == "high"
    assert fix_llm_call_kwargs("zai/glm-5.2", severity="medium")["reasoning_effort"] == "medium"
    assert fix_llm_call_kwargs("zai/glm-5.2", severity="high")["reasoning_effort"] == "high"


def test_agent_budget_helpers_are_configurable(monkeypatch) -> None:
    monkeypatch.setenv("HARNESS_AGENT_BUDGET_SEC", "30")
    monkeypatch.setenv("HARNESS_AGENT_DEADLINE_RESERVE_SEC", "10")
    monkeypatch.setenv("HARNESS_MAIN_LLM_TIMEOUT_SEC", "25")
    assert agent_budget_sec() == 30
    assert agent_deadline_reserve_sec() == 10
    assert remaining_call_timeout(None) == 25
