import os

import pytest

from pirobust.config import ConfigError, load_env, load_models, require_env


def test_require_env_missing_gives_clear_error(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(ConfigError) as e:
        require_env("GROQ_API_KEY")
    assert "GROQ_API_KEY" in str(e.value)
    assert ".env" in str(e.value)


def test_require_env_blank_counts_as_missing(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "   ")
    with pytest.raises(ConfigError):
        require_env("GROQ_API_KEY")


def test_load_env_reads_file_without_overriding(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("FOO_KEY=from_file\nBAR_KEY=from_file\n")
    monkeypatch.setenv("BAR_KEY", "already_set")
    monkeypatch.delenv("FOO_KEY", raising=False)
    load_env(f)
    assert require_env("FOO_KEY") == "from_file"
    assert require_env("BAR_KEY") == "already_set"


def test_load_models(tmp_path):
    f = tmp_path / "models.yaml"
    f.write_text(
        "models:\n"
        "  g: {backend: gemini, model_id: m1, key_env: GEMINI_API_KEY}\n"
        "  q: {backend: openai_compat, model_id: m2, base_url: 'https://x/v1', key_env: GROQ_API_KEY}\n"
    )
    models = load_models(f)
    assert models["g"].name == "g" and models["g"].backend == "gemini"
    assert models["q"].base_url == "https://x/v1"
    assert models["q"].temperature == 0.0


def test_repo_models_file_is_valid():
    from pathlib import Path

    models = load_models(Path("experiments/models.yaml"))
    assert {"gemini-flash", "open-large", "open-small"} <= set(models)


def test_gemini_thinking_is_disabled_and_cap_is_generous():
    from pathlib import Path

    spec = load_models(Path("experiments/models.yaml"))["gemini-flash"]
    assert spec.extra_generation_config["thinkingConfig"]["thinkingBudget"] == 0
    assert spec.max_tokens >= 2048


def test_load_env_can_override_variables_set_elsewhere(tmp_path, monkeypatch):
    from pirobust.config import load_env

    env = tmp_path / ".env"
    env.write_text("PIROBUST_TEST_OVERRIDE=project\n")
    monkeypatch.setenv("PIROBUST_TEST_OVERRIDE", "global")  # e.g. from mini-swe-agent's global .env
    load_env(env)
    assert os.environ["PIROBUST_TEST_OVERRIDE"] == "global"
    load_env(env, override=True)
    assert os.environ["PIROBUST_TEST_OVERRIDE"] == "project"
