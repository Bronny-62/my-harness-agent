import pytest
from harbor.environments.base import ExecResult

from harness.snapshot import gather_environment_snapshot, gather_project_snapshot
from harness.text import truncate_text


class FakeEnvironment:
    def __init__(self, output: str) -> None:
        self.output = output

    def exec(self, command: str, cwd: str | None = None, env=None, timeout_sec=None, user=None):
        return ExecResult(stdout=self.output, stderr=None, return_code=0)


def test_truncate_text_preserves_head_and_tail() -> None:
    text = "a" * 100 + "TAIL"
    truncated = truncate_text(text, 40, label="demo")
    assert "truncated" in truncated
    assert truncated.startswith("a")
    assert truncated.endswith("TAIL")


@pytest.mark.asyncio
async def test_environment_snapshot_parses_markers() -> None:
    env = FakeEnvironment(
        "@@PWD@@\n/app\n@@APP_LS@@\ntotal 1\n@@LANG@@\nPython 3.13\n"
        "@@PKG@@\npip 25\n@@SYSTEM@@\nmem\n@@TOOLS@@\nrg=/usr/bin/rg\n"
    )
    snapshot = await gather_environment_snapshot(env, max_chars=2000)  # type: ignore[arg-type]
    assert snapshot.status == "ok"
    assert "Working directory" in snapshot.text
    assert "Python 3.13" in snapshot.text


@pytest.mark.asyncio
async def test_project_snapshot_parses_markers() -> None:
    env = FakeEnvironment(
        "@@START_DIR@@\n/app/repo\n@@ROOT@@\n/app/repo\n@@MARKERS@@\npyproject.toml\nMakefile\n"
        "@@TREE@@\n./src\n@@HINTS@@\npython: pyproject.toml present\n"
    )
    snapshot = await gather_project_snapshot(env, max_chars=2000)  # type: ignore[arg-type]
    assert "Initial working directory" in snapshot.text
    assert "Build/test marker files" in snapshot.text
    assert "pyproject.toml" in snapshot.text
