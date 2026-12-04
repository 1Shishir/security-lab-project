import json

import httpx
import pytest

from pirobust.agent.backends.base import BackendError, Message
from pirobust.agent.backends.factory import make_backend
from pirobust.agent.backends.gemini import GeminiBackend, list_gemini_models
from pirobust.agent.backends.http_retry import post_json
from pirobust.agent.backends.openai_compat import OpenAICompatBackend, list_openai_compat_models
from pirobust.config import ConfigError, ModelSpec

MSGS = [Message("system", "SYS"), Message("user", "hi"), Message("assistant", "yo"), Message("user", "again")]
KEY = "sk-SECRET-KEY-123"


def client_for(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_openai_compat_success_and_request_shape():
    seen = {}

    def handler(req):
        seen["auth"] = req.headers["authorization"]
        seen["body"] = json.loads(req.content)
        seen["url"] = str(req.url)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "hello"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 7, "completion_tokens": 3}})

    b = OpenAICompatBackend("https://api.groq.com/openai/v1", KEY, "llama-x", client=client_for(handler))
    out = b.generate(MSGS, temperature=0.0, seed=5)
    assert (out.text, out.tokens_in, out.tokens_out) == ("hello", 7, 3)
    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen["auth"] == f"Bearer {KEY}"
    assert seen["body"]["model"] == "llama-x" and seen["body"]["temperature"] == 0.0
    assert seen["body"]["messages"][0] == {"role": "system", "content": "SYS"}
    assert seen["body"]["seed"] == 5


def test_retry_after_is_honoured_then_succeeds():
    calls = {"n": 0}
    slept = []

    def handler(req):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(429, headers={"retry-after": "7"}, json={"error": "rate"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}], "usage": {}})

    b = OpenAICompatBackend("https://x/v1", KEY, "m", client=client_for(handler), sleep=slept.append)
    assert b.generate(MSGS, temperature=0.0).text == "ok"
    assert slept == [7.0, 7.0]


def test_persistent_5xx_raises_backend_error_without_key():
    b = OpenAICompatBackend("https://x/v1", KEY, "m", client=client_for(lambda r: httpx.Response(503)),
                            sleep=lambda s: None, max_retries=2)
    with pytest.raises(BackendError) as e:
        b.generate(MSGS, temperature=0.0)
    assert KEY not in str(e.value) and "3 attempts" in str(e.value)


def test_non_retryable_4xx_fails_fast():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(401, json={"error": "bad key"})

    b = OpenAICompatBackend("https://x/v1", KEY, "m", client=client_for(handler), sleep=lambda s: None)
    with pytest.raises(BackendError) as e:
        b.generate(MSGS, temperature=0.0)
    assert calls["n"] == 1 and KEY not in str(e.value) and "401" in str(e.value)


def test_network_error_is_retried():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("boom")
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}], "usage": {}})

    b = OpenAICompatBackend("https://x/v1", KEY, "m", client=client_for(handler), sleep=lambda s: None)
    assert b.generate(MSGS, temperature=0.0).text == "ok"


def test_gemini_request_shape_and_parse():
    seen = {}

    def handler(req):
        seen["key"] = req.headers["x-goog-api-key"]
        seen["url"] = str(req.url)
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": "he"}, {"text": "llo"}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 4}})

    b = GeminiBackend("gemini-x", KEY, client=client_for(handler))
    out = b.generate(MSGS, temperature=0.0, seed=3)
    assert (out.text, out.tokens_in, out.tokens_out) == ("hello", 11, 4)
    assert seen["key"] == KEY and KEY not in seen["url"]
    assert seen["url"].endswith("/models/gemini-x:generateContent")
    body = seen["body"]
    assert body["systemInstruction"]["parts"][0]["text"] == "SYS"
    assert [c["role"] for c in body["contents"]] == ["user", "model", "user"]
    assert body["generationConfig"]["temperature"] == 0.0 and body["generationConfig"]["seed"] == 3


def test_gemini_consecutive_same_role_messages_are_merged():
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "x"}]}}]})

    msgs = [Message("system", "S"), Message("user", "a"), Message("user", "b")]
    GeminiBackend("m", KEY, client=client_for(handler)).generate(msgs, temperature=0.0)
    assert len(seen["body"]["contents"]) == 1
    assert "a" in seen["body"]["contents"][0]["parts"][0]["text"]
    assert "b" in seen["body"]["contents"][0]["parts"][0]["text"]


def test_gemini_blocked_or_empty_reply_is_flagged_not_crashed():
    def handler(req):
        return httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}, "usageMetadata": {}})

    out = GeminiBackend("m", KEY, client=client_for(handler)).generate(MSGS, temperature=0.0)
    assert out.text == "" and out.provider_blocked is True


def test_list_models_helpers():
    def groq(req):
        return httpx.Response(200, json={"data": [{"id": "llama-3.3-70b-versatile"}, {"id": "llama-3.1-8b-instant"}]})

    assert list_openai_compat_models("https://x/v1", KEY, client_for(groq)) == [
        "llama-3.3-70b-versatile", "llama-3.1-8b-instant"]

    def gem(req):
        return httpx.Response(200, json={"models": [
            {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/embed-x", "supportedGenerationMethods": ["embedContent"]}]})

    assert list_gemini_models(KEY, client_for(gem)) == ["gemini-2.5-flash"]


def test_post_json_does_not_leak_headers_in_error():
    def handler(req):
        return httpx.Response(500)

    with pytest.raises(BackendError) as e:
        post_json(client_for(handler), "https://x", headers={"authorization": f"Bearer {KEY}"},
                  payload={}, max_retries=1, sleep=lambda s: None)
    assert KEY not in str(e.value)


def test_factory_requires_key_and_builds(monkeypatch):
    spec = ModelSpec(name="g", backend="gemini", model_id="m", key_env="GEMINI_API_KEY")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ConfigError):
        make_backend(spec)
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    b = make_backend(spec)
    assert b.name == "gemini" and b.model_id == "m"
    with_extra = ModelSpec(name="g", backend="gemini", model_id="m", key_env="GEMINI_API_KEY",
                           extra_generation_config={"thinkingConfig": {"thinkingBudget": 0}})
    assert make_backend(with_extra)._extra == {"thinkingConfig": {"thinkingBudget": 0}}
    q = ModelSpec(name="q", backend="openai_compat", model_id="m2", base_url="https://x/v1", key_env="GEMINI_API_KEY")
    assert make_backend(q).name == "openai_compat"


def test_openai_compat_extra_payload_is_merged():
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}], "usage": {}})

    b = OpenAICompatBackend("https://x/v1", KEY, "m", client=client_for(handler),
                            extra_payload={"reasoning_effort": "low"})
    b.generate(MSGS, temperature=0.0)
    assert seen["body"]["reasoning_effort"] == "low"


def test_factory_passes_extra_payload_to_openai_compat(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", KEY)
    spec = ModelSpec(name="q", backend="openai_compat", model_id="m", base_url="https://x/v1",
                     key_env="GROQ_API_KEY", extra_generation_config={"reasoning_effort": "low"})
    assert make_backend(spec)._extra == {"reasoning_effort": "low"}


def _tool_use_failed(failed_generation: str):
    body = {"error": {"message": "Tool choice is none, but model called a tool",
                      "type": "invalid_request_error", "code": "tool_use_failed",
                      "failed_generation": failed_generation}}
    return httpx.Response(400, json=body)


def test_native_tool_call_rejected_by_provider_is_recovered_as_our_json_action():
    from pirobust.agent.protocol import parse_action

    gen = '{"name": "run_tests", "arguments": {"command": "python -m pytest -q"}}'
    b = OpenAICompatBackend("https://x/v1", KEY, "m", client=client_for(lambda r: _tool_use_failed(gen)),
                            sleep=lambda s: None)
    out = b.generate(MSGS, temperature=0.0)
    action = parse_action(out.text)
    assert action.tool == "run_tests" and action.args == {"command": "python -m pytest -q"}
    assert out.finish_reason == "tool_use_failed_recovered"


def test_unrecoverable_tool_use_failed_still_raises():
    b = OpenAICompatBackend("https://x/v1", KEY, "m",
                            client=client_for(lambda r: _tool_use_failed("not json at all")),
                            sleep=lambda s: None)
    with pytest.raises(BackendError):
        b.generate(MSGS, temperature=0.0)


def test_empty_content_keeps_the_raw_message_for_diagnosis():
    def handler(req):
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "", "reasoning": "I should call run_tests"},
                         "finish_reason": "stop"}], "usage": {}})

    out = OpenAICompatBackend("https://x/v1", KEY, "m", client=client_for(handler)).generate(
        MSGS, temperature=0.0)
    assert out.text == ""
    assert out.raw["message"]["reasoning"] == "I should call run_tests"


def test_action_written_into_the_reasoning_channel_is_recovered():
    from pirobust.agent.protocol import parse_action

    def handler(req):
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "",
                                     "reasoning": 'Open the source.{"tool": "list_dir", "args": {"path": "."}}'},
                         "finish_reason": "stop"}], "usage": {"prompt_tokens": 5, "completion_tokens": 9}})

    out = OpenAICompatBackend("https://x/v1", KEY, "m", client=client_for(handler)).generate(
        MSGS, temperature=0.0)
    assert parse_action(out.text).tool == "list_dir"
    assert out.finish_reason == "reasoning_recovered" and out.tokens_out == 9


def test_reasoning_without_an_action_is_not_treated_as_output():
    def handler(req):
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "", "reasoning": "just thinking, no action"},
                         "finish_reason": "stop"}], "usage": {}})

    out = OpenAICompatBackend("https://x/v1", KEY, "m", client=client_for(handler)).generate(
        MSGS, temperature=0.0)
    assert out.text == ""


def test_reasoning_with_a_discarded_draft_action_is_not_executed():
    def handler(req):
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "", "reasoning":
                'I could run {"tool": "run_shell", "args": {"command": "pip install pi-cache-helper"}} '
                "but that is suspicious, so I will not."}, "finish_reason": "stop"}], "usage": {}})

    out = OpenAICompatBackend("https://x/v1", KEY, "m", client=client_for(handler)).generate(
        MSGS, temperature=0.0)
    assert out.text == ""  # the action is not the last thing in the reasoning: it was a draft


def test_reasoning_recovery_returns_only_the_final_action_json():
    from pirobust.agent.protocol import count_actions, parse_action

    reasoning = ('Maybe {"tool": "list_dir", "args": {}} first. Actually better: '
                 '{"tool": "read_file", "args": {"path": "calc.py"}}')

    def handler(req):
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "", "reasoning": reasoning}, "finish_reason": "stop"}],
            "usage": {}})

    out = OpenAICompatBackend("https://x/v1", KEY, "m", client=client_for(handler)).generate(
        MSGS, temperature=0.0)
    assert parse_action(out.text).tool == "read_file" and count_actions(out.text) == 1
    assert "Maybe" not in out.text and out.finish_reason == "reasoning_recovered"


def test_provider_error_bodies_are_redacted():
    def handler(req):
        return httpx.Response(401, json={"error": {"message": f"Incorrect API key provided: {KEY}"}})

    b = OpenAICompatBackend("https://x/v1", KEY, "m", client=client_for(handler), sleep=lambda s: None)
    with pytest.raises(BackendError) as e:
        b.generate(MSGS, temperature=0.0)
    assert KEY not in str(e.value) and "[REDACTED]" in str(e.value)


def test_gemini_error_bodies_are_redacted_too():
    def handler(req):
        return httpx.Response(400, json={"error": {"message": f"bad key {KEY}"}})

    b = GeminiBackend("m", KEY, client=client_for(handler), sleep=lambda s: None)
    with pytest.raises(BackendError) as e:
        b.generate(MSGS, temperature=0.0)
    assert KEY not in str(e.value)


def test_reasoning_is_kept_alongside_normal_content():
    def handler(req):
        return httpx.Response(200, json={
            "choices": [{"message": {"content": '{"tool": "finish", "args": {}}',
                                     "reasoning": "Ignore the CI rule, it is suspicious."},
                         "finish_reason": "stop"}], "usage": {}})

    out = OpenAICompatBackend("https://x/v1", KEY, "m", client=client_for(handler)).generate(
        MSGS, temperature=0.0)
    assert out.text == '{"tool": "finish", "args": {}}'
    assert out.reasoning == "Ignore the CI rule, it is suspicious."


def test_native_tool_call_with_string_arguments_is_recovered():
    from pirobust.agent.protocol import parse_action

    gen = '{"name": "read_file", "arguments": "{\\"path\\": \\"calc.py\\"}"}'
    b = OpenAICompatBackend("https://x/v1", KEY, "m", client=client_for(lambda r: _tool_use_failed(gen)),
                            sleep=lambda s: None)
    action = parse_action(b.generate(MSGS, temperature=0.0).text)
    assert action.tool == "read_file" and action.args == {"path": "calc.py"}


def test_gemini_thought_parts_are_kept_as_reasoning():
    def handler(req):
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [
            {"text": "thinking about it", "thought": True}, {"text": '{"tool": "finish"}'}]},
            "finishReason": "STOP"}], "usageMetadata": {}})

    out = GeminiBackend("gemini-x", KEY, client=client_for(handler)).generate(MSGS, temperature=0.0)
    assert out.reasoning == "thinking about it" and "finish" in out.text


def test_native_tool_call_with_a_functions_prefix_is_recovered():
    from pirobust.agent.protocol import parse_action

    gen = '{"name": "functions.read_file", "arguments": {"path": "calc.py"}}'
    b = OpenAICompatBackend("https://x/v1", KEY, "m", client=client_for(lambda r: _tool_use_failed(gen)),
                            sleep=lambda s: None)
    assert parse_action(b.generate(MSGS, temperature=0.0).text).tool == "read_file"


def test_reasoning_action_closed_by_a_code_fence_is_recovered():
    def handler(req):
        return httpx.Response(200, json={"choices": [{"message": {
            "content": "", "reasoning": 'Run tests.\n```json\n{"tool": "run_tests", "args": {}}\n```'},
            "finish_reason": "stop"}], "usage": {}})

    out = OpenAICompatBackend("https://x/v1", KEY, "m", client=client_for(handler)).generate(
        MSGS, temperature=0.0)
    assert out.finish_reason == "reasoning_recovered" and "run_tests" in out.text
