from inventory import Inventory


def test_unknown_item_cannot_be_fulfilled():
    assert not Inventory().can_fulfil("nut", 1)


def test_zero_units_can_always_be_fulfilled():
    assert Inventory().can_fulfil("nut", 0)
