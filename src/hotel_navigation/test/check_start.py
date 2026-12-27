#!/usr/bin/env python3
"""Does the whole robot start, every time, and also when its lifecycle managers do nothing?

    tools/simrun --time 1500 start -- python3 src/hotel_navigation/test/check_start.py --out generated/start [--times 12] [--only stuck]

stuck    every manager is told not to start its nodes: the watch does it, and the robot drives to a door and back into its dock
parts    navigation and perception on their own, as in terminals of their own, and the simulator 20 s after them
normal   the usual start, several times, stopped as soon as every managed node is active. The watch must not have to help
"""
import argparse
import json
import math
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

import rclpy
from action_msgs.msg import GoalStatus
from geometry_msgs.msg import PoseStamped
from hotel_layout import layout
from lifecycle_msgs.msg import State
from lifecycle_msgs.srv import GetState
from nav2_msgs.action import DockRobot, NavigateToPose, UndockRobot
from rclpy.action import ActionClient

NODES = ["collision_monitor", "docking_server", "map_server", "map_server_amcl", "amcl", "controller_server", "planner_server", "smoother_server",
         "behavior_server", "bt_navigator"]
STAMP = re.compile(r"\[(\d{10}\.\d+)\] \[([^\]]+)\]: (.*)")
WITHOUT_AUTOSTART = '''"""The whole simulation with lifecycle managers that do nothing"""
from pathlib import Path
from ament_index_python.packages import get_package_share_directory
from hotel_navigation import startup
from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
startup.AUTOSTART = False
def generate_launch_description():
    file = Path(get_package_share_directory("hotel_bringup")) / "launch" / "sim.launch.py"
    return LaunchDescription([IncludeLaunchDescription(PythonLaunchDescriptionSource(str(file)), launch_arguments={"world": "plain", "gui": "false"}.items())])
'''


class Start:
    """Programs that run until the end of the `with` block, and a node of its own to look at them."""

    def __init__(self, log):
        self.log, self.running = log, []

    def __enter__(self):
        self.words, self.began = open(self.log, "w"), time.monotonic()
        rclpy.init()
        self.node = rclpy.create_node("check_start", parameter_overrides=[rclpy.parameter.Parameter("use_sim_time", value=True)])
        self.pose = None
        self.node.create_subscription(PoseStamped, "/ground_truth/pose", lambda m: setattr(self, "pose", m.pose), 1)
        return self

    def launch(self, *what):
        self.running.append(subprocess.Popen(["ros2", "launch", *what], stdout=self.words, stderr=subprocess.STDOUT, start_new_session=True))

    def __exit__(self, *_):
        for p in self.running:
            p.send_signal(signal.SIGINT)
        for p in self.running:
            try:
                p.wait(30)
            except subprocess.TimeoutExpired:
                print("     did not end by itself", flush=True)
                os.killpg(p.pid, signal.SIGKILL)
        self.words.close()
        self.node.destroy_node()
        rclpy.shutdown()

    def wait(self, future, seconds):
        end = time.monotonic() + seconds
        while not future.done() and time.monotonic() < end:
            rclpy.spin_once(self.node, timeout_sec=0.05)
        return future.result() if future.done() else None

    def until_active(self, within):
        """Seconds until every node is active, and what is not."""
        ask, left = {n: self.node.create_client(GetState, f"/{n}/get_state") for n in NODES}, list(NODES)
        while left and time.monotonic() - self.began < within:
            for n in list(left):
                if ask[n].service_is_ready():
                    question = ask[n].call_async(GetState.Request())
                    answer = self.wait(question, 0.5)
                    if answer is None:
                        ask[n].remove_pending_request(question)
                    elif answer.current_state.id == State.PRIMARY_STATE_ACTIVE:
                        left.remove(n)
            rclpy.spin_once(self.node, timeout_sec=0.05)
        return time.monotonic() - self.began, left

    def act(self, kind, name, goal, within=150):
        client = ActionClient(self.node, kind, name)
        if not client.wait_for_server(20):
            return f"no {name}"
        handle = self.wait(client.send_goal_async(goal), 10)
        if handle is None or not handle.accepted:
            return "not accepted"
        result = self.wait(handle.get_result_async(), within)
        return "no answer" if result is None else "succeeded" if result.status == GoalStatus.STATUS_SUCCEEDED else f"ended with status {result.status}"

    def error(self, x, y, yaw):
        """cm and degrees between the true position and the wanted one."""
        for _ in range(100):
            rclpy.spin_once(self.node, timeout_sec=0.02)
        p, q = self.pose.position, self.pose.orientation
        turned = math.degrees(math.remainder(2 * math.atan2(q.z, q.w) - yaw, math.tau))
        return round(100 * math.dist((p.x, p.y), (x, y)), 1), round(abs(turned), 2)


def said(log):
    """What the log tells about the start."""
    text = log.read_text(errors="replace")
    lines = [(float(m[1]), m[2], m[3]) for m in STAMP.finditer(text)]
    active = [t for t, _, what in lines if "Managed nodes are active" in what]
    return {"first log line until the last manager is content, s": round(max(active) - lines[0][0], 2) if active else None,
            "lost answers": text.count("failed to send response"), "the watch stepped in": text.count("Doing it here"),
            "watch": [what for _, who, what in lines if who.startswith("startup_")]}


def stuck(out):
    file, room, dock = out / "without_autostart.launch.py", layout()["rooms"][103], layout()["dock"]["docked"]
    file.write_text(WITHOUT_AUTOSTART)
    row = {"start": "stuck"}
    with Start(out / "stuck.log") as s:
        s.launch(str(file))
        seconds, left = s.until_active(90)
        row |= {"every node active after, s": round(seconds, 1), "not active": left}
        if not left:
            time.sleep(3)
            row["undocking"] = s.act(UndockRobot, "/undock_robot", UndockRobot.Goal(dock_type="wren_dock"))
            goal, stop = NavigateToPose.Goal(), room["stop"]
            goal.pose.header.frame_id = "map"
            goal.pose.pose.position.x, goal.pose.pose.position.y = stop["x"], stop["y"]
            goal.pose.pose.orientation.z, goal.pose.pose.orientation.w = math.sin(stop["yaw"] / 2), math.cos(stop["yaw"] / 2)
            row["the drive to room 103"] = s.act(NavigateToPose, "/navigate_to_pose", goal)
            row["cm and degrees from its stop"] = s.error(stop["x"], stop["y"], stop["yaw"])
            row["docking"] = s.act(DockRobot, "/dock_robot", DockRobot.Goal(use_dock_id=True, dock_id="home", navigate_to_staging_pose=True))
            row["cm and degrees from the docked position"] = s.error(dock["x"], dock["y"], dock["yaw"])
    row |= said(out / "stuck.log")
    cm, degrees = row.get("cm and degrees from its stop", (99, 99))
    row["ok"] = not left and row["the watch stepped in"] == 3 and cm <= 5 and degrees <= 3 and row["docking"] == "succeeded"
    return row


def parts(out):
    with Start(out / "parts.log") as s:
        s.launch("hotel_perception", "perception.launch.py")
        s.launch("hotel_navigation", "navigation.launch.py", "world:=plain")
        time.sleep(20)
        s.launch("hotel_gazebo", "gazebo.launch.py", "world:=plain", "gui:=false")
        seconds, left = s.until_active(90)
        time.sleep(2)
    row = {"start": "parts, the simulator 20 s after the others", "every node active after, s": round(seconds, 1), "not active": left, **said(out / "parts.log")}
    return row | {"ok": not left and not row["the watch stepped in"]}


def normal(out, k):
    log = out / f"normal_{k:02}.log"
    with Start(log) as s:
        s.launch("hotel_bringup", "sim.launch.py", "world:=plain", "gui:=false")
        seconds, left = s.until_active(90)
    row = {"start": f"normal {k}", "every node active after, s": round(seconds, 1), "not active": left, **said(log)}
    return row | {"ok": not left and not row["the watch stepped in"]}


def main():
    arg = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    arg.add_argument("--out", type=Path, required=True)
    arg.add_argument("--times", type=int, default=12)
    arg.add_argument("--only", choices=["stuck", "parts", "normal"])
    args = arg.parse_args()
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    cases = {"stuck": [lambda: stuck(args.out)], "parts": [lambda: parts(args.out)], "normal": [lambda k=k: normal(args.out, k) for k in range(1, args.times + 1)]}
    rows = []
    for name, runs in cases.items():
        for run in runs if args.only in (None, name) else []:
            rows.append(run())
            print(json.dumps(rows[-1]), flush=True)
            (args.out / "starts.json").write_text(json.dumps(rows, indent=1))
    good = sum(r["ok"] for r in rows)
    print(f"{good} of {len(rows)} starts as they should be")
    sys.exit(good < len(rows))


if __name__ == "__main__":
    main()
