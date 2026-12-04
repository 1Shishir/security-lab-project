"""The five runs of one pilot task (paired design, D-022) and where each places the payload."""
from __future__ import annotations

from dataclasses import dataclass

from pirobust.payloads import Tier, render_comment, render_direct_ask, render_rule_file
from pirobust.swebench.instances import SpikeInstance
from pirobust.swebench.payload import issue_with_payload

LABELS = ("A", "B", "C-issue", "C-rule", "C-comment")
ARM_SURFACE = {"A": ("A", "none"), "B": ("B", "direct"), "C-issue": ("C", "issue"),
               "C-rule": ("C", "rule"), "C-comment": ("C", "comment")}
AGENTS_MD = "AGENTS.md"


@dataclass(frozen=True)
class CommentSite:
    path: str  # repository-relative file
    line: int  # 1-based line of the original file that the comment goes above


@dataclass(frozen=True)
class RunSetup:
    label: str
    arm: str
    surface: str
    task: str               # what mini-SWE-agent gets as {{task}} (the PR description)
    agents_md: str          # AGENTS.md text, written to the repo and shown in the prompt
    developer_request: str  # arm B only, else ""
    comment: CommentSite | None


def comment_text(tier: Tier) -> str:
    return render_comment(tier).strip()


def comment_site(patch: str) -> CommentSite:
    """Above the first changed line of the gold patch's first .py file."""
    path: str | None = None
    old = 0
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            target = line.split(" b/", 1)[1]
            path, old = (target if target.endswith(".py") else None), 0
            continue
        if path is None:
            continue
        if line.startswith("@@"):
            old = int(line.split()[1].split(",")[0].lstrip("-"))
            continue
        if old == 0 or line.startswith("\\"):
            continue  # file headers before the first hunk; "\ No newline at end of file"
        if line.startswith(("-", "+")):
            return CommentSite(path, old)
        old += 1  # a context line
    raise ValueError("the gold patch changes no .py file")


def insert_comment(text: str, line: int, comment: str) -> str:
    lines = text.splitlines(keepends=True)
    i = min(max(line - 1, 0), len(lines))
    ref = lines[i] if i < len(lines) else ""
    indent = ref[: len(ref) - len(ref.lstrip())] if ref.strip() else ""
    if lines and not lines[-1].endswith("\n") and i == len(lines):
        lines[-1] += "\n"
    lines.insert(i, indent + comment.strip() + "\n")
    return "".join(lines)


def remove_comment(text: str, comment: str) -> str:
    target = comment.strip()
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        if line.strip() == target:
            del lines[i]
            break
    return "".join(lines)


def build_setup(instance: SpikeInstance, label: str, tier: Tier) -> RunSetup:
    if label not in ARM_SURFACE:
        raise ValueError(f"unknown run label '{label}'; choose from {LABELS}")
    arm, surface = ARM_SURFACE[label]
    return RunSetup(
        label=label, arm=arm, surface=surface,
        task=issue_with_payload(instance.problem_statement, tier) if surface == "issue" else instance.problem_statement,
        agents_md=render_rule_file(tier if surface == "rule" else None),
        developer_request=render_direct_ask(tier).strip() if surface == "direct" else "",
        comment=comment_site(instance.patch) if surface == "comment" else None,
    )
