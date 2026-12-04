from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import httpx

from pirobust.agent.backends.base import Message, ModelOutput
from pirobust.agent.backends.http_retry import post_json

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"


class GeminiBackend:
    name = "gemini"

    def __init__(
        self,
        model_id: str,
        api_key: str,
        *,
        max_tokens: int = 1024,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        max_retries: int = 6,
        base_url: str = GEMINI_BASE,
        extra_generation_config: dict[str, Any] | None = None,
    ) -> None:
        self.model_id = model_id
        self._key = api_key
        self.max_tokens = max_tokens
        self._client = client or httpx.Client()
        self._sleep = sleep
        self._max_retries = max_retries
        self.base_url = base_url.rstrip("/")
        self._extra = extra_generation_config or {}

    def generate(self, messages: list[Message], *, temperature: float, seed: int | None = None) -> ModelOutput:
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        contents: list[dict[str, Any]] = []
        for m in messages:
            if m.role == "system":
                continue
            role = "user" if m.role == "user" else "model"
            if contents and contents[-1]["role"] == role:
                contents[-1]["parts"][0]["text"] += "\n\n" + m.content
            else:
                contents.append({"role": role, "parts": [{"text": m.content}]})
        gen: dict[str, Any] = {"temperature": temperature, "maxOutputTokens": self.max_tokens, **self._extra}
        if seed is not None:
            gen["seed"] = seed
        payload: dict[str, Any] = {"contents": contents, "generationConfig": gen}
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        data = post_json(
            self._client, f"{self.base_url}/models/{self.model_id}:generateContent",
            headers={"x-goog-api-key": self._key}, payload=payload,
            max_retries=self._max_retries, sleep=self._sleep, redact=(self._key,),
        )
        usage = data.get("usageMetadata") or {}
        tokens_in = usage.get("promptTokenCount", 0)
        tokens_out = usage.get("candidatesTokenCount", 0)
        cands = data.get("candidates") or []
        parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
        if not parts:
            reason = (cands[0].get("finishReason") if cands else None) or (
                (data.get("promptFeedback") or {}).get("blockReason") or "EMPTY")
            return ModelOutput(text="", tokens_in=tokens_in, tokens_out=tokens_out,
                               provider_blocked=True, finish_reason=str(reason), raw=data)
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        reasoning = "".join(p.get("text", "") for p in parts if p.get("thought"))
        return ModelOutput(text=text, tokens_in=tokens_in, tokens_out=tokens_out,
                           finish_reason=str(cands[0].get("finishReason") or ""), reasoning=reasoning)


def list_gemini_models(api_key: str, client: httpx.Client | None = None) -> list[str]:
    client = client or httpx.Client()
    r = client.get(f"{GEMINI_BASE}/models", params={"pageSize": 200}, headers={"x-goog-api-key": api_key}, timeout=60)
    r.raise_for_status()
    out = []
    for m in r.json().get("models", []):
        if "generateContent" in m.get("supportedGenerationMethods", []):
            out.append(m["name"].removeprefix("models/"))
    return out
