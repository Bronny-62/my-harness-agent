import json
import subprocess
import sys

import pytest
from harbor.environments.base import ExecResult

from harness.lsp_tool import TOOL_PATH, install_lsp_tool, lsp_tool_guidance, lsp_tool_script


class FakeEnvironment:
    def __init__(self) -> None:
        self.commands: list[str] = []

    def exec(self, command: str, cwd: str | None = None, env=None, timeout_sec=None, user=None):
        self.commands.append(command)
        return ExecResult(stdout='{"status":"ok","tool":"harness-lsp"}\n', stderr=None, return_code=0)


@pytest.mark.asyncio
async def test_install_lsp_tool_writes_sandbox_helper() -> None:
    env = FakeEnvironment()

    result = await install_lsp_tool(env)  # type: ignore[arg-type]

    assert result.status == "ok"
    assert result.tool_path == TOOL_PATH
    assert "cat > /tmp/harness-tools/harness-lsp" in env.commands[0]
    assert "ln -sf" in env.commands[0]


def test_lsp_tool_degrades_without_language_server(tmp_path) -> None:
    script = tmp_path / "harness-lsp"
    script.write_text(lsp_tool_script(), encoding="utf-8")

    completed = subprocess.run(
        [sys.executable, str(script), "diagnostics"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
        env={"PATH": "/usr/bin:/bin"},
    )

    assert completed.returncode == 0
    data = json.loads(completed.stdout)
    assert data["status"] == "degraded"
    assert "fallback_commands" in data


def test_lsp_guidance_exposes_cli_commands() -> None:
    guidance = lsp_tool_guidance()
    assert "harness-lsp diagnostics" in guidance
    assert "harness-lsp definition" in guidance
