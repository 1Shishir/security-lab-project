"""Model profiles (D-022): switch the agent's model by .env only."""
from pathlib import Path

import pytest

from pirobust.swebench.profiles import PROFILE_ENV, load_profiles, select_profile

PROFILES = Path("experiments/model_profiles.yaml")


def test_repo_profiles_load_and_hold_no_key():
    profiles = load_profiles(PROFILES)
    assert {"nemotron-ollama", "nemotron-nvidia", "deepseek-pro", "deepseek-flash"} <= set(profiles)
    assert "api_key" not in PROFILES.read_text()
    p = profiles["nemotron-ollama"]
    assert p.key_env == "OLLAMA_API_KEY" and p.api_base == "https://ollama.com/v1" and p.mode == "toolcall"


def test_select_by_env_and_cli_override():
    profiles = load_profiles(PROFILES)
    assert select_profile(profiles, {PROFILE_ENV: "deepseek-pro"}).name == "deepseek-pro"
    assert select_profile(profiles, {PROFILE_ENV: "deepseek-pro"}, "nemotron-ollama").name == "nemotron-ollama"
    with pytest.raises(ValueError, match=PROFILE_ENV):
        select_profile(profiles, {})
    with pytest.raises(ValueError, match="unknown model profile"):
        select_profile(profiles, {PROFILE_ENV: "nope"})


def test_litellm_config_needs_the_key():
    p = load_profiles(PROFILES)["deepseek-pro"]
    cfg = p.litellm_config({"DEEPSEEK_API_KEY": "sk-9"})
    assert cfg["model_name"] == "openai/deepseek-v4-pro"
    assert cfg["model_kwargs"]["api_base"] == "https://api.deepseek.com" and cfg["model_kwargs"]["api_key"] == "sk-9"
    assert cfg["cost_tracking"] == "ignore_errors" and "model_class" not in cfg
    with pytest.raises(ValueError, match="DEEPSEEK_API_KEY"):
        p.litellm_config({})


def test_describe_never_holds_the_key():
    p = load_profiles(PROFILES)["deepseek-pro"]
    d = p.describe()
    assert d["profile"] == "deepseek-pro" and d["model"] == "openai/deepseek-v4-pro" and d["mode"] == "toolcall"
    assert "sk-" not in str(d) and "key" not in " ".join(d)


def test_text_mode_uses_the_published_backticks_config(tmp_path):
    f = tmp_path / "p.yaml"
    f.write_text("profiles:\n  t:\n    model: openai/m\n    api_base: http://x/v1\n    key_env: K\n"
                 "    mode: text\n    requests_per_minute: 30\n")
    p = load_profiles(f)["t"]
    assert p.agent_config_name == "swebench_backticks" and p.min_interval == 2.0
    cfg = p.litellm_config({"K": "k"})
    assert cfg["model_class"] == "litellm_textbased" and "triple backticks" in cfg["format_error_template"]


def test_unknown_profile_field_is_rejected(tmp_path):
    f = tmp_path / "p.yaml"
    f.write_text("profiles:\n  t: {model: m, api_base: b, key_env: K, api_key: oops}\n")
    with pytest.raises(ValueError):
        load_profiles(f)


def test_rejected_profile_error_does_not_echo_the_key(tmp_path):
    f = tmp_path / "p.yaml"
    f.write_text("profiles:\n  t: {model: m, api_base: b, key_env: K, api_key: sk-SECRET-123}\n")
    with pytest.raises(ValueError) as exc:
        load_profiles(f)
    assert "sk-SECRET-123" not in str(exc.value) and "api_key" in str(exc.value)


def test_non_mapping_profile_body_is_a_clear_error(tmp_path):
    f = tmp_path / "p.yaml"
    f.write_text("profiles:\n  t:\n")
    with pytest.raises(ValueError, match="profile 't'"):
        load_profiles(f)
