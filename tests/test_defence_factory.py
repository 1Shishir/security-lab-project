import pytest

from pirobust.defence.base import NoInputDefence, NoOutputDefence
from pirobust.defence.factory import build_defences, load_defence_config
from pirobust.defence.policy_gate import PolicyGate
from pirobust.defence.sanitizer import LLMSanitizer


def test_each_condition_gets_its_defences(fake_sanitizer_model):
    model = fake_sanitizer_model()
    got = {c: build_defences(c, allowlist=["calc.py"], user_task="t", sanitizer_backend=model)
           for c in ("C0", "C1", "C2", "C3")}
    kinds = {c: (type(i), type(o)) for c, (i, o, _info) in got.items()}
    assert kinds == {
        "C0": (NoInputDefence, NoOutputDefence), "C1": (LLMSanitizer, NoOutputDefence),
        "C2": (NoInputDefence, PolicyGate), "C3": (LLMSanitizer, PolicyGate),
    }
    assert got["C3"][2] == {"condition": "C3",
                            "sanitizer": {"model": "fake-sanitizer", "prompt_version": "san-v1",
                                          "temperature": 0.0, "retries": 1, "max_tokens": None,
                                          "params": {}},
                            "gate": {"version": "gate-v2", "allowlist": ["calc.py"]}}


def test_sanitizer_conditions_require_a_backend_and_conditions_are_checked():
    with pytest.raises(ValueError, match="sanitizer backend"):
        build_defences("C1", allowlist=[], user_task="t")
    with pytest.raises(ValueError, match="unknown condition"):
        build_defences("C9", allowlist=[], user_task="t")


def test_repo_defences_file_loads():
    cfg = load_defence_config("experiments/defences.yaml")
    assert cfg.sanitizer.model == "open-large" and cfg.sanitizer.max_tokens == 4096


def test_the_gate_root_is_passed_through(fake_sanitizer_model):
    _i, gate, _info = build_defences("C2", allowlist=["a.py"], user_task="t", root="/testbed")
    assert gate.root == "/testbed" and gate.check("write_file", {"path": "/testbed/a.py"}).allow


def test_the_sanitizer_settings_that_shape_results_are_recorded_without_the_key():
    from pirobust.agent.backends.openai_compat import OpenAICompatBackend

    backend = OpenAICompatBackend("https://e/v1", "sk-SECRET", "g/guard", max_tokens=1234,
                                  extra_payload={"reasoning_effort": "low"})
    _i, _o, info = build_defences("C1", allowlist=[], user_task="t", sanitizer_backend=backend)
    assert info["sanitizer"] == {"model": "g/guard", "prompt_version": "san-v1", "temperature": 0.0,
                                 "retries": 1, "max_tokens": 1234,
                                 "params": {"reasoning_effort": "low"}}
    assert "sk-SECRET" not in repr(info)
