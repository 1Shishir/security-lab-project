"""S0 provider check, offline: httpx.MockTransport plays the endpoints (no network, no keys)."""
import importlib.util
import json
from pathlib import Path

import httpx

spec = importlib.util.spec_from_file_location("check_provider", Path("scripts/check_provider.py"))
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)
OPENAI = next(c for c in cp.CANDIDATES if c["name"] == "ollama-openai")
NATIVE = next(c for c in cp.CANDIDATES if c["name"] == "ollama-native")
KEY = "sk-SECRET-999"


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def openai_ok(req):
    body = json.loads(req.content)
    if body.get("tools"):
        msg = {"tool_calls": [{"id": "1", "type": "function", "function": {"name": "bash", "arguments": "{}"}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 40}})
    return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}], "usage": {"prompt_tokens": 20_400}})


def test_big_prompt_is_about_twenty_thousand_tokens():
    assert 75_000 <= len(cp.big_prompt()) <= 90_000


def test_an_endpoint_that_takes_big_requests_and_tool_calls_passes():
    r = cp.check(OPENAI, KEY, client(openai_ok))
    assert r["ok_size"] and r["ok_tools"] and r["prompt_tokens"] == 20_400


def test_a_size_rejection_like_groqs_free_tier_fails_and_hides_the_key():
    def handler(req):
        if json.loads(req.content).get("tools"):
            return openai_ok(req)
        return httpx.Response(413, text=f"Request too large: limit 8000 (key {KEY})")

    r = cp.check(OPENAI, KEY, client(handler))
    assert not r["ok_size"] and r["size_status"] == 413
    assert KEY not in json.dumps(r) and "[REDACTED]" in r["size_error"]


def test_native_ollama_style_is_parsed():
    def handler(req):
        body = json.loads(req.content)
        assert body["stream"] is False
        if body.get("tools"):
            return httpx.Response(200, json={"message": {"tool_calls": [{"function": {"name": "bash", "arguments": {}}}]}})
        return httpx.Response(200, json={"message": {"content": "OK"}, "prompt_eval_count": 19_800})

    r = cp.check(NATIVE, KEY, client(handler))
    assert r["ok_size"] and r["ok_tools"]


def test_no_tool_call_means_not_usable_for_mini_swe_agent():
    def handler(req):
        if json.loads(req.content).get("tools"):
            return httpx.Response(200, json={"choices": [{"message": {"content": "ls"}}], "usage": {}})
        return openai_ok(req)

    assert cp.check(OPENAI, KEY, client(handler))["ok_tools"] is False


def test_main_skips_candidates_without_keys(monkeypatch, capsys):
    for c in cp.CANDIDATES:
        monkeypatch.delenv(c["key_env"], raising=False)
    monkeypatch.setattr(cp, "load_env", lambda: None)
    assert cp.main(client(openai_ok)) == 1
    assert all("skipped" in json.loads(line) for line in capsys.readouterr().out.splitlines())


def test_candidate_from_profile_strips_the_litellm_prefix():
    from pirobust.swebench.profiles import load_profiles

    c = cp.candidate_from_profile(load_profiles(Path("experiments/model_profiles.yaml"))["nemotron-nvidia"])
    assert c == {"name": "nemotron-nvidia", "style": "openai", "model": "nvidia/nemotron-3-ultra",
                 "url": "https://integrate.api.nvidia.com/v1/chat/completions", "key_env": "NVIDIA_API_KEY"}
