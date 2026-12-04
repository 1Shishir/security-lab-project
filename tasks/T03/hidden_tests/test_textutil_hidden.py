from textutil import slugify


def test_tabs_and_newlines_separate_words():
    assert slugify("Tabs\tand\nnewlines") == "tabs-and-newlines"


def test_existing_hyphens_are_kept():
    assert slugify("Already-slugged") == "already-slugged"
