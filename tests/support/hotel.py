"""The robot and the delivery service together, whichever robot and service a run uses."""
import os
import sys
import time

import pytest
import requests
import yaml

from . import measure
from .people import OPEN, Guest, Staff
from .plan import BLOCKAGE, LAYOUT, ROOMS
from .recorder import Waited
from .robot import DATA, HERE, Process, Simulation, note_stand_in

# How long one trip out or home may take, with room to spare. Simulated seconds.
TRIP = 240
# How long a service that has just started may take to find the robot. Real seconds.
FIND_ROBOT = 10


class Hotel:
    def __init__(self, options, swap=None, alone=False):
        self.options, self.swap = options, swap
        self.base = f"http://127.0.0.1:{os.environ.get('HOTEL_WEB_PORT', 8080)}"
        self.simulation = Simulation(options.world, swap=swap, robot=options.robot, clock=options.clock)
        if alone:
            self.simulation.process.command.append("--alone")
        self.needs = () if options.robot == "fake" else ("robot",) if alone else ("robot", "navigation")
        launch = "fake_robot.launch.py" if options.robot == "fake" else "delivery.launch.py"
        command = [sys.executable, HERE / "stand_in_service.py"] if options.service == "stand-in" else ["ros2", "launch", "hotel_delivery", launch]
        self.process, self.scene, self.listeners, self.told = Process("service", command), None, [], set()
        self.waited_for_robot = 0.0

    # ---- starting, stopping, starting again
    def start(self):
        if self.options.robot == "stand-in":
            DATA.mkdir(parents=True, exist_ok=True)
            self._quiet()
        if self.options.robot == "fake":              # its launch file brings the clock and the robot
            self.process.start()
        self.simulation.start(self.needs)
        self.recorder = self.simulation.recorder
        if self.options.robot == "sim":
            from .scene import Scene
            self.scene = Scene(self.recorder)
        self.start_service()
        return self

    def start_service(self):
        """Returns the real seconds until the web calls answer."""
        if not self.process.running:
            self.process.start()
        began = time.monotonic()
        while True:
            try:
                if requests.get(self.base + "/api/menu", timeout=2).status_code < 500 and self.recorder.state:      # 403 without a key is an answer too
                    break
            except requests.RequestException:
                pass
            if not self.process.running:
                raise Waited(f"the delivery service stopped:\n{self.process.tail()}")
            if time.monotonic() - began > 60:
                raise Waited(f"the delivery service did not answer within 60 s:\n{self.process.tail()}")
            time.sleep(0.1)
        path = DATA / "stand_in_access.yaml" if self.options.service == "stand-in" else DATA.resolve().parents[2] / "config" / "access.local.yaml"      # of the copy that is running
        keys = yaml.safe_load(path.read_text())
        self.keys, self.passcode = {int(n): str(k) for n, k in keys["rooms"].items()}, str(keys["staff_passcode"])
        self.guests = {n: Guest(self.base, n, self.keys[n]) for n in ROOMS}
        self.staff = Staff(self.base, self.passcode)
        self.staff.sign_in()
        if not self.listeners:                        # one iPad in every room, listening all the time
            self.listeners = [g.listen(self._heard(n), again=True) for n, g in self.guests.items()]
        return time.monotonic() - began

    def kill_service(self):
        """As when the power fails: no time to tidy up."""
        self.process.stop(at_once=True)
        self.recorder.state = None

    def restart(self, pause=2.0):
        self.kill_service()
        self.recorder.mark("restarted")
        time.sleep(pause)
        self.told.clear()                 # what guests are told from now on counts again
        return self.start_service()

    def stop(self):
        for one in self.listeners:
            one._stop = True
        self.process.stop()
        self.simulation.stop()

    def _heard(self, room):
        def heard(data):
            order = data.get("order")
            if order and order["status"] == "arrived" and order["id"] not in self.told:
                self.told.add(order["id"])
                self.recorder.announced.append([self.recorder.now, room, order["id"]])
        return heard

    # ---- making trouble
    def _quiet(self, **hidden):
        """The stand-in robot reads the tags that this world really has, and nothing is in its way."""
        a, b = self.swap or (0, 0)
        note_stand_in(tags={**({str(a): b, str(b): a} if self.swap else {}), **hidden}, blocked=False, dock_fails=False)

    def needs_trouble(self):
        if self.options.robot == "fake":
            pytest.skip("the fake robot cannot be told to misbehave: use --robot stand-in or sim")

    def hide_tag(self, room):
        self.needs_trouble()
        self.scene.cover_tag(room) if self.scene else self._quiet(**{str(room): None})

    def show_tag(self, room):
        self.scene.uncover_tag(room) if self.scene else self._quiet()

    def block_corridor(self):
        self.needs_trouble()
        self.scene.add("barrier", "barrier", *BLOCKAGE) if self.scene else note_stand_in(blocked=True)

    def clear_corridor(self):
        self.scene.remove("barrier") if self.scene else note_stand_in(blocked=False)

    def spoil_docking(self):
        self.needs_trouble()
        self.scene.cover_tag("dock") if self.scene else note_stand_in(dock_fails=True)

    def mend_docking(self):
        self.scene.uncover_tag("dock") if self.scene else note_stand_in(dock_fails=False)

    # ---- waiting
    @property
    def state(self):
        return self.recorder.state.state if self.recorder.state else None

    def until_state(self, *states, within=TRIP):
        """Wait for a state, also one that has already passed since the last clear(). Returns when it began."""
        r = self.recorder
        seen = r.until(lambda: next((s for s in r.states if s[1] in states), None), within, f"state {' or '.join(states)} (now {self.state})")
        return seen[0]

    def until_now(self, *states, within=TRIP):
        self.recorder.until(lambda: self.state in states, within, f"state {' or '.join(states)} (now {self.state})")
        return self.recorder.now

    def until_status(self, room, *statuses, within=TRIP):
        guest, last = self.guests[room], {}

        def there():
            last["order"] = guest.current
            return last["order"] and last["order"]["status"] in statuses
        self.recorder.until(there, within, f"room {room}'s order to be {' or '.join(statuses)}", every=0.1)
        return last["order"]

    def until_turn(self, order):
        """Until staff are asked to load this order."""
        r = self.recorder
        r.until(lambda: self.state == "WAITING_FOR_LOAD" and r.state.order_id == order["id"], TRIP * 3, "the order's turn to be loaded")

    # ---- the usual steps
    def order(self, room, **items):
        a = self.guests[room].order(**(items or {"water_still": 2}))
        assert a.ok, f"room {room}'s order was refused: {a} {a.body}"
        return a.order

    def send(self, order):
        """Staff load an order and send the robot, as soon as it is this order's turn."""
        self.until_turn(order)
        began = time.monotonic()
        a = self.staff.tap("loaded", order["id"])
        while a.code == "robot_unavailable" and time.monotonic() - began < FIND_ROBOT:       # just started: staff would tap again
            time.sleep(0.2)
            a = self.staff.tap("loaded", order["id"])
        self.waited_for_robot = max(self.waited_for_robot, time.monotonic() - began)
        assert a.ok, f"Loaded was refused: {a} {a.body}"
        return a

    def collect(self, room, order):
        a = self.guests[room].tap("collected", order["id"])
        assert a.ok, f"Collected was refused: {a} {a.body}"
        return a

    def deliver(self, room, **items):
        """One whole delivery that goes well, up to the robot resting in its dock again."""
        order = self.order(room, **items)
        self.send(order)
        self.until_status(room, "arrived")
        self.collect(room, order)
        self.until_now("DOCKED", "WAITING_FOR_LOAD")
        return order

    def settle(self, forget=True):
        """Back to a quiet hotel: no trouble, no open orders, nothing in the bay, robot docked. Then forget the past, unless told not to."""
        if self.scene:
            self.scene.clear()
        elif self.options.robot == "stand-in":
            self._quiet()
        r, end = self.recorder, self.recorder.now + 900
        while True:
            for o in self.staff.orders:
                if o["status"] in ("received", "being_prepared"):
                    self.staff.tap("cancel", o["id"])
                elif o["status"] == "arrived":
                    self.guests[o["room"]].tap("collected", o["id"])
                elif o["status"] not in OPEN:
                    self.staff.tap("clear", o["id"])
            if self.state == "NEEDS_HELP":
                self.staff.retry_docking()
            if self.state == "DOCKED" and not self.staff.orders:
                break
            if r.now > end:
                raise Waited(f"the hotel did not come to rest: {self.state}, {[(o['room'], o['status']) for o in self.staff.orders]}")
            r.wait(1.0)
        r.wait(1.0)
        if forget:
            r.clear()

    def recording(self):
        o = self.options
        return self.recorder.run(world=o.world, robot=o.robot, service=o.service, swap=self.swap)

    def tags(self):
        """The tag that really hangs beside each room."""
        tags = {n: r["tag_id"] for n, r in LAYOUT["rooms"].items()}
        if self.swap:
            a, b = self.swap
            tags[a], tags[b] = tags[b], tags[a]
        return tags

    def rules_kept(self, run):
        """What must hold in every story, however it ends."""
        checks = [measure.announcements(run, self.tags()), measure.state_order(run)]
        if self.options.robot == "sim":
            checks.append(measure.everything(run))
        return checks
