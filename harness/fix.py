"""Bounded fix subagent driven by pre-verifier review issues."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from harbor.agents.terminus_2 import Terminus2
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

from harness.evidence import write_evidence_packet
from harness.model_config import (
    default_model_info,
    fix_llm_call_kwargs,
    resolved_zai_api_base,
)
from harness.review import (
    ReviewDocument,
    ReviewIssue,
    ReviewResult,
    is_delivery_hygiene_issue,
    review_task_trace_with_agent,
)
from harness.session import harness_session_id
from harness.tracer import PersistentTracer

FIX_MAX_TURNS = 4
FIX_MAX_PASSES = 2


class FixTerminus2(Terminus2):
    """Terminus-2 variant with an isolated tmux session name."""

    def __init__(self, *args, session_name: str, **kwargs) -> None:
        self._fix_session_name = session_name
        super().__init__(*args, **kwargs)

    def name(self) -> str:
        return self._fix_session_name


@dataclass(frozen=True)
class FixRunResult:
    ran: bool
    passes: int = 0
    final_status: str = "passed"
    review_result: ReviewResult | None = None
    context: AgentContext | None = None


class FixSubagentRunner:
    """Run a bounded review-fix loop for concrete review issues."""

    def __init__(
        self,
        *,
        run_id: str,
        task_name: str,
        model_name: str,
        trace_root: Path,
        review_root: Path,
        review_messages: list[dict[str, str]] | None = None,
        max_passes: int = FIX_MAX_PASSES,
    ) -> None:
        self.run_id = run_id
        self.task_name = task_name
        self.model_name = model_name
        self.trace_root = trace_root
        self.review_root = review_root
        self.review_messages = review_messages if review_messages is not None else []
        self.max_passes = max(max_passes, 0)

    async def run_if_needed(
        self,
        *,
        review_result: ReviewResult,
        instruction: str,
        environment: BaseEnvironment,
    ) -> FixRunResult:
        current_review = review_result
        aggregate_context = AgentContext()
        ran = False

        for pass_index in range(1, self.max_passes + 1):
            document = current_review.document
            self._record_loop_event(
                "review",
                {
                    "pass": pass_index,
                    "review_status": document.review_status,
                    "delivery_risk": document.delivery_risk,
                    "issue_ids": [issue.id for issue in document.issues],
                },
            )
            if not should_run_fix(document):
                aggregate_context.metadata = {"fix_subagent_passes": pass_index - 1}
                return FixRunResult(
                    ran=ran,
                    passes=pass_index - 1,
                    final_status=document.review_status,
                    review_result=current_review,
                    context=aggregate_context if ran else None,
                )

            fix_issues = actionable_issues(document)
            if not fix_issues:
                aggregate_context.metadata = {"fix_subagent_passes": pass_index - 1}
                return FixRunResult(
                    ran=ran,
                    passes=pass_index - 1,
                    final_status="deliver_with_risk",
                    review_result=current_review,
                    context=aggregate_context if ran else None,
                )

            ran = True
            fix_context, fix_tracer = await self._run_fix_pass(
                pass_index=pass_index,
                document=document,
                instruction=instruction,
                environment=environment,
            )
            _merge_context_usage(aggregate_context, fix_context)

            self._record_loop_event(
                "fix_complete",
                {
                    "pass": pass_index,
                    "prompt": "修复完成，请再次审查。",
                    "trace_dir": str(fix_tracer.paths.root),
                },
            )
            self.review_messages.append({"role": "user", "content": "修复完成，请再次审查。"})
            current_review = await review_task_trace_with_agent(
                task_dir=fix_tracer.paths.root,
                review_root=self.review_root,
                model_name=self.model_name,
                message_history=self.review_messages,
                session_id=harness_session_id(
                    run_id=self.run_id,
                    task_name=self.task_name,
                    role="review",
                ),
            )

        final_status = current_review.document.review_status
        if final_status != "passed":
            final_status = "deliver_with_risk"
            self._record_loop_event(
                "max_fix_passes_reached",
                {"max_passes": self.max_passes, "decision": final_status},
            )

        aggregate_context.metadata = {"fix_subagent_passes": self.max_passes if ran else 0}
        return FixRunResult(
            ran=ran,
            passes=self.max_passes if ran else 0,
            final_status=final_status,
            review_result=current_review,
            context=aggregate_context if ran else None,
        )

    async def _run_fix_pass(
        self,
        *,
        pass_index: int,
        document: ReviewDocument,
        instruction: str,
        environment: BaseEnvironment,
    ) -> tuple[AgentContext, PersistentTracer]:
        fix_tracer = PersistentTracer(
            run_id=self.run_id,
            task_name=f"{self.task_name}/fix_pass_{pass_index}",
            trace_root=self.trace_root,
        )
        system_prompt = build_fix_system_prompt()
        prompt = build_fix_prompt(document=document)
        fix_tracer.write_prompts(system_prompt=system_prompt, user_prompt=prompt)

        fix_context = AgentContext()
        severity = max((issue.severity for issue in actionable_issues(document)), default="medium")
        fix_agent = FixTerminus2(
            logs_dir=_fix_logs_dir(environment, pass_index=pass_index),
            model_name=self.model_name,
            model_info=default_model_info(self.model_name),
            api_base=resolved_zai_api_base(),
            llm_call_kwargs=fix_llm_call_kwargs(
                self.model_name,
                severity=severity,
                instruction=instruction,
            ),
            max_turns=FIX_MAX_TURNS,
            suppress_max_turns_warning=True,
            session_id=harness_session_id(
                run_id=self.run_id,
                task_name=self.task_name,
                role="fix",
                pass_index=pass_index,
            ),
            session_name=_fix_session_name(self.run_id, self.task_name, pass_index),
        )

        status = "completed"
        error: str | None = None
        try:
            await fix_agent.setup(environment)
            await fix_agent.run(prompt, environment, fix_context)
        except Exception as exc:
            status = "error"
            error = repr(exc)
            fix_tracer.write_runtime_event(event_type="fix_error", message=repr(exc))
        finally:
            await fix_tracer.write_workspace_manifest(environment)
            fix_tracer.write_trajectory(getattr(fix_agent, "_trajectory_steps", []))
            write_evidence_packet(fix_tracer.paths.root)
            fix_tracer.write_summary(status=status, context=fix_context, error=error)
        return fix_context, fix_tracer

    def _record_loop_event(self, event_type: str, data: dict[str, object]) -> None:
        loop_dir = self.review_root / self.run_id / self.task_name
        loop_dir.mkdir(parents=True, exist_ok=True)
        with (loop_dir / "review_fix_loop.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"event_type": event_type, **data}, ensure_ascii=False) + "\n")


def should_run_fix(document: ReviewDocument) -> bool:
    return document.review_status == "fix_required" and bool(actionable_issues(document))


def actionable_issues(document: ReviewDocument) -> list[ReviewIssue]:
    return [
        issue
        for issue in document.issues
        if issue.fixable and (issue.severity in {"high", "medium"} or is_delivery_hygiene_issue(issue))
    ]


def build_fix_system_prompt() -> str:
    return (
        "You are a bounded fix subagent for a Terminal-Bench task.\n\n"
        "You receive only a review-generated issue packet, allowed scope, and required verification. "
        "Do not infer broad task context beyond that packet. Make the smallest precise repair, verify it, "
        "and mark complete only when the evidence supports the issue resolution."
    )


def build_fix_prompt(*, document: ReviewDocument) -> str:
    issue_lines = "\n".join(
        "\n".join(
            [
                f"- id: {issue.id}",
                f"  severity: {issue.severity}",
                f"  evidence: {issue.evidence}",
                f"  root_cause: {issue.root_cause or issue.why_it_matters}",
                f"  allowed_scope: {issue.allowed_scope}",
                f"  required_fix: {issue.required_fix}",
                f"  verification: {issue.verification}",
            ]
        )
        for issue in actionable_issues(document)
    )
    return (
        "[Review Issues To Fix]\n"
        f"{issue_lines or '(none)'}\n\n"
        "Instructions:\n"
        "- First confirm the current target state with a narrow command.\n"
        "- Make only the minimal repair required by the listed issue ids.\n"
        "- Run the specified validation or the closest narrow equivalent.\n"
        "- Do not pursue unrelated improvements or task-specific shortcuts.\n"
        "- Mark complete only after the verification evidence supports delivery.\n"
    )


def _fix_logs_dir(environment: BaseEnvironment, *, pass_index: int) -> Path:
    trial_paths = getattr(environment, "trial_paths", None)
    if trial_paths is not None:
        path = Path(trial_paths.agent_dir) / "fix_subagent" / f"pass_{pass_index}"
    else:
        path = Path(os.getenv("HARNESS_LOG_DIR", "logs")) / "fix_subagent" / f"pass_{pass_index}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _fix_session_name(run_id: str, task_name: str, pass_index: int) -> str:
    safe_task = re.sub(r"[^a-zA-Z0-9_-]+", "-", task_name).strip("-")[:32] or "task"
    safe_run = re.sub(r"[^a-zA-Z0-9_-]+", "-", run_id)[-12:] or "run"
    return f"fix-{safe_run}-{safe_task}-{pass_index}"


def _merge_context_usage(context: AgentContext, fix_context: AgentContext) -> None:
    context.n_input_tokens = (context.n_input_tokens or 0) + (fix_context.n_input_tokens or 0)
    context.n_output_tokens = (context.n_output_tokens or 0) + (fix_context.n_output_tokens or 0)
    context.n_cache_tokens = (context.n_cache_tokens or 0) + (fix_context.n_cache_tokens or 0)
    if fix_context.cost_usd is not None:
        context.cost_usd = (context.cost_usd or 0) + fix_context.cost_usd
