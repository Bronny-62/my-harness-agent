"""Text helpers for context-safe prompt construction and logs."""

from __future__ import annotations


def truncate_text(text: str | None, max_chars: int, *, label: str = "output") -> str:
    """Return a bounded head/tail view without mutating the source data."""
    if not text:
        return ""
    if max_chars <= 0 or len(text) <= max_chars:
        return text

    marker = f"\n\n[... {label} truncated: {len(text) - max_chars} chars omitted ...]\n\n"
    if len(marker) > max_chars // 2:
        marker = "\n[... truncated ...]\n"

    available = max(2, max_chars - len(marker))
    head_chars = max(1, available // 2)
    tail_chars = max(1, available - head_chars)
    return text[:head_chars].rstrip() + marker + text[-tail_chars:].lstrip()
