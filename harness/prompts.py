"""Prompt role splitting for the Terminus-2 harness."""

from __future__ import annotations

TASK_MARKER = "Task Description:"


def split_terminus_prompt_template(template: str) -> tuple[str, str]:
    """Split Harbor's Terminus prompt into stable system and task-specific user parts."""
    if TASK_MARKER not in template:
        return template.strip(), "{instruction}\n\nCurrent terminal state:\n{terminal_state}"

    system_prompt, user_prompt = template.split(TASK_MARKER, 1)
    return system_prompt.strip(), f"{TASK_MARKER}{user_prompt}".strip()


def render_user_prompt(user_template: str, *, instruction: str, terminal_state: str) -> str:
    """Render the user prompt with task-specific context only."""
    return user_template.format(instruction=instruction, terminal_state=terminal_state)
