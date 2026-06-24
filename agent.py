"""Harbor entrypoint for the enhanced Meta-Harness agent."""

from __future__ import annotations

from dotenv import load_dotenv
from harbor.agents.terminus_2 import Terminus2
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

from harness.snapshot import build_enhanced_instruction
from harness.tracer import PersistentTracer

load_dotenv()


class AgentHarness(Terminus2):
    """Terminus-2 based agent with an additive harness policy layer."""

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
        try:
            return await super().run(enhanced_instruction, environment, context)
        except Exception as exc:
            status = "error"
            error = repr(exc)
            raise
        finally:
            tracer.write_trajectory(getattr(self, "_trajectory_steps", []))
            tracer.write_summary(status=status, context=context, error=error)
