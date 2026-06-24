"""Harbor entrypoint for the enhanced Meta-Harness agent."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from harbor.agents.terminus_2 import Terminus2
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

from harness.fix import FixRunResult, FixSubagentRunner
from harness.model_config import (
    default_llm_call_kwargs,
    default_model_info,
    default_reasoning_effort,
)
from harness.review import review_task_trace
from harness.snapshot import build_enhanced_instruction
from harness.tracer import PersistentTracer

load_dotenv()


class AgentHarness(Terminus2):
    """Terminus-2 based agent with an additive harness policy layer."""

    def __init__(
        self,
        logs_dir: Path,
        model_name: str | None = None,
        *,
        model_info: dict[str, Any] | None = None,
        api_base: str | None = None,
        **kwargs: Any,
    ) -> None:
        resolved_model_info = model_info or default_model_info(model_name)
        resolved_api_base = api_base or os.getenv("ZAI_API_BASE") or None
        if kwargs.get("llm_call_kwargs") is None:
            default_call_kwargs = default_llm_call_kwargs(model_name)
            if default_call_kwargs:
                kwargs["llm_call_kwargs"] = default_call_kwargs
        if kwargs.get("reasoning_effort") is None:
            reasoning_effort = default_reasoning_effort(model_name)
            if reasoning_effort is not None:
                kwargs["reasoning_effort"] = reasoning_effort
        super().__init__(
            logs_dir=logs_dir,
            model_name=model_name,
            model_info=resolved_model_info,
            api_base=resolved_api_base,
            **kwargs,
        )

    @staticmethod
    def name() -> str:
        return "enhanced-meta-harness"

    async def run(
        self,
        instruction: str,
        environment: BaseEnvironment,
        context: AgentContext,
    ) -> None:
        """Inject harness context, then delegate execution to Terminus-2."""
        enhanced_instruction = await build_enhanced_instruction(instruction, environment)
        tracer = PersistentTracer.from_env(instruction=instruction)
        tracer.write_snapshot(enhanced_instruction)

        status = "completed"
        error: str | None = None
        finalized = False
        try:
            await super().run(enhanced_instruction, environment, context)
            await self._finalize_trace(tracer, environment, context, status=status, error=error)
            finalized = True
            fix_result = await self._review_and_fix_if_needed(
                tracer=tracer,
                instruction=instruction,
                environment=environment,
            )
            if fix_result is not None and fix_result.context:
                _merge_context_usage(context, fix_result.context)
            return None
        except Exception as exc:
            status = "error"
            error = repr(exc)
            raise
        finally:
            if not finalized:
                await self._finalize_trace(tracer, environment, context, status=status, error=error)

    async def _finalize_trace(
        self,
        tracer: PersistentTracer,
        environment: BaseEnvironment,
        context: AgentContext,
        *,
        status: str,
        error: str | None,
    ) -> None:
        await tracer.write_workspace_manifest(environment)
        tracer.write_trajectory(getattr(self, "_trajectory_steps", []))
        tracer.write_summary(status=status, context=context, error=error)

    async def _review_and_fix_if_needed(
        self,
        *,
        tracer: PersistentTracer,
        instruction: str,
        environment: BaseEnvironment,
    ) -> FixRunResult | None:
        review_root = Path(os.getenv("HARNESS_REVIEW_DIR", "logs/review"))
        try:
            review_result = review_task_trace(task_dir=tracer.paths.root, review_root=review_root)
            runner = FixSubagentRunner(
                run_id=tracer.run_id,
                task_name=tracer.task_name,
                model_name=self._model_name,
                trace_root=tracer.paths.root.parents[1],
                review_root=review_root,
            )
            return await runner.run_if_needed(
                review_result=review_result,
                instruction=instruction,
                environment=environment,
            )
        except Exception as exc:
            error_dir = review_root / tracer.run_id / tracer.task_name
            error_dir.mkdir(parents=True, exist_ok=True)
            (error_dir / "review_error.txt").write_text(repr(exc), encoding="utf-8")
            return None


def _merge_context_usage(context: AgentContext, fix_context: AgentContext) -> None:
    context.n_input_tokens = (context.n_input_tokens or 0) + (fix_context.n_input_tokens or 0)
    context.n_output_tokens = (context.n_output_tokens or 0) + (fix_context.n_output_tokens or 0)
    context.n_cache_tokens = (context.n_cache_tokens or 0) + (fix_context.n_cache_tokens or 0)
    if fix_context.cost_usd is not None:
        context.cost_usd = (context.cost_usd or 0) + fix_context.cost_usd
    metadata = dict(context.metadata or {})
    metadata["fix_subagent_passes"] = int(metadata.get("fix_subagent_passes", 0)) + 1
    context.metadata = metadata
