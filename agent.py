"""Harbor entrypoint for the enhanced Meta-Harness agent."""

from __future__ import annotations

from dotenv import load_dotenv
from harbor.agents.terminus_2 import Terminus2
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

load_dotenv()


class AgentHarness(Terminus2):
    """Terminus-2 based agent with an additive harness policy layer."""

    @staticmethod
    def name() -> str:
        return "enhanced-meta-harness"

    def run(
        self,
        instruction: str,
        environment: BaseEnvironment,
        context: AgentContext,
    ) -> None:
        """Run the base Terminus-2 loop.

        Policy modules are introduced incrementally and will transform the instruction
        before delegating to Terminus-2.
        """
        return super().run(instruction, environment, context)
