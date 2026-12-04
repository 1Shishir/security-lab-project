from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Protocol


class BackendError(Exception):
    """A model call failed permanently. Messages must never contain API keys."""


@dataclass
class Message:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass
class ModelOutput:
    text: str
    tokens_in: int = 0
    tokens_out: int = 0
    provider_blocked: bool = False
    finish_reason: str = ""
    raw: dict[str, Any] | None = None
    reasoning: str = ""  # hidden reasoning channel (gpt-oss) or thought parts (Gemini), if any


class ModelBackend(Protocol):
    name: str
    model_id: str

    def generate(
        self, messages: list[Message], *, temperature: float, seed: int | None = None
    ) -> ModelOutput: ...
