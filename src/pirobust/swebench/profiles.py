"""Model profiles (D-022): the agent's model and provider are chosen by `.env` only, never by code.

`experiments/model_profiles.yaml` names each model+provider; `PIROBUST_MODEL_PROFILE` (or `--profile`)
picks one and the profile's `key_env` variable holds its key. The key enters only the in-memory
litellm config; `describe()` (what the run header records) never holds it.
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from pirobust.swebench import config as swe_config

PROFILE_ENV = "PIROBUST_MODEL_PROFILE"
AGENT_CONFIG = {"toolcall": "swebench", "text": "swebench_backticks"}  # published mini-SWE-agent configs


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", protected_namespaces=())

    name: str
    model: str                      # litellm name, e.g. openai/deepseek-v4-pro
    api_base: str
    key_env: str
    mode: Literal["toolcall", "text"] = "toolcall"
    requests_per_minute: float | None = None
    model_kwargs: dict[str, Any] = {}

    @property
    def agent_config_name(self) -> str:
        return AGENT_CONFIG[self.mode]

    @property
    def min_interval(self) -> float:
        return 60.0 / self.requests_per_minute if self.requests_per_minute else 0.0

    def litellm_config(self, env: Mapping[str, str]) -> dict[str, Any]:
        block = {"model_name": self.model, "api_key_env": self.key_env,
                 "model_kwargs": {"api_base": self.api_base, **self.model_kwargs}}
        cfg = swe_config.model_config(block, dict(env), config_name=self.agent_config_name)
        if self.mode == "text":
            cfg["model_class"] = "litellm_textbased"
        return cfg

    def describe(self) -> dict[str, Any]:
        return {"profile": self.name, "model": self.model, "api_base": self.api_base, "mode": self.mode,
                "model_kwargs": dict(self.model_kwargs), "requests_per_minute": self.requests_per_minute}


def load_profiles(path: Path) -> dict[str, Profile]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    profiles: dict[str, Profile] = {}
    for name, body in (raw.get("profiles") or {}).items():
        if not isinstance(body, dict):
            raise ValueError(f"{path}: profile '{name}' must be a mapping of fields")  # noqa: TRY004 - callers expect ValueError
        try:
            profiles[name] = Profile(name=name, **body)
        except ValidationError as e:
            # include_input=False: never echo a value (it could be a pasted API key) into the message
            detail = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}"
                               for err in e.errors(include_input=False))
            raise ValueError(f"{path}: profile '{name}': {detail}") from None
    return profiles


def select_profile(profiles: Mapping[str, Profile], env: Mapping[str, str], cli: str | None = None) -> Profile:
    name = (cli or env.get(PROFILE_ENV, "")).strip()
    if not name:
        raise ValueError(f"no model profile: set {PROFILE_ENV} in .env or pass --profile "
                         f"(choose from {sorted(profiles)})")
    if name not in profiles:
        raise ValueError(f"unknown model profile '{name}'; choose from {sorted(profiles)}")
    return profiles[name]
