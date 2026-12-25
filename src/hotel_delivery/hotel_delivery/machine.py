"""What the robot does next. Plain Python: no ROS, no threads, no clock of its own.

The machine is told four kinds of things: a person's request (`submit`, `act`, `retry_docking`), the end of a robot
action (`finished`), how far there is to go (`progress`), and that time has passed (`tick`).

Four habits keep orders safe:
- A new state is stored before the robot is asked to act on it (`_go`), so a restart always knows more than the robot.
- Every robot action goes through `_start`, which promises that its `done` is called exactly once: with the result, or
  after a time limit and a cancel. No state can wait for ever on something that never answers.
- An action's own "success" is never enough. The battery and the position have to agree.
- Only `_tag_read` may say that the robot has arrived, and only straight after reading the right tag. A restart takes the
  announcement back until the tag has been read again, because nothing else proves that the robot is still at that door.

`robot` is the way to the real thing, and to a pretend one in the tests:
    robot.pose        Pose, or None when it is not known at the moment
    robot.charging    True, False, or None before the battery has been heard
    robot.start(token, action, target)    action: drive (Pose), verify (room), dock, undock, relocalise, stop
    robot.cancel(token)
"""
import math
import sqlite3
from dataclasses import dataclass, replace
from typing import Any, Callable, Optional

from . import orders as o
from .orders import Refused

DOCKED = "DOCKED"
WAITING_FOR_LOAD = "WAITING_FOR_LOAD"
UNDOCKING = "UNDOCKING"
TRAVELLING = "TRAVELLING"
VERIFYING = "VERIFYING"
WAITING_FOR_PICKUP = "WAITING_FOR_PICKUP"
RETURNING = "RETURNING"
DOCKING = "DOCKING"
NEEDS_HELP = "NEEDS_HELP"

STATES = (DOCKED, WAITING_FOR_LOAD, UNDOCKING, TRAVELLING, VERIFYING, WAITING_FOR_PICKUP, RETURNING, DOCKING, NEEDS_HELP)
OUTWARD = (UNDOCKING, TRAVELLING, VERIFYING, WAITING_FOR_PICKUP)     # loaded, with an order to hand over

NEAR = 0.5              # m: close enough to a goal to believe that the drive ended there
IN_FRONT = 0.15         # m, and rad: still standing as it should to read a tag
AT_DOCK = 0.05          # m: used only while the battery has not been heard
MOVED = 0.25            # m: less than this is not progress
GOT_ON = 2.0            # m nearer to the goal: what blocks the way now is something else
LOOK_AWAY = 1.0         # s between two tries on a blocked way, during which the robot does not look
CRUISE = 0.85           # part of the top speed that a normal trip averages


@dataclass
class _Job:
    token: int
    action: str
    ends: float
    done: Callable
    target: Any = None
    why: str = ""                       # set once it has been cancelled
    seen_at: Any = None                 # where the robot was when it last made progress
    seen_when: float = 0.0
    distance: Optional[float] = None
    once_moving: str = ""               # what to tell staff as soon as the robot gets on


@dataclass
class _Pause:
    until: float
    then: Callable
    when: Optional[Callable] = None     # ends the pause early


class Machine:
    def __init__(self, rules, places, log, robot, clock, changed=lambda: None, say=lambda text: None):
        self.rules, self.places, self.log, self.robot, self.clock = rules, places, log, robot, clock
        self._changed, self._say = changed, say
        self.trip = self._take_back_arrival(self._leave_unknown_rooms(log.trip()))
        self.starting = True            # until the robot has been stopped and found
        self._stopped = False
        self._started_at = None
        self._job = None
        self._wait = None
        self._stood = 0.0               # s without getting anywhere when the last action ended
        self._token = 0
        self._begin = {
            DOCKED: self._next_order, WAITING_FOR_LOAD: lambda: None, UNDOCKING: self._undock,
            TRAVELLING: self._drive_to_room, VERIFYING: self._read_tag, WAITING_FOR_PICKUP: lambda: None,
            RETURNING: self._drive_home, DOCKING: self._dock, NEEDS_HELP: lambda: None}

    # ------------------------------------------------------------ requests from people

    def submit(self, room, items):
        """Stores an order and returns it."""
        if room not in self.places.stops:
            raise Refused("not_found", "We do not know that room.")
        items = o.check_items(self.rules, items)
        try:
            order = self.log.add(room, items, self.rules.open_orders_per_room)
        except sqlite3.Error as error:
            self._say(f"an order could not be stored: {error}")
            raise Refused("robot_unavailable", "We cannot take orders right now. Please try again in a moment.") from None
        if order is None:
            raise Refused("open_order_exists", "Your last order is still on its way. You can order again once it is with you.")
        self._changed()
        if self.trip.state == DOCKED and not self.starting:
            self._next_order()
        return self.log.order(order.id)

    def act(self, order_id, action):
        """loaded, collected, cancel or clear. Repeating one that already took effect is not an error, because a
        tablet that lost the answer will ask again."""
        order, trip = self.log.order(order_id), self.trip
        if order is None:
            raise Refused("not_found", "We could not find that order.")
        serving = order_id == trip.order_id
        if action == "loaded":
            if order.status not in (o.RECEIVED, o.BEING_PREPARED, o.CANCELLED):
                return                      # it has been loaded before, or it could not have come this far
            if not (serving and trip.state == WAITING_FOR_LOAD):
                raise Refused("not_allowed_now", "This order is waiting its turn." if order.status == o.RECEIVED
                              else "This order has already been sent or closed.")
            self._go(UNDOCKING, "Wren is leaving its dock.", status=o.ON_THE_WAY, bay=order_id, undock_tries=0,
                     pickup_until=0.0)
        elif action == "collected":
            if order.status == o.DELIVERED:
                return
            # While the tag is read again after a restart, a guest who took the items before it may still say so.
            again = trip.state == VERIFYING and trip.pickup_until > 0 and (self.starting or self._doing("verify"))
            if not (serving and (trip.state == WAITING_FOR_PICKUP or again)):
                raise Refused("not_allowed_now", "Wren is not at your door with this order right now.")
            self._go(RETURNING, f"Room {trip.room} has its order. Wren is on its way home.", status=o.DELIVERED,
                     order_id="", room=0, bay="", drive_tries=0)
        elif action == "cancel":
            if order.status == o.CANCELLED:
                return
            if order.status == o.RECEIVED:
                self._save(trip, {order_id: o.CANCELLED})
            elif serving and trip.state == WAITING_FOR_LOAD:
                self._go(DOCKED, "Wren is at its dock.", status=o.CANCELLED, order_id="", room=0)
            else:
                raise Refused("not_allowed_now", "Wren has already left with this order, so it can no longer be cancelled."
                              if order.open else "This order is already closed.")
        elif action == "clear":
            if order.status not in o.CAME_BACK:
                raise Refused("not_allowed_now", "Only an order that came back can be cleared.")
            if order.cleared:
                return
            # The items can only be taken out where staff can reach them. Otherwise the bay is emptied on arrival.
            if trip.bay == order_id and trip.state in (DOCKED, WAITING_FOR_LOAD, NEEDS_HELP):
                trip = replace(trip, bay="")
                if trip.state == DOCKED:
                    trip = replace(trip, detail="Wren is at its dock.")
            self._save(trip, clear=order_id)
        else:
            raise Refused("not_allowed_now", "That is not something an order can do.")

    def retry_docking(self):
        if self.trip.state != NEEDS_HELP:
            raise Refused("not_allowed_now", "Wren does not need help right now.")
        if self._docked():
            self._home()
        else:
            self._go(RETURNING, "Wren is on its way home.", drive_tries=0)

    # ------------------------------------------------------------ news from the robot

    def finished(self, token, ok, why="", tag=None):
        """An action has ended. Anything about an action we no longer wait for is ignored."""
        job = self._job
        if job is None or job.token != token:
            return
        self._job, self._stood = None, self.clock() - job.seen_when
        if not ok:
            self._say(f"{job.action}: {job.why or why or 'failed'}")
        job.done(ok, tag)

    def progress(self, token, distance):
        if self._job is not None and self._job.token == token:
            self._job.distance = distance

    def tick(self):
        now = self.clock()
        if self._started_at is None:
            self._started_at = now
            self._start("stop", self.rules.stop_timeout_s, self._has_stopped)
        if self._job is not None:
            self._watch(self._job, now)
        elif self._wait is not None and (now >= self._wait.until or (self._wait.when and self._wait.when())):
            wait, self._wait = self._wait, None
            wait.then()
        if self.starting:
            self._find_robot(now)
        elif self.trip.state == WAITING_FOR_PICKUP and self._docked():      # someone put it back there
            self._go(UNDOCKING, "Wren is leaving its dock.", status=o.ON_THE_WAY, undock_tries=0, pickup_until=0.0)
        elif self.trip.state == WAITING_FOR_PICKUP and now >= self.trip.pickup_until:
            self._go(RETURNING, f"Nobody collected the order for room {self.trip.room}. Wren is bringing it back.",
                     status=o.NOT_COLLECTED, drive_tries=0)

    def view(self):
        """What to tell everyone: the fields of DeliveryState."""
        trip, now = self.trip, self.clock()
        distance = eta = left = 0.0
        if trip.state in (UNDOCKING, TRAVELLING) and trip.room:
            distance, eta = self._still_to_go(self.places.stops[trip.room], now)
        elif trip.state == RETURNING:
            distance, eta = self._still_to_go(self.places.staging, now)
        elif trip.state == WAITING_FOR_PICKUP:
            left = max(0.0, trip.pickup_until - now)
        detail = "Wren is starting up and finding its position." if self.starting else trip.detail
        return {"state": trip.state, "order_id": trip.order_id, "room": trip.room, "distance_remaining": distance,
                "eta": eta, "pickup_seconds_left": left, "detail": detail}

    def _still_to_go(self, goal, now):
        pose, job = self.robot.pose, self._job
        if pose is None:
            distance = self.places.road(self.places.docked, goal)
        else:
            # Nav2 reports 0 until it has a path, so it is not believed when the goal is clearly further away.
            heard = job.distance if job and job.action == "drive" else None
            distance = heard if heard is not None and heard > 0.7 * pose.distance(goal) else self.places.road(pose, goal)
        extra = 3.0 if distance > NEAR else 0.0
        if self._wait is not None:
            extra += max(0.0, self._wait.until - now)
        return distance, distance / (CRUISE * self.places.max_speed) + extra

    # ------------------------------------------------------------ the two promises

    def _save(self, trip, statuses=None, clear=None):
        self.log.save(trip, statuses, clear)
        self.trip = trip
        self._changed()

    def _go(self, state, detail, status=None, **changes):
        """Stores the new state and the order's status together, then lets the robot act on it."""
        serving = changes.get("order_id") or self.trip.order_id
        if not self.starting:
            if self._job is not None:
                self.robot.cancel(self._job.token)
            self._job = self._wait = None
        self._say(f"{self.trip.state} -> {state}: {detail}")
        self._save(replace(self.trip, state=state, detail=detail, **changes), {serving: status} if status else None)
        if not self.starting:
            self._begin[state]()

    def _note(self, detail, **changes):
        self._say(detail)
        self._save(replace(self.trip, detail=detail, **changes))

    def _start(self, action, seconds, done, target=None):
        self._token += 1
        now = self.clock()
        self._job = _Job(self._token, action, now + seconds, done, target, seen_at=self.robot.pose, seen_when=now)
        self._wait = None
        self.robot.start(self._token, action, target)

    def _watch(self, job, now):
        if job.why:
            if now >= job.ends:         # it did not even confirm the cancel
                self.finished(job.token, False)
            return
        if job.action == "drive":
            pose = self.robot.pose
            if pose is not None and (job.seen_at is None or pose.distance(job.seen_at) > MOVED):
                if job.once_moving and job.seen_at is not None:
                    self._note(job.once_moving)
                    job.once_moving = ""
                job.seen_at, job.seen_when = pose, now
        if now >= job.ends:
            job.why = "took too long"
        elif job.action == "drive" and now - job.seen_when > self.rules.stall_timeout_s:
            job.why = "no movement"
        if job.why:
            job.ends = now + self.rules.cancel_wait_s
            self.robot.cancel(job.token)

    def _pause(self, seconds, then, when=None):
        self._wait = _Pause(self.clock() + seconds, then, when)

    def _doing(self, action):
        return self._job is not None and self._job.action == action

    # ------------------------------------------------------------ after a start

    def _leave_unknown_rooms(self, trip):
        """Nobody can drive to a room that has been taken off the floor plan since the order was placed, so staff take over."""
        gone = [order for order in self.log.in_line() if order.room not in self.places.stops]
        under_way = trip.state in OUTWARD
        if (under_way or trip.state == WAITING_FOR_LOAD) and trip.room not in self.places.stops:
            # What is on board stays in the bay until staff clear the order.
            trip = replace(trip, state=RETURNING if under_way else DOCKED, order_id="", room=0, drive_tries=0, pickup_until=0.0,
                           detail="Wren is on its way home." if under_way else "Wren is at its dock.")
        elif not gone:
            return trip
        for order in gone:
            self._say(f"room {order.room} is not on the floor plan any more, so its order is left to staff")
        self.log.save(trip, {order.id: o.NEEDS_STAFF for order in gone})
        return trip

    def _take_back_arrival(self, trip):
        if trip.state != WAITING_FOR_PICKUP:
            return trip
        trip = replace(trip, state=VERIFYING, detail=f"Wren is checking the tag at room {trip.room} again.")
        self.log.save(trip, {trip.order_id: o.ON_THE_WAY})
        return trip

    def _has_stopped(self, ok, _):
        self._stopped = True

    def _find_robot(self, now):
        """Works out where the robot really is. The log says what it was doing, which may no longer be true."""
        if not self._stopped:
            return
        charging, pose, waited = self.robot.charging, self.robot.pose, now - self._started_at
        lost = False
        if charging is None:
            if pose is None or waited < self.rules.server_wait_s:
                return
        elif not charging and pose is None:
            if self.trip.state in (DOCKED, WAITING_FOR_LOAD) or waited < self.rules.relocalise_timeout_s:
                return
            lost = True
        self.starting = False
        self._tidy()
        self._resume(lost)

    def _tidy(self):
        """Puts right any order that says it is being served when the log's trip is not about it."""
        astray = {order.id: o.RECEIVED if order.status == o.BEING_PREPARED else o.NEEDS_STAFF
                  for order in self.log.in_line() if order.status != o.RECEIVED and order.id != self.trip.order_id}
        if astray:
            self._save(self.trip, astray)

    def _resume(self, lost):
        trip, docked = self.trip, self._docked()
        order = self.log.order(trip.order_id) if trip.order_id else None
        outward = trip.state in OUTWARD and order is not None and order.open
        if lost:
            self._go(NEEDS_HELP, "Wren does not know where it is. Bring it to its dock, then tap Try docking again.",
                     status=o.NEEDS_STAFF if outward else None)
        elif outward and docked:
            self._go(UNDOCKING, "Wren is leaving its dock.", status=o.ON_THE_WAY, undock_tries=0, pickup_until=0.0)
        elif outward and trip.state == VERIFYING and self._in_front_of(trip.room):
            self._go(VERIFYING, trip.detail, verify_tries=0)
        elif outward:
            self._go(TRAVELLING, f"Wren is on its way to room {trip.room}.", status=o.ON_THE_WAY, drive_tries=0)
        elif docked and trip.state == WAITING_FOR_LOAD and order is not None and order.open:
            self._go(WAITING_FOR_LOAD, trip.detail)
        elif docked:
            self._home()
        elif trip.state == NEEDS_HELP:
            self._go(NEEDS_HELP, trip.detail)
        elif trip.state == WAITING_FOR_LOAD:      # not at the dock after all, so nobody can load it yet
            self._go(RETURNING, "Wren is on its way home.", status=o.RECEIVED, order_id="", room=0, drive_tries=0)
        else:
            self._go(RETURNING, "Wren is on its way home.", drive_tries=0)

    def _in_front_of(self, room):
        """Close enough to read the tag without moving, so that a guest who is just taking the items is left alone."""
        pose, stop = self.robot.pose, self.places.stops[room]
        return pose is not None and pose.distance(stop) < IN_FRONT and math.cos(pose.yaw - stop.yaw) > math.cos(IN_FRONT)

    def _docked(self):
        if self.robot.charging is not None:
            return self.robot.charging
        return self.robot.pose is not None and self.robot.pose.distance(self.places.docked) < AT_DOCK

    # ------------------------------------------------------------ the trip, state by state

    def _next_order(self):
        waiting = [order for order in self.log.in_line() if order.status == o.RECEIVED]
        if waiting:
            order = waiting[0]
            self._go(WAITING_FOR_LOAD, f"Load the order for room {order.room}, then send Wren.",
                     status=o.BEING_PREPARED, order_id=order.id, room=order.room)

    def _undock(self):
        # "Success" can mean that nothing happened, so the robot itself has to show that it has left.
        self._start("undock", self.rules.undock_timeout_s,
                    lambda ok, _: self._pause(self.rules.settle_s, self._undocked, when=self._has_left_dock))

    def _has_left_dock(self):
        pose, dock = self.robot.pose, self.places
        return not self.robot.charging and pose is not None and pose.distance(dock.docked) > dock.docked.distance(dock.staging) / 2

    def _undocked(self):
        tries = self.trip.undock_tries + 1
        # After the last try, a robot that is off the charger but close to the dock can still drive from there.
        if self._has_left_dock() or (tries >= self.rules.undock_attempts and self.robot.charging is False and self.robot.pose):
            self._go(TRAVELLING, f"Wren is on its way to room {self.trip.room}.", drive_tries=0, verify_tries=0)
        elif tries < self.rules.undock_attempts:
            self._note("Wren has not left its dock yet. It is trying again.", undock_tries=tries)
            self._undock()
        else:
            self._go(NEEDS_HELP, f"Wren cannot leave its dock. Please take the order to room {self.trip.room} by hand and "
                     "check what is holding Wren.", status=o.NEEDS_STAFF)

    def _drive(self, goal, way, arrived, gave_up, in_dock):
        """Drives to `goal`, waiting and trying again when the way is blocked. `way`: how to name it to staff.
        `in_dock`: what to do instead when the robot stands in its dock, because someone put it back there."""
        moving = self.trip.detail
        counted_from = None             # m that were left to drive when the tries began to count

        def go(blocked=False):
            if self._docked():
                return in_dock()
            start = self.robot.pose or self.places.docked
            seconds = self.rules.drive_slack_s + 4 * self.places.road(start, goal) / self.places.max_speed
            self._start("drive", seconds, ended, goal)
            self._job.once_moving = moving if blocked else ""

        def ended(ok, _):
            nonlocal counted_from
            pose = self.robot.pose
            if ok and (pose is None or pose.distance(goal) < NEAR):
                return arrived()
            tries = self.trip.drive_tries + 1
            if pose is not None:
                left = self.places.road(pose, goal)
                counted_from = left if counted_from is None else counted_from
                # Only new ground starts the count again. Shuffling to and fro in front of one blockage has to end some time.
                if counted_from - left >= GOT_ON:
                    tries, counted_from = 1, left
            if tries > self.rules.retries_on_blocked_path:
                return gave_up()
            self._note(f"{way} is blocked. Wren is waiting and will try again.", drive_tries=tries)
            # While it tries, the robot stands there and looks for a way all the time, and drives on at once when there is one. So that
            # counts as waiting, and the pause in which it does not look stays short.
            self._pause(max(LOOK_AWAY, self.rules.blocked_path_wait_s - self._stood), lambda: go(blocked=True))

        go()

    def _drive_to_room(self):
        room = self.trip.room
        self._drive(self.places.stops[room], f"The way to room {room}",
                    lambda: self._go(VERIFYING, f"Wren is checking the tag at room {room}."),
                    lambda: self._bring_back(f"The way to room {room} stayed blocked."),
                    lambda: self._go(UNDOCKING, "Wren is leaving its dock.", undock_tries=0))

    def _read_tag(self):
        self._start("verify", self.rules.verify_timeout_s, self._tag_read, self.trip.room)

    def _tag_read(self, ok, tag):
        room = self.trip.room
        if ok and tag == self.places.tags[room]:
            return self._go(WAITING_FOR_PICKUP, f"Wren is at room {room}, waiting for the guest.", status=o.ARRIVED,
                            pickup_until=self.clock() + self._time_to_collect())
        tries = self.trip.verify_tries + 1
        wrong = tag is not None and tag >= 0 and tag != self.places.tags[room]
        problem = f"The tag beside room {room} " + (f"says {tag}" if wrong else "could not be read")
        if tries >= self.rules.verify_attempts:
            return self._bring_back(f"{problem}.")
        self._note(f"{problem}. Wren is finding its position again.", verify_tries=tries)
        self._start("relocalise", self.rules.relocalise_timeout_s, lambda *_: self._go(
            TRAVELLING, f"Wren is approaching room {room} again.", drive_tries=0))

    def _time_to_collect(self):
        """What is left of it when a restart came in between, but always enough to reach the door."""
        whole = self.rules.pickup_timeout_s
        if not self.trip.pickup_until:
            return whole
        return min(whole, max(self.trip.pickup_until - self.clock(), min(self.rules.pickup_grace_s, whole)))

    def _bring_back(self, reason):
        self._go(RETURNING, f"{reason} Wren is bringing the order back.", status=o.NEEDS_STAFF, drive_tries=0)

    def _drive_home(self):
        self._drive(self.places.staging, "The way home",
                    lambda: self._go(DOCKING, "Wren is docking.", dock_tries=0),
                    lambda: self._go(NEEDS_HELP, "The way home is blocked, so Wren is waiting where it stands. Clear the way, "
                                     "then tap Try docking again."), self._home)

    def _dock(self):
        self._start("dock", self.rules.dock_timeout_s,
                    lambda ok, _: self._pause(self.rules.settle_s, self._dock_ended, when=self._docked))

    def _dock_ended(self):
        if self._docked():
            return self._home()
        tries, most = self.trip.dock_tries + 1, self.rules.docking_retries + 1
        self._note(f"Docking try {tries} of {most} did not work. Wren is backing out{' to try again' if tries < most else ''}.",
                   dock_tries=tries, drive_tries=0)
        self._drive(self.places.staging, "The way out of the dock", self._dock if tries < most else self._cannot_dock,
                    self._cannot_dock, self._home)

    def _cannot_dock(self):
        self._go(NEEDS_HELP, "Wren cannot dock and is waiting in front of its dock. Check that the dock is clear, then tap "
                 "Try docking again.")

    def _home(self):
        left = self.log.order(self.trip.bay) if self.trip.bay else None
        on_board = left is not None and left.status in o.CAME_BACK and not left.cleared
        self._go(DOCKED, f"Wren is at its dock with the items for room {left.room} still on board." if on_board
                 else "Wren is at its dock.", order_id="", room=0, bay=self.trip.bay if on_board else "",
                 drive_tries=0, undock_tries=0, verify_tries=0, dock_tries=0)
