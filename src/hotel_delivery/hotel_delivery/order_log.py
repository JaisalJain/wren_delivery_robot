"""The order log: one SQLite file that holds every order and what the robot was doing.

The delivery manager is the only writer. An order and the robot's state always change in one transaction, before the
robot is told to do anything, so a kill at any instant leaves a log that makes sense. The web gateway only reads.
"""
import fcntl
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields
from datetime import datetime, timezone
from pathlib import Path

from . import orders as o
from .orders import Order

FILE = "orders.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
  number INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE, room INTEGER NOT NULL, items TEXT NOT NULL,
  status TEXT NOT NULL, placed_at TEXT NOT NULL, cleared INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS orders_by_room ON orders (room, number);
CREATE INDEX IF NOT EXISTS orders_by_status ON orders (status, number);
CREATE TABLE IF NOT EXISTS trip (only_row INTEGER PRIMARY KEY CHECK (only_row = 1), data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS history (
  number INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, state TEXT NOT NULL, order_id TEXT NOT NULL,
  status TEXT NOT NULL, detail TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS history_by_order ON history (order_id, number);
"""
COLUMNS = "number, id, room, items, status, placed_at, cleared"


class LogInUse(Exception):
    pass


@dataclass(frozen=True)
class Trip:
    """What the robot is doing. This is everything a restarted manager needs to know."""
    state: str = "DOCKED"
    order_id: str = ""            # the order being served; empty once it has been handed over
    room: int = 0
    bay: str = ""                 # the order whose items are in the bay
    detail: str = "Wren is at its dock."
    drive_tries: int = 0          # failed tries of the drive in progress
    undock_tries: int = 0
    verify_tries: int = 0
    dock_tries: int = 0
    pickup_until: float = 0.0     # robot clock; 0 until the guest has been told on this trip


def folder():
    """HOTEL_DATA_DIR, or generated/data in the repository."""
    if os.environ.get("HOTEL_DATA_DIR"):
        return Path(os.environ["HOTEL_DATA_DIR"])
    from hotel_layout import ROOT
    return ROOT / "generated" / "data"


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _order(row):
    return Order(number=row[0], id=row[1], room=row[2], items=tuple((n, c) for n, c in json.loads(row[3])),
                 status=row[4], placed_at=row[5], cleared=bool(row[6]))


class _Queries:
    db = None

    def _orders(self, where="", values=(), order="number"):
        return [_order(r) for r in self.db.execute(f"SELECT {COLUMNS} FROM orders {where} ORDER BY {order}", values)]

    def order(self, order_id):
        found = self._orders("WHERE id = ?", (order_id,))
        return found[0] if found else None

    def in_line(self):
        """Open orders, first come first served."""
        return self._orders(f"WHERE status IN ({','.join('?' * len(o.OPEN))})", o.OPEN)

    def for_staff(self):
        """Open orders, and those that came back and are not cleared."""
        wanted = o.OPEN + o.CAME_BACK
        return self._orders(f"WHERE cleared = 0 AND status IN ({','.join('?' * len(wanted))})", wanted)

    def latest(self, room):
        found = self._orders("WHERE room = ?", (room,), "number DESC LIMIT 1")
        return found[0] if found else None

    def over_since(self, order_id):
        """When the order was delivered or cancelled, or cleared by staff, as ISO time. None if it never was."""
        row = self.db.execute("SELECT at FROM history WHERE order_id = ? AND status IN (?, ?, 'cleared') ORDER BY number DESC "
                              "LIMIT 1", (order_id, o.DELIVERED, o.CANCELLED)).fetchone()
        return row[0] if row else None

    def trip(self):
        row = self.db.execute("SELECT data FROM trip").fetchone()
        if not row:
            return Trip()
        known = {f.name for f in fields(Trip)}
        return Trip(**{k: v for k, v in json.loads(row[0]).items() if k in known})

    def history(self, order_id=None):
        where, values = ("WHERE order_id = ?", (order_id,)) if order_id else ("", ())
        return self.db.execute(f"SELECT at, state, order_id, status, detail FROM history {where} ORDER BY number",
                               values).fetchall()


class OrderLog(_Queries):
    """The writer. Only one can exist per folder; the lock goes away with the process, however it ends."""

    def __init__(self, data, wait_s=0.0):
        data = Path(data)
        data.mkdir(parents=True, exist_ok=True)
        self.path = data / FILE
        self.set_aside = None
        self._lock = open(data / "manager.lock", "w")
        deadline = time.monotonic() + wait_s
        while True:
            try:
                fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    self._lock.close()
                    raise LogInUse(f"another delivery manager is already using {data}") from None
                time.sleep(0.1)
        try:
            self._open()
        except sqlite3.DatabaseError as error:
            self.db.close()
            if isinstance(error, sqlite3.OperationalError):
                raise                  # busy or full, not damaged
            # Keep the damaged file for a person to look at, and carry on taking orders.
            self.set_aside = self.path.with_name(f"orders.damaged-{time.time_ns()}.db")
            for end in ("-wal", "-shm"):
                part = Path(f"{self.path}{end}")
                if part.exists():
                    part.rename(f"{self.set_aside}{end}")
            self.path.rename(self.set_aside)
            self._open()

    def _open(self):
        self.db = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute("PRAGMA synchronous = FULL")
        self.db.executescript(SCHEMA)
        problem = self.db.execute("PRAGMA quick_check").fetchone()[0]
        if problem != "ok":
            raise sqlite3.DatabaseError(problem)

    @contextmanager
    def _all_or_nothing(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            if self.db.in_transaction:
                self.db.execute("ROLLBACK")
            raise

    def add(self, room, items, limit):
        """Stores a new order. Returns None if the room already has `limit` open ones."""
        with self._all_or_nothing():
            if sum(1 for order in self.in_line() if order.room == room) >= limit:
                return None
            order_id = secrets.token_hex(4)
            self.db.execute("INSERT INTO orders (id, room, items, status, placed_at) VALUES (?, ?, ?, ?, ?)",
                            (order_id, room, json.dumps(items), o.RECEIVED, now_iso()))
            self._note(self.trip(), order_id, o.RECEIVED, "")
        return self.order(order_id)

    def save(self, trip, statuses=None, clear=None):
        """Stores the robot's state together with every order that changed. All of it, or none."""
        with self._all_or_nothing():
            for order_id, status in (statuses or {}).items():
                self.db.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
                self._note(trip, order_id, status, trip.detail)
            if clear:
                self.db.execute("UPDATE orders SET cleared = 1 WHERE id = ?", (clear,))
                self._note(trip, clear, "cleared", "")
            if not statuses and not clear:
                self._note(trip, trip.order_id, "", trip.detail)
            self.db.execute("INSERT INTO trip VALUES (1, ?) ON CONFLICT (only_row) DO UPDATE SET data = excluded.data",
                            (json.dumps(asdict(trip)),))

    def _note(self, trip, order_id, status, detail):
        self.db.execute("INSERT INTO history (at, state, order_id, status, detail) VALUES (?, ?, ?, ?, ?)",
                        (now_iso(), trip.state, order_id, status, detail))

    def close(self):
        self.db.close()
        self._lock.close()


class OrderReader(_Queries):
    """The gateway's view. Never writes, and copes with a log that does not exist yet or has been replaced."""

    def __init__(self, data):
        self.path = Path(data) / FILE
        self._file = None
        self._version = False       # nothing seen, and nothing there yet

    def changed(self):
        """True when something was written since the last call. Cheap enough to ask many times a second."""
        version = self._ready() and (self._file, self.db.execute("PRAGMA data_version").fetchone()[0])
        if version == self._version:
            return False
        self._version = version
        return True

    def _ready(self):
        """Opens the log, or opens it again if the file is another one now."""
        try:
            info = os.stat(self.path)
            if self.db is not None and self._file == (info.st_dev, info.st_ino):
                return True
            self._drop()
            self.db = sqlite3.connect(f"{self.path.absolute().as_uri()}?mode=rw", uri=True, timeout=1.0,
                                      isolation_level=None, check_same_thread=False)
            self.db.execute("PRAGMA query_only = ON")
            self.db.execute("SELECT number FROM orders LIMIT 1")
            self.db.execute("SELECT data FROM trip")
            self._file = (info.st_dev, info.st_ino)
            return True
        except (OSError, sqlite3.Error):        # not there yet, or still being made
            self._drop()
            return False

    def _drop(self):
        if self.db is not None:
            self.db.close()
        self.db, self._file = None, None

    def _orders(self, *args, **kwargs):
        return super()._orders(*args, **kwargs) if self._ready() else []

    def over_since(self, order_id):
        return super().over_since(order_id) if self._ready() else None

    def trip(self):
        return super().trip() if self._ready() else Trip()

    def history(self, order_id=None):
        return super().history(order_id) if self._ready() else []
