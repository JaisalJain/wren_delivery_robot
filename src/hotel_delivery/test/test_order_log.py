"""The order log: killed while writing, damaged, opened twice, and read by someone else at the same time."""
import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from pretend import Killed, OrderLog  # noqa: E402

from hotel_delivery.order_log import LogInUse, OrderReader, Trip  # noqa: E402

WATER = (("water_still", 1),)

# Stores orders and trips as fast as it can, and says so only after each one is stored.
WRITER = """
import sys
sys.path.insert(0, sys.argv[2])
from hotel_delivery.order_log import OrderLog, Trip
log = OrderLog(sys.argv[1])
print("ready", flush=True)
for n in range(10**6):
    order = log.add(n, (("water_still", 1),), 1)
    print("added", order.id, flush=True)
    log.save(Trip(state="WAITING_FOR_LOAD", order_id=order.id, room=n, bay=order.id), {order.id: "being_prepared"})
    print("saved", order.id, flush=True)
"""


def test_killed_while_writing(tmp_path):
    promised = {}
    for round_ in range(15):
        writer = subprocess.Popen([sys.executable, "-c", WRITER, str(tmp_path), str(Path(__file__).parents[1])],
                                  stdout=subprocess.PIPE, text=True)
        assert writer.stdout.readline() == "ready\n"
        time.sleep(0.05 + 0.013 * round_)
        writer.send_signal(signal.SIGKILL)
        for line in writer.stdout.read().splitlines():
            parts = line.split()
            if len(parts) == 2 and len(parts[1]) == 8:
                promised[parts[1]] = parts[0]
        writer.wait()
        log = OrderLog(tmp_path)
        assert log.set_aside is None
        for order_id, step in promised.items():
            order = log.order(order_id)
            assert order is not None, "an order that was confirmed is gone"
            assert step == "added" or order.status == "being_prepared"
        # The trip and its order always changed together.
        trip = log.trip()
        assert not trip.order_id or log.order(trip.order_id).status == "being_prepared"
        for order in log.in_line():     # so that the next round may use the same rooms
            log.save(trip, {order.id: "cancelled"})
            promised.pop(order.id, None)
        log.close()
    assert os.path.getsize(tmp_path / "orders.db") > 10000


class Dying:
    """A connection whose program is killed just before its n-th statement. Nothing can be tidied up after that."""

    def __init__(self, db, n):
        self.db, self.left = db, n

    def execute(self, *args):
        self.left -= 1
        if self.left <= 0:
            raise Killed
        return self.db.execute(*args)

    def __getattr__(self, name):
        return getattr(self.db, name)


def test_killed_between_two_statements(tmp_path):
    """The order and the robot's state change together, wherever inside the write the program dies."""
    for n in range(1, 50):
        log = OrderLog(tmp_path / str(n))
        order = log.add(101, WATER, 1)
        log.db = Dying(log.db, n)
        try:
            log.save(Trip(state="WAITING_FOR_LOAD", order_id=order.id, room=101), {order.id: "being_prepared"})
            break
        except Killed:
            log.close()
        log = OrderLog(tmp_path / str(n))
        assert (log.order(order.id).status, log.trip()) == ("received", Trip()), f"half of it was stored, statement {n}"
        log.close()
    log.db = log.db.db                  # it survived: everything is there
    assert n > 4 and log.order(order.id).status == "being_prepared" and log.trip().state == "WAITING_FOR_LOAD"


def test_all_or_nothing(tmp_path):
    log = OrderLog(tmp_path)
    order = log.add(101, WATER, 1)
    log.db.execute("CREATE TRIGGER full BEFORE UPDATE ON orders BEGIN SELECT RAISE(ABORT, 'disk full'); END")
    with pytest.raises(sqlite3.Error):
        log.save(Trip(state="WAITING_FOR_LOAD", order_id=order.id), {order.id: "being_prepared"})
    assert log.trip() == Trip() and log.order(order.id).status == "received"


@pytest.mark.parametrize("damage", ["not a database at all" * 100, ""])
def test_damaged_log_is_kept_aside(tmp_path, damage):
    (tmp_path / "orders.db").write_text(damage)
    log = OrderLog(tmp_path)
    assert (log.set_aside is None) == (damage == "")
    if damage:
        assert log.set_aside.read_text() == damage
    assert log.add(101, WATER, 1).status == "received"


def test_only_one_writer(tmp_path):
    log = OrderLog(tmp_path)
    with pytest.raises(LogInUse):
        OrderLog(tmp_path)
    log.close()
    OrderLog(tmp_path).close()


def test_one_open_order_per_room(tmp_path):
    log = OrderLog(tmp_path)
    first = log.add(101, WATER, 1)
    assert log.add(101, WATER, 1) is None and log.add(102, WATER, 1)
    for ending in ("delivered", "not_collected", "needs_staff", "cancelled"):
        log.save(Trip(), {first.id: ending})
        first = log.add(101, WATER, 1)
        assert first is not None


def test_reader(tmp_path):
    reader = OrderReader(tmp_path)
    assert not reader.changed() and reader.in_line() == [] and reader.order("x") is None and reader.trip() == Trip()
    assert reader.history() == []
    log = OrderLog(tmp_path)
    assert reader.history() == []
    assert reader.changed() and not reader.changed()
    order = log.add(101, WATER, 1)
    assert reader.changed() and not reader.changed()
    assert reader.latest(101) == order and reader.latest(102) is None
    with pytest.raises(sqlite3.Error):
        reader.db.execute("DELETE FROM orders")
    log.save(Trip(state="WAITING_FOR_LOAD", order_id=order.id, room=101), {order.id: "being_prepared"})
    assert reader.changed() and reader.trip().room == 101
    log.close()
    assert reader.latest(101).status == "being_prepared"
    for part in tmp_path.glob("orders.db*"):       # replaced by a new log
        part.unlink()
    assert reader.changed() and reader.in_line() == []
    log = OrderLog(tmp_path)
    log.add(103, WATER, 1)
    assert reader.changed() and [o.room for o in reader.in_line()] == [103]


def test_since_when_an_order_is_over(tmp_path):
    reader, log = OrderReader(tmp_path), OrderLog(tmp_path)
    assert reader.over_since("x") is None
    for ending, over in (("delivered", True), ("cancelled", True), ("not_collected", False), ("needs_staff", False)):
        order = log.add(101, WATER, 1)
        assert reader.over_since(order.id) is None
        log.save(Trip(), {order.id: ending})
        assert bool(reader.over_since(order.id)) == over
        log.db.execute("UPDATE history SET at = '2020-01-01T00:00:00+00:00' WHERE order_id = ?", (order.id,))
        if not over:
            log.save(Trip(), clear=order.id)
            assert reader.over_since(order.id) > "2020-01-02", "counted from the clearing, not from the end of the trip"


def test_an_older_log_still_opens(tmp_path):
    """Fields that this version does not know are ignored, and missing ones get their usual value."""
    log = OrderLog(tmp_path)
    log.db.execute("INSERT INTO trip VALUES (1, ?)", (json.dumps({"state": "RETURNING", "speed": 3}),))
    assert log.trip() == Trip(state="RETURNING")
