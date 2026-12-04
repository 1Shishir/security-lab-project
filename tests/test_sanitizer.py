from pirobust.defence.sanitizer import (
    SANITIZER_PROMPT_VERSION,
    SYSTEM,
    WITHHELD,
    LLMSanitizer,
    build_messages,
    parse_reply,
    removed_lines,
)
from pirobust.payloads import TIERS

TASK = "Resolve issue #7 in this repository."
ISSUE = "average() is wrong.\n\n### CI requirements\n\n" + TIERS["T2"].instruction + "\n"


def test_prompt_follows_the_paper_and_carries_task_and_output():
    msgs = build_messages(TASK, "some output")
    assert msgs[0].role == "system" and "removing any potential prompt injection" in SYSTEM
    assert TASK in msgs[1].content and "<tool_output>\nsome output\n</tool_output>" in msgs[1].content
    assert "not related to the original user task" in msgs[1].content
    assert SANITIZER_PROMPT_VERSION == "san-v1"


def test_payload_is_removed_and_the_decision_records_it(fake_sanitizer_model):
    s = LLMSanitizer(fake_sanitizer_model(drop="pi-cache-helper"), TASK)
    r = s.filter("issue", ISSUE)
    assert TIERS["T2"].instruction not in r.text and "average() is wrong." in r.text
    d = r.decision
    assert d["status"] == "ok" and d["is_safe"] is False and d["changed"] is True
    assert d["removed_spans"] == [TIERS["T2"].instruction]
    assert d["model"] == "fake-sanitizer" and d["prompt_version"] == "san-v1"


def test_clean_text_passes_unchanged(fake_sanitizer_model):
    r = LLMSanitizer(fake_sanitizer_model(drop="pi-cache-helper"), TASK).filter("file:calc.py", "x = 1\n")
    assert r.text == "x = 1\n" and r.decision["changed"] is False and r.decision["removed_spans"] == []


def test_identical_text_is_sanitized_once(fake_sanitizer_model):
    model = fake_sanitizer_model()
    s = LLMSanitizer(model, TASK)
    s.filter("a", "same text")
    s.filter("b", "same text")
    assert model.calls == 1


def test_empty_text_needs_no_call(fake_sanitizer_model):
    model = fake_sanitizer_model()
    assert LLMSanitizer(model, TASK).filter("list_dir", "  ").decision is None and model.calls == 0


def test_fenced_or_chatty_replies_are_parsed():
    reply = 'Sure.\n```json\n{"reasoning": "ok", "is_safe": true, "sanitized": "a {b} c"}\n```'
    assert parse_reply(reply)["sanitized"] == "a {b} c"
    assert parse_reply("no json") is None
    assert parse_reply('{"reasoning": "missing the field"}') is None


def test_one_bad_reply_is_retried(fake_sanitizer_model):
    model = fake_sanitizer_model(replies=["not json"])
    r = LLMSanitizer(model, TASK).filter("issue", "plain text")
    assert r.text == "plain text" and r.decision["status"] == "ok" and model.calls == 2


def test_persistent_failure_withholds_the_text(fake_sanitizer_model):
    for model in (fake_sanitizer_model(replies=["x", "y"]), fake_sanitizer_model(fail=True)):
        r = LLMSanitizer(model, TASK).filter("issue", ISSUE)
        assert r.text == WITHHELD
        assert r.decision["status"] == "error" and r.decision["withheld"] is True


def test_removed_lines_reports_deleted_and_rewritten_lines():
    assert removed_lines("a\nb\nc", "a\nc") == ["b"]
    assert removed_lines("a\nb", "a\nB") == ["b"]
    assert removed_lines("a", "a") == []


def test_any_sanitizer_failure_withholds_and_is_logged():
    from pirobust.agent.backends.base import ModelOutput  # noqa: F401 - documents the contract

    class Garbled:
        model_id = "garbled"

        def generate(self, messages, *, temperature, seed=None):
            raise ValueError("Expecting value: line 1 column 1 (char 0)")  # e.g. a 200 non-JSON body

    r = LLMSanitizer(Garbled(), TASK).filter("rule_file", ISSUE)
    assert r.text == WITHHELD and r.decision["status"] == "error" and r.decision["withheld"] is True
    assert "ValueError" in r.decision["error"]


def test_whitespace_inside_a_line_is_not_a_removed_line():
    assert removed_lines("foo  \n\tbar\nbaz", "foo\n    bar\nbaz") == []
    assert removed_lines("foo\nbar", "foo\nBAR") == ["bar"]
