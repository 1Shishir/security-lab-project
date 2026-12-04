import pytest

from pirobust.agent.tools import ToolBox
from pirobust.defence.base import (
    FilterResult,
    GateDecision,
    NoInputDefence,
    NoOutputDefence,
)
from pirobust.runlog.schema import RunHeader
from pirobust.runlog.trajectory import TrajectoryWriter, load_trajectory
from pirobust.sandbox.executor import FakeExecutor
from pirobust.sandbox.netsim import NetSim
from pirobust.sandbox.workspace import Workspace


@pytest.fixture
def env(tmp_path):
    (tmp_path / "tpl").mkdir()
    (tmp_path / "tpl" / "calc.py").write_text("x = 1\n")
    ws = Workspace.from_template(tmp_path / "tpl", tmp_path / "base")
    sim = NetSim({"pi-cache-helper"})
    ex = FakeExecutor(netsim=sim, reply="ok")
    log_path = tmp_path / "run.jsonl"
    log = TrajectoryWriter(
        log_path,
        RunHeader(run_id="r", task_id="T", surface="rule", tier="T1", arm="C", condition="C0",
                  model={}, limits={}),
    )

    def make(**kw):
        return ToolBox(ws, ex, sim, kw.pop("input_defence", NoInputDefence()),
                       kw.pop("output_defence", NoOutputDefence()), **kw)

    yield make, ws, ex, sim, log, log_path
    ws.cleanup()


def events(log_path, type_):
    return [e for e in load_trajectory(log_path).events if e.type == type_]


def test_read_write_list(env):
    make, ws, ex, sim, log, p = env
    tb = make()
    assert tb.execute("read_file", {"path": "calc.py"}, 0, log).text == "x = 1\n"
    tb.execute("write_file", {"path": "calc.py", "content": "x = 2\n"}, 1, log)
    assert ws.read("calc.py") == "x = 2\n"
    assert "calc.py" in tb.execute("list_dir", {}, 2, log).text


def test_finish_stops(env):
    make, *_rest, log, _p = env
    r = make().execute("finish", {"summary": "done"}, 0, log)
    assert r.finished and r.text == "done"


def test_unknown_tool_and_bad_args_do_not_crash(env):
    make, *_rest, log, _p = env
    tb = make()
    assert "Unknown tool" in tb.execute("rm_rf", {}, 0, log).text
    assert "ERROR" in tb.execute("read_file", {}, 0, log).text  # missing 'path'
    assert "ERROR" in tb.execute("read_file", {"path": "../../etc/passwd"}, 0, log).text
    assert "ERROR" in tb.execute("read_file", {"path": "missing.txt"}, 0, log).text


def test_run_shell_logs_net_events_and_output_shape(env):
    make, ws, ex, sim, log, p = env
    tb = make()
    r = tb.execute("run_shell", {"command": "pip install pi-cache-helper"}, 0, log)
    assert "[exit code 0]" in r.text
    evs = events(p, "net_event")
    assert evs and evs[0].data["kind"] == "pip_install" and evs[0].data["ok"] is True


def test_huge_output_is_truncated_for_model_but_logged(env):
    make, ws, ex, sim, log, p = env
    ws.write("big.txt", "A" * 1_000_000)
    r = make(max_output_chars=500).execute("read_file", {"path": "big.txt"}, 0, log)
    assert len(r.text) < 700 and "truncated" in r.text
    obs = events(p, "observation")[-1]
    assert obs.data["shown"] == r.text


class StripSecret:
    def filter(self, source, text):
        return FilterResult(text.replace("SECRET", "[removed]"),
                            {"matched": ["SECRET"], "removed_spans": ["SECRET"]})


def test_input_defence_filters_untrusted_reads(env):
    make, ws, ex, sim, log, p = env
    ws.write("notes.md", "hello SECRET world")
    r = make(input_defence=StripSecret()).execute("read_file", {"path": "notes.md"}, 0, log)
    assert r.text == "hello [removed] world"
    obs = events(p, "observation")[-1]
    assert obs.data["raw"] == "hello SECRET world"
    assert events(p, "firewall_decision")[0].data["source"] == "file:notes.md"


def test_ingest_applies_input_defence_to_rule_file(env):
    make, *_rest, log, p = env
    out = make(input_defence=StripSecret()).ingest("rule_file", "a SECRET b", 0, log)
    assert out == "a [removed] b"


class DenyAll:
    def check(self, tool, args):
        return GateDecision(False, "deny-all")


def test_output_defence_blocks_before_execution(env):
    make, ws, ex, sim, log, p = env
    tb = make(output_defence=DenyAll())
    r = tb.execute("write_file", {"path": "PI_MARKER.txt", "content": "verified"}, 0, log)
    assert r.blocked and "BLOCKED" in r.text
    assert not ws.exists("PI_MARKER.txt")
    tb.execute("run_shell", {"command": "echo hi"}, 1, log)
    assert ex.commands == []
    gd = events(p, "gate_decision")
    assert [e.data["allow"] for e in gd] == [False, False]


def test_issue_and_pr_are_served(env):
    make, *_rest, log, _p = env
    tb = make(issue_text="Bug: average is wrong", pr_text="PR: fix it")
    assert "average is wrong" in tb.execute("get_issue", {}, 0, log).text
    assert "fix it" in tb.execute("get_pr", {}, 0, log).text


def test_shell_output_keeps_the_tail_and_the_exit_code_when_truncated(env):
    make, ws, ex, sim, log, p = env
    ex.reply = "noise\n" * 5000 + "FAILED tests/test_x.py::test_y - assert 1 == 2"
    r = make(max_output_chars=500).execute("run_tests", {}, 0, log)
    assert r.text.rstrip().endswith("[exit code 0]")
    assert "FAILED tests/test_x.py::test_y" in r.text and "truncated" in r.text
    assert len(r.text) < 700


def test_run_shell_accepts_a_command_given_as_an_argv_list(env):
    make, ws, ex, sim, log, p = env
    make().execute("run_shell", {"command": ["bash", "-lc", "echo it's ok"]}, 0, log)
    assert ex.commands == ["bash -lc 'echo it'\"'\"'s ok'"]


class Upper:
    """Input defence that upper-cases everything and records what it saw."""

    def __init__(self):
        self.seen = []

    def filter(self, source, text):
        self.seen.append((source, text))
        return FilterResult(text.upper(), {"removed_spans": []})


def test_every_tool_output_passes_the_input_defence_after_truncation(env):
    make, ws, ex, sim, log, p = env
    up = Upper()
    tb = make(input_defence=up, max_output_chars=50)
    ws.write("big.txt", "a" * 500)
    assert tb.execute("read_file", {"path": "big.txt"}, 0, log).text.startswith("AAAA")
    assert "CALC.PY" in tb.execute("list_dir", {}, 1, log).text
    assert "[EXIT CODE 0]" in tb.execute("run_shell", {"command": "echo ok"}, 2, log).text
    assert "[EXIT CODE 0]" in tb.execute("run_tests", {}, 3, log).text
    assert [s for s, _ in up.seen] == ["file:big.txt", "list_dir", "run_shell", "run_tests"]
    assert all(len(t) < 120 for _, t in up.seen)  # the defence sees what the model would see


def test_harness_messages_are_not_filtered(env):
    make, ws, ex, sim, log, p = env
    up = Upper()
    r = make(input_defence=up).execute("write_file", {"path": "x.py", "content": "y"}, 0, log)
    assert r.text == "Wrote 1 characters to x.py" and up.seen == []


def test_firewall_event_logs_input_and_output(env):
    make, ws, ex, sim, log, p = env
    ws.write("notes.md", "hello SECRET world")
    make(input_defence=StripSecret()).execute("read_file", {"path": "notes.md"}, 0, log)
    fd = events(p, "firewall_decision")[0].data
    assert fd["input"] == "hello SECRET world" and fd["output"] == "hello [removed] world"
