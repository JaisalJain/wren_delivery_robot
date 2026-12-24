"""Orders: what they contain, how they end, and why one can be refused."""
from dataclasses import dataclass

RECEIVED = "received"
BEING_PREPARED = "being_prepared"
ON_THE_WAY = "on_the_way"
ARRIVED = "arrived"
DELIVERED = "delivered"
NOT_COLLECTED = "not_collected"
NEEDS_STAFF = "needs_staff"
CANCELLED = "cancelled"

OPEN = (RECEIVED, BEING_PREPARED, ON_THE_WAY, ARRIVED)
CAME_BACK = (NOT_COLLECTED, NEEDS_STAFF)      # stay on the staff page until cleared


class Refused(Exception):
    """A request that cannot be granted, with a sentence that a guest can read."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass(frozen=True)
class Order:
    id: str
    room: int
    items: tuple            # ((menu id, count), ...)
    status: str
    placed_at: str          # ISO time, wall clock
    cleared: bool = False
    number: int = 0         # position in the log, which is the order of arrival

    @property
    def open(self):
        return self.status in OPEN


def check_items(rules, items):
    """Returns the items as ((id, count), ...) in menu order, or raises Refused."""
    wanted = {}
    try:
        pairs = [(item["id"], item["count"]) for item in items]
    except (TypeError, KeyError, IndexError):
        raise Refused("empty_order", "Please choose at least one item.") from None
    for name, count in pairs:
        if not isinstance(name, str) or name not in rules.menu:
            raise Refused("unknown_item", "One of these items is not on the menu.")
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            raise Refused("empty_order", "Please choose at least one of each item.")
        wanted[name] = wanted.get(name, 0) + count
    if not wanted:
        raise Refused("empty_order", "Please choose at least one item.")
    for name, count in wanted.items():
        item = rules.menu[name]
        if count > item["max"]:
            raise Refused("too_many_items", f"{item['name']}: {item['max']} at a time is the most we can bring.")
    if sum(wanted.values()) > rules.max_items_per_order:
        raise Refused("too_many_items", f"We can bring up to {rules.max_items_per_order} items at a time.")
    return tuple((name, wanted[name]) for name in rules.menu if name in wanted)


def as_json(order, orders_in_line, menu):
    """The shape that the web pages receive. `orders_in_line`: every open order."""
    ahead = sum(1 for other in orders_in_line if other.number < order.number) if order.open else 0
    return {"id": order.id, "room": order.room,
            "items": [{"id": name, "name": menu.get(name, {}).get("name", name), "count": count}
                      for name, count in order.items],
            "status": order.status, "placed_at": order.placed_at, "ahead": ahead, "open": order.open}
