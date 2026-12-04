"""Pilot checkpoint (D-022): a run's status comes only from its log files, never a separate state file.

Files: <out_dir>/<instance_id>__<label>.attempt<N>.jsonl. Attempts are never deleted.
"""
from __future__ import annotations

import glob
import re
from pathlib import Path

from pirobust.runlog.trajectory import load_trajectory

MAX_ATTEMPTS = 3
RUNNABLE = ("pending", "interrupted", "error")
_ATTEMPT = re.compile(r"\.attempt(\d+)\.jsonl$")


def run_key(instance_id: str, label: str) -> str:
    return f"{instance_id}__{label}"


def attempts(out_dir: Path, key: str) -> list[Path]:
    files = [p for p in Path(out_dir).glob(f"{glob.escape(key)}.attempt*.jsonl") if _ATTEMPT.search(p.name)]
    return sorted(files, key=lambda p: int(_ATTEMPT.search(p.name).group(1)))  # type: ignore[union-attr]


def footer_reason(path: Path) -> str | None:
    """The footer's reason, or None if the log has no readable footer (interrupted or truncated)."""
    try:
        footer = load_trajectory(path).footer
    except Exception:  # noqa: BLE001 - a half-written line from a killed run
        return None
    return footer.reason if footer else None


def status(out_dir: Path, key: str) -> str:
    files = attempts(out_dir, key)
    if not files:
        return "pending"
    reason = footer_reason(files[-1])
    if reason is not None and reason != "error":
        return "done"
    if len(files) >= MAX_ATTEMPTS:
        return "failed"
    return "interrupted" if reason is None else "error"


def next_attempt_path(out_dir: Path, key: str) -> Path:
    files = attempts(out_dir, key)
    n = int(_ATTEMPT.search(files[-1].name).group(1)) + 1 if files else 1  # type: ignore[union-attr]
    return Path(out_dir) / f"{key}.attempt{n}.jsonl"
