"""Bounded fix subagent driven by pre-verifier review issues."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from harbor.agents.terminus_2 import Terminus2
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

from harness.model_config import (
    default_llm_call_kwargs,
    default_model_info,
    default_reasoning_effort,
)
from harness.review import ReviewDocument, ReviewIssue, ReviewResult, review_task_trace
from harness.tracer import PersistentTracer

FIX_MAX_TURNS = 4


class FixTerminus2(Terminus2):
    """Terminus-2 variant with an isolated tmux session name."""

    @staticmethod
    def name() -> str:
        return "terminus-2-fix-subagent"


@dataclass(frozen=True)
class FixRunResult:
    ran: bool
    fix_plan_path: Path | None = None
    review_result: ReviewResult | None = None
    context: AgentContext | None = None


class FixSubagentRunner:
    """Run one bounded repair pass for concrete review issues."""

    def __init__(
        self,
        *,
        run_id: str,
        task_name: str,
        model_name: str,
        trace_root: Path,
        review_root: Path,
    ) -> None:
        self.run_id = run_id
        self.task_name = task_name
        self.model_name = model_name
        self.trace_root = trace_root
        self.review_root = review_root

    async def run_if_needed(
        self,
        *,
        review_result: ReviewResult,
        instruction: str,
        environment: BaseEnvironment,
    ) -> FixRunResult:
        document = review_result.document
        if not should_run_fix(document):
            return FixRunResult(ran=False, review_result=review_result)

        fix_issues = actionable_issues(document)
        fix_plan = render_fix_plan(document, fix_issues)
        fix_plan_path = self.review_root / self.run_id / self.task_name / "fix_plan.md"
        fix_plan_path.parent.mkdir(parents=True, exist_ok=True)
        fix_plan_path.write_text(fix_plan, encoding="utf-8")

        workspace_manifest_path = self.trace_root / self.run_id / self.task_name / "workspace_manifest.md"
        fix_tracer = PersistentTracer(
            run_id=self.run_id,
            task_name=f"{self.task_name}/fix_pass_1",
            trace_root=self.trace_root,
        )
        prompt = build_fix_prompt(
            instruction=instruction,
            document=document,
            fix_plan=fix_plan,
            workspace_manifest=workspace_manifest_path.read_text(encoding="utf-8")
            if workspace_manifest_path.exists()
            else "",
        )
        fix_tracer.write_snapshot(prompt)

        fix_context = AgentContext()
        fix_agent = FixTerminus2(
            logs_dir=_fix_logs_dir(environment),
            model_name=self.model_name,
            model_info=default_model_info(self.model_name),
            api_base=os.getenv("ZAI_API_BASE") or None,
            llm_call_kwargs=default_llm_call_kwargs(self.model_name),
            reasoning_effort=default_reasoning_effort(self.model_name),
            max_turns=FIX_MAX_TURNS,
            suppress_max_turns_warning=True,
        )

        status = "completed"
        error: str | None = None
        try:
            await fix_agent.setup(environment)
            await fix_agent.run(prompt, environment, fix_context)
        except Exception as exc:
            status = "error"
            error = repr(exc)
        finally:
            await fix_tracer.write_workspace_manifest(environment)
            fix_tracer.write_trajectory(getattr(fix_agent, "_trajectory_steps", []))
            fix_tracer.write_summary(status=status, context=fix_context, error=error)

        post_review = review_task_trace(task_dir=fix_tracer.paths.root, review_root=self.review_root)
        return FixRunResult(
            ran=True,
            fix_plan_path=fix_plan_path,
            review_result=post_review,
            context=fix_context,
        )


def should_run_fix(document: ReviewDocument) -> bool:
    return document.recommended_decision == "run_fix_subagent" and bool(actionable_issues(document))


def actionable_issues(document: ReviewDocument) -> list[ReviewIssue]:
    return [
        issue
        for issue in document.issues
        if issue.fixable and issue.severity in {"high", "medium"}
    ]


def render_fix_plan(document: ReviewDocument, issues: list[ReviewIssue]) -> str:
    lines = [
        f"# Fix Plan: {document.task_name}",
        "",
        "## Target Issues",
    ]
    for issue in issues:
        lines.extend(
            [
                f"- `{issue.id}` ({issue.severity})",
                f"  Required fix: {issue.required_fix}",
                f"  Verification: {issue.verification}",
            ]
        )
    lines.extend(
        [
            "",
            "## Boundaries",
            "- Make the smallest change that directly resolves the listed issue ids.",
            "- Do not perform unrelated refactors, broad exploration, or benchmark/task-specific shortcuts.",
            "- Re-read the original task before changing files or state.",
            "- Run the listed verification or the narrowest equivalent check before completion.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def build_fix_prompt(
    *,
    instruction: str,
    document: ReviewDocument,
    fix_plan: str,
    workspace_manifest: str,
) -> str:
    issue_lines = "\n".join(
        f"- {issue.id}: {issue.required_fix} Verification: {issue.verification}"
        for issue in actionable_issues(document)
    )
    return (
        "You are a bounded fix subagent for a Terminal-Bench task.\n\n"
        "[Original Task]\n"
        f"{instruction.strip()}\n\n"
        "[Review Issues To Fix]\n"
        f"{issue_lines or '(none)'}\n\n"
        "[Fix Plan]\n"
        f"{fix_plan}\n"
        "[Workspace Manifest]\n"
        f"{workspace_manifest or '(not available)'}\n\n"
        "Instructions:\n"
        "- First confirm the current target state with a narrow command.\n"
        "- Make only the minimal repair required by the listed issue ids.\n"
        "- Run the specified validation or the closest narrow equivalent.\n"
        "- Do not pursue unrelated improvements or task-specific shortcuts.\n"
        "- Mark complete only after the verification evidence supports delivery.\n"
    )


def _fix_logs_dir(environment: BaseEnvironment) -> Path:
    trial_paths = getattr(environment, "trial_paths", None)
    if trial_paths is not None:
        path = Path(trial_paths.agent_dir) / "fix_subagent"
    else:
        path = Path(os.getenv("HARNESS_LOG_DIR", "logs")) / "fix_subagent"
    path.mkdir(parents=True, exist_ok=True)
    return path
