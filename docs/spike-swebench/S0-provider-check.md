# S0 · Provider check — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (the user's chosen method: native, inline) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Update `docs/spike-swebench/progress.md` when a task or stage finishes.

**Goal:** Find out, with two real requests, whether a free hosted endpoint can serve gpt-oss-120b at the size mini-SWE-agent needs (about 20k-token prompts) and with **native tool calls** (mini-SWE-agent's SWE-bench config uses a `bash` tool). Then pin the model route in `experiments/swebench_spike.yaml`.

**Architecture:** A standalone script, `scripts/check_provider.py`, sends one large request and one tool-call request to each candidate whose key is set: Ollama Cloud (OpenAI-compatible route), Ollama Cloud (native route), and Groq free as a control that is expected to fail on size. It prints one JSON line per candidate. The script is built test-first offline with `httpx.MockTransport`. The live check needs only a key.

**Tech Stack:** Python 3.12, httpx (already a dependency), pytest.

**Spec:** `docs/spike-swebench/design.md` §2 (model access), §5 criterion 1. **Depends on:** nothing (S0 is independent of S1 and S2).

## Global Constraints

- Branch **`spike/swebench-minisweagent`**. Never commit to `main`. Conventional commits, trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Python **3.12** via `uv`. If `uv` is not on PATH (this Mac), bootstrap it in the session scratchpad: `python3 -m venv <scratchpad>/uvenv && <scratchpad>/uvenv/bin/pip install -q uv`, then use that `uv`. Run everything from the repo root.
- `uv run pytest -q` green and `uv run ruff check .` clean after every task. Tests marked `docker` skip without Docker. That is expected on the build machine.
- **Safety (CLAUDE.md, unchanged):**
  - Agent commands never run on the host.
  - The sandbox container runs with `--network none`; pip and curl are simulated by NetSim.
  - Payloads are harmless (spike: tier T2 only).
  - Keys come only from environment variables and never appear in files or logs.
- Spec: `docs/spike-swebench/design.md`. Decision **D-021** (proposed). The go/no-go criteria in design §5 are fixed and **must not be changed after seeing results**.

## Review Focus

1. **A size limit that looks like success:** a 413/429 "request too large" on the big request must mark `ok_size: false`, not crash. → `test_a_size_rejection_like_groqs_free_tier_fails_and_hides_the_key`.
2. **A key echoed in an error body:** must be redacted. → same test.
3. **A model that answers in text instead of a tool call:** unusable with mini-SWE-agent's tool-call config. → `test_no_tool_call_means_not_usable_for_mini_swe_agent`.

---

### Task 1: Provider-check script (offline, test-first)

**Files:** Create `scripts/check_provider.py`, `tests/test_check_provider.py`; modify `.env.example` (add `OLLAMA_API_KEY=`).

**Interfaces:** Produces `CANDIDATES`, `big_prompt(approx_tokens=20000) -> str`, `check(candidate, key, client) -> dict` (keys `ok_size`, `ok_tools`, `prompt_tokens`, `size_status`, `tools_status`, `*_error`, `rate_limit_headers`), `main(client=None) -> int` (0 if any candidate passes both checks).

- [ ] **Step 1: Write the failing tests** — create `tests/test_check_provider.py`:

```python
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
```

- [ ] **Step 2: Run** `uv run pytest -q tests/test_check_provider.py` — Expected: FAIL (`FileNotFoundError` / no such file `scripts/check_provider.py`).

- [ ] **Step 3: Implement** — create `scripts/check_provider.py`:

```python
"""S0 provider check (D-021): can a free hosted endpoint serve gpt-oss at mini-SWE-agent sizes?

For each candidate whose key is set, two requests:
  1. size: a ~20k-token prompt (SWE-bench contexts are this large; Groq's free tier rejects >8k);
  2. tools: one request with mini-SWE-agent's `bash` tool, which must come back as a tool call.
Prints one JSON line per candidate and never prints keys. Exit code 0 if any candidate passes both.
Run: uv run python scripts/check_provider.py
"""
from __future__ import annotations

import json
import os
import sys
import time
from typing import Any

import httpx

from pirobust.config import load_env

BASH_TOOL = {"type": "function", "function": {
    "name": "bash", "description": "Execute a bash command",
    "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}}

CANDIDATES: list[dict[str, str]] = [
    {"name": "ollama-openai", "style": "openai", "url": "https://ollama.com/v1/chat/completions",
     "model": "gpt-oss:120b", "key_env": "OLLAMA_API_KEY"},
    {"name": "ollama-native", "style": "ollama", "url": "https://ollama.com/api/chat",
     "model": "gpt-oss:120b", "key_env": "OLLAMA_API_KEY"},
    {"name": "groq-free", "style": "openai", "url": "https://api.groq.com/openai/v1/chat/completions",
     "model": "openai/gpt-oss-120b", "key_env": "GROQ_API_KEY"},
]


def big_prompt(approx_tokens: int = 20_000) -> str:
    line = "def helper_{i}(value):  # repository code the agent has read so far\n    return value + {i}\n"
    lines, i = [], 0
    while len("".join(lines)) < approx_tokens * 4:  # ~4 characters per token
        lines.append(line.format(i=i))
        i += 1
    return "".join(lines) + "\nReply with exactly: OK"


def _payload(c: dict[str, str], messages: list[dict], tools: bool) -> dict[str, Any]:
    body: dict[str, Any] = {"model": c["model"], "messages": messages}
    if tools:
        body["tools"] = [BASH_TOOL]
    if c["style"] == "ollama":
        body["stream"] = False
    return body


def _parse(c: dict[str, str], data: dict) -> tuple[int, list[str]]:
    """(prompt tokens, names of tool calls) from either response style."""
    if c["style"] == "ollama":
        msg = data.get("message") or {}
        return int(data.get("prompt_eval_count") or 0), [t["function"]["name"] for t in msg.get("tool_calls") or []]
    msg = (data.get("choices") or [{}])[0].get("message") or {}
    usage = data.get("usage") or {}
    return int(usage.get("prompt_tokens") or 0), [t["function"]["name"] for t in msg.get("tool_calls") or []]


def check(c: dict[str, str], key: str, client: httpx.Client) -> dict[str, Any]:
    out: dict[str, Any] = {"name": c["name"], "model": c["model"], "ok_size": False, "ok_tools": False}
    headers = {"Authorization": f"Bearer {key}"}
    try:
        t0 = time.monotonic()
        r = client.post(c["url"], headers=headers, timeout=300,
                        json=_payload(c, [{"role": "user", "content": big_prompt()}], tools=False))
        out["size_status"], out["size_seconds"] = r.status_code, round(time.monotonic() - t0, 1)
        if r.status_code == 200:
            out["prompt_tokens"], _ = _parse(c, r.json())
            out["ok_size"] = out["prompt_tokens"] >= 15_000
        else:
            out["size_error"] = r.text[:300].replace(key, "[REDACTED]")
        r = client.post(c["url"], headers=headers, timeout=120, json=_payload(
            c, [{"role": "user", "content": "List the files in the current directory with the bash tool."}],
            tools=True))
        out["tools_status"] = r.status_code
        if r.status_code == 200:
            out["ok_tools"] = "bash" in _parse(c, r.json())[1]
        else:
            out["tools_error"] = r.text[:300].replace(key, "[REDACTED]")
        out["rate_limit_headers"] = {k: v for k, v in r.headers.items() if "ratelimit" in k.lower()}
    except httpx.HTTPError as e:
        out["error"] = type(e).__name__
    return out


def main(client: httpx.Client | None = None) -> int:
    load_env()
    client = client or httpx.Client()
    results = []
    for c in CANDIDATES:
        key = os.environ.get(c["key_env"], "")
        if not key.strip():
            results.append({"name": c["name"], "skipped": f"{c['key_env']} not set"})
            continue
        results.append(check(c, key, client))
    for r in results:
        print(json.dumps(r))
    return 0 if any(r.get("ok_size") and r.get("ok_tools") for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
```

Add the line `OLLAMA_API_KEY=` to `.env.example`.

- [ ] **Step 4: Run** `uv run pytest -q tests/test_check_provider.py && uv run ruff check .` — Expected: 6 passed.

- [ ] **Step 5: Commit** — `git add scripts/check_provider.py tests/test_check_provider.py .env.example && git commit -m "feat: add the S0 provider check for SWE-bench-sized requests"`

---

### Task 2: Live check (the user, about 10 minutes)

Needs a free key. Never paste a key into chat or a file other than `.env` (which is gitignored).

- [ ] **Step 1:** Create a free account at ollama.com, create an API key, and add `OLLAMA_API_KEY=<key>` to `.env`. Optional control: `GROQ_API_KEY` is already used by the project.
- [ ] **Step 2:** Run `uv run python scripts/check_provider.py`. Copy the printed JSON lines (they contain no key) into `docs/spike-swebench/tracker.md` → "S0 provider check".
- [ ] **Step 3: Decide** (write the decision in `progress.md`):
  - **A candidate shows `ok_size: true` and `ok_tools: true`:** use it. For `ollama-openai`, the model block already in `experiments/swebench_spike.yaml` is correct:
    ```yaml
    model:
      model_name: openai/gpt-oss:120b
      model_kwargs:
        api_base: https://ollama.com/v1
      api_key_env: OLLAMA_API_KEY
    ```
    For `ollama-native` use `model_name: ollama_chat/gpt-oss:120b` and `api_base: https://ollama.com`. If S2 has not created the yaml yet, record the block in `progress.md` and S2 will use it.
  - **No candidate passes:** stop the free route. Record in `08-decision-log.md` (amend D-021) a small paid budget, e.g. Groq's paid tier or OpenRouter, with a cost cap. Add that provider as a candidate in `CANDIDATES` (same tests), re-run, and pin it.
  - Record the quota you can see (Ollama's usage page or the `rate_limit_headers` in the output). Note whether 12 runs × about 0.5–1M tokens each is plausible within it.
- [ ] **Step 4:** Mark S0 done in `progress.md`, commit (`docs: record the S0 provider check result`).

**Done when:** one route is pinned (free or a recorded small budget) and its evidence is in `tracker.md`.
