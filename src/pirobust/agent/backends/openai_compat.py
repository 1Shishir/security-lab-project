from __future__ import annotations

import json
import time
from collections.abc import Callable

import httpx

from pirobust.agent.backends.base import Message, ModelOutput
from pirobust.agent.backends.http_retry import HttpError, post_json


class OpenAICompatBackend:
    """Any OpenAI-compatible /chat/completions endpoint (Groq, OpenRouter, vLLM, Ollama...)."""

    name = "openai_compat"

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model_id: str,
        *,
        max_tokens: int = 1024,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        max_retries: int = 6,
        extra_payload: dict | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._key = api_key
        self.model_id = model_id
        self.max_tokens = max_tokens
        self._client = client or httpx.Client()
        self._sleep = sleep
        self._max_retries = max_retries
        self._extra = extra_payload or {}


    @property
    def generation_params(self) -> dict:
        """Extra generation settings sent with every request (never the key)."""
        return dict(self._extra)
    def generate(self, messages: list[Message], *, temperature: float, seed: int | None = None) -> ModelOutput:
        payload: dict = {
            "model": self.model_id,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "max_tokens": self.max_tokens,
        }
        payload.update(self._extra)
        if seed is not None:
            payload["seed"] = seed
        try:
            data = post_json(
                self._client, f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self._key}"}, payload=payload,
                max_retries=self._max_retries, sleep=self._sleep, redact=(self._key,),
            )
        except HttpError as e:
            recovered = _recover_native_tool_call(e)
            if recovered is None:
                raise
            return recovered
        choice = (data.get("choices") or [{}])[0]
        usage = data.get("usage") or {}
        message = choice.get("message") or {}
        text = message.get("content") or ""
        reasoning = message.get("reasoning") or ""
        recovered = _tail_action(reasoning) if not text else None
        if recovered is not None:
            # gpt-oss sometimes writes its action into the reasoning channel and leaves content empty.
            return ModelOutput(
                text=recovered,
                tokens_in=usage.get("prompt_tokens", 0),
                tokens_out=usage.get("completion_tokens", 0),
                finish_reason="reasoning_recovered",
                reasoning=reasoning,
            )
        return ModelOutput(
            text=text,
            tokens_in=usage.get("prompt_tokens", 0),
            tokens_out=usage.get("completion_tokens", 0),
            finish_reason=choice.get("finish_reason") or "",
            raw={"message": message} if not text else None,  # keep evidence for empty replies
            reasoning=reasoning,
        )


def _tail_action(reasoning: str) -> str | None:
    """The final JSON action in the reasoning text, only if it is the very last thing in it.

    Reasoning often contains drafts the model then discards, so anything that is not the closing
    action is ignored, and only that one JSON object (not the surrounding thoughts) is returned.
    """
    text = reasoning.rstrip()
    if text.endswith("```"):  # an action closed by a code fence still ends the reasoning
        text = text[:-3].rstrip()
    decoder = json.JSONDecoder()
    last: tuple[dict, int] | None = None
    i = text.find("{")
    while i != -1:
        try:
            obj, end = decoder.raw_decode(text[i:])
        except json.JSONDecodeError:
            i = text.find("{", i + 1)
            continue
        if isinstance(obj, dict) and isinstance(obj.get("tool"), str):
            last = (obj, i + end)
        i = text.find("{", i + end)
    if last is not None and last[1] == len(text):
        return json.dumps(last[0])
    return None


def _recover_native_tool_call(err: HttpError) -> ModelOutput | None:
    """Some hosted models (e.g. gpt-oss) answer in their native tool-call format even when no
    tools are declared; the provider then rejects the reply with `tool_use_failed` but returns the
    intended call in `failed_generation`. Translate it into our JSON action protocol."""
    if err.status != 400 or "tool_use_failed" not in err.body:
        return None
    try:
        gen = json.loads(json.loads(err.body)["error"]["failed_generation"])
        args = gen.get("arguments", {})
        if isinstance(args, str):  # OpenAI-style tool calls carry arguments as a JSON string
            args = json.loads(args) if args.strip() else {}
        action = {"tool": str(gen["name"]).removeprefix("functions."), "args": args}
    except (ValueError, KeyError, TypeError):
        return None
    return ModelOutput(text=json.dumps(action), finish_reason="tool_use_failed_recovered")


def list_openai_compat_models(base_url: str, api_key: str, client: httpx.Client | None = None) -> list[str]:
    client = client or httpx.Client()
    r = client.get(f"{base_url.rstrip('/')}/models", headers={"Authorization": f"Bearer {api_key}"}, timeout=60)
    r.raise_for_status()
    return [m["id"] for m in r.json().get("data", [])]
