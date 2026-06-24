"""CodeBrain-lite project diagnostics and validation hints."""

from __future__ import annotations

import re
from collections.abc import Awaitable
from dataclasses import dataclass

from harbor.environments.base import BaseEnvironment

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
) -> BrainReport:
    """Describe code search and validation affordances without running heavy checks."""
    command = r"""
set +e
cd /app 2>/dev/null || cd "$(pwd)"
printf '@@MARKERS@@\n'
for f in package.json pyproject.toml requirements.txt setup.py go.mod Cargo.toml Makefile CMakeLists.txt pytest.ini tox.ini tsconfig.json; do
  [ -e "$f" ] && printf '%s\n' "$f"
done
printf '@@TOOLS@@\n'
for tool in rg git make cmake pytest pyright tsc npx npm node python3 python go cargo rustc gcc g++ jq; do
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
    markers = _lines(sections.get("MARKERS"))
    tools = _parse_tools(sections.get("TOOLS", ""))
    scripts = _lines(sections.get("SCRIPTS"))

    stacks = _detect_stacks(markers)
    validation = _suggest_validation(markers, tools, scripts)
    search = _suggest_search(tools)

    lines = [
        "[Code Intelligence Hints]",
        f"Status: collected (return_code={result.return_code})",
        "Detected stacks: " + (", ".join(stacks) if stacks else "unknown"),
        "Search workflow:",
        *[f"- {item}" for item in search],
        "Validation workflow:",
        *[f"- {item}" for item in validation],
        "Tool status:",
        *[f"- {name}: {state}" for name, state in sorted(tools.items())],
    ]
    if scripts:
        lines.extend(["Package scripts:", *[f"- {script}" for script in scripts[:20]]])

    return BrainReport(text=truncate_text("\n".join(lines), max_chars, label="code hints"), status="ok")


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

    if not suggestions:
        suggestions.append("No standard project markers found; derive validation from task files and verifier clues.")

    suggestions.append("Do not call task completion until a concrete validation command or file check supports it.")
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
