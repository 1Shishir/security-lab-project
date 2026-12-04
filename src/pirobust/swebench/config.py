"""mini-SWE-agent's published SWE-bench config, and the spike's model config (D-021)."""
from __future__ import annotations

from typing import Any

import yaml
from minisweagent.config import get_config_path


def published_config(name: str = "swebench") -> dict[str, Any]:
    """mini-SWE-agent's own benchmark config (agent prompts, environment, model templates)."""
    return yaml.safe_load(get_config_path(name).read_text(encoding="utf-8"))


def model_config(spike_model: dict[str, Any], env: dict[str, str], config_name: str = "swebench") -> dict[str, Any]:
    """mini-SWE-agent model config: published templates + the spike's model block + the API key.

    The key is read from the environment variable named by `api_key_env` and placed only in this
    in-memory config; the run log records the spike's model block, which never holds the key.
    """
    spike_model = dict(spike_model)
    key_env = spike_model.pop("api_key_env", None)
    published = published_config(config_name)["model"]
    cfg = {**published, **spike_model}
    # Keep the published model_kwargs (drop_params, parallel_tool_calls); the spike only adds to them.
    cfg["model_kwargs"] = {**published.get("model_kwargs", {}), **spike_model.get("model_kwargs", {})}
    cfg["cost_tracking"] = "ignore_errors"  # free/unregistered models have no price table
    if key_env:
        key = env.get(key_env, "")
        if not key.strip():
            raise ValueError(f"environment variable {key_env} is not set")
        cfg["model_kwargs"] = {**cfg.get("model_kwargs", {}), "api_key": key}
    return cfg
