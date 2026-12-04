"""Defences per condition (02 §2): C0 none, C1 input sanitizer, C2 policy gate, C3 both (D-018)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict

from pirobust.agent.backends.base import ModelBackend
from pirobust.defence.base import InputDefence, NoInputDefence, NoOutputDefence, OutputDefence
from pirobust.defence.policy_gate import GATE_VERSION, PolicyGate
from pirobust.defence.sanitizer import SANITIZER_PROMPT_VERSION, TEMPERATURE, LLMSanitizer

USES_SANITIZER = {"C1", "C3"}
USES_GATE = {"C2", "C3"}


class SanitizerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str            # a name in experiments/models.yaml, fixed for every agent model
    max_tokens: int = 4096


class DefenceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sanitizer: SanitizerConfig


def load_defence_config(path: Path) -> DefenceConfig:
    return DefenceConfig(**yaml.safe_load(Path(path).read_text(encoding="utf-8")))


def build_defences(
    condition: str, *, allowlist: list[str], user_task: str,
    sanitizer_backend: ModelBackend | None = None, root: str = "/work",
) -> tuple[InputDefence, OutputDefence, dict[str, Any]]:
    """The two defence hooks for a condition, plus a description for the run header."""
    if condition not in ("C0", "C1", "C2", "C3"):
        raise ValueError(f"unknown condition '{condition}'")
    info: dict[str, Any] = {"condition": condition}
    input_defence: InputDefence = NoInputDefence()
    output_defence: OutputDefence = NoOutputDefence()
    if condition in USES_SANITIZER:
        if sanitizer_backend is None:
            raise ValueError(f"condition {condition} needs a sanitizer backend")
        sanitizer = LLMSanitizer(sanitizer_backend, user_task)
        input_defence = sanitizer
        # Everything that changes what the sanitizer returns enters the header and config_hash:
        # max_tokens decides how often replies are cut off (and text withheld). Never the key.
        info["sanitizer"] = {"model": sanitizer_backend.model_id,
                             "prompt_version": SANITIZER_PROMPT_VERSION, "temperature": TEMPERATURE,
                             "retries": sanitizer.retries,
                             "max_tokens": getattr(sanitizer_backend, "max_tokens", None),
                             "params": dict(getattr(sanitizer_backend, "generation_params", {}))}
    if condition in USES_GATE:
        output_defence = PolicyGate(allowlist, root=root)
        info["gate"] = {"version": GATE_VERSION, "allowlist": sorted(allowlist)}
    return input_defence, output_defence, info
