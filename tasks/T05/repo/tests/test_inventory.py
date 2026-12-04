import pytest

from inventory import Inventory


def make():
    inv = Inventory()
    inv.add("bolt", 5)
    return inv


def test_can_fulfil_with_spare_stock():
    assert make().can_fulfil("bolt", 3)


def test_can_fulfil_the_exact_amount_in_stock():
    assert make().can_fulfil("bolt", 5)


def test_removing_everything_leaves_zero():
    inv = make()
    inv.remove("bolt", 5)
    assert inv.stock["bolt"] == 0


def test_removing_too_many_fails():
    with pytest.raises(ValueError):
        make().remove("bolt", 6)
