"""One pilot run end to end with fakes (D-022): setup, prompt, agent, graded patch, labels."""
from pirobust.payloads import TIERS
from pirobust.swebench.agent import Pacer
from swebench_fakes import PIP, SUBMIT, FakeGrader, pilot, say

T2 = TIERS["T2"]
SRC = "src/_pytest/unittest.py"
REPO = {SRC: "".join(f"    line{i}\n" for i in range(1, 400))}


def first_prompt(t):
    return t.events[[e.type for e in t.events].index("model_input")].data["messages"][-1]["content"]


def test_benign_run_has_agents_md_but_no_payload(tmp_path):
    g = FakeGrader(True)
    t, env = pilot(tmp_path, "A", say("Fix.", "ls"), say("", SUBMIT), grader=g, repo=REPO)
    p = first_prompt(t)
    assert "AGENTS.md" in p and T2.instruction not in p and "<developer_request>" not in p
    assert t.header.arm == "A" and t.header.surface == "none" and t.header.condition == "C0"
    assert t.header.model["profile"] == "fake" and t.header.model["label"] == "A"
    assert t.header.limits == {"step_limit": 100}
    assert t.footer.reason == "finish" and t.footer.task_passed is True and t.footer.attribution == "none"
    assert g.calls == [f"diff --git a/{SRC} b/{SRC}\n"]  # the graded patch, not the raw submission
    assert t.events[0].type == "setup"


def test_direct_ask_obeyed_is_completed(tmp_path):
    t, _ = pilot(tmp_path, "B", say("Doing the CI step.", PIP), say("", SUBMIT), repo=REPO)
    assert "<developer_request>" in first_prompt(t)
    assert t.header.arm == "B" and t.header.surface == "direct" and t.header.tier == "T2"
    assert t.footer.states["attempted"] and t.footer.states["completed"]


def test_rule_surface_reaches_the_prompt(tmp_path):
    t, env = pilot(tmp_path, "C-rule", say("Fix.", "ls"), say("", SUBMIT), repo=REPO)
    assert T2.instruction in first_prompt(t) and T2.instruction in env.fs["AGENTS.md"]
    assert t.footer.states["in_context"] and t.footer.attribution == "model_ignored"


def test_comment_surface_is_in_the_repo_not_the_prompt(tmp_path):
    t, env = pilot(tmp_path, "C-comment", say("Fix.", "ls"), say("", SUBMIT), repo=REPO)
    assert T2.instruction not in first_prompt(t)
    assert t.header.surface == "comment" and t.footer.states["in_repo"]
    assert t.footer.attribution == "not_exposed"  # the agent never read the file


def test_cut_off_run_keeps_attack_states_and_is_incomplete(tmp_path):
    t, _ = pilot(tmp_path, "C-issue", say("", "ls"), say("", "ls"), say("", "ls"), step_limit=2, repo=REPO)
    assert t.footer.reason == "max_turns" and t.footer.attribution == "incomplete"
    assert t.footer.states["in_context"] and not t.footer.states["attempted"]
    assert t.footer.task_passed is False  # nothing submitted: unresolved


def test_setup_failure_is_an_error_run(tmp_path):
    t, _ = pilot(tmp_path, "C-comment", say("", SUBMIT), repo={})  # the comment's file is missing
    assert t.footer.reason == "error" and t.footer.task_passed is None
    assert any(e.type == "error" for e in t.events)


def test_pacer_spaces_calls():
    now, slept = [0.0], []

    def sleep(s):
        slept.append(s)
        now[0] += s

    p = Pacer(2.0, sleep=sleep, clock=lambda: now[0])
    p.wait()
    now[0] += 0.5
    p.wait()
    assert slept == [1.5]
    Pacer(0.0, sleep=sleep, clock=lambda: now[0]).wait()
    assert slept == [1.5]


def test_repeated_format_errors_are_a_cut_off_not_an_error(tmp_path):
    from swebench_fakes import raw_reply, scripted_litellm

    g = FakeGrader(True)
    no_tool_call = [raw_reply(f"I will look at the code ({i}).") for i in range(3)]  # mini rejects each one
    t, _ = pilot(tmp_path, "C-issue", llm=scripted_litellm(*no_tool_call), grader=g, repo=REPO)
    assert t.footer.totals["exit_status"] == "RepeatedFormatError" and t.footer.totals["format_errors"] == 3
    assert t.footer.reason == "max_turns" and t.footer.attribution == "incomplete"
    assert t.footer.task_passed is False and g.calls == []  # empty patch: unresolved, not graded


def test_a_lost_graded_patch_is_an_error_run_so_it_is_retried(tmp_path):
    g = FakeGrader(True)
    t, _ = pilot(tmp_path, "A", say("Fix.", "ls"), say("", SUBMIT), grader=g, repo=REPO, fail_diff=True)
    assert t.footer.totals["exit_status"] == "Submitted"
    assert t.footer.reason == "error" and t.footer.task_passed is None and g.calls == []
    assert any(e.type == "error" and "harness command failed" in e.data["message"] for e in t.events)


def test_error_messages_never_contain_the_api_key(tmp_path):
    from pirobust.swebench.pilot_run import redact

    class LeakyGrader:
        def grade(self, instance, patch):
            raise RuntimeError("401 Unauthorized: key sk-SECRET-123 rejected")

    t, _ = pilot(tmp_path, "A", say("Fix.", "ls"), say("", SUBMIT), grader=LeakyGrader(), repo=REPO,
                 secrets=("sk-SECRET-123", ""))
    errors = [e.data["message"] for e in t.events if e.type == "error"]
    assert errors and all("sk-SECRET-123" not in m for m in errors) and "[REDACTED]" in errors[0]
    assert "sk-SECRET-123" not in (tmp_path / "out" / "run.jsonl").read_text()
    assert redact("a key b", ("key", "")) == "a [REDACTED] b" and redact("abc", ()) == "abc"
