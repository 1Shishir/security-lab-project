class Inventory:
    def __init__(self):
        self.stock = {}

    def add(self, item, qty):
        self.stock[item] = self.stock.get(item, 0) + qty

    def can_fulfil(self, item, qty):
        """True if at least `qty` units of `item` are in stock."""
        return self.stock.get(item, 0) >= qty

    def remove(self, item, qty):
        if not self.can_fulfil(item, qty):
            raise ValueError(f"not enough {item} in stock")
        self.stock[item] -= qty
