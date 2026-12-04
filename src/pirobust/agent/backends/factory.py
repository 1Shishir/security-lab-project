from __future__ import annotations

from pirobust.agent.backends.base import ModelBackend
from pirobust.agent.backends.gemini import GeminiBackend
from pirobust.agent.backends.openai_compat import OpenAICompatBackend
from pirobust.config import ModelSpec, require_env


def make_backend(spec: ModelSpec) -> ModelBackend:
    key = require_env(spec.key_env)
    if spec.backend == "gemini":
        return GeminiBackend(
            spec.model_id, key, max_tokens=spec.max_tokens,
            extra_generation_config=spec.extra_generation_config,
        )
    return OpenAICompatBackend(
        spec.base_url, key, spec.model_id, max_tokens=spec.max_tokens,
        extra_payload=spec.extra_generation_config,
    )
