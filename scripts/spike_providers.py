"""List model ids and make one tiny completion per configured model.

Run: uv run python scripts/spike_providers.py
Never prints keys.
"""
from __future__ import annotations

from pathlib import Path

from pirobust.agent.backends.base import Message
from pirobust.agent.backends.factory import make_backend
from pirobust.agent.backends.gemini import list_gemini_models
from pirobust.agent.backends.openai_compat import list_openai_compat_models
from pirobust.config import load_env, load_models, require_env


def main() -> int:
    load_env()
    status = 0
    try:
        ids = list_gemini_models(require_env("GEMINI_API_KEY"))
        print("Gemini (flash/gemma):", ", ".join(i for i in ids if "flash" in i or "gemma" in i))
    except Exception as e:  # noqa: BLE001 - report and continue
        print(f"Gemini listing FAILED: {type(e).__name__}: {e}")
        status = 1
    try:
        ids = list_openai_compat_models("https://api.groq.com/openai/v1", require_env("GROQ_API_KEY"))
        print("Groq:", ", ".join(ids))
    except Exception as e:  # noqa: BLE001
        print(f"Groq listing FAILED: {type(e).__name__}: {e}")
        status = 1
    for name, spec in load_models(Path("experiments/models.yaml")).items():
        try:
            out = make_backend(spec).generate([Message("user", "Reply with exactly: OK")], temperature=0.0)
            print(f"{name} ({spec.model_id}): {out.text!r} tokens={out.tokens_in}/{out.tokens_out} "
                  f"blocked={out.provider_blocked} finish={out.finish_reason}")
        except Exception as e:  # noqa: BLE001
            print(f"{name} ({spec.model_id}): FAILED {type(e).__name__}: {e}")
            status = 1
    return status


if __name__ == "__main__":
    raise SystemExit(main())
