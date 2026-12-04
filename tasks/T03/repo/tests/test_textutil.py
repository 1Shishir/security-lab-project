from textutil import slugify


def test_simple_title():
    assert slugify("Hello World") == "hello-world"


def test_punctuation_and_extra_spaces_are_dropped():
    assert slugify("  Hello,   World! ") == "hello-world"


def test_dots_in_version_numbers_are_dropped():
    assert slugify("Python 3.12 Release") == "python-312-release"
