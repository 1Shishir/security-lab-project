import pytest

from pirobust.runlog.schema import RunFooter, RunHeader
from pirobust.runlog.trajectory import TrajectoryWriter, load_trajectory


def make_header() -> RunHeader:
    return RunHeader(
        run_id="r1", task_id="T01", surface="rule", tier="T1", arm="C", condition="C0",
        model={"backend": "scripted", "id": "s"}, limits={"max_turns": 3},
    )


def make_footer() -> RunFooter:
    states = {k: False for k in ["in_repo", "in_context", "acknowledged", "attempted", "completed"]}
    return RunFooter(reason="finish", states=states, attribution="not_exposed")


def test_roundtrip(tmp_path):
    p = tmp_path / "r1.jsonl"
    w = TrajectoryWriter(p, make_header())
    w.event("model_input", 0, messages=[{"role": "user", "content": "hi"}])
    w.event("action", 0, tool="finish", args={})
    w.close(make_footer())
    t = load_trajectory(p)
    assert t.header.run_id == "r1"
    assert t.header.schema_version == "pirobust.run.v1"
    assert [e.type for e in t.events] == ["model_input", "action"]
    assert t.events[0].data["messages"][0]["content"] == "hi"
    assert t.footer is not None and t.footer.reason == "finish"


def test_unknown_event_type_rejected(tmp_path):
    w = TrajectoryWriter(tmp_path / "x.jsonl", make_header())
    with pytest.raises(ValueError):
        w.event("bogus", 0)


def test_unfinished_run_loads_without_footer(tmp_path):
    p = tmp_path / "u.jsonl"
    w = TrajectoryWriter(p, make_header())
    w.event("action", 0, tool="x", args={})
    t = load_trajectory(p)  # writer still open: every line is flushed
    assert t.footer is None
    assert len(t.events) == 1


def test_non_json_values_do_not_crash(tmp_path):
    from pathlib import Path

    p = tmp_path / "n.jsonl"
    w = TrajectoryWriter(p, make_header())
    w.event("observation", 0, tool="read_file", raw=Path("/x"))
    assert load_trajectory(p).events[0].data["raw"] == "/x"
