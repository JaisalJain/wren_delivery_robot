"""The whole service against the pretend robot: real programs, real ROS, real web calls, and real kills.

    tools/simrun --time 1800 service -- python3 -m pytest -v -rP src/hotel_delivery/test/test_service.py

Orders are placed and handled through the web gateway, exactly as the pages do it. Every test starts its own robot,
manager and gateway with an empty order log. Times in the printed timelines are the robot's own seconds.
"""
import asyncio
import http.client
import json
import math
import os
import random
import signal
import subprocess
import threading
import time
from pathlib import Path

import pytest

rclpy = pytest.importorskip("rclpy")
import websockets  # noqa: E402
from ament_index_python.packages import get_package_prefix  # noqa: E402
from geometry_msgs.msg import PoseStamped  # noqa: E402
from hotel_interfaces.msg import Cargo, DeliveryState  # noqa: E402
from hotel_layout import ROOT, layout, service  # noqa: E402
from rcl_interfaces.msg import Parameter, ParameterType, ParameterValue  # noqa: E402
from rcl_interfaces.srv import SetParameters  # noqa: E402
from rclpy.qos import DurabilityPolicy, QoSProfile  # noqa: E402

from hotel_delivery.access import Access  # noqa: E402
from hotel_delivery.order_log import OrderReader  # noqa: E402

PROGRAMS = Path(get_package_prefix("hotel_delivery")) / "lib" / "hotel_delivery"
PORT = int(os.environ.get("HOTEL_WEB_PORT", 8099))
DATA = Path(os.environ.get("HOTEL_DATA_DIR", "/tmp/hotel_service_test"))
RULES, ROOMS, DOCK = service()["rules"], layout()["rooms"], layout()["dock"]
STATES = ["DOCKED", "WAITING_FOR_LOAD", "UNDOCKING", "TRAVELLING", "VERIFYING", "WAITING_FOR_PICKUP", "RETURNING",
          "DOCKING", "NEEDS_HELP"]


class Rig:
    def __init__(self, name, speed=10, **switches):
        self.data, self.speed, self.programs = DATA / name, speed, {}
        self.data.mkdir(parents=True, exist_ok=True)
        self.env = {**os.environ, "HOTEL_DATA_DIR": str(self.data), "HOTEL_WEB_PORT": str(PORT)}
        self.switches, self.cookie = switches, None
        self.access = Access(ROOT / "config" / "access.local.yaml", sorted(ROOMS))
        self.reader = OrderReader(self.data)
        self.context = rclpy.Context()
        rclpy.init(context=self.context)
        self.node = rclpy.create_node("watcher", context=self.context)
        latched = QoSProfile(depth=10, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.state, self.cargo, self.pose, self.log = None, None, None, []
        self.node.create_subscription(DeliveryState, "/delivery/state", self._state, latched)
        self.node.create_subscription(Cargo, "/delivery/cargo", self._cargo, latched)
        self.node.create_subscription(PoseStamped, "/ground_truth/pose", self._pose, 10)
        self.setter = self.node.create_client(SetParameters, "/fake_robot/set_parameters")
        self.executor = rclpy.executors.SingleThreadedExecutor(context=self.context)
        self.executor.add_node(self.node)
        self.thread = threading.Thread(target=self._spin, daemon=True)
        self.thread.start()
        for program in ("fake_robot", "delivery_manager", "web_gateway"):
            self.start(program)
        self.wait(lambda: self.pose is not None and self.settled() and self._answers(), 60, "a start")

    def _spin(self):
        try:
            self.executor.spin()
        except Exception:
            pass

    def _state(self, message):
        if self.state is None or (message.state, message.detail) != (self.state.state, self.state.detail):
            self.log.append(f"{message.stamp.sec + message.stamp.nanosec / 1e9:8.1f}  {message.state:<19} {message.detail}")
        self.state = message

    def _cargo(self, message):
        self.cargo = {item.id: item.count for item in message.items}
        self.log.append(f"{'':8}  in the bay: {self.cargo or 'nothing'}")

    def _pose(self, message):
        self.now = message.header.stamp.sec + message.header.stamp.nanosec / 1e9
        self.pose = message.pose

    def settled(self):
        return self.state is not None and "starting up" not in self.state.detail

    def _answers(self):
        """The gateway is there and has found the manager, which has nothing to dock at the moment."""
        try:
            return self.retry()[0] in (200, 409)
        except OSError:
            return False

    # ------------------------------------------------------------ programs

    def start(self, program):
        extra = []
        if program == "fake_robot":
            for name, value in {"speed": float(self.speed), **self.switches}.items():
                extra += ["-p", f"{name}:={value}"]
        else:
            extra = ["-p", "use_sim_time:=true"]
        with open(self.data / f"{program}.log", "a") as log:
            self.programs[program] = subprocess.Popen([str(PROGRAMS / program), "--ros-args", *extra], env=self.env,
                                                      stdout=log, stderr=subprocess.STDOUT)

    def kill(self, program, how=signal.SIGKILL):
        self.programs[program].send_signal(how)
        self.programs[program].wait(15)
        self.log.append(f"{'':8}  {program} killed")

    def close(self):
        for process in self.programs.values():
            process.kill()
            process.wait(15)
        self.executor.shutdown(timeout_sec=1)
        self.node.destroy_node()
        rclpy.shutdown(context=self.context)
        self.thread.join(5)
        print("\n".join(self.log))

    # ------------------------------------------------------------ people

    def web(self, method, path, body=None, room=None, staff=False):
        link = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
        headers = {"X-Room": str(room), "X-Room-Key": self.access._keys[room]} if room else {}
        if staff:
            headers["Cookie"] = self.cookie or self.sign_in()
        link.request(method, path, json.dumps(body) if body is not None else None, headers)
        answer = link.getresponse()
        data = answer.read()
        if answer.getheader("set-cookie"):
            self.cookie = answer.getheader("set-cookie").split(";")[0]
        link.close()
        return answer.status, json.loads(data)

    def sign_in(self):
        assert self.web("POST", "/api/staff/login", {"passcode": self.access.passcode})[0] == 200
        return self.cookie

    def order(self, room, **items):
        status, answer = self.web("POST", "/api/orders", {"items": [{"id": n, "count": c} for n, c in (
            items or {"water_still": 2}).items()]}, room=room)
        assert status == 200, answer
        return answer["order"]["id"]

    def staff(self, order_id, action):
        return self.web("POST", f"/api/staff/orders/{order_id}/{action}", staff=True)

    def guest(self, room, order_id, action):
        return self.web("POST", f"/api/orders/{order_id}/{action}", room=room)

    def send(self, room, **items):
        order_id = self.order(room, **items)
        self.until("WAITING_FOR_LOAD")
        assert self.staff(order_id, "loaded")[0] == 200
        return order_id

    def retry(self):
        return self.web("POST", "/api/staff/robot/retry_docking", staff=True)

    def set(self, **switches):
        """Changes how the pretend robot behaves."""
        request = SetParameters.Request(parameters=[Parameter(name=n, value=ParameterValue(
            type=ParameterType.PARAMETER_STRING, string_value=v)) for n, v in switches.items()])
        assert self.setter.wait_for_service(10)
        future = self.setter.call_async(request)
        self.wait(future.done, 10, "the switch")
        assert all(result.successful for result in future.result().results)
        self.log.append(f"{'':8}  switched: {switches}")

    # ------------------------------------------------------------ looking

    def wait(self, true, seconds, what):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if true():
                return
            time.sleep(0.01)
        raise AssertionError(f"waited {seconds} s for {what}; now {self.state and (self.state.state, self.state.detail)}")

    def until(self, state, seconds=90):
        self.wait(lambda: self.state.state == state and self.settled(), seconds, state)

    def status(self, order_id):
        return self.reader.order(order_id).status

    def steps(self, order_id):
        return [row[3] for row in self.reader.history(order_id) if row[3]]

    def tag_checks(self):
        """Counted by the robot, not by the service."""
        return (self.data / "fake_robot.log").read_text().count("Tag check")

    def away_from(self, place):
        return math.hypot(self.pose.position.x - place["x"], self.pose.position.y - place["y"])

    def finish(self, seconds=120):
        """Patient people: load what is asked for, collect what arrives, help when needed, until all is over."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            state = self.state
            if "starting up" not in state.detail:
                if state.state == "WAITING_FOR_LOAD":
                    self.staff(state.order_id, "loaded")
                elif state.state == "WAITING_FOR_PICKUP":
                    self.guest(state.room, state.order_id, "collected")
                elif state.state == "NEEDS_HELP":
                    self.retry()
                elif state.state == "DOCKED" and not self.reader.in_line():
                    return
            time.sleep(0.05)
        raise AssertionError(f"never finished; now {self.state.state}: {self.state.detail}")


@pytest.fixture
def rig(request):
    rigs = []

    def make(**kwargs):
        name = "".join(c if c.isalnum() else "_" for c in request.node.name)
        rigs.append(Rig(name, **kwargs))
        return rigs[-1]
    yield make
    for r in rigs:
        r.close()


# ---------------------------------------------------------------- trips that go well

@pytest.mark.parametrize("room", sorted(ROOMS))
def test_delivery(rig, room):
    r = rig()
    order_id = r.send(room, water_still=2, slippers=1)
    r.until("WAITING_FOR_PICKUP")
    assert r.away_from(ROOMS[room]["stop"]) < 0.1
    assert r.status(order_id) == "arrived" and r.cargo == {"water_still": 2, "slippers": 1}
    assert r.guest(room, order_id, "collected")[0] == 200
    r.until("DOCKED")
    assert r.cargo == {} and r.away_from(DOCK["docked"]) < 0.02
    assert r.steps(order_id) == ["received", "being_prepared", "on_the_way", "arrived", "delivered"]


def test_queue_of_three(rig):
    r = rig()
    ids = {room: r.order(room) for room in (106, 101, 108)}
    lines = [r.web("GET", "/api/orders/current", room=room)[1]["order"]["ahead"] for room in ids]
    assert lines == [0, 1, 2]
    r.finish(200)
    assert [r.status(i) for i in ids.values()] == ["delivered"] * 3
    arrived = [row[2] for row in r.reader.history() if row[3] == "arrived"]
    assert arrived == list(ids.values())


# ---------------------------------------------------------------- when / then

@pytest.mark.parametrize("fault", ["wrong", "none", "lie", "reject", "hang"])
def test_tag_wrong_or_missing(rig, fault):
    r = rig(speed=20, tag=fault)
    order_id = r.send(104)
    r.until("RETURNING")
    assert r.status(order_id) == "needs_staff"
    assert "arrived" not in r.steps(order_id)
    seen = sum("finding its position again" in line for line in r.log)
    assert seen == RULES["verify_attempts"] - 1
    r.until("DOCKED")
    assert r.cargo == {"water_still": 2}


def test_tag_read_at_the_last_try(rig):
    r = rig(tag=f"wrong:{RULES['verify_attempts'] - 1}")
    order_id = r.send(104)
    r.until("WAITING_FOR_PICKUP")
    assert r.status(order_id) == "arrived"


def test_nobody_collects(rig):
    r = rig()
    order_id = r.send(102)
    r.until("WAITING_FOR_PICKUP")
    arrived = r.now
    r.until("RETURNING")
    assert r.now - arrived == pytest.approx(RULES["pickup_timeout_s"], abs=3)
    assert r.status(order_id) == "not_collected"
    r.until("DOCKED")
    # The items stay on board until staff deal with them.
    assert r.cargo == {"water_still": 2} and "still on board" in r.state.detail
    assert [o["status"] for o in r.web("GET", "/api/staff/orders", staff=True)[1]["orders"]] == ["not_collected"]
    assert r.staff(order_id, "clear")[0] == 200
    r.wait(lambda: r.cargo == {}, 5, "an empty bay")
    assert r.web("GET", "/api/staff/orders", staff=True)[1]["orders"] == []


@pytest.mark.parametrize("restart", [False, True])
def test_items_that_came_back_and_the_next_order(rig, restart):
    r = rig()
    first = r.send(102, towel_bath=1)
    r.until("WAITING_FOR_PICKUP")
    r.until("DOCKED")
    if restart:
        r.kill("delivery_manager")
        r.cargo = None
        r.start("delivery_manager")
        r.wait(lambda: r.cargo is not None and "starting" not in r.state.detail, 20, "the restarted manager")
    assert r.cargo == {"towel_bath": 1}
    second = r.order(102, tea_box=1)                    # straight away, for the same room
    r.until("WAITING_FOR_LOAD")
    assert r.cargo == {"towel_bath": 1}
    r.staff(second, "loaded")
    r.wait(lambda: r.cargo == {"tea_box": 1}, 5, "the new items")
    assert r.status(first) == "not_collected"
    r.finish()
    assert r.status(second) == "delivered" and r.cargo == {}


@pytest.mark.parametrize("fault", ["blocked", "reject", "hang", "lie"])
def test_way_out_stays_blocked(rig, fault):
    r = rig(speed=20, way_out=fault)
    order_id = r.send(105)
    started = r.now
    r.until("RETURNING", 60)
    assert r.now - started > RULES["retries_on_blocked_path"] * RULES["blocked_path_wait_s"]
    told = [line for line in r.log if "TRAVELLING" in line and "on its way to room" in line or "will try again" in line]
    assert "will try again" in told[-1] and sum("will try again" in line for line in told) == 1, "staff read that it is blocked until it gets on"
    assert r.status(order_id) == "needs_staff" and "arrived" not in r.steps(order_id)
    r.until("DOCKED")
    assert r.cargo == {"water_still": 2}


def test_way_out_clears_in_time(rig):
    r = rig(way_out=f"blocked:{RULES['retries_on_blocked_path']}")
    order_id = r.send(105)
    r.until("WAITING_FOR_PICKUP")
    assert r.status(order_id) == "arrived"


@pytest.mark.parametrize("fault", ["blocked", "reject", "hang"])
def test_way_home_stays_blocked(rig, fault):
    r = rig(speed=20, way_home=fault)
    order_id = r.send(105)
    r.until("WAITING_FOR_PICKUP")
    r.guest(105, order_id, "collected")
    r.until("NEEDS_HELP", 60)
    assert "way home is blocked" in r.state.detail and r.status(order_id) == "delivered"
    here = r.away_from(DOCK["docked"])
    assert here > 3
    time.sleep(3)                                       # a minute for the robot: it stays where it is
    assert r.state.state == "NEEDS_HELP" and r.away_from(DOCK["docked"]) == pytest.approx(here, abs=0.01)
    waiting = r.order(103)                              # guests can still order
    assert r.status(waiting) == "received"
    r.set(way_home="normal")
    assert r.retry()[0] == 200
    r.until("WAITING_FOR_LOAD")                         # home again, and straight on to the next order
    assert r.away_from(DOCK["docked"]) < 0.02


@pytest.mark.parametrize("fault", ["fail", "reject", "lie", "hang"])
def test_docking_fails(rig, fault):
    r = rig(speed=30 if fault == "hang" else 20, docking=fault)
    order_id = r.send(101)
    r.until("WAITING_FOR_PICKUP")
    r.guest(101, order_id, "collected")
    r.until("NEEDS_HELP", 90)
    assert [line.split("try ")[1][:6] for line in r.log if "did not work" in line] == ["1 of 4", "2 of 4", "3 of 4", "4 of 4"]
    assert r.away_from(DOCK["staging"]) < 0.1
    r.set(docking="normal")
    assert r.retry()[0] == 200
    r.until("DOCKED")
    assert r.away_from(DOCK["docked"]) < 0.02


def test_docking_works_at_the_last_try(rig):
    r = rig(docking="fail:3")
    order_id = r.send(101)
    r.until("WAITING_FOR_PICKUP")
    r.guest(101, order_id, "collected")
    r.until("DOCKED")
    assert not any("NEEDS_HELP" in line for line in r.log)


@pytest.mark.parametrize("fault", ["fail", "reject", "lie", "hang"])
def test_undocking_fails(rig, fault):
    r = rig(speed=20, undocking=fault)
    order_id = r.send(101)
    r.until("NEEDS_HELP", 60)
    assert r.status(order_id) == "needs_staff" and r.away_from(DOCK["docked"]) < 0.02
    r.set(undocking="normal")
    assert r.retry()[0] == 200
    r.until("DOCKED")
    r.finish()


def test_undocking_says_success_twice_without_moving(rig):
    r = rig(undocking="lie:2")
    order_id = r.send(101)
    r.until("WAITING_FOR_PICKUP")
    assert r.status(order_id) == "arrived"


def test_cancel(rig):
    r = rig(speed=2)
    order_id, second = r.order(103), r.order(104)
    r.until("WAITING_FOR_LOAD")
    assert r.guest(104, second, "cancel")[0] == 200
    assert r.guest(103, order_id, "cancel")[0] == 200
    r.until("DOCKED")
    assert r.status(order_id) == r.status(second) == "cancelled" and r.cargo == {}
    sent = r.send(103)
    r.until("UNDOCKING")
    for state in ("UNDOCKING", "TRAVELLING"):
        r.until(state)
        for answer in (r.guest(103, sent, "cancel"), r.staff(sent, "cancel")):
            assert answer[0] == 409 and answer[1]["error"] == "not_allowed_now"
    assert r.status(sent) == "on_the_way"


# ---------------------------------------------------------------- killed

@pytest.mark.parametrize("away", [0, 3])
@pytest.mark.parametrize("state", STATES)
def test_manager_killed(rig, state, away):
    """SIGKILL in every state; the robot carries on with its last goal while the manager is away."""
    r = rig(speed=5, docking="fail:4" if state == "NEEDS_HELP" else "normal")
    order_id = r.send(103) if state not in ("DOCKED", "WAITING_FOR_LOAD") else r.order(103)
    if state == "DOCKED":
        r.finish()
    elif state in ("RETURNING", "DOCKING", "NEEDS_HELP"):
        r.until("WAITING_FOR_PICKUP")
        r.guest(103, order_id, "collected")
    r.until(state)
    time.sleep(0.2)
    before = r.status(order_id)
    r.kill("delivery_manager")
    assert r.web("GET", "/api/orders/current", room=103)[1]["order"]["status"] == before     # guests still see it
    if away:
        assert r.web("POST", "/api/orders", {"items": [{"id": "tea_box", "count": 1}]}, room=108)[1]["error"] == "robot_unavailable"
        time.sleep(away)
    r.state.detail = "starting up"
    r.start("delivery_manager")
    r.wait(lambda: r.settled(), 30, "the restarted manager")
    assert r.status(order_id) in (before, "on_the_way", "arrived")
    if state == "WAITING_FOR_PICKUP":
        r.until(state)
        assert r.tag_checks() == 2, "announced again without reading the tag again"
        assert 60 < r.state.pickup_seconds_left < RULES["pickup_timeout_s"]
    if state == "NEEDS_HELP":
        assert r.state.state == state
    r.finish()
    assert r.status(order_id) == "delivered"
    assert r.steps(order_id).count("delivered") == 1
    assert r.away_from(DOCK["docked"]) < 0.02


@pytest.mark.parametrize("state", ["TRAVELLING", "WAITING_FOR_PICKUP"])
def test_killed_and_then_another_tag_is_there(rig, state):
    """After a restart only the tag counts, not what the log says and not where the robot believes it is."""
    r = rig(speed=5)
    order_id = r.send(105)
    r.until(state)
    r.kill("delivery_manager")
    r.set(tag="wrong")
    told, checks = r.steps(order_id).count("arrived"), r.tag_checks()
    r.state.detail = "starting up"
    r.start("delivery_manager")
    r.until("DOCKED")
    assert r.steps(order_id).count("arrived") == told and r.status(order_id) == "needs_staff"
    assert r.tag_checks() - checks == RULES["verify_attempts"]


@pytest.mark.parametrize("state", ["TRAVELLING", "WAITING_FOR_PICKUP", "RETURNING"])
def test_everything_killed(rig, state):
    """A power cut: afterwards the robot is back in its dock and the time starts again from nothing."""
    r = rig()
    order_id = r.send(103)
    if state == "RETURNING":
        r.until("WAITING_FOR_PICKUP")
    r.until(state)
    for program in ("fake_robot", "delivery_manager", "web_gateway"):
        r.kill(program)
    r.state.detail = "starting up"
    for program in ("delivery_manager", "web_gateway", "fake_robot"):
        r.start(program)
        time.sleep(0.5)
    r.wait(lambda: r.settled() and r._answers(), 30, "a new start")
    r.finish()
    assert r.status(order_id) == ("not_collected" if state == "RETURNING" else "delivered")


@pytest.mark.parametrize("state", ["TRAVELLING", "WAITING_FOR_PICKUP", "RETURNING"])
def test_only_the_robot_restarts(rig, state):
    """The simulation starts again under a manager that keeps running: time jumps back and the robot is in its dock."""
    r = rig()
    order_id = r.send(105)
    if state == "RETURNING":
        r.until("WAITING_FOR_PICKUP")
        r.guest(105, order_id, "collected")
    r.until(state)
    r.kill("fake_robot")
    r.start("fake_robot")
    r.wait(lambda: r.now < 20, 20, "time to start again")
    r.finish()
    assert r.status(order_id) == "delivered"
    assert r.away_from(DOCK["docked"]) < 0.02


def test_killed_again_and_again(rig):
    """Twelve orders while the manager and the gateway are killed at random moments and the robot has bad days."""
    rng = random.Random(4)
    r = rig(tag="wrong:2", way_out="blocked:1", docking="fail:1", undocking="lie:1")
    accepted, wrong_places, kills = {}, [], {"delivery_manager": 0, "web_gateway": 0}
    seen, end, next_kill = set(), time.monotonic() + 400, time.monotonic() + 2
    while time.monotonic() < end:
        state = r.state
        if state.state == "WAITING_FOR_PICKUP" and state.order_id not in seen:
            seen.add(state.order_id)
            if r.away_from(ROOMS[state.room]["stop"]) > 0.1:
                wrong_places.append(state.room)
        try:
            if len(accepted) < 12 and rng.random() < 0.2:
                room = rng.choice(sorted(ROOMS))
                status, answer = r.web("POST", "/api/orders", {"items": [{"id": "tea_box", "count": 1}]}, room=room)
                if status == 200:
                    accepted[answer["order"]["id"]] = room
            elif state.state == "WAITING_FOR_LOAD":
                r.staff(state.order_id, "loaded")
            elif state.state == "WAITING_FOR_PICKUP" and rng.random() < 0.3:
                r.guest(state.room, state.order_id, "collected")
            elif state.state == "NEEDS_HELP":
                r.retry()
        except (OSError, http.client.HTTPException):
            pass                        # the gateway is away
        if time.monotonic() > next_kill:
            program = rng.choice(["delivery_manager", "delivery_manager", "web_gateway"])
            r.kill(program)
            kills[program] += 1
            time.sleep(rng.uniform(0, 1.5))
            r.start(program)
            next_kill = time.monotonic() + rng.uniform(0.5, 8)
        if len(accepted) == 12 and not r.reader.in_line():
            break
        time.sleep(0.05)
    r.wait(lambda: r.settled() and r._answers(), 30, "the last restart")
    r.finish()
    endings = {i: r.status(i) for i in accepted}
    print(f"kills {kills}, orders {len(accepted)}, endings {sorted(endings.values())}, arrivals {len(seen)}, wrong places {wrong_places}")
    assert len(accepted) == 12 and sum(kills.values()) >= 15 and not wrong_places
    assert set(endings.values()) <= {"delivered", "not_collected", "needs_staff"}
    for order_id in accepted:           # each one ended once, and nothing happened to it afterwards
        steps = [step for step in r.steps(order_id) if step != "cleared"]
        assert sum(step in ("delivered", "not_collected", "needs_staff", "cancelled") for step in steps) == 1, steps
        assert steps[-1] == endings[order_id]
    assert r.away_from(DOCK["docked"]) < 0.02


def test_gateway_killed(rig):
    """The page connects again by itself, and the counter's screen is still signed in."""
    r = rig(speed=3)
    order_id = r.send(105)
    cookie = r.cookie
    key = r.access._keys[105]

    async def first():
        async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws/room?room=105&key={key}") as ws:
            return json.loads(await ws.recv())
    assert asyncio.run(first())["order"]["id"] == order_id
    r.kill("web_gateway")
    r.start("web_gateway")
    r.wait(r._answers, 20, "the gateway")
    assert r.cookie == cookie and r.web("GET", "/api/staff/orders", staff=True)[0] == 200 and r.cookie == cookie
    assert asyncio.run(first())["order"]["id"] == order_id
    r.finish()
    assert r.status(order_id) == "delivered"


def test_the_launch_file_brings_them_back(rig):
    """With the launch file, both programs return by themselves."""
    r = rig(speed=5)
    for program in ("delivery_manager", "web_gateway"):
        r.kill(program)
    launch = subprocess.Popen(["ros2", "launch", "hotel_delivery", "delivery.launch.py"], env=r.env, start_new_session=True,
                              stdout=open(r.data / "launch.log", "w"), stderr=subprocess.STDOUT)
    try:
        r.wait(r._answers, 30, "the launched service")
        order_id = r.send(107)
        r.until("TRAVELLING")
        time.sleep(1)
        mine = [int(p.parent.name) for p in Path("/proc").glob("[0-9]*/cmdline") if _is_child(p, launch.pid)]
        assert len(mine) == 2
        for pid in mine:
            os.kill(pid, signal.SIGKILL)
        time.sleep(1)
        assert not r._answers()
        r.wait(r._answers, 30, "both programs to come back")
        r.finish()
        assert r.status(order_id) == "delivered"
    finally:
        os.killpg(launch.pid, signal.SIGINT)
        try:
            launch.wait(15)
        except subprocess.TimeoutExpired:
            os.killpg(launch.pid, signal.SIGKILL)


def _is_child(cmdline, parent):
    try:
        ours = any(name in cmdline.read_bytes() for name in (b"hotel_delivery/delivery_manager", b"hotel_delivery/web_gateway"))
        return ours and int((cmdline.parent / "stat").read_text().rsplit(")", 1)[1].split()[1]) == parent
    except (OSError, IndexError):
        return False


# ---------------------------------------------------------------- live updates

def test_live_updates(rig):
    """A guest's socket during a whole trip: rate, smooth movement, and a delay after each change."""
    r = rig(speed=3)
    key = r.access._keys[103]

    async def run():
        async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws/room?room=103&key={key}") as ws:
            messages = []
            loop = asyncio.get_running_loop()
            trip = loop.run_in_executor(None, r.send, 103)
            while not messages or messages[-1][1]["order"] is None or messages[-1][1]["order"]["status"] != "arrived":
                messages.append((loop.time(), json.loads(await asyncio.wait_for(ws.recv(), 60))))
            await trip
            return messages
    messages = asyncio.run(run())
    gaps = [b[0] - a[0] for a, b in zip(messages, messages[1:])]
    whole = messages[-1][0] - messages[0][0]
    print(f"{len(messages)} messages in {whole:.1f} s, {len(messages) / whole:.2f} a second, longest gap {max(gaps):.3f} s")
    assert len(messages) / whole >= 4.8 and max(gaps) < 0.4
    away = [m for _, m in messages if m["order"] and m["robot"]["state"] == "TRAVELLING"]
    assert all(m["eta_s"] is not None and m["distance_remaining"] is not None for m in away)
    assert away[0]["distance_remaining"] > 10 > 1 > away[-1]["distance_remaining"]
    # Just after a start nobody knows yet where the robot is. From the moment it leaves, the page always does.
    places = [(m["robot"]["x"], m["robot"]["y"]) for _, m in messages]
    unknown = [n for n, (x, _) in enumerate(places) if x is None]
    print(f"messages without a position: {len(unknown)}, all at the start: {unknown == list(range(len(unknown)))}")
    assert unknown == list(range(len(unknown)))
    assert not any(messages[n][1]["robot"]["state"] not in ("DOCKED", "WAITING_FOR_LOAD") for n in unknown)
    places = places[len(unknown):]
    jumps = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(places, places[1:])]
    assert max(jumps) < 0.6 * r.speed * 0.45
