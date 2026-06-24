"""Harbor entrypoint for the enhanced Meta-Harness agent."""

from __future__ import annotations

from dotenv import load_dotenv
from harbor.agents.terminus_2 import Terminus2
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

from harness.snapshot import build_enhanced_instruction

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
        enhanced_instruction = build_enhanced_instruction(instruction, environment)
        return await super().run(enhanced_instruction, environment, context)
