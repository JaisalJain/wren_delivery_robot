#!/usr/bin/env python3
"""Sends the robot to its dock from all over the lobby and measures where it really stops.

    tools/simrun --time 1500 docking -- python3 src/hotel_perception/test/sim/check_docking.py --out FOLDER [--runs 10]

The robot, its odometry, smoother, collision monitor, battery and the docking server are the real ones. The rest of
navigation is a stand-in: it brings
the robot to the staging position up to 3.5 cm each way and 3 degrees wrong, on top of a position estimate that is up to
5 cm each way and 3 degrees wrong. After every docking the robot leaves again, as it would for the next delivery. At the end a box stands in the way, once behind the docked robot
and once in front of the dock, and is taken away after a while: the robot must wait, touch nothing, and then carry on.

With --runs 0 --boxes 0 it only tests the first undocking after a fresh start, and adds it to the saved summary.

Exit code 1 if any docking fails, stops more than 3 cm from the docked position, or leaving the dock fails.
"""
import argparse
import csv
import json
import math
import random
import sys
import threading
from pathlib import Path

from geometry_msgs.msg import PoseStamped
from nav2_msgs.action import DockRobot, UndockRobot
from rcl_interfaces.srv import SetParameters
from rclpy.action import ActionClient
from rclpy.parameter import Parameter
from ros_gz_interfaces.msg import Contacts
from sensor_msgs.msg import BatteryState

import worlds
from driver import STATUS, seconds, session, wrap
from hotel_layout import ROOT, config, layout

DOCK = layout()["dock"]
LIMIT = 0.03


def starts(count, seed):
    """Free places all over the lobby, the first four near its corners."""
    lobby, reach = config()["building"]["lobby"], layout()["robot"]["turning_radius"] + 0.1
    solids = [b for b in layout()["walls"] + layout()["solids"] if b["z0"] < config()["robot"]["total_height"]]
    free = lambda x, y: all(math.hypot(max(b["x0"] - x, 0, x - b["x1"]), max(b["y0"] - y, 0, y - b["y1"])) > reach for b in solids)
    rng = random.Random(seed)
    (x0, x1), (y0, y1) = lobby["x"], lobby["y"]
    places = []
    for cx, cy in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        options = [(x0 + 0.1 * i, y0 + 0.1 * j) for i in range(int((x1 - x0) * 10)) for j in range(int((y1 - y0) * 10))]
        places.append(min((p for p in options if free(*p)), key=lambda p: math.hypot(p[0] - cx, p[1] - cy)))
    while len(places) < count:
        p = (rng.uniform(x0, x1), rng.uniform(y0, y1))
        if free(*p):
            places.append(p)
    return [{"x": x, "y": y, "yaw": rng.uniform(-math.pi, math.pi)} for x, y in places[:count]]


class Docking:
    def __init__(self, driver):
        self.d = driver
        self.dock = ActionClient(driver, DockRobot, "/dock_robot")
        self.undock = ActionClient(driver, UndockRobot, "/undock_robot")
        self.readings = []           # when each reading of the dock's tag was taken, and when it arrived
        driver.create_subscription(PoseStamped, "/detected_dock_pose", lambda m: self.readings.append((seconds(m.header.stamp), driver.now())), 50)
        self.amps, self.battery_messages, self.contacts = 0.0, 0, 0
        driver.create_subscription(Contacts, "/ground_truth/contacts", lambda m: setattr(self, "contacts", self.contacts + 1), 50)
        driver.create_subscription(BatteryState, "/battery", self.on_battery, 10)
        self.setters = {n: driver.create_client(SetParameters, f"/{n}/set_parameters") for n in ("stand_in_position", "stand_in_navigation")}
        if not (self.dock.wait_for_server(60) and self.undock.wait_for_server(60)):
            raise RuntimeError("the docking server did not start")

    def on_battery(self, message):
        self.amps, self.battery_messages = message.current, self.battery_messages + 1

    def set(self, node, name, value):
        client = self.setters[node]
        client.wait_for_service(10)
        future = client.call_async(SetParameters.Request(parameters=[Parameter(name, value=value).to_parameter_msg()]))
        if not self.d.until(future.done) or not future.result().results[0].successful:
            raise RuntimeError(f"could not set {name}")

    def carry(self, pose):
        """Puts the robot down somewhere and lets its battery and its position frames notice."""
        self.d.place(pose, near=0.01)
        moved = self.d.pose_stamp
        self.d.until(lambda: self.amps < 0 and self.d.pose_stamp > moved + 0.7, 20)

    def act(self, client, goal, limit):
        """Runs an action. For docking it also returns where the robot really was when each stage began."""
        stages = []

        def note(m):
            if not stages or stages[-1][0] != m.feedback.state:
                stages.append((m.feedback.state, *(round(1000 * v) for v in self.error()[:2])))
        note = note if client is self.dock else None
        future = client.send_goal_async(goal, feedback_callback=note)
        self.d.until(future.done)
        if not future.result().accepted:
            return "refused", None, stages
        result = future.result().get_result_async()
        if not self.d.until(result.done, limit):
            return "no answer", None, stages
        return STATUS.get(result.result().status, "?"), result.result().result, stages

    def error(self):
        p, d = self.d.pose, DOCK["docked"]
        c, s = math.cos(d["yaw"]), math.sin(d["yaw"])
        dx, dy = p["x"] - d["x"], p["y"] - d["y"]
        return dx * c + dy * s, dy * c - dx * s, wrap(p["yaw"] - d["yaw"])

    def leave(self):
        """Undocks and says how it ended and how far the robot went."""
        before = dict(self.d.pose)
        status, result, _ = self.act(self.undock, UndockRobot.Goal(dock_type="wren_dock"), 90)
        self.d.until(lambda: False, 0.5)
        p = self.d.pose
        return status, bool(result and result.success), math.hypot(p["x"] - before["x"], p["y"] - before["y"])


def dock_from(driver, k, start):
    k.set("stand_in_position", "position_error", [0.0, 0.0, 0.0])
    k.set("stand_in_navigation", "arrival_error", [0.0, 0.0, 0.0])
    k.carry(start)
    return k.act(k.dock, DockRobot.Goal(use_dock_id=True, dock_id="home", navigate_to_staging_pose=True), 240)


def obstacle(driver, k, where, wait):
    """A box appears, stays for `wait` simulated seconds and goes. Says whether the robot waited and then finished."""
    robot, staging, docked = config()["robot"], DOCK["staging"], DOCK["docked"]
    contacts = k.contacts
    size = (0.3, 0.3, 0.7)                              # tall enough for the LiDAR
    if where.startswith("behind"):
        dock_from(driver, k, staging)
        at = docked["x"] + robot["length"] / 2 + 0.25 + size[0] / 2
        client, goal = k.undock, UndockRobot.Goal(dock_type="wren_dock", max_undocking_time=60.0)
    else:
        k.carry(staging)
        k.set("stand_in_navigation", "arrival_error", [0.0, 0.0, 0.0])
        at = docked["x"] - robot["length"] / 2 + 0.12
        size = (0.12, 0.3, 0.3)                         # low, so that the tag stays in view above it
        client, goal = k.dock, DockRobot.Goal(use_dock_id=True, dock_id="home", navigate_to_staging_pose=False)
    driver.world.add_box("in_the_way", size, at, docked["y"])
    begin, closest, ended = driver.now(), 9.0, []
    task = threading.Thread(target=lambda: ended.append(k.act(client, goal, 240)))
    task.start()
    while driver.now() - begin < wait:
        x = driver.pose["x"]
        gap = (at - size[0] / 2) - (x + robot["length"] / 2) if where.startswith("behind") else (x - robot["length"] / 2) - (at + size[0] / 2)
        closest = min(closest, gap)
        driver.until(lambda: False, 0.05)
    waited = not ended
    driver.world.remove("in_the_way")
    task.join()
    status, result, places = ended[0]
    driver.until(lambda: False, 0.7)
    row = {"box": where, "closest_m": round(closest, 3), "waited": waited, "then": status, "success": bool(result and result.success),
           "retries": getattr(result, "num_retries", 0), "contacts": k.contacts - contacts, "seconds": round(driver.now() - begin, 1),
           "off_mm": round(1000 * math.hypot(*k.error()[:2]), 1), "stages": places}
    row["passed"] = waited and status == "succeeded" and row["success"] and not row["contacts"] and closest > 0
    print(row, flush=True)
    if not where.startswith("behind"):
        k.leave()       # never carried out of the dock: the wheels would not know, and the server would call it docked
    return row


def first_undocking(driver, k):
    """Right after a fresh start, two seconds after the battery first says that the robot is on its dock."""
    if not driver.until(lambda: k.amps > 0.5, 30):
        first = {"status": "not tried", "moved_m": 0.0, "passed": False,
                 "why": f"{k.battery_messages} battery messages in 30 s, last current {k.amps:.1f} A, though the robot stands on its dock"}
        print("first undocking after a fresh start:", first, flush=True)
        return first
    begin = driver.now()
    driver.until(lambda: driver.now() > begin + 2)
    status, ok, moved = k.leave()
    first = {"status": status, "moved_m": round(moved, 3), "passed": status == "succeeded" and ok and moved > 0.6}
    print("first undocking after a fresh start:", first, flush=True)
    return first


def work(driver, runs, boxes, seed, out):
    rng, k, rows = random.Random(seed), Docking(driver), []
    first = first_undocking(driver, k)
    if not first["passed"] and runs:
        raise RuntimeError("the robot did not leave its dock, so nothing else can be tested")
    for i, start in enumerate(starts(runs, seed)):
        slip = lambda metres, degrees: [round(rng.uniform(-metres, metres), 3), round(rng.uniform(-metres, metres), 3), round(rng.uniform(-degrees, degrees), 2)]
        position, arrival = slip(0.05, 3.0), slip(0.035, 3.0)
        k.set("stand_in_position", "position_error", [float(v) for v in position])
        k.set("stand_in_navigation", "arrival_error", [float(v) for v in arrival])
        k.carry(start)
        k.readings.clear()
        begin = driver.now()
        status, result, places = k.act(k.dock, DockRobot.Goal(use_dock_id=True, dock_id="home", navigate_to_staging_pose=True), 240)
        took = driver.now() - begin
        driver.until(lambda: False, 0.7)            # let it come to rest
        ahead, left, turn = k.error()
        taken = [t for t, _ in k.readings]
        row = {"run": i + 1, "start_x": round(start["x"], 2), "start_y": round(start["y"], 2), "start_yaw_deg": round(math.degrees(start["yaw"])),
               "position_error": position, "arrival_error": arrival, "status": status, "success": bool(result and result.success),
               "error_code": result.error_code if result else "", "retries": result.num_retries if result else "", "seconds": round(took, 1),
               "ahead_mm": round(1000 * ahead, 1), "left_mm": round(1000 * left, 1), "turn_deg": round(math.degrees(turn), 2),
               "off_mm": round(1000 * math.hypot(ahead, left), 1), "longest_gap_s": round(max((b - a for a, b in zip(taken, taken[1:])), default=0), 2),
               "contact_mm": next((p[1:] for p in reversed(places) if p[0] == DockRobot.Feedback.WAIT_FOR_CHARGE), ""),
               "slowest_reading_s": round(max((b - a for a, b in k.readings), default=0), 2)}
        row["leaving"], row["left_ok"], moved = k.leave()
        row["moved_m"] = round(moved, 3)
        row["passed"] = status == "succeeded" and row["success"] and row["off_mm"] <= 1000 * LIMIT and row["leaving"] == "succeeded" and abs(moved - config()["dock"]["staging_distance"]) < 0.08
        rows.append(row)
        print(row, flush=True)
    blocked = [obstacle(driver, k, *case) for case in (("behind the docked robot", 8.0), ("in front of the dock", 8.0)) * boxes]
    if not rows:
        saved = out / "docking_summary.json"
        if saved.exists():
            summary = json.loads(saved.read_text())
            summary["first_undockings"].append(first)
            saved.write_text(json.dumps(summary, indent=1))
        return first["passed"] and all(b["passed"] for b in blocked)
    with open(out / "docking.csv", "w", newline="") as f:
        w = csv.DictWriter(f, rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    passed = sum(r["passed"] for r in rows)
    summary = {"dockings": len(rows), "passed": passed, "worst_off_mm": max(r["off_mm"] for r in rows), "mean_off_mm": round(sum(r["off_mm"] for r in rows) / len(rows), 1),
               "worst_turn_deg": max(abs(r["turn_deg"]) for r in rows), "retries": sum(int(r["retries"] or 0) for r in rows), "first_undockings": [first], "obstacles": blocked, "contacts": k.contacts}
    (out / "docking_summary.json").write_text(json.dumps(summary, indent=1))
    print(summary, flush=True)
    return passed == len(rows) and first["passed"] and all(b["passed"] for b in blocked) and not k.contacts


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--boxes", type=int, default=1, help="how often to put a box in the way, behind and in front")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", type=Path, default=ROOT / "generated" / "perception" / "docking")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    world = ROOT / "generated" / "perception" / "docking.sdf"
    world.parent.mkdir(parents=True, exist_ok=True)
    world.write_text(worlds.build(with_robot=False))
    launch = Path(__file__).resolve().parent / "dock.launch.py"
    good = session(world, lambda d: work(d, a.runs, a.boxes, a.seed, a.out), launch)
    sys.exit(0 if good else 1)
