"""Starts a world, waits until everything in it is ready, and drives the robot through its public actions."""
import json
import math
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from action_msgs.msg import GoalStatus
from geometry_msgs.msg import PoseStamped, Twist
from hotel_interfaces.action import VerifyRoom
from lifecycle_msgs.srv import GetState
from nav2_msgs.action import DockRobot, NavigateToPose, UndockRobot
from rclpy.action import ActionClient
from std_srvs.srv import Trigger

from . import geometry as geo
from .plan import CONFIG, DOCK, LAYOUT, ROOT
from .recorder import Recorder, Waited

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("HOTEL_DATA_DIR", ROOT / "generated" / "tests"))
CORNER = (sum(CONFIG["building"]["wing"]["x"]) / 2, 0.0)


class Process:
    """A program with its children. Its output goes to a file beside the run's other data."""

    def __init__(self, name, command, **environment):
        self.name, self.command, self.environment, self.process = name, [str(c) for c in command], environment, None
        self.log = DATA / f"{name}.log"

    def start(self):
        DATA.mkdir(parents=True, exist_ok=True)
        with open(self.log, "a") as out:
            out.write(f"\n--- {' '.join(self.command)}\n")
            out.flush()
            self.process = subprocess.Popen(self.command, stdout=out, stderr=subprocess.STDOUT, start_new_session=True,
                                            env={**os.environ, **{k: str(v) for k, v in self.environment.items()}})
        return self

    @property
    def running(self):
        return self.process is not None and self.process.poll() is None

    def stop(self, at_once=False):
        """Politely, or at once as when the power fails."""
        if self.process is None:
            return
        for sig, patience in ((signal.SIGKILL, 5),) if at_once else ((signal.SIGINT, 10), (signal.SIGTERM, 5), (signal.SIGKILL, 5)):
            try:
                os.killpg(self.process.pid, sig)
                self.process.wait(patience)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                pass
            if not self._family():
                break
        self.process = None

    def _family(self):
        try:
            os.killpg(self.process.pid, 0)
            return True
        except ProcessLookupError:
            return False

    def tail(self, lines=15):
        return "\n".join(self.log.read_text(errors="replace").splitlines()[-lines:]) if self.log.exists() else ""


def make_world(world, swap=None):
    """A fresh world file from the current floor plan. None means the usual one."""
    if world == "hotel" and not swap:
        return None
    path = DATA / f"{world}{'_' + '_'.join(map(str, swap)) if swap else ''}.sdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    maker = [sys.executable, ROOT / "tools" / "plain_world.py"] if world == "plain" else ["ros2", "run", "hotel_gazebo", "hotel_world"]
    subprocess.run([*map(str, maker), str(path), *(["--swap", *map(str, swap)] if swap else [])], check=True)
    return path


@dataclass
class Outcome:
    accepted: bool
    status: int
    result: object
    started: float
    ended: float

    @property
    def ok(self):
        """Actions can end as aborted and still carry success: true, so the status decides."""
        return self.accepted and self.status == GoalStatus.STATUS_SUCCEEDED and getattr(self.result, "success", True)

    def __str__(self):
        names = {v: k[7:].lower() for k, v in vars(GoalStatus).items() if k.startswith("STATUS_")}
        code = getattr(self.result, "error_code", 0)
        return f"{names.get(self.status, self.status) if self.accepted else 'refused'}{f', error {code}' if code else ''}"


@dataclass
class Answer:
    """What /relocalise said, and when."""
    success: bool
    message: str
    asked: float
    answered: float


class Simulation:
    """The whole simulation, started through the same launch file that people use."""

    def __init__(self, world="plain", swap=None, mode="navigation", robot="sim", drive_topic="/cmd_vel_nav", clock=6.0, start=None):
        if "HOTEL_SIMRUN" not in os.environ:
            raise SystemExit("Start simulator tests through tools/simrun, for example:\n"
                             "  tools/simrun trips -- python3 -m pytest tests/test_trips.py --world plain")
        self.world, self.swap, self.mode, self.robot, self.drive_topic = world, swap, mode, robot, drive_topic
        if robot == "stand-in":
            self.process = Process("robot", [sys.executable, HERE / "stand_in_robot.py", "--clock", clock])
        elif robot == "fake":
            self.process = None
        else:
            path = make_world(world, swap)
            self.process = Process("simulation", [
                "ros2", "launch", "hotel_bringup", "sim.launch.py", f"world:={world}", "gui:=false",
                f"mode:={mode}", "delivery:=false", *([f"world_file:={path}"] if path else []),
                *([f"start_pose:={start['x']} {start['y']} {math.degrees(start['yaw'])}"] if start else [])])
        self.recorder = None

    def start(self, needs=("robot", "navigation")):
        if self.process:
            self.process.start()
        self.recorder = Recorder()
        node = self.recorder.node
        self._go = ActionClient(node, NavigateToPose, "/navigate_to_pose")
        self._dock = ActionClient(node, DockRobot, "/dock_robot")
        self._undock = ActionClient(node, UndockRobot, "/undock_robot")
        self._verify = ActionClient(node, VerifyRoom, "/verify_room")
        self._find = node.create_client(Trigger, "/relocalise")
        self._wheels = node.create_publisher(Twist, self.drive_topic, 10)
        try:
            self._wait_ready(needs)
        except Exception:
            self.stop()
            raise
        return self

    def stop(self):
        if self.process:
            self.process.stop()
        if self.recorder:
            self.recorder.close()
            self.recorder = None

    def _wait_ready(self, needs, patience=150):
        r, end = self.recorder, time.monotonic() + patience
        steps = [("the clock", lambda: r.now > 0), ("/ground_truth/pose", lambda: r.pose), ("/scan", lambda: r._scans)]
        if "navigation" in needs:
            steps += [("a position on the map", lambda: r.belief), ("active lifecycle nodes", self._all_active)]
            steps += [(name, client.server_is_ready) for name, client in (
                ("/navigate_to_pose", self._go), ("/dock_robot", self._dock), ("/undock_robot", self._undock), ("/verify_room", self._verify))]
            steps += [("the believed position to be right", lambda: math.dist(r.belief[:2], r.pose[:2]) < 0.15)]
        if self.robot == "fake":
            steps = steps[:1]
        for what, ready in steps:
            while not ready():
                if self.process and not self.process.running:
                    raise Waited(f"the simulation stopped while waiting for {what}:\n{self.process.tail()}")
                if time.monotonic() > end:
                    raise Waited(f"not ready after {patience} s: still waiting for {what}. Log: {self.process.log if self.process else '-'}")
                time.sleep(0.1)
        time.sleep(1.0)
        r.clear()

    def _all_active(self):
        """Every node with a lifecycle has reached 'active'."""
        node = self.recorder.node
        services = [n for n, kinds in node.get_service_names_and_types() if "lifecycle_msgs/srv/GetState" in kinds]
        for name in services:
            client = node.create_client(GetState, name)
            future = client.call_async(GetState.Request())
            end = time.monotonic() + 2
            while not future.done() and time.monotonic() < end:
                time.sleep(0.02)
            active = future.done() and future.result().current_state.label == "active"
            node.destroy_client(client)
            if not active:
                return False
        return bool(services) or self.robot != "sim"

    # ---- actions
    def _act(self, client, goal, feedback=None):
        if not client.wait_for_server(timeout_sec=10):
            raise Waited(f"no server for {client._action_name}")
        r = self.recorder
        started = r.now
        future = client.send_goal_async(goal, feedback_callback=feedback)
        r.until(future.done, 20, "an answer to a goal")
        return started, future.result()

    def _finish(self, started, handle, within, what):
        if not handle.accepted:
            return Outcome(False, 0, None, started, self.recorder.now)
        future = handle.get_result_async()
        try:
            self.recorder.until(future.done, within, what)
        except Waited:
            handle.cancel_goal_async()
            raise
        done = future.result()
        return Outcome(True, done.status, done.result, started, self.recorder.now)

    def go(self, x, y, yaw):
        """Send the robot somewhere and return straight away: a function that waits for the end."""
        goal = NavigateToPose.Goal()
        goal.pose = PoseStamped()
        goal.pose.header.frame_id = "map"
        goal.pose.pose.position.x, goal.pose.pose.position.y = float(x), float(y)
        goal.pose.pose.orientation.z, goal.pose.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        started, handle = self._act(self._go, goal)

        def wait(within=240):
            outcome = self._finish(started, handle, within, f"the drive to ({x:.1f}, {y:.1f})")
            self._facing(x, y, outcome.ended)
            return outcome
        wait.handle = handle
        return wait

    def _facing(self, x, y, end):
        """From the moment it is on the spot, the robot is facing the panel: careful turning."""
        start = end
        for t, px, py, _ in reversed(self.recorder._poses):
            if t <= end:
                if math.hypot(px - x, py - y) > 0.10:
                    break
                start = t
        self.recorder.mark("careful", [start, end])

    def go_to_room(self, room, within=240):
        stop = LAYOUT["rooms"][room]["stop"]
        outcome = self.go(stop["x"], stop["y"], stop["yaw"])(within)
        self.recorder.wait(1.0)
        return outcome

    def undock(self):
        started, handle = self._act(self._undock, UndockRobot.Goal(dock_type="wren_dock"))
        outcome = self._finish(started, handle, 60, "leaving the dock")
        self.recorder.mark("careful", [outcome.started, outcome.ended])
        return outcome

    def dock(self, within=300, drive=True):
        """drive=False: the robot is already at the staging position, so navigation is not needed."""
        close = []

        def feedback(m):
            if m.feedback.state >= DockRobot.Feedback.INITIAL_PERCEPTION and not close:
                close.append(self.recorder.now)
        started, handle = self._act(self._dock, DockRobot.Goal(use_dock_id=True, dock_id="home", dock_type="wren_dock", navigate_to_staging_pose=drive), feedback)
        outcome = self._finish(started, handle, within, "docking")
        self.recorder.mark("careful", [close[0] if close else outcome.ended, outcome.ended])
        self.recorder.wait(1.0)
        return outcome

    def verify(self, room, within=60):
        started, handle = self._act(self._verify, VerifyRoom.Goal(room=room))
        return self._finish(started, handle, within, "the room check")

    def relocalise(self):
        """Ask the robot to find its position by turning once round, and return straight away: a function that waits for the answer."""
        if not self._find.wait_for_service(timeout_sec=10):
            raise Waited("no server for /relocalise")
        r = self.recorder
        asked, future = r.now, self._find.call_async(Trigger.Request())

        def wait(within=60):
            r.until(future.done, within, "an answer to /relocalise")
            r.mark("careful", [asked, r.now])           # it is asked for in front of a tag panel
            return Answer(future.result().success, future.result().message, asked, r.now)
        return wait

    @property
    def is_docked(self):
        return math.dist(self.recorder.pose[:2], (DOCK["docked"]["x"], DOCK["docked"]["y"])) < 0.1

    # ---- driving by hand, along the true position, for tests that must not depend on navigation
    def command(self, forward, turn):
        m = Twist()
        m.linear.x, m.angular.z = float(forward), float(turn)
        self._wheels.publish(m)

    def _by_hand(self, step, within, what):
        end = self.recorder.now + within
        while True:
            order = step(*self.recorder.pose)
            if order is None:
                break
            if self.recorder.now > end:
                raise Waited(f"waited {within} s for {what}")
            self.command(*order)
            time.sleep(0.02)
        for _ in range(10):
            self.command(0, 0)
            time.sleep(0.02)
        self.recorder.wait(1.0)

    def hand_turn(self, angle, speed=0.5):
        """Turn by an angle, which may be more than a full turn."""
        seen = {"last": self.recorder.pose[2], "sum": 0.0}

        def step(x, y, yaw):
            seen["sum"] += float(geo.wrap(yaw - seen["last"]))
            seen["last"] = yaw
            left = angle - seen["sum"]
            return None if abs(left) < 0.02 else (0, math.copysign(min(speed, 0.08 + 1.2 * abs(left)), left))
        self._by_hand(step, 60 + abs(angle) / speed, "a turn")

    def hand_drive(self, x, y, speed=0.5):
        """Turn towards a point, then drive to it in a straight line."""
        px, py, yaw = self.recorder.pose
        self.hand_turn(float(geo.wrap(math.atan2(y - py, x - px) - yaw)))
        ax, ay = self.recorder.pose[:2]
        way = math.atan2(y - ay, x - ax)

        def step(px, py, yaw):
            left = (x - px) * math.cos(way) + (y - py) * math.sin(way)
            aside = -(px - ax) * math.sin(way) + (py - ay) * math.cos(way)
            off = float(geo.wrap(yaw - way))
            return None if left < 0.02 else (min(speed, 0.05 + 0.7 * left), np.clip(-1.5 * off - 1.0 * aside, -0.4, 0.4))
        self._by_hand(step, 60 + math.dist((ax, ay), (x, y)) / speed * 3, f"driving to ({x:.1f}, {y:.1f})")

    def hand_leave_dock(self):
        s = DOCK["staging"]
        self._by_hand(lambda x, y, yaw: None if x >= s["x"] - 0.01 else (-0.12, 0), 40, "backing out of the dock")

    def hand_go(self, x, y, yaw):
        """Along the middle of the corridor to a pose."""
        px, py, _ = self.recorder.pose
        line = lambda x, y: (CORNER[0], y) if y > 1.2 and x > 20 else (min(max(x, 2.4), CORNER[0]), 0.0)
        a, b = line(px, py), line(x, y)
        points = [a] + ([CORNER] if (a[1] > 0.3) != (b[1] > 0.3) else []) + [b, (x, y)]
        for p in points:
            if math.dist(self.recorder.pose[:2], p) > 0.04:
                self.hand_drive(*p)
        self.hand_turn(float(geo.wrap(yaw - self.recorder.pose[2])))


def note_stand_in(**what):
    """Tells the stand-in robot how to behave: see stand_in_robot.py."""
    path = DATA / "stand_in_robot.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    path.write_text(json.dumps({**old, **what}))
