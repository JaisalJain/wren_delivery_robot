"""A robot for the state machine tests: no ROS and no real time. It does what the script says, or succeeds."""
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hotel_layout"))

from hotel_layout import layout, service  # noqa: E402

from hotel_delivery import machine as m  # noqa: E402
from hotel_delivery.order_log import OrderLog  # noqa: E402
from hotel_delivery.rules import Places, Pose, Rules  # noqa: E402

RULES = Rules.from_service(service())
PLACES = Places.from_layout(layout())
SECONDS = {"drive": 10.0, "verify": 1.0, "dock": 5.0, "undock": 3.0, "relocalise": 6.0, "stop": 0.2}


class Killed(BaseException):
    """Stands for the program being killed: nothing in the machine may catch it."""


@dataclass
class Going:
    token: int
    action: str
    target: object
    how: str
    ends: float
    cancelled: bool = False


class Robot:
    """The body: it keeps going when the program is killed. `script[action]` is a list of ways to behave, used up one
    call at a time; "ok" afterwards."""

    def __init__(self, places=PLACES):
        self.places, self.now = places, 0.0
        self.pose, self.charging = places.docked, True
        self.going, self.script, self.calls, self.listener = {}, {}, [], None
        self.tags = dict(places.tags)
        self.time = lambda action: SECONDS[action]
        self.last_read = None           # (room asked for, tag seen), since the last movement

    def start(self, token, action, target=None):
        ways = self.script.get(action) or []
        how = ways.pop(0) if ways else "ok"
        self.calls.append((action, target))
        if action == "stop":
            self.going.clear()
        self.going[token] = Going(token, action, target, how, self.now + (0.1 if how == "reject" else self.time(action)))

    def cancel(self, token):
        if token in self.going and self.going[token].how != "deaf":
            self.going[token].cancelled = True

    def count(self, action):
        return sum(1 for name, _ in self.calls if name == action)

    def step(self, seconds):
        self.now += seconds
        for go in list(self.going.values()):
            if go.how in ("hang", "deaf") and not go.cancelled:
                continue
            if go.cancelled or self.now >= go.ends:
                self.going.pop(go.token, None)
                ok, tag = (False, None) if go.cancelled else self._end(go)
                if self.listener:
                    self.listener.finished(go.token, ok, go.how, tag)

    def _end(self, go):
        if go.how in ("fail", "reject"):
            return False, None
        if go.how == "lie":             # says success, does nothing
            return True, None
        if go.action == "drive":
            self.pose, self.charging, self.last_read = go.target, False, None
        elif go.action == "undock" and self.charging:
            self.pose, self.charging = self.places.staging, False
        elif go.action == "dock":
            self.pose, self.charging = self.places.docked, True
        elif go.action == "verify":
            tag = {"wrong": 999, "none": -1}.get(go.how, self.tags[go.target])
            self.last_read = (go.target, tag)
            return tag == self.places.tags[go.target], tag
        return True, None


class Service:
    """A manager without ROS: the machine, its log and the robot, with a way to kill and restart it."""

    def __init__(self, data, rules=RULES, robot=None):
        self.data, self.rules, self.robot = data, rules, robot or Robot()
        self.states, self.machine, self.log = [], None, None
        self.start()

    def start(self, places=PLACES):
        self.log = OrderLog(self.data)
        self.robot.last_read = None     # what was read before a restart proves nothing after it
        self.machine = m.Machine(self.rules, places, self.log, self.robot, lambda: self.robot.now, self._changed)
        self.robot.listener = self.machine

    def _changed(self):
        state = self.machine.trip.state if self.machine else None
        if state and (not self.states or self.states[-1] != state):
            self.states.append(state)

    def kill(self):
        self.robot.listener = None
        self.log.close()

    def restart(self, away=2.0):
        """Killed at once, back after `away` seconds. The robot carries on with whatever it was told."""
        self.kill()
        self.run(away)
        self.start()

    def run(self, seconds, step=0.25, until=None):
        for _ in range(int(seconds / step)):
            self.robot.step(step)
            if self.robot.listener:
                self.machine.tick()
            if until and until():
                return True
        return until is None

    def until(self, state, seconds=3000):
        assert self.run(seconds, until=lambda: self.state == state and not self.machine.starting), \
            f"never reached {state}; stuck in {self.state}: {self.machine.trip.detail}"

    @property
    def state(self):
        return self.machine.trip.state

    def order(self, room=105, items=(("water_still", 2),)):
        return self.machine.submit(room, [{"id": n, "count": c} for n, c in items]).id

    def log_rows(self, order_id):
        """Every status the order has had, also while the program is down."""
        with sqlite3.connect(self.log.path) as db:
            return [row[0] for row in db.execute("SELECT status FROM history WHERE order_id = ? AND status != '' ORDER BY number",
                                                 (order_id,))]

    def status(self, order_id):
        return self.log.order(order_id).status

    def send(self, room=105):
        """Orders, loads and sends."""
        order_id = self.order(room)
        self.until(m.WAITING_FOR_LOAD)
        self.machine.act(order_id, "loaded")
        return order_id


__all__ = ["RULES", "PLACES", "Robot", "Service", "Killed", "Pose", "m"]
