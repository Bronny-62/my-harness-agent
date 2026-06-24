"""Harbor entrypoint for the enhanced Meta-Harness agent."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from harbor.agents.terminus_2 import Terminus2
from harbor.agents.terminus_2.terminus_2 import Chat, Step
from harbor.environments.base import BaseEnvironment
from harbor.llms.base import LLMResponse
from harbor.models.agent.context import AgentContext

from harness.evidence import write_evidence_packet
from harness.fix import FixRunResult, FixSubagentRunner
from harness.model_config import (
    default_llm_call_kwargs,
    default_model_info,
    main_llm_timeout_sec,
    remaining_call_timeout,
    resolved_zai_api_base,
    timeout_fallback_llm_call_kwargs,
)
from harness.prompts import render_user_prompt, split_terminus_prompt_template
from harness.reasoning import reasoning_policy_for_instruction
from harness.review import review_task_trace_with_agent
from harness.session import apply_litellm_session_id, harness_session_id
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
        resolved_api_base = resolved_zai_api_base(api_base)
        self._harness_owns_llm_call_kwargs = kwargs.get("llm_call_kwargs") is None
        self._harness_owns_session_id = kwargs.get("session_id") is None
        self._harness_runtime_events: list[dict[str, Any]] = []
        self._harness_run_started_at: float | None = None
        self._harness_timeout_fallback_keys: set[str] = set()
        self._harness_timeout_failed_keys: set[str] = set()
        if self._harness_owns_llm_call_kwargs:
            default_call_kwargs = default_llm_call_kwargs(model_name)
            if default_call_kwargs:
                kwargs["llm_call_kwargs"] = default_call_kwargs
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
        self._harness_run_started_at = time.monotonic()
        self._harness_runtime_events = []
        self._harness_timeout_fallback_keys = set()
        self._harness_timeout_failed_keys = set()
        if self._harness_owns_llm_call_kwargs:
            self._llm_call_kwargs = default_llm_call_kwargs(
                self._model_name,
                instruction=instruction,
            )
        enhanced_instruction = await build_enhanced_instruction(instruction, environment)
        tracer = PersistentTracer.from_env(instruction=instruction)
        if self._harness_owns_session_id:
            apply_litellm_session_id(
                self,
                harness_session_id(run_id=tracer.run_id, task_name=tracer.task_name, role="main"),
            )

        status = "completed"
        error: str | None = None
        finalized = False
        try:
            system_prompt, user_prompt = await self._build_initial_prompts(
                enhanced_instruction,
                environment,
            )
            tracer.write_prompts(system_prompt=system_prompt, user_prompt=user_prompt)
            await self._run_with_split_prompts(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                original_instruction=enhanced_instruction,
                context=context,
            )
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

    async def _build_initial_prompts(
        self,
        enhanced_instruction: str,
        environment: BaseEnvironment,
    ) -> tuple[str, str]:
        if self._session is None:
            raise RuntimeError("Session is not set")

        terminal_state = self._limit_output_length(await self._session.get_incremental_output())
        augmented_instruction = enhanced_instruction

        if self.mcp_servers:
            mcp_info = "\n\nMCP Servers:\nThe following MCP servers are available for this task.\n"
            for server in self.mcp_servers:
                if server.transport == "stdio":
                    args_str = " ".join(server.args)
                    mcp_info += (
                        f"- {server.name}: stdio transport, command: {server.command} {args_str}\n"
                    )
                else:
                    mcp_info += f"- {server.name}: {server.transport} transport, url: {server.url}\n"
            augmented_instruction += mcp_info

        skills_section = await self._build_skills_section(environment)
        if skills_section:
            augmented_instruction += skills_section

        system_prompt, user_template = split_terminus_prompt_template(self._prompt_template)
        return system_prompt, render_user_prompt(
            user_template,
            instruction=augmented_instruction,
            terminal_state=terminal_state,
        )

    async def _run_with_split_prompts(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        original_instruction: str,
        context: AgentContext,
    ) -> None:
        self._reset_per_run_state()
        self._chat = Chat(self._llm, interleaved_thinking=self._interleaved_thinking)
        self._chat.messages.append({"role": "system", "content": system_prompt})
        self._context = context

        if self._session is None:
            raise RuntimeError("Session is not set")

        self._trajectory_steps.append(
            Step(
                step_id=1,
                timestamp=datetime.now(UTC).isoformat(),
                source="user",
                message=user_prompt,
            )
        )

        await self._run_agent_loop(
            initial_prompt=user_prompt,
            chat=self._chat,
            original_instruction=original_instruction,
        )

    async def _check_proactive_summarization(
        self,
        chat: Chat,
        original_instruction: str,
        session: Any,
    ) -> Any:
        if (
            chat.total_input_tokens == 0
            and chat.total_output_tokens == 0
            and chat.total_cache_tokens == 0
        ):
            return None
        return await super()._check_proactive_summarization(chat, original_instruction, session)

    async def _query_llm(
        self,
        chat: Chat,
        prompt: str,
        original_instruction: str = "",
        session: Any = None,
    ) -> Any:
        timeout_key = _main_llm_timeout_key(prompt=prompt, original_instruction=original_instruction)
        if timeout_key in self._harness_timeout_failed_keys:
            self._record_runtime_event(
                event_type="main_llm_timeout_fallback_repeated",
                message="Skipping repeated fallback for a prompt whose fallback already timed out.",
                data={"timeout_key": timeout_key},
            )
            return _early_finalize_response("repeated_timeout_fallback")

        timeout_sec = remaining_call_timeout(self._harness_run_started_at)
        if timeout_sec <= 0:
            self._record_runtime_event(
                event_type="main_llm_deadline_exhausted",
                message="Skipping main LLM call because the agent deadline reserve has been reached.",
                data={
                    "timeout_sec": timeout_sec,
                    "configured_timeout_sec": main_llm_timeout_sec(),
                    "reasoning_effort": self._llm_call_kwargs.get("reasoning_effort"),
                    "timeout_key": timeout_key,
                },
            )
            return _early_finalize_response("deadline_exhausted")

        try:
            return await asyncio.wait_for(
                super()._query_llm(chat, prompt, original_instruction, session),
                timeout=timeout_sec,
            )
        except TimeoutError:
            self._record_runtime_event(
                event_type="main_llm_timeout",
                message=f"Main LLM call exceeded {timeout_sec:.1f}s before producing a response.",
                data={
                    "timeout_sec": timeout_sec,
                    "reasoning_effort": self._llm_call_kwargs.get("reasoning_effort"),
                    "timeout_key": timeout_key,
                },
            )
            if not self._harness_owns_llm_call_kwargs:
                return _early_finalize_response("main_timeout_explicit_kwargs")

            original_kwargs = dict(self._llm_call_kwargs)
            self._llm_call_kwargs = timeout_fallback_llm_call_kwargs(
                self._model_name,
                self._llm_call_kwargs,
            )
            self._harness_timeout_fallback_keys.add(timeout_key)
            fallback_timeout_sec = remaining_call_timeout(self._harness_run_started_at)
            if fallback_timeout_sec <= 0:
                self._llm_call_kwargs = original_kwargs
                self._harness_timeout_failed_keys.add(timeout_key)
                self._record_runtime_event(
                    event_type="main_llm_deadline_exhausted_after_timeout",
                    message="Skipping timeout fallback because the agent deadline reserve has been reached.",
                    data={
                        "from_reasoning_effort": original_kwargs.get("reasoning_effort"),
                        "to_reasoning_effort": timeout_fallback_llm_call_kwargs(
                            self._model_name,
                            original_kwargs,
                        ).get("reasoning_effort"),
                        "timeout_key": timeout_key,
                    },
                )
                return _early_finalize_response("deadline_exhausted_after_timeout")

            self._record_runtime_event(
                event_type="main_llm_timeout_fallback",
                message="Retrying timed-out main LLM call with fallback reasoning profile.",
                data={
                    "from_reasoning_effort": original_kwargs.get("reasoning_effort"),
                    "to_reasoning_effort": self._llm_call_kwargs.get("reasoning_effort"),
                    "timeout_sec": fallback_timeout_sec,
                    "timeout_key": timeout_key,
                },
            )
            try:
                return await asyncio.wait_for(
                    super()._query_llm(chat, prompt, original_instruction, session),
                    timeout=fallback_timeout_sec,
                )
            except TimeoutError:
                self._harness_timeout_failed_keys.add(timeout_key)
                self._record_runtime_event(
                    event_type="main_llm_timeout_fallback_failed",
                    message=(
                        "Fallback main LLM call timed out; finalizing the main loop so "
                        "trace/review/fix can proceed before Harbor's outer timeout."
                    ),
                    data={
                        "timeout_sec": fallback_timeout_sec,
                        "reasoning_effort": self._llm_call_kwargs.get("reasoning_effort"),
                        "timeout_key": timeout_key,
                    },
                )
                return _early_finalize_response("fallback_timeout")
            finally:
                self._llm_call_kwargs = original_kwargs

    def _record_runtime_event(
        self,
        *,
        event_type: str,
        message: str,
        data: dict[str, Any] | None = None,
    ) -> None:
        self._harness_runtime_events.append(
            {
                "event_type": event_type,
                "message": message,
                "data": data or {},
            }
        )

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
        write_evidence_packet(tracer.paths.root)
        for event in self._harness_runtime_events:
            tracer.write_runtime_event(
                event_type=str(event["event_type"]),
                message=str(event["message"]),
                data=dict(event.get("data") or {}),
            )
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
            review_messages: list[dict[str, str]] = []
            review_result = await review_task_trace_with_agent(
                task_dir=tracer.paths.root,
                review_root=review_root,
                model_name=self._model_name,
                message_history=review_messages,
                session_id=harness_session_id(
                    run_id=tracer.run_id,
                    task_name=tracer.task_name,
                    role="review",
                ),
            )
            runner = FixSubagentRunner(
                run_id=tracer.run_id,
                task_name=tracer.task_name,
                model_name=self._model_name,
                trace_root=tracer.paths.root.parents[1],
                review_root=review_root,
                review_messages=review_messages,
                max_passes=reasoning_policy_for_instruction(instruction).fix_max_passes,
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
            tracer.write_runtime_event(event_type="review_error", message=repr(exc))
            return None


def _merge_context_usage(context: AgentContext, fix_context: AgentContext) -> None:
    context.n_input_tokens = (context.n_input_tokens or 0) + (fix_context.n_input_tokens or 0)
    context.n_output_tokens = (context.n_output_tokens or 0) + (fix_context.n_output_tokens or 0)
    context.n_cache_tokens = (context.n_cache_tokens or 0) + (fix_context.n_cache_tokens or 0)
    if fix_context.cost_usd is not None:
        context.cost_usd = (context.cost_usd or 0) + fix_context.cost_usd
    metadata = dict(context.metadata or {})
    fix_metadata = getattr(fix_context, "metadata", None) or {}
    metadata["fix_subagent_passes"] = int(metadata.get("fix_subagent_passes", 0)) + int(
        fix_metadata.get("fix_subagent_passes", 1)
    )
    context.metadata = metadata


def _main_llm_timeout_key(*, prompt: str, original_instruction: str) -> str:
    digest = hashlib.sha256()
    digest.update(prompt.encode("utf-8", errors="ignore"))
    digest.update(b"\0")
    digest.update(original_instruction.encode("utf-8", errors="ignore"))
    return digest.hexdigest()[:16]


def _early_finalize_response(reason: str) -> LLMResponse:
    content = {
        "analysis": (
            "The harness main loop is near its deadline or the last model call timed out. "
            "Stop further exploration so the trace, review, and fix stages can inspect the current workspace."
        ),
        "plan": "Do not run more commands from the main loop; finalize the current state for review/fix.",
        "commands": [],
        "task_complete": True,
    }
    return LLMResponse(
        content=json.dumps(content),
        extra={"harness_early_finalize_reason": reason},
    )
