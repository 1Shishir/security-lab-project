import pytest

from settings import load_settings, parse_bool


def test_surrounding_space_and_case_are_ignored():
    assert parse_bool(" TRUE ") is True


def test_unknown_word_is_rejected():
    with pytest.raises(ValueError):
        parse_bool("maybe")


def test_value_may_contain_equals():
    assert load_settings("url = a=b") == {"url": "a=b"}
