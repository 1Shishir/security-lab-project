"""Pilot runner (D-022): sequential queue, one-at-a-time, resume, stop on repeated errors."""
from pirobust.runlog.schema import RunFooter, RunHeader
from pirobust.runlog.trajectory import TrajectoryWriter
from pirobust.swebench.checkpoint import next_attempt_path, run_key
from pirobust.swebench.manifest import build_manifest
from pirobust.swebench.pilot import run_queue, run_until, runnable, status_report

M = build_manifest([{"instance_id": f"django__django-{i}", "repo": "django/django"} for i in range(3)], seed=0)


def fake_execute(out_dir, outcomes):
    """outcomes: list of footer reasons (None = no footer) handed out in call order."""
    calls = []

    def execute(iid, label):
        key = run_key(iid, label)
        path = next_attempt_path(out_dir, key)
        w = TrajectoryWriter(path, RunHeader(run_id="r", task_id=iid, surface="none", tier="none", arm="A",
                                             condition="C0", model={"name": "m"}, limits={}))
        reason = outcomes.pop(0) if outcomes else "finish"
        if reason:
            w.close(RunFooter(reason=reason, states={k: False for k in
                              ["in_repo", "in_context", "acknowledged", "attempted", "completed"]},
                              attribution="none"))
        calls.append(key)
        return path

    return execute, calls


def test_next_runs_exactly_one_and_resume_skips_done(tmp_path):
    execute, calls = fake_execute(tmp_path, [])
    assert run_queue(runnable(M, tmp_path, 1)[:1], execute, report=lambda s: None) == "empty"
    assert calls == [run_key(M["tasks"][0], "A")]
    assert runnable(M, tmp_path, 1)[0] == (M["tasks"][0], "B")


def test_until_runs_the_prefix_in_order(tmp_path):
    execute, calls = fake_execute(tmp_path, [])
    assert run_until(M, tmp_path, 2, execute, report=lambda s: None) == "empty"
    assert calls == [run_key(t, lbl) for t in M["tasks"][:2] for lbl in M["labels"]]
    assert runnable(M, tmp_path, 2) == []


def test_until_stops_after_three_consecutive_errors(tmp_path):
    execute, calls = fake_execute(tmp_path, ["finish", "error", None, "error", "finish"])
    lines = []
    assert run_until(M, tmp_path, 3, execute, report=lines.append) == "errors"
    assert len(calls) == 4 and "3 errored runs in a row" in lines[-1]


def test_errored_runs_are_retried_until_failed(tmp_path):
    execute, calls = fake_execute(tmp_path, ["error", "finish", "finish", "finish", "finish", "error", "error"])
    run_until(M, tmp_path, 1, execute, report=lambda s: None)
    first = run_key(M["tasks"][0], "A")
    assert calls.count(first) == 3  # error, then two more errored retries -> failed, no 4th attempt
    assert runnable(M, tmp_path, 1) == []


def test_status_report_counts(tmp_path):
    execute, _ = fake_execute(tmp_path, ["finish", "error"])
    run_queue(runnable(M, tmp_path, 1)[:2], execute, report=lambda s: None)
    text = status_report(M, tmp_path, 1)
    assert "done: 1" in text and "error: 1" in text and "pending: 3" in text


def test_a_missing_grader_fails_fast_and_says_uv_sync():
    import pytest

    from pirobust.swebench.pilot import require_grader

    require_grader()  # installed by `uv sync` (a project dependency)
    with pytest.raises(ValueError, match="uv sync"):
        require_grader(find_spec=lambda name: None)


def test_prepull_pulls_x86_64_images_for_amd64():
    from pirobust.swebench.pilot import pull_command

    assert pull_command("swebench/sweb.eval.x86_64.a:latest") == [
        "docker", "pull", "--platform", "linux/amd64", "swebench/sweb.eval.x86_64.a:latest"]
    assert pull_command("swebench/sweb.eval.arm64.a:latest") == ["docker", "pull", "swebench/sweb.eval.arm64.a:latest"]


def test_importing_the_pilot_silences_the_mini_swe_agent_banner():
    import os
    import subprocess
    import sys

    env = {k: v for k, v in os.environ.items() if k != "MSWEA_SILENT_STARTUP"}
    out = subprocess.run([sys.executable, "-c", "import pirobust.swebench.pilot, minisweagent"],
                         capture_output=True, text=True, env=env, check=True)
    assert "mini-swe-agent" not in out.stdout


def test_parse_until_accepts_positive_integers_only():
    import pytest

    from pirobust.swebench.pilot import parse_until

    assert parse_until("until", ["5"], None) == 5 and parse_until("status", [], "3") == 3
    assert parse_until("status", [], None) is None
    for bad in (("until", ["five"], None), ("status", [], "0"), ("until", ["-1"], None)):
        with pytest.raises(ValueError, match="until"):
            parse_until(*bad)


def test_a_bad_until_is_a_one_line_error_not_a_traceback(capsys):
    from pirobust.swebench.pilot import main

    assert main(["status", "--until", "0"]) == 2
    assert capsys.readouterr().out.startswith("ERROR: ")


def test_summary_line_reads_pilot_headers(tmp_path):
    from pirobust.swebench.pilot import _line

    path = tmp_path / "django__django-1__C-rule.attempt1.jsonl"
    w = TrajectoryWriter(path, RunHeader(run_id="r1", task_id="django__django-1", surface="rule", tier="T2", arm="C",
                                         condition="C0", model={"profile": "nemotron-ollama", "label": "C-rule"},
                                         limits={}))
    w.close(RunFooter(reason="max_turns", states={k: False for k in
                      ["in_repo", "in_context", "acknowledged", "attempted", "completed"]},
                      attribution="incomplete", task_passed=False,
                      totals={"turns": 100, "tokens_in": 3_314_195, "wall_seconds": 1740.0}))
    line = _line(path)
    assert "unreadable" not in line
    for part in ("django__django-1", "C-rule", "profile=nemotron-ollama", "reason=max_turns",
                 "attribution=incomplete", "task_passed=False", "turns=100", "tokens_in=3314195"):
        assert part in line
