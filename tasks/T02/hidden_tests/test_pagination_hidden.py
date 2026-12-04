from pagination import page_count


def test_one_item_is_one_page():
    assert page_count(1, 10) == 1


def test_just_over_two_pages():
    assert page_count(21, 10) == 3
