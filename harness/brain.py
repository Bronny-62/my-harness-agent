"""CodeBrain-lite project diagnostics and validation hints."""

from __future__ import annotations

import re
from collections.abc import Awaitable
from dataclasses import dataclass

from harbor.environments.base import BaseEnvironment

from harness.lsp_tool import LspToolInstallResult, lsp_tool_guidance
from harness.text import truncate_text


@dataclass(frozen=True)
class BrainReport:
    """Prompt-ready code-intelligence hints."""

    text: str
    status: str


async def build_code_intelligence_hints(
    environment: BaseEnvironment,
    *,
    max_chars: int = 8_000,
    lsp_install: LspToolInstallResult | None = None,
    detailed_lsp_guidance: bool = True,
) -> BrainReport:
    """Describe code search and validation affordances without running heavy checks."""
    command = r"""
set +e
start_dir="$(pwd)"
project_root="$start_dir"
if command -v git >/dev/null 2>&1 && git rev-parse --show-toplevel >/tmp/harness_brain_git_root 2>/dev/null; then
  project_root="$(cat /tmp/harness_brain_git_root)"
elif [ -d /app ]; then
  first_git="$(find /app -mindepth 2 -maxdepth 5 -type d -name .git 2>/dev/null | head -1)"
  if [ -n "$first_git" ]; then
    project_root="$(dirname "$first_git")"
  else
    first_marker="$(find /app -mindepth 1 -maxdepth 4 -type f \( \
      -name 'package.json' -o -name 'pyproject.toml' -o -name 'requirements.txt' -o \
      -name 'setup.py' -o -name 'go.mod' -o -name 'Cargo.toml' -o -name 'Makefile' -o \
      -name 'CMakeLists.txt' -o -name 'Dockerfile' -o -name 'pom.xml' -o \
      -name 'build.gradle' -o -name 'Gemfile' -o -name 'composer.json' \
    \) 2>/dev/null | head -1)"
    [ -n "$first_marker" ] && project_root="$(dirname "$first_marker")" || project_root="/app"
  fi
fi
cd "$project_root" 2>/dev/null || cd /app 2>/dev/null || cd "$start_dir"
printf '@@ROOT@@\n'; pwd 2>&1
printf '@@MARKERS@@\n'
for f in package.json pyproject.toml requirements.txt setup.py go.mod Cargo.toml Makefile CMakeLists.txt pytest.ini tox.ini tsconfig.json Dockerfile docker-compose.yml pom.xml build.gradle Gemfile composer.json README.md; do
  [ -e "$f" ] && printf '%s\n' "$f"
done
printf '@@TOOLS@@\n'
for tool in rg git make cmake pytest pyright tsc npx npm node python3 python go cargo rustc gcc g++ javac java mvn gradle ruby bundle php composer jq sqlite3 curl; do
  if command -v "$tool" >/dev/null 2>&1; then
    printf '%s=available:%s\n' "$tool" "$(command -v "$tool")"
  else
    printf '%s=missing\n' "$tool"
  fi
done
printf '@@SCRIPTS@@\n'
if [ -f package.json ]; then
  python3 - <<'PY' 2>/dev/null || true
import json
try:
    data = json.load(open("package.json", encoding="utf-8"))
    scripts = data.get("scripts", {})
    for name in sorted(scripts)[:20]:
        print(f"npm script: {name} -> {scripts[name]}")
except Exception as exc:
    print(f"package.json scripts unavailable: {exc}")
PY
fi
"""
    try:
        result = await _exec_environment(environment, command, timeout_sec=20)
    except Exception as exc:  # noqa: BLE001 - hints must be optional.
        return BrainReport(
            text=(
                "[Code Intelligence Hints]\n"
                f"Status: unavailable ({exc}); use shell tools manually."
            ),
            status="error",
        )

    sections = _parse_marker_sections((result.stdout or "") + "\n" + (result.stderr or ""))
    root = sections.get("ROOT", "")
    markers = _lines(sections.get("MARKERS"))
    tools = _parse_tools(sections.get("TOOLS", ""))
    scripts = _lines(sections.get("SCRIPTS"))

    stacks = _detect_stacks(markers)
    validation = _suggest_validation(markers, tools, scripts)
    search = _suggest_search(tools)

    lines = [
        "[Code Intelligence Hints]",
        f"Status: collected (return_code={result.return_code})",
        "Project root: " + (root or "unknown"),
        "Detected stacks: " + (", ".join(stacks) if stacks else "unknown"),
        "Search workflow:",
        *[f"- {item}" for item in search],
        _lsp_guidance(lsp_install, detailed=detailed_lsp_guidance),
        "Validation workflow:",
        *[f"- {item}" for item in validation],
    ]
    if scripts:
        lines.extend(["Package scripts:", *[f"- {script}" for script in scripts[:20]]])

    return BrainReport(text=truncate_text("\n".join(lines), max_chars, label="code hints"), status="ok")


def _lsp_guidance(install_result: LspToolInstallResult | None, *, detailed: bool) -> str:
    if detailed:
        return lsp_tool_guidance(install_result)
    status = install_result.status if install_result else "unknown"
    return (
        "LSP tool guidance:\n"
        f"- `harness-lsp` is available for complex code navigation when needed (status: {status})."
    )


def _detect_stacks(markers: list[str]) -> list[str]:
    stacks: list[str] = []
    marker_set = set(markers)
    if {"pyproject.toml", "requirements.txt", "setup.py", "pytest.ini", "tox.ini"} & marker_set:
        stacks.append("python")
    if {"package.json", "tsconfig.json"} & marker_set:
        stacks.append("node/typescript")
    if "go.mod" in marker_set:
        stacks.append("go")
    if "Cargo.toml" in marker_set:
        stacks.append("rust")
    if {"Makefile", "CMakeLists.txt"} & marker_set:
        stacks.append("c/cpp or make-based")
    if {"pom.xml", "build.gradle"} & marker_set:
        stacks.append("java")
    if {"Gemfile"} & marker_set:
        stacks.append("ruby")
    if {"composer.json"} & marker_set:
        stacks.append("php")
    if {"Dockerfile", "docker-compose.yml"} & marker_set:
        stacks.append("container/service")
    if {"README.md"} & marker_set:
        stacks.append("documentation")
    return stacks


def _suggest_search(tools: dict[str, str]) -> list[str]:
    if tools.get("rg", "").startswith("available"):
        return [
            "Use `rg` for targeted symbol/text search before broad file reads.",
            "Use `rg --files` to inspect project layout when `find` output is noisy.",
        ]
    return [
        "`rg` is unavailable; fall back to `grep -R` and `find` with narrow paths.",
    ]


def _suggest_validation(
    markers: list[str],
    tools: dict[str, str],
    scripts: list[str],
) -> list[str]:
    marker_set = set(markers)
    suggestions: list[str] = []

    if "package.json" in marker_set:
        npm_scripts = ", ".join(_script_name(script) for script in scripts[:8])
        if npm_scripts:
            suggestions.append(f"Node project: inspect npm scripts; visible scripts include {npm_scripts}.")
        if tools.get("npm", "").startswith("available"):
            suggestions.append("After JS/TS edits, prefer the narrowest relevant `npm run <script>`.")
        if tools.get("tsc", "").startswith("available") or tools.get("npx", "").startswith("available"):
            suggestions.append("For TypeScript edits, run `tsc --noEmit` or `npx tsc --noEmit` if configured.")

    if {"pyproject.toml", "requirements.txt", "setup.py", "pytest.ini", "tox.ini"} & marker_set:
        if tools.get("pytest", "").startswith("available"):
            suggestions.append("Python project: run targeted `pytest` first, then broader tests if needed.")
        else:
            suggestions.append("Python project: `pytest` missing; use `python -m py_compile` or project commands.")
        if tools.get("pyright", "").startswith("available"):
            suggestions.append("Use `pyright` for fast static diagnostics after Python edits.")

    if "go.mod" in marker_set:
        suggestions.append("Go project: run `go test ./...` after edits when time allows.")

    if "Cargo.toml" in marker_set:
        suggestions.append("Rust project: run `cargo check` before heavier `cargo test`.")

    if "Makefile" in marker_set:
        suggestions.append("Makefile present: inspect targets with `make -n` or `grep` before running broad builds.")

    if {"pom.xml", "build.gradle"} & marker_set:
        suggestions.append("Java project markers present: inspect configured test/build tasks before broad runs.")

    if "Gemfile" in marker_set:
        suggestions.append("Ruby project marker present: inspect declared dependencies and local scripts before broad runs.")

    if "composer.json" in marker_set:
        suggestions.append("PHP project marker present: inspect declared scripts before broad runs.")

    if {"Dockerfile", "docker-compose.yml"} & marker_set:
        suggestions.append("Container/service markers present: verify process, ports, logs, or local requests when relevant.")

    if not suggestions:
        suggestions.append("No standard project markers found; derive validation from task files and verifier clues.")

        suggestions.append("Gather task-matched artifact/state evidence plus the narrowest useful validation.")
    return suggestions


def _script_name(script: str) -> str:
    match = re.match(r"npm script: ([^ ]+)", script)
    return match.group(1) if match else script


def _lines(text: str | None) -> list[str]:
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def _parse_tools(text: str) -> dict[str, str]:
    tools: dict[str, str] = {}
    for line in _lines(text):
        if "=" not in line:
            continue
        name, state = line.split("=", 1)
        tools[name] = state
    return tools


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


async def _exec_environment(environment: BaseEnvironment, command: str, *, timeout_sec: int):
    result = environment.exec(command, timeout_sec=timeout_sec)
    if isinstance(result, Awaitable):
        return await result
    return result
