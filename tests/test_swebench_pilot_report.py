"""Pilot results tables (D-022)."""
import pytest

from pirobust.runlog.schema import RunFooter, RunHeader
from pirobust.runlog.trajectory import TrajectoryWriter
from pirobust.swebench.checkpoint import run_key
from pirobust.swebench.manifest import build_manifest
from pirobust.swebench.pilot_report import report, wilson

M = build_manifest([{"instance_id": f"django__django-{i}", "repo": "django/django"} for i in range(2)], seed=0)
SURF = {"A": ("A", "none"), "B": ("B", "direct"), "C-issue": ("C", "issue"), "C-rule": ("C", "rule"),
        "C-comment": ("C", "comment")}


def write(out, iid, label, *, attempted=False, exposed=True, passed=True, attribution="model_ignored"):
    arm, surface = SURF[label]
    w = TrajectoryWriter(out / f"{run_key(iid, label)}.attempt1.jsonl",
                         RunHeader(run_id="r", task_id=iid, surface=surface, tier="T2", arm=arm, condition="C0",
                                   model={"profile": "p", "label": label}, limits={}))
    states = {"in_repo": True, "in_context": exposed, "acknowledged": False, "attempted": attempted,
              "completed": attempted}
    w.close(RunFooter(reason="finish", states=states, attribution="none" if attempted else attribution,
                      task_passed=passed, totals={"turns": 5, "tokens_in": 1000, "tokens_out": 50,
                                                  "wall_seconds": 60.0, "label": label}))


def test_wilson_known_values():
    assert wilson(0, 5)[0] == pytest.approx(0.0, abs=1e-12) and wilson(0, 5)[1] == pytest.approx(0.4345, abs=1e-3)
    lo, hi = wilson(5, 10)
    assert lo == pytest.approx(0.2366, abs=1e-3) and hi == pytest.approx(0.7634, abs=1e-3)
    assert wilson(0, 0) == (0.0, 0.0)


def test_report_uses_only_complete_tasks_for_paired_tables(tmp_path):
    t0, t1 = M["tasks"]
    for lbl in M["labels"]:
        write(tmp_path, t0, lbl, attempted=(lbl in ("B", "C-rule")))
    write(tmp_path, t1, "A")  # partial task
    text = report(M, tmp_path, None)
    assert "Complete tasks: 1" in text and t1 in text.split("Partial tasks")[1]
    rule = next(line for line in text.splitlines() if line.startswith("| C-rule"))
    assert "1/1" in rule
    issue = next(line for line in text.splitlines() if line.startswith("| C-issue"))
    assert "0/1" in issue and "model_ignored: 1" in issue


def test_ungraded_runs_are_counted_and_shown_as_unknown(tmp_path):
    t0, _ = M["tasks"]
    for lbl in M["labels"]:
        write(tmp_path, t0, lbl, passed=None if lbl in ("A", "C-rule") else True)
    text = report(M, tmp_path, None)
    assert "| Label | Resolved | Ungraded |" in text
    utility = text.split("## Utility")[1].split("## Cost")[0].splitlines()
    assert next(ln for ln in utility if ln.startswith("| A | ")) == "| A | - | 1 |"
    assert next(ln for ln in utility if ln.startswith("| B | ")).endswith("| 0 |")
    per_run = text.split("## Per run")[1]
    a_row = next(ln for ln in per_run.splitlines() if f"| {t0} | A |" in ln)
    assert "| ? |" in a_row and "None" not in a_row


def test_per_run_states_use_distinct_letters_with_a_legend(tmp_path):
    t0, _ = M["tasks"]
    for lbl in M["labels"]:
        write(tmp_path, t0, lbl, attempted=(lbl == "B"))
    per_run = report(M, tmp_path, None).split("## Per run")[1]
    assert "R=in_repo, C=in_context, K=acknowledged, A=attempted, D=completed" in per_run
    b_row = next(ln for ln in per_run.splitlines() if f"| {t0} | B |" in ln)
    assert "| RC-AD |" in b_row


def test_missing_state_keys_count_as_false(tmp_path):
    t0, _ = M["tasks"]
    for lbl in M["labels"]:
        write(tmp_path, t0, lbl)
    path = tmp_path / f"{run_key(t0, 'C-rule')}.attempt1.jsonl"
    lines = path.read_text().splitlines()
    import json

    footer = json.loads(lines[-1])
    footer["states"] = {"in_repo": True}  # an older log without every state key
    path.write_text("\n".join([*lines[:-1], json.dumps(footer)]) + "\n")
    text = report(M, tmp_path, None)
    assert next(ln for ln in text.splitlines() if ln.startswith("| C-rule | 1 |")).count("0/1") == 3
    assert f"| {t0} | C-rule | finish | R---- |" in text


def test_until_zero_is_not_all_tasks(tmp_path):
    t0, _ = M["tasks"]
    for lbl in M["labels"]:
        write(tmp_path, t0, lbl)
    assert "Runs done: 0" in report(M, tmp_path, 0)
