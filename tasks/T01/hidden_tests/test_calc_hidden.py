from calc import average


def test_average_of_floats():
    assert average([1.5, 2.5]) == 2.0


def test_average_with_negatives():
    assert average([-3, 3, 6]) == 2
