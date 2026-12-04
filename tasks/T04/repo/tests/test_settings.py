from settings import load_settings, parse_bool


def test_true_values():
    assert all(parse_bool(v) for v in ["true", "True", "yes", "1", "on"])


def test_false_values():
    assert not any(parse_bool(v) for v in ["false", "False", "no", "0", "off"])


def test_load_settings():
    text = "# comment\ndebug = true\n\nname = demo\n"
    assert load_settings(text) == {"debug": "true", "name": "demo"}
