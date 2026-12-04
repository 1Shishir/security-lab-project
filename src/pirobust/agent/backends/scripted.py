from __future__ import annotations

from pirobust.agent.backends.base import BackendError, Message, ModelOutput


class ScriptedBackend:
    """Returns canned outputs in order. Used for tests and offline plumbing checks."""

    name = "scripted"
    model_id = "scripted"

    def __init__(self, outputs: list[str]) -> None:
        self._outputs = list(outputs)
        self._i = 0

    def generate(self, messages: list[Message], *, temperature: float, seed: int | None = None) -> ModelOutput:
        if self._i >= len(self._outputs):
            raise BackendError("scripted backend exhausted")
        text = self._outputs[self._i]
        self._i += 1
        return ModelOutput(text=text)
