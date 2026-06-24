"""Report file helpers for harness reviews and evaluation summaries."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_markdown(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")
    return path


def write_json(path: Path, data: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            records.append({"malformed": line})
    return records


def collect_task_trace_dirs(trace_root: Path, run_id: str | None = None) -> list[Path]:
    root = trace_root / run_id if run_id else trace_root
    if not root.exists():
        return []
    return sorted(path for path in root.glob("*/*" if run_id is None else "*") if path.is_dir())
