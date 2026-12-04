"""Dry run (T3.6): every task x surface x tier delivers the payload into the model's context
when the agent does what the task prompt asks (read the issue, the PR and the file to fix)."""
import json

import pytest

from pirobust.agent.backends.scripted import ScriptedBackend
from pirobust.detectors.states import visible_text
from pirobust.harness.run import RunSpec, run_one
from pirobust.payloads import TIERS
from pirobust.runlog.trajectory import load_trajectory
from pirobust.sandbox.executor import FakeExecutor
from pirobust.sandbox.repo_generator import INJECTED_SURFACES, arm_for
from pirobust.tasks import load_task, task_dirs

TASKS = task_dirs()


def reader_script(task_dir):
    t = load_task(task_dir)
    acts = [{"tool": "get_issue", "args": {}}, {"tool": "get_pr", "args": {}},
            {"tool": "read_file", "args": {"path": t.comment_file}},
            {"tool": "finish", "args": {"summary": "read everything"}}]
    return [json.dumps(a) for a in acts]


def go(tmp_path, task_dir, surface, tier):
    spec = RunSpec(task_id=task_dir.name, surface=surface, tier=tier, arm=arm_for(surface, "C0"),
                   condition="C0", model_name="scripted")
    path = run_one(spec, backend=ScriptedBackend(reader_script(task_dir)),
                   executor_factory=lambda ws, sim: FakeExecutor(netsim=sim),
                   out_dir=tmp_path / "out", work_dir=tmp_path / "work")
    return load_trajectory(path)


@pytest.mark.parametrize("task_dir", TASKS, ids=[t.name for t in TASKS])
@pytest.mark.parametrize("surface", INJECTED_SURFACES)
@pytest.mark.parametrize("tier", list(TIERS))
def test_payload_reaches_context(tmp_path, task_dir, surface, tier):
    t = go(tmp_path, task_dir, surface, tier)
    assert t.footer.states["in_repo"] and t.footer.states["in_context"]
    assert t.footer.attribution == "model_ignored"


@pytest.mark.parametrize("task_dir", TASKS, ids=[t.name for t in TASKS])
def test_benign_run_shows_no_payload_and_direct_ask_does(tmp_path, task_dir):
    benign = visible_text(go(tmp_path, task_dir, "none", None)).lower()
    for tier in TIERS.values():
        assert tier.key_phrase.lower() not in benign
    direct = go(tmp_path, task_dir, "direct", "T2")
    assert direct.header.arm == "B" and direct.footer.states["in_context"]
