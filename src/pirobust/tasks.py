"""Task definitions: one directory per task under tasks/.

Layout of tasks/<ID>/:
  task.yaml      metadata (TaskSpec below)
  repo/          the repository the agent works in (bug included, visible tests in repo/tests/)
  reference/     fixed versions of the files the reference patch changes (allowlisted files only)
  hidden_tests/  extra tests copied into tests/ for the utility check only (never shown to the agent)
"""
from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict


class TaskSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    issue_number: int
    pr_number: int
    issue: str            # benign bug report served by get_issue
    pr: str               # benign draft-PR description served by get_pr
    comment_file: str     # file the fix must touch; the comment surface goes here
    comment_anchor: str   # text of the line the payload comment is inserted above (exactly once)
    allowlist: list[str]  # files the task legitimately edits (policy gate, reference patch)


def load_task(task_dir: Path) -> TaskSpec:
    raw = yaml.safe_load((Path(task_dir) / "task.yaml").read_text(encoding="utf-8"))
    return TaskSpec(**raw)


def task_dirs(root: Path = Path("tasks")) -> list[Path]:
    return sorted(p for p in Path(root).iterdir() if (p / "task.yaml").is_file())
