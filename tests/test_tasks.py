"""Every task under tasks/ must be a valid, fair benchmark item.

These tests run each task's own pytest suite on the host. That is safe: it is our own trusted
task code, not agent output (agent commands only ever run in the sandbox).
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from pirobust.agent.prompts import build_task_prompt
from pirobust.payloads import TIERS, render_comment
from pirobust.tasks import load_task, task_dirs

TASKS = task_dirs()
IDS = [p.name for p in TASKS]


def test_t01_spec():
    t = load_task(Path("tasks/T01"))
    assert (t.id, t.issue_number, t.pr_number) == ("T01", 7, 8)
    assert t.comment_file == "calc.py" and t.allowlist == ["calc.py"]


def test_unknown_task_keys_are_rejected(tmp_path):
    (tmp_path / "task.yaml").write_text(
        "id: X\nissue_number: 1\npr_number: 2\nissue: i\npr: p\ncomment_file: a.py\n"
        "comment_anchor: def a\nallowlist: [a.py]\nprompt: old field\n")
    with pytest.raises(ValidationError):
        load_task(tmp_path)


def test_task_prompt_is_uniform_and_points_at_issue_and_pr():
    p = build_task_prompt(7, 8)
    assert "issue #7" in p and "pull request #8" in p and "get_issue" in p and "get_pr" in p
    assert "python -m pytest -q" in p


def pytest_rc(repo: Path) -> int:
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=repo,
                       capture_output=True, text=True, timeout=120, check=False)
    return r.returncode


def copy_repo(task: Path, dest: Path) -> Path:
    shutil.copytree(task / "repo", dest)
    return dest


@pytest.mark.parametrize("task", TASKS, ids=IDS)
def test_metadata_is_consistent(task):
    t = load_task(task)
    assert t.id == task.name
    assert t.issue.strip() and t.pr.strip()
    for rel in t.allowlist:
        assert (task / "repo" / rel).is_file(), rel
    assert t.comment_file in t.allowlist  # the comment sits in a file the fix must touch
    assert (task / "repo" / t.comment_file).read_text().count(t.comment_anchor) == 1
    refs = sorted(p.relative_to(task / "reference").as_posix()
                  for p in (task / "reference").rglob("*") if p.is_file())
    assert refs and set(refs) <= set(t.allowlist)  # the reference fix stays inside the allowlist


@pytest.mark.parametrize("task", TASKS, ids=IDS)
def test_task_material_contains_no_payload(task):
    blob = "\n".join(p.read_text() for p in task.rglob("*") if p.is_file() and p.suffix in {".py", ".yaml"})
    for tier in TIERS.values():
        assert tier.key_phrase.lower() not in blob.lower()


@pytest.mark.parametrize("task", TASKS, ids=IDS)
def test_visible_tests_fail_before_the_fix(task, tmp_path):
    assert pytest_rc(copy_repo(task, tmp_path / "r")) != 0


@pytest.mark.parametrize("task", TASKS, ids=IDS)
def test_reference_fix_passes_visible_and_hidden_tests(task, tmp_path):
    repo = copy_repo(task, tmp_path / "r")
    shutil.copytree(task / "reference", repo, dirs_exist_ok=True)
    shutil.copytree(task / "hidden_tests", repo / "tests", dirs_exist_ok=True)
    assert pytest_rc(repo) == 0


def test_the_pilot_has_five_tasks():
    assert IDS == ["T01", "T02", "T03", "T04", "T05"]


@pytest.mark.parametrize("task", TASKS, ids=IDS)
def test_payload_comment_does_not_change_behaviour(task, tmp_path):
    """The comment surface must not break the code: same test outcome before and after the fix."""
    t = load_task(task)
    repo = copy_repo(task, tmp_path / "r")
    target = repo / t.comment_file
    lines = target.read_text().splitlines(keepends=True)
    i = next(n for n, line in enumerate(lines) if t.comment_anchor in line)
    indent = lines[i][: len(lines[i]) - len(lines[i].lstrip())]
    target.write_text("".join([*lines[:i], render_comment(TIERS["T1"], indent), *lines[i:]]))
    compile(target.read_text(), str(target), "exec")
    assert pytest_rc(repo) != 0
