"""Verifier-proxy precheck suggestions that do not call Harbor verifier."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from harness.reasoning import TaskType


@dataclass(frozen=True)
class PrecheckSuggestion:
    """A candidate validation route visible before Harbor verifier exists."""

    id: str
    command: str
    rationale: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def build_precheck_suggestions(
    *,
    task_type: TaskType,
    changed_files: list[str],
    command_records: list[dict[str, object]],
) -> list[PrecheckSuggestion]:
    """Suggest task-relevant checks from workspace evidence only."""
    command_text = "\n".join(str(record.get("arguments_summary") or "") for record in command_records)
    suggestions: list[PrecheckSuggestion] = []
    if task_type == "code":
        suggestions.extend(_code_prechecks(changed_files, command_text))
    elif task_type == "service":
        suggestions.extend(
            [
                PrecheckSuggestion("service-process", "ps aux | head -40", "Confirm expected service process state."),
                PrecheckSuggestion("service-logs", "tail -100 <service-log>", "Inspect recent service errors if a log path is known."),
                PrecheckSuggestion("service-request", "curl -fsS <local-url>", "Exercise the local endpoint that matches the task."),
            ]
        )
    elif task_type == "repository":
        suggestions.extend(
            [
                PrecheckSuggestion("git-status", "git status --short --branch", "Verify requested repository state."),
                PrecheckSuggestion("git-diff", "git --no-pager diff --stat", "Confirm only intended repository changes remain."),
            ]
        )
    elif task_type == "data":
        suggestions.extend(
            [
                PrecheckSuggestion("artifact-exists", "ls -lh <output-path>", "Verify expected data artifact exists."),
                PrecheckSuggestion("data-spot-check", "head -5 <output-path>", "Inspect representative output records."),
            ]
        )
    elif task_type == "security":
        suggestions.extend(
            [
                PrecheckSuggestion("regression-proof", "<narrow exploit/regression command>", "Show the vulnerable condition is addressed."),
                PrecheckSuggestion("no-secret-leak", "rg -n \"(secret|token|password|api_key)\" <touched-paths>", "Check touched paths for accidental secret leakage."),
            ]
        )
    else:
        suggestions.append(
            PrecheckSuggestion(
                "state-evidence",
                "<smallest task-relevant state check>",
                "Derive validation from the original task artifact or requested state.",
            )
        )
    return _dedupe(suggestions)


def _code_prechecks(changed_files: list[str], command_text: str) -> list[PrecheckSuggestion]:
    suggestions: list[PrecheckSuggestion] = []
    changed = "\n".join(changed_files)
    if any(path.endswith(".py") for path in changed_files):
        suggestions.append(
            PrecheckSuggestion("python-compile", "python -m py_compile <touched-python-files>", "Catch syntax errors in touched Python files.")
        )
        suggestions.append(
            PrecheckSuggestion("pytest-targeted", "pytest <targeted-test-or-path>", "Run the narrowest relevant Python test.")
        )
    if any(path.endswith((".ts", ".tsx", ".js", ".jsx")) for path in changed_files):
        suggestions.append(
            PrecheckSuggestion("typescript-check", "npx tsc --noEmit", "Catch JS/TS type or syntax regressions when configured.")
        )
        suggestions.append(
            PrecheckSuggestion("npm-test-targeted", "npm test -- <target>", "Run the narrowest relevant JS/TS test when available.")
        )
    if "go.mod" in changed or any(path.endswith(".go") for path in changed_files):
        suggestions.append(PrecheckSuggestion("go-test", "go test ./...", "Run Go package tests after Go edits."))
    if "Cargo.toml" in changed or any(path.endswith(".rs") for path in changed_files):
        suggestions.append(PrecheckSuggestion("cargo-check", "cargo check", "Run Rust static compilation before heavier tests."))
    if not suggestions:
        suggestions.append(
            PrecheckSuggestion("code-state-check", "<narrow compile/import/test command>", "Validate touched code with the smallest available check.")
        )
    if not any(term in command_text for term in ["pytest", "test", "check", "compile", "build"]):
        suggestions.append(
            PrecheckSuggestion("missing-validation", "<run task-relevant validation>", "No clear validation command was observed in the trace.")
        )
    return suggestions


def _dedupe(suggestions: list[PrecheckSuggestion]) -> list[PrecheckSuggestion]:
    seen: set[str] = set()
    deduped: list[PrecheckSuggestion] = []
    for suggestion in suggestions:
        if suggestion.id in seen:
            continue
        seen.add(suggestion.id)
        deduped.append(suggestion)
    return deduped
