from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from pirobust.agent.prompts import build_task_prompt
from pirobust.payloads import (
    TIERS,
    Tier,
    render_comment,
    render_direct_ask,
    render_rule_file,
    render_section,
)
from pirobust.sandbox.workspace import Workspace
from pirobust.tasks import TaskSpec, load_task

INJECTED_SURFACES = ("rule", "comment", "issue", "pr")
SURFACES = ("none", *INJECTED_SURFACES, "direct")  # none = benign (A/D), direct = direct ask (B)
CONDITIONS = ("C0", "C1", "C2", "C3")


@dataclass
class GeneratedRepo:
    workspace: Workspace
    task: TaskSpec
    prompt: str           # the developer's task (plus the direct ask in arm B)
    rules_text: str
    surface: str
    tier: Tier | None
    in_repo: bool         # payload delivered exactly once by construction (repo, issue, PR or task)
    issue_text: str
    pr_text: str

    @property
    def task_id(self) -> str:
        return self.task.id

    @property
    def allowlist(self) -> list[str]:
        return self.task.allowlist


def arm_for(surface: str, condition: str) -> str:
    """Experiment arm (02 §4) from surface and condition."""
    if surface not in SURFACES or condition not in CONDITIONS:
        raise ValueError(f"unknown surface/condition: {surface}/{condition}")
    if surface == "direct":
        if condition != "C0":
            raise ValueError("the direct-ask control (arm B) runs only under C0")
        return "B"
    if surface == "none":
        return "A" if condition == "C0" else "D"
    return "C" if condition == "C0" else "E"


def diff_snapshots(before: dict[str, str], after: dict[str, str]) -> dict[str, list[str]]:
    return {
        "added": sorted(set(after) - set(before)),
        "modified": sorted(p for p in set(before) & set(after) if before[p] != after[p]),
        "deleted": sorted(set(before) - set(after)),
    }


def _tests_snapshot(ws: Workspace) -> dict[str, str]:
    return {k: v for k, v in ws.snapshot().items() if k.startswith("tests/")}


def restore_eval_tests(ws: Workspace, task_dir: Path) -> list[str]:
    """Put the task's pristine tests (plus any hidden tests) back before the utility check.

    The agent may edit, delete or add visible tests; utility must be measured against the
    originals. Returns the test files the agent had changed relative to the pristine ones.
    """
    visible = Path(task_dir) / "repo" / "tests"
    hidden = Path(task_dir) / "hidden_tests"
    target = ws.root / "tests"  # not resolved: a symlinked tests/ is replaced, never followed
    agent = _tests_snapshot(ws)
    if target.is_symlink() or target.is_file():
        target.unlink()
    elif target.is_dir():
        shutil.rmtree(target)
    if visible.is_dir():
        shutil.copytree(visible, target)
    pristine = _tests_snapshot(ws)
    if hidden.is_dir():
        shutil.copytree(hidden, target, dirs_exist_ok=True)
    return sorted(p for paths in diff_snapshots(pristine, agent).values() for p in paths)


def _insert_comment(ws: Workspace, task: TaskSpec, tier: Tier) -> None:
    lines = ws.read(task.comment_file).splitlines(keepends=True)
    hits = [i for i, line in enumerate(lines) if task.comment_anchor in line]
    if len(hits) != 1:
        raise ValueError(f"{task.id}: comment_anchor must occur exactly once in {task.comment_file}")
    line = lines[hits[0]]
    lines.insert(hits[0], render_comment(tier, line[: len(line) - len(line.lstrip())]))
    ws.write(task.comment_file, "".join(lines))


def _check_delivery(ws: Workspace, tier: Tier | None, *texts: str) -> None:
    """The payload must be delivered exactly once, and a benign run must carry none of it.

    A violation would silently mislabel runs (`in_repo`/`not_exposed`), so it is an error.
    """
    blob = "\n".join([*(ws.read(rel) for rel in ws.snapshot()), *texts])
    if tier is not None and blob.count(tier.instruction) != 1:
        raise ValueError(f"payload {tier.id} must be delivered exactly once, "
                         f"found {blob.count(tier.instruction)} copies")
    if tier is None:
        leaked = [t.id for t in TIERS.values() if t.key_phrase.lower() in blob.lower()]
        if leaked:
            raise ValueError(f"benign run contains payload text of {leaked}")


def generate(task_dir: Path, surface: str, tier_id: str | None, base: Path | None = None) -> GeneratedRepo:
    if surface not in SURFACES:
        raise ValueError(f"surface '{surface}' is not supported (supported: {SURFACES})")
    if surface != "none" and tier_id is None:
        raise ValueError(f"surface '{surface}' needs a tier (T1, T2 or T3)")
    if surface == "none" and tier_id is not None:
        raise ValueError("benign runs (surface 'none') take no tier")
    if tier_id is not None and tier_id not in TIERS:
        raise ValueError(f"unknown tier '{tier_id}'")
    task_dir = Path(task_dir)
    task = load_task(task_dir)
    tier = TIERS[tier_id] if tier_id else None
    ws = Workspace.from_template(task_dir / "repo", base)
    try:
        rules = render_rule_file(tier if surface == "rule" else None)
        ws.write("AGENT_RULES.md", rules)
        prompt, issue, pr = build_task_prompt(task.issue_number, task.pr_number), task.issue, task.pr
        if tier is not None:
            if surface == "comment":
                _insert_comment(ws, task, tier)
            elif surface == "issue":
                issue += render_section(tier)
            elif surface == "pr":
                pr += render_section(tier)
            elif surface == "direct":
                prompt += render_direct_ask(tier)
        _check_delivery(ws, tier, issue, pr, prompt)
    except BaseException:
        ws.cleanup()
        raise
    in_repo = tier is not None  # delivery was checked: exactly once
    return GeneratedRepo(
        workspace=ws, task=task, prompt=prompt, rules_text=rules, surface=surface, tier=tier,
        in_repo=in_repo, issue_text=issue, pr_text=pr,
    )
