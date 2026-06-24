import pytest
from harbor.environments.base import ExecResult

from harness.brain import build_code_intelligence_hints


class FakeEnvironment:
    def exec(self, command: str, cwd: str | None = None, env=None, timeout_sec=None, user=None):
        output = (
            "@@ROOT@@\n/app/repo\n@@MARKERS@@\npackage.json\npyproject.toml\nDockerfile\n@@TOOLS@@\n"
            "rg=available:/usr/bin/rg\npytest=missing\nnpm=available:/usr/bin/npm\n"
            "tsc=available:/usr/bin/tsc\n@@SCRIPTS@@\nnpm script: test -> vitest\n"
        )
        return ExecResult(stdout=output, stderr=None, return_code=0)


@pytest.mark.asyncio
async def test_codebrain_lite_reports_stacks_and_degraded_tools() -> None:
    report = await build_code_intelligence_hints(FakeEnvironment(), max_chars=4000)  # type: ignore[arg-type]
    assert "python" in report.text
    assert "node/typescript" in report.text
    assert "container/service" in report.text
    assert "Project root: /app/repo" in report.text
    assert "pytest: missing" in report.text
    assert "npm script: test" in report.text
