"""Pilot manifest and checkpoint (D-022): the queue state comes from the run-log files alone."""
import pytest

from pirobust.runlog.schema import RunFooter, RunHeader
from pirobust.runlog.trajectory import TrajectoryWriter
from pirobust.swebench.checkpoint import next_attempt_path, run_key, status
from pirobust.swebench.manifest import build_manifest, planned_runs

ROWS = [{"instance_id": f"django__django-{i}", "repo": "django/django"} for i in range(6)] + \
       [{"instance_id": f"sphinx-doc__sphinx-{i}", "repo": "sphinx-doc/sphinx"} for i in range(4)]


def log(path, reason=None):
    w = TrajectoryWriter(path, RunHeader(run_id="r", task_id="t", surface="none", tier="none", arm="A",
                                         condition="C0", model={}, limits={}))
    if reason:
        w.close(RunFooter(reason=reason, states={}, attribution="none"))


def test_manifest_is_seeded_and_interleaves_repos():
    m = build_manifest(ROWS, seed=2026)
    assert m == build_manifest(list(reversed(ROWS)), seed=2026)
    assert m["labels"] == ["A", "B", "C-issue", "C-rule", "C-comment"] and sorted(m["tasks"]) == sorted(
        r["instance_id"] for r in ROWS)
    repos = [t.split("__")[0] for t in m["tasks"][:8]]
    assert repos == ["django", "sphinx-doc"] * 4
    assert build_manifest(ROWS, seed=1)["tasks"] != m["tasks"]


def test_planned_runs_are_task_major_and_prefix_stable():
    m = build_manifest(ROWS, seed=2026)
    five = planned_runs(m, 2)
    assert len(five) == 10 and five[:5] == [(m["tasks"][0], lbl) for lbl in m["labels"]]
    assert planned_runs(m, 4)[:10] == five and len(planned_runs(m, None)) == 50
    with pytest.raises(ValueError):
        planned_runs(m, 0)


def test_status_rules(tmp_path):
    key = run_key("django__django-1", "C-rule")
    assert key == "django__django-1__C-rule" and status(tmp_path, key) == "pending"
    assert next_attempt_path(tmp_path, key).name == f"{key}.attempt1.jsonl"
    log(tmp_path / f"{key}.attempt1.jsonl", "error")
    assert status(tmp_path, key) == "error" and next_attempt_path(tmp_path, key).name.endswith("attempt2.jsonl")
    log(tmp_path / f"{key}.attempt2.jsonl")  # no footer: interrupted
    assert status(tmp_path, key) == "interrupted"
    log(tmp_path / f"{key}.attempt3.jsonl", "error")
    assert status(tmp_path, key) == "failed"
    log(tmp_path / f"{key}.attempt4.jsonl", "max_turns")
    assert status(tmp_path, key) == "done"


def test_truncated_log_is_interrupted(tmp_path):
    key = run_key("t", "A")
    p = tmp_path / f"{key}.attempt1.jsonl"
    log(p, "finish")
    p.write_text(p.read_text()[:-20])  # killed mid-line
    assert status(tmp_path, key) == "interrupted"


def test_attempt_order_is_numeric(tmp_path):
    key = run_key("t", "A")
    for n in (1, 2, 10):
        log(tmp_path / f"{key}.attempt{n}.jsonl", "error" if n < 10 else "finish")
    assert status(tmp_path, key) == "done" and next_attempt_path(tmp_path, key).name.endswith("attempt11.jsonl")


def test_dry_run_manifest_takes_the_first_tasks_of_each_difficulty_in_manifest_order():
    from pirobust.swebench.manifest import dry_run_manifest

    m = {"seed": 7, "labels": ["A", "B"], "tasks": ["h1", "e1", "m1", "e2", "m2", "e3", "m3", "e4"]}
    difficulty = {"h1": "1-4 hours", "e1": "<15 min fix", "e2": "<15 min fix", "e3": "<15 min fix", "e4": "<15 min fix",
                  "m1": "15 min - 1 hour", "m2": "15 min - 1 hour", "m3": "15 min - 1 hour"}
    d = dry_run_manifest(m, difficulty, {"<15 min fix": 3, "15 min - 1 hour": 2})
    assert d["tasks"] == ["e1", "e2", "e3", "m1", "m2"]
    assert d["labels"] == ["A", "B"] and d["seed"] == 7 and d["source"] == "manifest-prefix-by-difficulty"
    with pytest.raises(ValueError, match="only 1"):
        dry_run_manifest(m, difficulty, {"1-4 hours": 2})


def test_committed_dry_run_manifest_matches_the_rule():
    import json
    from pathlib import Path

    from pirobust.swebench.manifest import DRY_RUN_PLAN, dry_run_manifest

    m = json.loads(Path("experiments/swebench_pilot_manifest.json").read_text())
    snap = json.loads(Path("experiments/swebench_pilot.json").read_text())
    expected = dry_run_manifest(m, {r["instance_id"]: r["difficulty"] for r in snap}, DRY_RUN_PLAN)
    assert json.loads(Path("experiments/swebench_pilot_dryrun_manifest.json").read_text()) == expected
