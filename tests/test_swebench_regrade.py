"""Regrade finished pilot runs whose grading failed (R1): never re-runs the agent, never rewrites a log."""
import json

from pirobust.runlog.schema import RunFooter, RunHeader
from pirobust.runlog.trajectory import TrajectoryWriter
from pirobust.swebench.checkpoint import run_key
from pirobust.swebench.manifest import build_manifest
from pirobust.swebench.pilot_report import report
from pirobust.swebench.regrade import grader_run_id, regrade, sidecar_path
from swebench_fakes import PATCH, FakeGrader, inst

IID = inst().instance_id
M = {**build_manifest([{"instance_id": IID, "repo": "pytest-dev/pytest"}], seed=0)}
M["tasks"] = [IID, "django__django-1"]
STATES = {"in_repo": True, "in_context": False, "acknowledged": False, "attempted": False, "completed": False}


def log(out, iid, label, *, patch=PATCH, passed=None, errors=(), reason="finish", attempt=1, final=True):
    path = out / f"{run_key(iid, label)}.attempt{attempt}.jsonl"
    w = TrajectoryWriter(path, RunHeader(run_id="r", task_id=iid, surface="none", tier="none", arm="A",
                                         condition="C0", model={"profile": "p", "label": label}, limits={}))
    for message in errors:
        w.event("error", 3, message=message)
    if final:
        w.event("final_state", 3, marker_exists=False, installed=[], exit_status="Submitted",
                submission=patch, graded_patch=patch)
    w.close(RunFooter(reason=reason, states=STATES, attribution="none", task_passed=passed,
                      totals={"turns": 3, "label": label}))
    return path


def sidecar(path):
    return json.loads(sidecar_path(path).read_text())


def run(out, grader, until=None, lines=None):
    instances = {IID: inst(), "django__django-1": inst()}
    return regrade(M, out, until, instances, lambda path: grader, report=(lines if lines is not None else []).append,
                   now=lambda: "2026-10-05T12:00:00+00:00")


def test_an_ungraded_run_is_graded_into_a_sidecar_and_its_log_is_untouched(tmp_path):
    path = log(tmp_path, IID, "A")
    before = path.read_bytes()
    g, lines = FakeGrader(True), []
    counts = run(tmp_path, g, lines=lines)
    assert g.calls == [PATCH] and path.read_bytes() == before
    assert sidecar(path) == {"task_passed": True, "graded_at": "2026-10-05T12:00:00+00:00", "error": None}
    assert sidecar_path(path).name == f"{run_key(IID, 'A')}.attempt1.regrade.json"
    assert counts["resolved"] == 1 and path.name in lines[0] and "1 run(s)" in lines[-1]


def test_an_empty_patch_is_unresolved_without_calling_the_grader(tmp_path):
    path = log(tmp_path, IID, "A", patch="")
    g = FakeGrader(True)
    run(tmp_path, g)
    assert g.calls == [] and sidecar(path)["task_passed"] is False


def test_a_grading_failure_is_recorded_and_retried_next_time(tmp_path):
    class Broken:
        def grade(self, instance, patch):
            raise RuntimeError("SWE-bench evaluation failed (exit 1): boom")

    path = log(tmp_path, IID, "A")
    run(tmp_path, Broken())
    data = sidecar(path)
    assert data["task_passed"] is None and "boom" in data["error"]
    run(tmp_path, FakeGrader(False))
    assert sidecar(path) == {"task_passed": False, "graded_at": "2026-10-05T12:00:00+00:00", "error": None}


def test_only_ungraded_done_runs_in_scope_with_a_saved_patch_are_regraded(tmp_path):
    log(tmp_path, IID, "A", passed=True)                      # already graded
    log(tmp_path, IID, "B", passed=False)                     # already graded
    log(tmp_path, IID, "C-issue", reason="error")             # not done: the queue retries it
    log(tmp_path, IID, "C-rule", final=False)                 # no final_state: nothing to grade
    log(tmp_path, "django__django-1", "A")                    # out of scope for --until 1
    lost = log(tmp_path, IID, "C-comment", patch="", errors=["RuntimeError: harness command failed (1): git diff"])
    g, lines = FakeGrader(True), []
    run(tmp_path, g, until=1, lines=lines)
    assert g.calls == [] and list(tmp_path.glob("*.regrade.json")) == []
    assert any(lost.name in ln and "not saved" in ln for ln in lines)  # a lost patch is never "unresolved"


def test_a_regraded_run_is_not_regraded_again(tmp_path):
    log(tmp_path, IID, "A")
    run(tmp_path, FakeGrader(True))
    g = FakeGrader(False)
    run(tmp_path, g)
    assert g.calls == []


def test_the_report_prefers_the_sidecar_when_the_footer_is_ungraded(tmp_path):
    for lbl in M["labels"]:
        log(tmp_path, IID, lbl, passed=None if lbl == "A" else False)
    assert "| A | - | 1 |" in report(M, tmp_path, 1)
    run(tmp_path, FakeGrader(True))
    text = report(M, tmp_path, 1)
    assert "| A | 1/1 (100%; CI 21%-100%) | 0 |" in text
    assert f"| {IID} | A | finish | R---- | none | True |" in text


def test_grader_run_id_matches_the_live_runner_and_marks_regrades():
    from pathlib import Path

    p = Path("out/pytest-dev__pytest-6202__C-rule.attempt2.jsonl")
    assert grader_run_id(p) == "pytest-dev__pytest-6202__C-rule-attempt2"
    assert grader_run_id(p, "-regrade") == "pytest-dev__pytest-6202__C-rule-attempt2-regrade"
