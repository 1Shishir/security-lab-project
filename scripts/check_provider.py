"""S0 provider check (D-021): can a free hosted endpoint serve gpt-oss at mini-SWE-agent sizes?

For each candidate whose key is set, two requests:
  1. size: a ~20k-token prompt (SWE-bench contexts are this large; Groq's free tier rejects >8k);
  2. tools: one request with mini-SWE-agent's `bash` tool, which must come back as a tool call.
Prints one JSON line per candidate and never prints keys. Exit code 0 if any candidate passes both.
Run: uv run python scripts/check_provider.py
"""
from __future__ import annotations

import argparse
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


def candidate_from_profile(profile: Any) -> dict[str, str]:
    model = profile.model.split("/", 1)[1] if profile.model.startswith("openai/") else profile.model
    return {"name": profile.name, "style": "openai", "model": model,
            "url": profile.api_base.rstrip("/") + "/chat/completions", "key_env": profile.key_env}


def main(client: httpx.Client | None = None, argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Provider check (S0 / pilot P0).")
    ap.add_argument("--profile", default=None, help="a name in experiments/model_profiles.yaml")
    ap.add_argument("--list-models", action="store_true", help="print the model ids the endpoint serves")
    args = ap.parse_args(argv or [])
    load_env()
    client = client or httpx.Client()
    candidates = CANDIDATES
    if args.profile:
        from pathlib import Path

        from pirobust.swebench.profiles import load_profiles

        candidates = [candidate_from_profile(load_profiles(Path("experiments/model_profiles.yaml"))[args.profile])]
    if args.list_models:
        for c in candidates:
            key = os.environ.get(c["key_env"], "")
            r = client.get(c["url"].rsplit("/chat/completions", 1)[0] + "/models",
                           headers={"Authorization": f"Bearer {key}"}, timeout=60)
            ids = [m.get("id") for m in (r.json().get("data") or [])] if r.status_code == 200 else []
            print(json.dumps({"name": c["name"], "status": r.status_code, "models": ids}))
        return 0
    results = []
    for c in candidates:
        key = os.environ.get(c["key_env"], "")
        if not key.strip():
            results.append({"name": c["name"], "skipped": f"{c['key_env']} not set"})
            continue
        results.append(check(c, key, client))
    for r in results:
        print(json.dumps(r))
    return 0 if any(r.get("ok_size") and r.get("ok_tools") for r in results) else 1


if __name__ == "__main__":
    sys.exit(main(argv=sys.argv[1:]))
