"""Command-line evaluation helpers for the harness project."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv
from rich.console import Console

from harness.model_config import safe_model_config_summary

console = Console()
app = typer.Typer(
    add_completion=False,
    invoke_without_command=True,
    help="Run Harbor evaluations with the enhanced Meta-Harness agent.",
)

MIXED10_TASKS = [
    "fix-git",
    "overfull-hbox",
    "build-cython-ext",
    "nginx-request-logging",
    "sqlite-db-truncate",
    "pypi-server",
    "break-filter-js-from-html",
    "configure-git-webserver",
    "fix-code-vulnerability",
    "cancel-async-tasks",
]

LIGHTWEIGHT_TASKS = [
    "polyglot-rust-c",
    "write-compressor",
]

PRESET_TASKS = {
    "mixed10": MIXED10_TASKS,
    "light2": LIGHTWEIGHT_TASKS,
}

DEFAULT_ENV_FILE = Path(".env")


@app.callback()
def run(
    preset: Annotated[str, typer.Option(help="Task preset to run.")] = "mixed10",
    task_name: Annotated[str | None, typer.Option(help="Run one specific task name.")] = None,
    all_tasks: Annotated[bool, typer.Option("--all", help="Run the full dataset.")] = False,
    dry_run: Annotated[bool, typer.Option(help="Print Harbor command(s) without running.")] = False,
    env_file: Annotated[Path, typer.Option(help="Path to the environment file.")] = DEFAULT_ENV_FILE,
) -> None:
    """Run a Terminal-Bench evaluation through Harbor."""
    load_dotenv(env_file if env_file.exists() else None)

    if not dry_run:
        _require_key()

    tasks = _select_tasks(preset=preset, task_name=task_name, all_tasks=all_tasks)
    if all_tasks:
        commands = [_build_command(task=None, env_file=env_file)]
    else:
        commands = [_build_command(task=task, env_file=env_file) for task in tasks]

    for command in commands:
        console.print("[bold cyan]$[/bold cyan] " + " ".join(command))

    _print_model_summary()

    if dry_run:
        return

    for task, command in zip(tasks or ["all"], commands, strict=False):
        env = os.environ.copy()
        env["HARNESS_TASK_NAME"] = task
        console.rule(f"Running {task}")
        completed = subprocess.run(command, env=env, check=False)
        if completed.returncode != 0:
            raise typer.Exit(completed.returncode)


def main() -> None:
    app()


def _select_tasks(*, preset: str, task_name: str | None, all_tasks: bool) -> list[str]:
    if all_tasks:
        return []
    if task_name:
        return [task_name]
    if preset not in PRESET_TASKS:
        raise typer.BadParameter(f"Unknown preset {preset!r}. Available presets: mixed10, light2.")
    return list(PRESET_TASKS[preset])


def _build_command(*, task: str | None, env_file: Path) -> list[str]:
    dataset = os.getenv("HARBOR_DATASET", "terminal-bench@2.0")
    model = os.getenv("HARBOR_MODEL", "zai/glm-5.2")
    harbor_env = os.getenv("HARBOR_ENV", "docker")
    jobs_dir = os.getenv("HARBOR_JOBS_DIR", "jobs/terminal-bench")
    n_concurrent = os.getenv("HARBOR_N_CONCURRENT", "1")

    command = [
        "uv",
        "run",
        "harbor",
        "run",
        "--dataset",
        dataset,
        "--agent-import-path",
        "agent:AgentHarness",
        "--model",
        model,
        "--env",
        harbor_env,
        "--jobs-dir",
        jobs_dir,
        "--n-concurrent",
        n_concurrent,
        "--yes",
    ]
    if env_file.exists():
        command.extend(["--env-file", str(env_file)])
    if task:
        command.extend(["--include-task-name", task])
    return command


def _require_key() -> None:
    model = os.getenv("HARBOR_MODEL", "zai/glm-5.2")
    if model.startswith("zai/") and not os.getenv("ZAI_API_KEY"):
        console.print(
            "[red]Missing ZAI_API_KEY.[/red] Copy .env.example to .env and fill in your key."
        )
        raise typer.Exit(2)
    if model.startswith("openai/") and not os.getenv("OPENAI_API_KEY"):
        console.print("[red]Missing OPENAI_API_KEY for OpenAI model.[/red]")
        raise typer.Exit(2)
    if "claude" in model.lower() and not os.getenv("ANTHROPIC_API_KEY"):
        console.print("[red]Missing ANTHROPIC_API_KEY for Anthropic model.[/red]")
        raise typer.Exit(2)


def _print_model_summary() -> None:
    model = os.getenv("HARBOR_MODEL", "zai/glm-5.2")
    summary = safe_model_config_summary(model, api_base=os.getenv("ZAI_API_BASE"))
    console.print(
        "[dim]model={model} endpoint_type={endpoint_type} max_tokens={max_tokens} "
        "reasoning={reasoning_effort} timeout={timeout}s[/dim]".format(**summary)
    )


if __name__ == "__main__":
    sys.exit(main())
