"""Environment and project snapshot construction for Terminal-Bench tasks."""

from __future__ import annotations

import os
import re
from collections.abc import Awaitable
from dataclasses import dataclass

from harbor.environments.base import BaseEnvironment

from harness.brain import build_code_intelligence_hints
from harness.completion import build_completion_policy
from harness.lsp_tool import install_lsp_tool
from harness.text import truncate_text

DEFAULT_MAX_SNAPSHOT_CHARS = 12_000


@dataclass(frozen=True)
class Snapshot:
    """A prompt-ready snapshot and diagnostic metadata."""

    text: str
    status: str
    error: str | None = None


async def build_enhanced_instruction(instruction: str, environment: BaseEnvironment) -> str:
    """Append additive harness context to the original benchmark instruction."""
    max_chars = int(os.getenv("HARNESS_MAX_SNAPSHOT_CHARS", str(DEFAULT_MAX_SNAPSHOT_CHARS)))
    env_snapshot = await gather_environment_snapshot(environment, max_chars=max_chars)
    project_snapshot = await gather_project_snapshot(environment, max_chars=max_chars)
    task_contract = build_task_contract(instruction)
    lsp_install = await install_lsp_tool(environment)

    sections = [
        instruction.strip(),
        task_contract,
        env_snapshot.text,
        project_snapshot.text,
        (await build_code_intelligence_hints(environment, max_chars=max_chars, lsp_install=lsp_install)).text,
        build_completion_policy(instruction).text,
    ]
    return "\n\n".join(section for section in sections if section.strip())


def build_task_contract(instruction: str) -> str:
    """Create a compact task-contract scaffold without trying to solve the task."""
    compact = " ".join(instruction.strip().split())
    compact = truncate_text(compact, 1800, label="task instruction")
    return (
        "[Task Contract]\n"
        "- Preserve the original task exactly; do not optimize for a different goal.\n"
        "- Identify required artifacts, file changes, services, or outputs before editing.\n"
        "- Prefer minimal, reversible changes and verify them before completion.\n"
        f"- Original instruction summary: {compact}"
    )


async def gather_environment_snapshot(
    environment: BaseEnvironment,
    *,
    max_chars: int = DEFAULT_MAX_SNAPSHOT_CHARS,
) -> Snapshot:
    """Collect stable environment facts from inside the task sandbox."""
    command = r"""
set +e
printf '@@PWD@@\n'; pwd 2>&1
printf '@@APP_LS@@\n'; ls -la /app 2>&1 | head -80
printf '@@LANG@@\n'
(python3 --version 2>&1 || true)
(python --version 2>&1 || true)
(node --version 2>&1 || true)
(npm --version 2>&1 || true)
(go version 2>&1 || true)
(rustc --version 2>&1 || true)
(cargo --version 2>&1 || true)
(gcc --version 2>&1 | head -1 || true)
(g++ --version 2>&1 | head -1 || true)
(java -version 2>&1 | head -2 || true)
printf '@@PKG@@\n'
(pip3 --version 2>&1 || true)
(pip --version 2>&1 || true)
(apt-get --version 2>&1 | head -2 || true)
(apk --version 2>&1 || true)
(yum --version 2>&1 | head -2 || true)
printf '@@SYSTEM@@\n'
(uname -a 2>&1 || true)
(free -h 2>&1 | head -2 || true)
(df -h / /app 2>&1 || true)
printf '@@TOOLS@@\n'
for tool in harness-lsp rg git make cmake pytest pyright tsc jq sqlite3 curl wget nc ss lsof tmux docker; do
  if command -v "$tool" >/dev/null 2>&1; then
    printf '%s=%s\n' "$tool" "$(command -v "$tool")"
  else
    printf '%s=(missing)\n' "$tool"
  fi
done
"""
    try:
        result = await _exec_environment(environment, command, timeout_sec=20)
    except Exception as exc:  # noqa: BLE001 - snapshot must never block the agent.
        return Snapshot(
            text="[Environment Snapshot]\nStatus: unavailable; using normal exploration.",
            status="error",
            error=str(exc),
        )

    combined = _combine_exec_output(result.stdout, result.stderr)
    sections = _parse_marker_sections(combined)
    lines = [
        "[Environment Snapshot]",
        f"Status: collected (return_code={result.return_code})",
        _format_section("Working directory", sections.get("PWD")),
        _format_section("/app listing", sections.get("APP_LS")),
        _format_section("Available languages/tools", sections.get("LANG")),
        _format_section("Package managers", sections.get("PKG")),
        _format_section("System resources", sections.get("SYSTEM")),
        _format_section("Tool availability", sections.get("TOOLS")),
    ]
    return Snapshot(text=truncate_text("\n".join(lines), max_chars, label="environment snapshot"), status="ok")


async def gather_project_snapshot(
    environment: BaseEnvironment,
    *,
    max_chars: int = DEFAULT_MAX_SNAPSHOT_CHARS,
) -> Snapshot:
    """Collect repository/project affordances visible in the sandbox."""
    command = r"""
set +e
start_dir="$(pwd)"
project_root="$start_dir"
if command -v git >/dev/null 2>&1 && git rev-parse --show-toplevel >/tmp/harness_git_root 2>/dev/null; then
  project_root="$(cat /tmp/harness_git_root)"
elif [ -d /app ]; then
  first_git="$(find /app -mindepth 2 -maxdepth 5 -type d -name .git 2>/dev/null | head -1)"
  if [ -n "$first_git" ]; then
    project_root="$(dirname "$first_git")"
  else
    first_marker="$(find /app -mindepth 1 -maxdepth 4 -type f \( \
      -name 'package.json' -o -name 'pyproject.toml' -o -name 'requirements.txt' -o \
      -name 'setup.py' -o -name 'go.mod' -o -name 'Cargo.toml' -o -name 'Makefile' -o \
      -name 'CMakeLists.txt' -o -name 'Dockerfile' -o -name 'docker-compose.yml' -o \
      -name 'pom.xml' -o -name 'build.gradle' -o -name 'Gemfile' -o -name 'composer.json' -o \
      -name 'pytest.ini' -o -name 'tox.ini' -o -name 'tsconfig.json' -o -name 'README.md' \
    \) 2>/dev/null | head -1)"
    if [ -n "$first_marker" ]; then
      project_root="$(dirname "$first_marker")"
    else
      project_root="/app"
    fi
  fi
fi
cd "$project_root" 2>/dev/null || cd /app 2>/dev/null || cd "$start_dir"
printf '@@START_DIR@@\n'; printf '%s\n' "$start_dir"
printf '@@ROOT@@\n'; pwd 2>&1
printf '@@MARKERS@@\n'
find . -maxdepth 4 -type f \( \
  -name 'package.json' -o -name 'pyproject.toml' -o -name 'requirements.txt' -o \
  -name 'setup.py' -o -name 'go.mod' -o -name 'Cargo.toml' -o -name 'Makefile' -o \
  -name 'CMakeLists.txt' -o -name 'Dockerfile' -o -name 'docker-compose.yml' -o \
  -name 'pom.xml' -o -name 'build.gradle' -o -name 'Gemfile' -o -name 'composer.json' -o \
  -name 'pytest.ini' -o -name 'tox.ini' -o -name 'tsconfig.json' -o -name 'README.md' -o \
  -name '*.tex' -o -name '*.sql' -o -name '*.csv' -o -name '*.json' \
\) 2>/dev/null | sort | head -120
printf '@@TREE@@\n'
find . -maxdepth 2 -mindepth 1 \( -type f -o -type d \) 2>/dev/null | sort | head -160
printf '@@HINTS@@\n'
[ -d .git ] && printf 'vcs: git repository root found; use status and diff as state evidence.\n'
[ -f package.json ] && printf 'project: package manifest present; inspect declared scripts before broad commands.\n'
[ -f pyproject.toml ] && printf 'project: python metadata present; inspect configured build/test entrypoints.\n'
[ -f go.mod ] && printf 'project: go module present; prefer narrow package checks before broad test runs.\n'
[ -f Cargo.toml ] && printf 'project: rust manifest present; prefer check before heavier tests.\n'
[ -f Makefile ] && printf 'project: make targets present; inspect targets before running broad builds.\n'
[ -f Dockerfile ] && printf 'project: container build marker present; inspect commands and exposed services.\n'
"""
    try:
        result = await _exec_environment(environment, command, timeout_sec=20)
    except Exception as exc:  # noqa: BLE001
        return Snapshot(
            text="[Project Snapshot]\nStatus: unavailable; inspect project manually.",
            status="error",
            error=str(exc),
        )

    combined = _combine_exec_output(result.stdout, result.stderr)
    sections = _parse_marker_sections(combined)
    lines = [
        "[Project Snapshot]",
        f"Status: collected (return_code={result.return_code})",
        _format_section("Initial working directory", sections.get("START_DIR")),
        _format_section("Project root", sections.get("ROOT")),
        _format_section("Build/test marker files", sections.get("MARKERS")),
        _format_section("Top-level tree", sections.get("TREE")),
        _format_section("Initial workflow hints", sections.get("HINTS")),
    ]
    return Snapshot(text=truncate_text("\n".join(lines), max_chars, label="project snapshot"), status="ok")


def _combine_exec_output(stdout: str | None, stderr: str | None) -> str:
    if stdout and stderr:
        return stdout + "\n@@STDERR@@\n" + stderr
    return stdout or stderr or ""


async def _exec_environment(environment: BaseEnvironment, command: str, *, timeout_sec: int):
    result = environment.exec(command, timeout_sec=timeout_sec)
    if isinstance(result, Awaitable):
        return await result
    return result


def _parse_marker_sections(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    marker_re = re.compile(r"^@@([A-Z0-9_]+)@@$")
    for line in text.splitlines():
        marker = marker_re.match(line.strip())
        if marker:
            current = marker.group(1)
            sections.setdefault(current, [])
            continue
        if current is not None:
            sections.setdefault(current, []).append(line)
    return {key: "\n".join(value).strip() for key, value in sections.items()}


def _format_section(title: str, value: str | None) -> str:
    body = value.strip() if value else "(not available)"
    return f"{title}:\n{body}"
