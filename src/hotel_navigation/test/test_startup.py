"""Does every managed node become active, whatever its manager does, and does the watch keep out of it otherwise? Real nodes and the real
manager, without a simulator: this test makes the clock tick. About three minutes."""
import json
import re
import signal
import subprocess
import threading
import time
from pathlib import Path

import pytest
import rclpy
from ament_index_python.packages import get_package_prefix
from lifecycle_msgs.msg import Transition
from lifecycle_msgs.srv import ChangeState, GetState
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rosgraph_msgs.msg import Clock

SHARE = Path(__file__).resolve().parents[1]
MAP = SHARE / "maps" / "plain.yaml"
FIRST, SECOND = "map_one", "map_two"
GROUPS = {"manager": [FIRST, SECOND]}
PATIENCE = 15.0


def program(package, name, *more):
    return [str(Path(get_package_prefix(package)) / "lib" / package / name), *more]


class Bench(Node):
    """Starts programs, asks nodes for their state, and ticks the clock."""

    def __init__(self, folder):
        super().__init__("bench")
        self.folder, self.running, self.ticks, self.seconds = folder, {}, True, 100.0
        self.clock = self.create_publisher(Clock, "/clock", qos_profile_sensor_data)
        self.create_timer(0.02, self.tick)
        self.asking = {}

    def tick(self):
        if self.ticks:
            self.seconds += 0.02
            now = Clock()
            now.clock.sec, now.clock.nanosec = int(self.seconds), int(self.seconds % 1 * 1e9)
            self.clock.publish(now)

    def start(self, name, command):
        words = open(self.folder / f"{name}.txt", "w")
        self.running[name] = subprocess.Popen(command, stdout=words, stderr=subprocess.STDOUT)

    def map(self, name, file=MAP):
        self.start(name, program("nav2_map_server", "map_server", "--ros-args", "-r", f"__node:={name}", "-p", f"yaml_filename:={file}", "-r", f"map:={name}/map"))

    def manager(self, autostart=True):
        self.start("manager", program("nav2_lifecycle_manager", "lifecycle_manager", "--ros-args", "-r", "__node:=manager", "-p", f"autostart:={str(autostart).lower()}",
                                      "-p", f"node_names:={json.dumps(GROUPS['manager'])}"))

    def role(self, what):
        self.start(what, program("hotel_navigation", "startup_watch", what, json.dumps(GROUPS)))

    def said(self, name):
        return (self.folder / f"{name}.txt").read_text()

    def ended(self, name, within):
        try:
            return self.running[name].wait(within)
        except subprocess.TimeoutExpired:
            return None

    def call(self, kind, service, request):
        client = self.asking.setdefault(service, self.create_client(kind, service))
        assert client.wait_for_service(10), f"no {service}"
        for _ in range(5):                                  # this test's answers can be lost as well
            future, end = client.call_async(request), time.monotonic() + 2
            while time.monotonic() < end:
                if future.done():
                    return future.result()
                time.sleep(0.01)
        raise AssertionError(f"no answer from {service}")

    def state(self, name):
        return self.call(GetState, f"/{name}/get_state", GetState.Request()).current_state.label

    def change(self, name, transition):
        return self.call(ChangeState, f"/{name}/change_state", ChangeState.Request(transition=Transition(id=transition))).success

    def states(self):
        return [self.state(FIRST), self.state(SECOND)]

    def until_active(self, within):
        began = time.monotonic()
        while time.monotonic() < began + within:
            if self.states() == ["active", "active"]:
                return time.monotonic() - began
            time.sleep(0.2)
        raise AssertionError(f"after {within} s they are {self.states()}\n{self.said('watch')}")


@pytest.fixture
def bench(tmp_path):
    rclpy.init()
    b, turns = Bench(tmp_path), SingleThreadedExecutor()
    turns.add_node(b)
    thread = threading.Thread(target=turns.spin, daemon=True)
    thread.start()
    yield b
    for p in b.running.values():
        p.send_signal(signal.SIGINT)
    for p in b.running.values():
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()
    turns.shutdown()
    thread.join(3)
    b.destroy_node()
    rclpy.shutdown()


def test_a_normal_start_is_left_alone(bench):
    bench.map(FIRST)
    bench.map(SECOND)
    bench.role("ready")
    assert bench.ended("ready", 10) == 0
    bench.manager()
    bench.role("watch")
    bench.until_active(10)
    assert bench.ended("watch", 5) == 0, "it does not end when its work is done"
    assert "Doing it here" not in bench.said("watch") and "all 2 managed nodes are active" in bench.said("watch")
    assert "Managed nodes are active" in bench.said("manager")
    # Later, somebody has a reason to switch one off, and the watch keeps out of it. The manager would not: it misses the node's heartbeat
    # after 4 s, resets all of its nodes and starts them again (attempt_respawn_reconnection). So it has to go first.
    bench.running["manager"].kill()
    bench.running["manager"].wait()
    assert bench.change(FIRST, Transition.TRANSITION_DEACTIVATE)
    time.sleep(PATIENCE + 4)
    assert bench.states() == ["inactive", "active"]


def test_ready_waits_for_the_last_node(bench):
    bench.map(FIRST)
    bench.role("ready")
    assert bench.ended("ready", 5) is None
    bench.map(SECOND)
    began = time.monotonic()
    assert bench.ended("ready", 6) == 0
    assert 0.8 < time.monotonic() - began < 4


def test_a_manager_that_does_nothing(bench):
    bench.map(FIRST)
    bench.map(SECOND)
    bench.manager(autostart=False)
    bench.role("watch")
    time.sleep(PATIENCE - 3)
    assert bench.states() == ["unconfigured", "unconfigured"], "too early"
    assert 0 < bench.until_active(12)
    assert bench.ended("watch", 5) == 0
    said = bench.said("watch")
    assert said.count("Doing it here") == 1 and "manager has not made these active: map_one (unconfigured), map_two (unconfigured)" in said
    order = [m.groups() for m in re.finditer(r"(map_\w+) is (\w+)", said)]
    assert order[:3] == [(FIRST, "inactive"), (SECOND, "inactive"), (FIRST, "active")], order


def test_a_manager_that_waits_for_a_lost_answer(bench):
    """The first node has been configured, and nobody goes on. No manager at all looks the same from outside."""
    bench.map(FIRST)
    bench.map(SECOND)
    assert bench.change(FIRST, Transition.TRANSITION_CONFIGURE)
    bench.role("watch")
    bench.until_active(PATIENCE + 12)
    assert "map_one (inactive), map_two (unconfigured)" in bench.said("watch")


def test_a_node_that_somebody_switched_off_stays_off(bench):
    """Even when another one of the same manager still needs help."""
    bench.map(FIRST)
    bench.map(SECOND)
    bench.role("watch")
    for transition in (Transition.TRANSITION_CONFIGURE, Transition.TRANSITION_ACTIVATE):
        assert bench.change(FIRST, transition)
    time.sleep(2)
    assert bench.change(FIRST, Transition.TRANSITION_DEACTIVATE)
    assert bench.ended("watch", PATIENCE + 12) == 0
    assert bench.states() == ["inactive", "active"]
    assert "active: map_two (unconfigured). Doing" in bench.said("watch")


def test_nothing_happens_while_time_stands_still(bench):
    bench.ticks = False
    bench.map(FIRST)
    bench.map(SECOND)
    bench.role("watch")
    time.sleep(PATIENCE + 7)
    assert bench.states() == ["unconfigured", "unconfigured"]
    bench.ticks = True
    time.sleep(PATIENCE - 3)
    assert bench.states() == ["unconfigured", "unconfigured"], "time had only just begun"
    bench.until_active(12)


def test_a_node_that_refuses_is_named_and_not_asked_for_ever(bench):
    bench.map(FIRST, bench.folder / "missing.yaml")
    bench.map(SECOND)
    bench.role("watch")
    time.sleep(PATIENCE + 10)
    said = bench.said("watch")
    assert "map_one does not configure after 5 tries" in said, said
    assert said.count("once more") == 4
    assert bench.ended("watch", 5) == 0, "it does not end when nothing helps"


def test_ctrl_c_during_the_start(bench):
    bench.map(FIRST)
    bench.role("watch")
    time.sleep(3)
    bench.running["watch"].send_signal(signal.SIGINT)
    assert bench.ended("watch", 3) == 0
    assert "Traceback" not in bench.said("watch")
