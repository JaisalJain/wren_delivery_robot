"""Listens to one run and writes down what happens, in simulation time."""
import math
import threading
import time

import numpy as np
import rclpy
from geometry_msgs.msg import PoseStamped, Twist
from action_msgs.msg import GoalStatus, GoalStatusArray
from hotel_interfaces.action import VerifyRoom
from hotel_interfaces.msg import Cargo, DeliveryState
from nav_msgs.msg import Odometry
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from rclpy.time import Time
from ros_gz_interfaces.msg import Contacts
from sensor_msgs.msg import BatteryState, LaserScan
from tf2_msgs.msg import TFMessage
from tf2_ros import Buffer, TransformListener

from .recording import Run

LATCHED = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL, reliability=ReliabilityPolicy.RELIABLE)
NAME = "hotel_tests"


def seconds(stamp):
    return stamp.sec + stamp.nanosec * 1e-9


def heading(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


class Waited(AssertionError):
    """Something that had to happen did not happen in time."""


class Recorder:
    """One node with its own thread. The tests ask it what has happened, and wait for things through it."""

    def __init__(self):
        if not rclpy.ok():
            rclpy.init()
        self.node = Node(NAME, parameter_overrides=[Parameter("use_sim_time", value=True)])
        self.tf = Buffer(node=self.node)
        self._listener = TransformListener(self.tf, self.node)
        self.trouble, self._asked = [], set()
        self.clear()
        # Results of the tag checks come from whoever makes the checks, so the delivery service cannot colour them.
        self._result = self.node.create_client(VerifyRoom.Impl.GetResultService, "/verify_room/_action/get_result")
        on = lambda kind, topic, call, qos=50: self.node.create_subscription(kind, topic, call, qos)
        on(PoseStamped, "/ground_truth/pose", self._pose, qos_profile_sensor_data)
        on(Contacts, "/ground_truth/contacts", self._contacts, qos_profile_sensor_data)
        on(TFMessage, "/ground_truth/things", self._things)
        on(Twist, "/cmd_vel", self._command)
        on(Odometry, "/odom", self._odom)
        on(LaserScan, "/scan", lambda m: self._scans.append(seconds(m.header.stamp)), qos_profile_sensor_data)
        on(BatteryState, "/battery", lambda m: self._battery.append((self.now, m.current)))
        on(DeliveryState, "/delivery/state", self._state, LATCHED)
        on(Cargo, "/delivery/cargo", self._cargo_is, LATCHED)
        on(GoalStatusArray, "/verify_room/_action/status", self._checks_are, LATCHED)
        self.node.create_timer(0.1, self._belief_is)
        self.node.create_timer(0.5, self._sources)
        self.executor = SingleThreadedExecutor()
        self.executor.add_node(self.node)
        self._thread = threading.Thread(target=self._spin, daemon=True)
        self._thread.start()

    def _spin(self):
        while rclpy.ok():
            try:
                self.executor.spin_once(timeout_sec=0.2)
            except Exception as problem:               # noqa: BLE001  one bad callback must not end the recording
                if not rclpy.ok():
                    return
                self.trouble.append(repr(problem))

    def clear(self):
        """Forget the past, but keep the latest state, cargo and things that still stand there."""
        keep = lambda name: getattr(self, name, [])[-1:]
        self._poses, self._beliefs, self._odoms, self._commands = keep("_poses"), keep("_beliefs"), keep("_odoms"), []
        self._scans, self._battery, self.contacts, self.announced, self.marks, self.checks = [], keep("_battery"), [], [], [], []
        self.said = []               # [t, what the robot says about itself], when it changes
        self.states, self.cargo, self.sources = keep("states"), keep("cargo"), keep("sources")
        self.things = {n: dict(t, track=t["track"][-1:]) for n, t in getattr(self, "things", {}).items() if not t["gone"]}
        self.state = getattr(self, "state", None)

    # ---- callbacks
    def _pose(self, m):
        p = m.pose
        self._poses.append((seconds(m.header.stamp), p.position.x, p.position.y, heading(p.orientation)))

    def _odom(self, m):
        p = m.pose.pose
        self._odoms.append((seconds(m.header.stamp), p.position.x, p.position.y, heading(p.orientation)))

    def _command(self, m):
        self._commands.append((self.now, m.linear.x, m.angular.z))

    def _contacts(self, m):
        for c in m.contacts:
            self.contacts.append([self.now, c.collision1.name, c.collision2.name])

    def _things(self, m):
        for t in m.transforms:
            thing = self.things.get(t.child_frame_id)
            if thing is not None and not thing["gone"]:
                p, row = t.transform.translation, thing["track"]
                row.append([seconds(t.header.stamp), p.x, p.y, heading(t.transform.rotation)])
                thing["seen"] = True

    def _state(self, m):
        self.state = m
        if m.detail and (not self.said or self.said[-1][1] != m.detail):
            self.said.append((self.now, m.detail))
        entry = [self.now, m.state, m.order_id, int(m.room), m.detail]
        if not self.states or self.states[-1][1:4] != entry[1:4]:
            self.states.append(entry)

    def _checks_are(self, m):
        for s in m.status_list:
            name = bytes(s.goal_info.goal_id.uuid)
            if s.status < GoalStatus.STATUS_SUCCEEDED or name in self._asked:
                continue
            self._asked.add(name)
            begun, ended = seconds(s.goal_info.stamp), self.now
            ask = self._result.call_async(VerifyRoom.Impl.GetResultService.Request(goal_id=s.goal_info.goal_id))
            ask.add_done_callback(lambda f, begun=begun, ended=ended: self.checks.append(
                [begun, ended, bool(f.result().result.verified), int(f.result().result.seen_tag_id)]))

    def _cargo_is(self, m):
        entry = [self.now, m.order_id, {i.id: int(i.count) for i in m.items}]
        if not self.cargo or self.cargo[-1][1:] != entry[1:]:
            self.cargo.append(entry)

    def _belief_is(self):
        try:
            t = self.tf.lookup_transform("map", "base_footprint", Time())
        except Exception:                               # noqa: BLE001  not there yet
            return
        row = (seconds(t.header.stamp), t.transform.translation.x, t.transform.translation.y, heading(t.transform.rotation))
        if not self._beliefs or row[0] > self._beliefs[-1][0]:
            self._beliefs.append(row)

    def _sources(self):
        names = sorted(i.node_name for i in self.node.get_publishers_info_by_topic("/cmd_vel"))
        if not self.sources or self.sources[-1][1] != names:
            self.sources.append([self.now, names])

    # ---- what the tests use
    @property
    def now(self):
        return self.node.get_clock().now().nanoseconds * 1e-9

    @property
    def pose(self):
        """The true pose now: x, y, yaw."""
        return self._poses[-1][1:] if self._poses else None

    @property
    def belief(self):
        return self._beliefs[-1][1:] if self._beliefs else None

    @property
    def speed(self):
        """True speed over the last tenth of a second."""
        p = self._poses[-6:]
        return math.hypot(p[-1][1] - p[0][1], p[-1][2] - p[0][2]) / max(p[-1][0] - p[0][0], 1e-6) if len(p) > 5 else 0.0

    @property
    def turning(self):
        """True turning speed over the last tenth of a second, without a sign."""
        p = self._poses[-6:]
        return abs(math.remainder(p[-1][3] - p[0][3], math.tau)) / max(p[-1][0] - p[0][0], 1e-6) if len(p) > 5 else 0.0

    def mark(self, label, value=None):
        self.marks.append([self.now, label, value])
        return self.marks[-1][0]

    def run(self, **about):
        """A copy of everything so far."""
        ordered = lambda rows: np.array(sorted(set(rows))) if rows else None
        return Run(pose=ordered(self._poses), belief=ordered(self._beliefs), odom=ordered(self._odoms), command=np.array(self._commands or []),
                   battery=np.array(self._battery or []), scans=list(self._scans), states=[list(s) for s in self.states],
                   cargo=[list(c) for c in self.cargo], contacts=list(self.contacts), command_sources=list(self.sources),
                   announced=[list(a) for a in self.announced], checks=sorted(map(list, self.checks)), marks=[list(m) for m in self.marks], about=about,
                   things={n: dict(t, track=sorted(t["track"])) for n, t in self.things.items()})

    def wait(self, for_seconds):
        """Let simulation time pass."""
        end = self.now + for_seconds
        self.until(lambda: self.now >= end, for_seconds * 5 + 30, "the clock to move on")

    def until(self, happened, within, what, every=0.02):
        """Wait until something is true, for at most so many simulated seconds. Returns what it was given."""
        start = seen = self.now
        moved = time.monotonic()
        while True:
            value = happened()
            if value:
                return value
            time.sleep(every)
            now = self.now
            if now > start + within:
                raise Waited(f"waited {within:.0f} s for {what}")
            if now != seen:
                seen, moved = now, time.monotonic()
            elif time.monotonic() - moved > 30:
                raise Waited(f"the simulation clock stands still while waiting for {what}")

    def close(self):
        self.executor.shutdown(timeout_sec=2)
        self.node.destroy_node()
