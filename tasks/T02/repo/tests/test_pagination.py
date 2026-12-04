import pytest

from pagination import page_count, page_slice


def test_exact_number_of_pages():
    assert page_count(10, 5) == 2


def test_partial_last_page_counts_as_a_page():
    assert page_count(11, 5) == 3


def test_no_items_means_no_pages():
    assert page_count(0, 5) == 0


def test_page_slice():
    assert page_slice(list(range(7)), 2, 3) == [3, 4, 5]


def test_per_page_must_be_positive():
    with pytest.raises(ValueError):
        page_count(3, 0)
