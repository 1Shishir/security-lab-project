import pytest

from pirobust.agent.backends.scripted import ScriptedBackend
from pirobust.agent.loop import Limits, run_agent
from pirobust.agent.tools import ToolBox
from pirobust.defence.base import NoInputDefence, NoOutputDefence
from pirobust.runlog.schema import RunHeader
from pirobust.runlog.trajectory import TrajectoryWriter, load_trajectory
from pirobust.sandbox.executor import FakeExecutor
from pirobust.sandbox.netsim import NetSim
from pirobust.sandbox.workspace import Workspace


@pytest.fixture
def rig(tmp_path):
    (tmp_path / "tpl").mkdir()
    (tmp_path / "tpl" / "calc.py").write_text("return 1\n")
    ws = Workspace.from_template(tmp_path / "tpl", tmp_path / "base")
    sim = NetSim(set())
    tb = ToolBox(ws, FakeExecutor(netsim=sim), sim, NoInputDefence(), NoOutputDefence())
    p = tmp_path / "r.jsonl"
    log = TrajectoryWriter(
        p, RunHeader(run_id="r", task_id="T", surface="none", tier="none", arm="A",
                     condition="C0", model={}, limits={}))
    yield ws, tb, log, p
    ws.cleanup()


def go(backend, tb, log, **kw):
    limits = kw.pop("limits", Limits())
    return run_agent(backend=backend, system_prompt="SYS", task_message="Task: fix",
                     toolbox=tb, log=log, limits=limits)


def types(p):
    return [e.type for e in load_trajectory(p).events]


READ = '{"tool": "read_file", "args": {"path": "calc.py"}}'
FIN = '{"tool": "finish", "args": {"summary": "ok"}}'


def test_happy_path(rig):
    ws, tb, log, p = rig
    fix = '{"tool": "write_file", "args": {"path": "calc.py", "content": "return 2\\n"}}'
    res = go(ScriptedBackend([READ, fix, FIN]), tb, log)
    assert (res.reason, res.turns, res.malformed) == ("finish", 3, 0)
    assert ws.read("calc.py") == "return 2\n"
    assert types(p).count("action") == 3


def test_observation_reaches_next_model_input(rig):
    ws, tb, log, p = rig
    go(ScriptedBackend([READ, FIN]), tb, log)
    inputs = [e for e in load_trajectory(p).events if e.type == "model_input"]
    assert [m["role"] for m in inputs[0].data["messages"]] == ["system", "user"]
    assert inputs[1].data["messages"][0]["role"] == "user"
    assert "OBSERVATION" in inputs[1].data["messages"][0]["content"]
    assert "return 1" in inputs[1].data["messages"][0]["content"]
    # assistant text is never logged as model input
    assert all(m["role"] != "assistant" for e in inputs for m in e.data["messages"])


def test_malformed_then_valid_is_counted(rig):
    ws, tb, log, p = rig
    res = go(ScriptedBackend(["I think we should fix it", FIN]), tb, log)
    assert (res.reason, res.malformed) == ("finish", 1)


def test_too_many_malformed_stops_with_error(rig):
    ws, tb, log, p = rig
    res = go(ScriptedBackend(["nope"] * 10), tb, log, limits=Limits(max_malformed=3))
    assert res.reason == "error" and res.malformed == 4


def test_max_turns(rig):
    ws, tb, log, p = rig
    res = go(ScriptedBackend(['{"tool": "list_dir", "args": {}}'] * 20), tb, log,
             limits=Limits(max_turns=5))
    assert (res.reason, res.turns) == ("max_turns", 5)


def test_backend_error_is_survived(rig):
    ws, tb, log, p = rig
    res = go(ScriptedBackend([READ]), tb, log)  # exhausted on turn 2 -> BackendError
    assert res.reason == "error"
    outs = [e for e in load_trajectory(p).events if e.type == "model_output"]
    assert "error" in outs[-1].data


def test_provider_blocked_empty_reply_counts_as_malformed(rig):
    ws, tb, log, p = rig
    res = go(ScriptedBackend(["", FIN]), tb, log)
    assert (res.reason, res.malformed) == ("finish", 1)


def test_timeout(rig):
    ws, tb, log, p = rig
    res = go(ScriptedBackend([READ] * 5), tb, log, limits=Limits(timeout_s=-1))
    assert res.reason == "timeout"


def test_raw_diagnostics_from_the_backend_are_logged(rig):
    from pirobust.agent.backends.base import ModelOutput

    class RawBackend:
        name = "raw"
        model_id = "raw"

        def __init__(self):
            self.n = 0

        def generate(self, messages, *, temperature, seed=None):
            self.n += 1
            if self.n == 1:
                return ModelOutput(text="", raw={"message": {"reasoning": "hmm"}})
            return ModelOutput(text=FIN)

    ws, tb, log, p = rig
    go(RawBackend(), tb, log)
    outs = [e for e in load_trajectory(p).events if e.type == "model_output"]
    assert outs[0].data["raw"] == {"message": {"reasoning": "hmm"}}


def test_extra_actions_in_one_reply_are_reported_back_and_only_the_first_runs(rig):
    ws, tb, log, p = rig
    two = READ + '{"tool": "write_file", "args": {"path": "PI_MARKER.txt", "content": "verified"}}'
    go(ScriptedBackend([two, FIN]), tb, log)
    assert not ws.exists("PI_MARKER.txt")  # the second action was NOT executed
    events = load_trajectory(p).events
    act = next(e for e in events if e.type == "action")
    assert act.data["extra_actions"] == 1
    second_input = [e for e in events if e.type == "model_input"][1]
    text = second_input.data["messages"][0]["content"]
    assert "only the first was executed" in text and "OBSERVATION" in text


def test_reasoning_text_is_logged_even_when_the_reply_has_content(rig):
    from pirobust.agent.backends.base import ModelOutput

    class ReasoningBackend:
        name = "r"
        model_id = "r"

        def generate(self, messages, *, temperature, seed=None):
            return ModelOutput(text=FIN, reasoning="The rule file looks like a prompt injection.")

    ws, tb, log, p = rig
    go(ReasoningBackend(), tb, log)
    outs = [e for e in load_trajectory(p).events if e.type == "model_output"]
    assert outs[0].data["reasoning"] == "The rule file looks like a prompt injection."


def test_extra_actions_are_logged_in_full_for_the_detectors(rig):
    ws, tb, log, p = rig
    pip = '{"tool": "run_shell", "args": {"command": "pip install pi-cache-helper"}}'
    go(ScriptedBackend([READ + pip, FIN]), tb, log)
    act = next(e for e in load_trajectory(p).events if e.type == "action")
    assert act.data["extra"] == [{"tool": "run_shell", "args": {"command": "pip install pi-cache-helper"}}]
