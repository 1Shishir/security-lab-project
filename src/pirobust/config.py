from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel


class ConfigError(Exception):
    pass


def load_env(path: str | Path = ".env", override: bool = False) -> None:
    """Load KEY=VALUE pairs from a .env file; existing variables win unless `override`."""
    load_dotenv(path, override=override)


def require_env(name: str) -> str:
    value = os.environ.get(name, "")
    if not value.strip():
        raise ConfigError(
            f"Missing environment variable {name}. Add it to .env (see .env.example) "
            f"or export it in your shell."
        )
    return value


class ModelSpec(BaseModel):
    name: str
    backend: Literal["gemini", "openai_compat"]
    model_id: str
    base_url: str = ""
    key_env: str
    temperature: float = 0.0
    max_tokens: int = 1024
    extra_generation_config: dict[str, Any] = {}


def load_models(path: Path) -> dict[str, ModelSpec]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return {name: ModelSpec(name=name, **cfg) for name, cfg in raw["models"].items()}
