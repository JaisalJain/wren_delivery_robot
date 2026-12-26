#!/usr/bin/env python3
"""A stand-in robot: no simulator, just the topics and actions of the real one, driving on invented tracks.

It lets the delivery service be tested in minutes, and it can misbehave on purpose, which proves that the tests notice.

    stand_in_robot.py [--clock 6]      simulated seconds for each real one

It reads stand_in_robot.json in the run's data folder again and again:
    tags      {"105": 103, "104": null}   the tag it reads beside a room, null for none; the right one otherwise
    blocked   true                        nothing gets past plan.BLOCKAGE
    dock_fails true                       docking ends as aborted
STAND_IN_FAULT names one mistake for the whole run; see FAULTS.
"""
import argparse
import json
import math
import os
import sys
import threading
import time
from pathlib import Path

import numpy as np
import rclpy
from apriltag_msgs.msg import AprilTagDetectionArray
from builtin_interfaces.msg import Time
from geometry_msgs.msg import PoseStamped, TransformStamped, Twist
from hotel_interfaces.action import VerifyRoom
from nav2_msgs.action import DockRobot, NavigateToPose, UndockRobot
from nav_msgs.msg import OccupancyGrid, Odometry
from rclpy.action import ActionServer, CancelResponse
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import QoSProfile, qos_profile_sensor_data
from ros_gz_interfaces.msg import Contact, Contacts
from rosgraph_msgs.msg import Clock
from sensor_msgs.msg import BatteryState, CameraInfo, Image, Imu, JointState, LaserScan, PointCloud2
from std_srvs.srv import Trigger
from tf2_msgs.msg import TFMessage

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from support import geometry as geo  # noqa: E402
from support import invented, plan  # noqa: E402
from support.plan import DOCK, LAYOUT, ROBOT  # noqa: E402
from support.recorder import LATCHED  # noqa: E402

FAULTS = {
    "second_commander": "a second node publishes /cmd_vel",
    "second_transform": "a second node publishes odom to base_footprint",
    "slow_lidar": "the LiDAR runs at 7 Hz",
    "missing_frame": "imu_link is not in the tree",
    "reads_truth": "the robot listens to its own true pose",
    "wall_clock": "one node does not use simulation time",
    "sees_itself": "the LiDAR hits the robot's own body",
    "poor_arrival": "stops 8 cm beside the right position",
    "poor_docking": "stops 4 cm short of the dock",
    "too_fast": "drives at 0.75 m/s",
    "cuts_corners": "drives straight through the furniture",
    "bad_odometry": "the EKF is 4 % off",
    "bad_map": "the map is 8 cm off",
    "bumps": "reports a contact now and then",
    "any_tag": "the room check says yes to every tag",
    "sleeps_in_front": "gives up at once in front of a blockage and does not see it go",
    "blind_at_103": "never reads the tag of room 103",
}
FAULT = os.environ.get("STAND_IN_FAULT", "")
FILE = Path(os.environ.get("HOTEL_DATA_DIR", "generated/tests")) / "stand_in_robot.json"


def quaternion(message, yaw):
    message.z, message.w = math.sin(yaw / 2), math.cos(yaw / 2)


class StandIn(Node):
    def __init__(self, factor, sensors, alone=False):
        clock = [Parameter("use_sim_time", value=True)]
        super().__init__("stand_in_robot", parameter_overrides=clock)
        self.guard = Node("collision_monitor", parameter_overrides=clock)
        self.factor, self.sensors, self.t, self.serial = factor, sensors, 1.0, 0
        d = DOCK["docked"]
        self.pose, self.rows, self.hand = (d["x"], d["y"], d["yaw"]), [], (0.0, 0.0, -9.0)
        pub = lambda kind, topic, qos=QoSProfile(depth=20), node=self: node.create_publisher(kind, topic, qos)
        self.clock = pub(Clock, "/clock")
        self.truth = pub(PoseStamped, "/ground_truth/pose")
        self.contacts = pub(Contacts, "/ground_truth/contacts")
        self.tf = pub(TFMessage, "/tf", QoSProfile(depth=100))
        self.command = pub(Twist, "/cmd_vel", node=self.guard)
        self.odom, self.wheel = pub(Odometry, "/odom"), pub(Odometry, "/wheel/odom")
        self.battery, self.scan = pub(BatteryState, "/battery"), pub(LaserScan, "/scan", qos_profile_sensor_data)
        self.imu = pub(Imu, "/imu/data", qos_profile_sensor_data)
        self.more = [pub(k, t) for k, t in ((Imu, "/imu/steady"), (JointState, "/joint_states"), (AprilTagDetectionArray, "/detections"))]
        self.camera = [pub(k, t) for k, t in (
            (Image, "/camera/image_raw"), (CameraInfo, "/camera/camera_info"), (PointCloud2, "/camera/points"))]
        self.fixed = pub(TFMessage, "/tf_static", LATCHED)
        self.fixed.publish(TFMessage(transforms=[self.transform(p, c, x, y, z, 0.0) for p, c, x, y, z in (
            ("base_footprint", "base_link", 0, 0, 0.1), ("base_link", "lidar_link", 0, 0, ROBOT["lidar_height"] - 0.1),
            ("base_link", "camera_link", ROBOT["camera_forward"], 0, ROBOT["camera_height"] - 0.1), ("camera_link", "camera_optical_frame", 0, 0, 0),
            ("base_link", "imu_link", 0, 0, 0), ("base_link", "left_wheel", 0, 0.15, 0), ("base_link", "right_wheel", 0, -0.15, 0))
            if not (c == "imu_link" and FAULT == "missing_frame")]))
        self.others = []
        if FAULT == "second_commander":
            self.others.append(pub(Twist, "/cmd_vel", node=self._other("docking_server")))
        if FAULT == "second_transform":
            self.second_tf = pub(TFMessage, "/tf", node=self._other("wheel_driver"))
        if FAULT == "reads_truth":
            self._other("planner").create_subscription(PoseStamped, "/ground_truth/pose", lambda m: None, qos_profile_sensor_data)
        if FAULT == "wall_clock":
            self.others.append(Node("watch"))
        if sensors:
            self.map = pub(OccupancyGrid, "/map", LATCHED)
            self.map.publish(self._map())
        self.create_subscription(Twist, "/cmd_vel_nav", self._by_hand, 10)
        group = ReentrantCallbackGroup()
        serve = lambda kind, name, call: ActionServer(self, kind, name, call, callback_group=group,
                                                      cancel_callback=lambda _: CancelResponse.ACCEPT)
        self.servers = [] if alone else [serve(NavigateToPose, "/navigate_to_pose", self._navigate), serve(DockRobot, "/dock_robot", self._dock),
                        serve(UndockRobot, "/undock_robot", self._undock), serve(VerifyRoom, "/verify_room", self._verify)]
        self.create_service(Trigger, "/relocalise", self._relocalise, callback_group=group)

    def _other(self, name):
        self.others.append(Node(name, parameter_overrides=[Parameter("use_sim_time", value=True)]))
        return self.others[-1]

    @property
    def orders(self):
        try:
            return json.loads(FILE.read_text())
        except (OSError, ValueError):
            return {}

    # ---- the world goes on
    def stamp(self, later=0.0):
        whole = round((self.t + later) * 1e6)
        return Time(sec=whole // 10 ** 6, nanosec=whole % 10 ** 6 * 1000)

    def transform(self, parent, child, x, y, z, yaw):
        m = TransformStamped()
        m.header.frame_id, m.child_frame_id, m.header.stamp = parent, child, self.stamp()
        m.transform.translation.x, m.transform.translation.y, m.transform.translation.z = float(x), float(y), float(z)
        quaternion(m.transform.rotation, yaw)
        return m

    def _by_hand(self, m):
        self.hand = (m.linear.x, m.angular.z, self.t)

    def live(self):
        start, tick, felt = time.monotonic(), 0, 0.0
        previous = self.pose
        while rclpy.ok():
            tick += 1
            self.t = 1.0 + tick * 0.02
            pause = start + tick * 0.02 / self.factor - time.monotonic()
            if pause > 0:
                time.sleep(pause)
            self.clock.publish(Clock(clock=self.stamp()))
            if self.rows:
                self.pose = self.rows.pop(0)[1:]
            elif self.t - self.hand[2] < 0.5:
                x, y, yaw = self.pose
                v, w, _ = self.hand
                self.pose = (x + v * 0.02 * math.cos(yaw), y + v * 0.02 * math.sin(yaw), yaw + w * 0.02)
            x, y, yaw = self.pose
            m = PoseStamped()
            m.header.frame_id, m.header.stamp = "map", self.stamp()
            m.pose.position.x, m.pose.position.y = float(x), float(y)
            quaternion(m.pose.orientation, yaw)
            self.truth.publish(m)
            felt += math.dist(previous[:2], (x, y)) * (0.04 if FAULT == "bad_odometry" else 0)
            if tick % 2 == 0:
                o = Odometry()
                o.header.frame_id, o.child_frame_id, o.header.stamp = "odom", "base_footprint", self.stamp()
                o.pose.pose.position.x, o.pose.pose.position.y = float(x + felt), float(y)
                quaternion(o.pose.pose.orientation, yaw)
                self.odom.publish(o)
                self.wheel.publish(o)
                moved = TFMessage(transforms=[self.transform("odom", "base_footprint", x + felt, y, 0, yaw)])
                self.tf.publish(moved)
                if FAULT == "second_transform":
                    self.second_tf.publish(moved)
                self.command.publish(Twist())
            if tick % 5 == 0:
                self.tf.publish(TFMessage(transforms=[self.transform("map", "odom", -felt, 0, 0, 0)]))
                seen = Contacts()
                if FAULT == "bumps" and tick % 1000 == 0:
                    seen.contacts.append(Contact())
                    seen.contacts[0].collision1.name, seen.contacts[0].collision2.name = "wren", "cabinet_north"
                self.contacts.publish(seen)
            if tick % 25 == 0:
                d = DOCK["docked"]
                charge = BatteryState(current=1.5 if math.dist((x, y), (d["x"], d["y"])) < 0.02 else -0.6, percentage=0.9)
                charge.header.stamp = self.stamp()
                self.battery.publish(charge)
            if tick % (7 if FAULT == "slow_lidar" else 5) == 0:
                self._see(x, y, yaw)
            if self.sensors:
                for half in range(2):
                    i = Imu()
                    i.header.stamp, i.header.frame_id = self.stamp(0.01 * half), "imu_link"
                    self.imu.publish(i)
                    self.more[0].publish(i)
            previous = self.pose

    def _see(self, x, y, yaw):
        m = LaserScan(angle_min=-math.pi, angle_max=math.pi - 2 * math.pi / 720, angle_increment=2 * math.pi / 720, range_min=0.1,
                      range_max=ROBOT["lidar_range"])
        m.header.stamp, m.header.frame_id = self.stamp(), "lidar_link"
        if self.sensors:
            angles = m.angle_min + np.arange(720) * m.angle_increment
            reach = geo.cast_rays(x, y, angles + yaw, geo.fixed_boxes(ROBOT["lidar_height"]))
            if FAULT == "sees_itself":
                reach[300:310] = 0.15
            m.ranges = reach.astype(np.float32).tolist()
            image, info, points = Image(width=1280, height=720, encoding="rgb8", step=3840, data=bytes(1280 * 720 * 3)), CameraInfo(), PointCloud2()
            for part, publisher in zip((image, info, points), self.camera):
                part.header.stamp, part.header.frame_id = self.stamp(), "camera_optical_frame"
                publisher.publish(part)
        self.scan.publish(m)
        for publisher, kind in zip(self.more[1:], (JointState, AprilTagDetectionArray)):
            other = kind()
            other.header.stamp = m.header.stamp
            publisher.publish(other)

    def _map(self):
        grid, cell, origin = invented.paint_map(cell=0.025, shift=(0.08, 0) if FAULT == "bad_map" else (0, 0))
        m = OccupancyGrid()
        m.header.frame_id, m.info.resolution = "map", cell
        m.info.height, m.info.width = grid.shape
        m.info.origin.position.x, m.info.origin.position.y = origin[:2]
        m.data = grid.astype(np.int8).ravel().tolist()
        return m

    # ---- actions
    def _free_part(self, drive):
        """How much of a drive can be done before the blockage, if it leads through there."""
        x = np.array([row[1] for row in drive.rows])
        side = np.sign(x[0] - plan.BLOCKAGE[0])
        beyond = np.flatnonzero((x - plan.BLOCKAGE[0]) * side < 0.6) if self.orders.get("blocked") else []
        return max(beyond[0] - 1, 0) / len(x) if len(beyond) else 1.0

    def _play(self, handle, drive, keep=1.0):
        self.serial += 1
        mine, rows = self.serial, drive.rows[1:]
        self.rows = rows[: int(len(rows) * keep)]
        while self.rows and rclpy.ok():
            if self.serial != mine or handle.is_cancel_requested:
                if self.serial == mine:
                    self.rows = []
                return False
            time.sleep(0.005)
        return self.serial == mine

    def _rest(self, seconds):
        end = self.t + seconds
        while self.t < end and rclpy.ok():
            time.sleep(0.005)

    def _drive(self):
        return invented.Drive(*self.pose)

    def _navigate(self, handle):
        p = handle.request.pose.pose
        yaw = 2 * math.atan2(p.orientation.z, p.orientation.w)
        aside = 0.08 if FAULT == "poor_arrival" else 0.0
        if FAULT == "cuts_corners":
            drive = self._drive().to(p.position.x, p.position.y, careful=False).turn(yaw)
        elif FAULT == "too_fast":
            plan.TOP_SPEED, plan.SLOW_DISTANCE = 0.75, 0.0
            drive = self._drive().goal(p.position.x, p.position.y, yaw)
        else:
            drive = self._drive().goal(p.position.x + aside, p.position.y, yaw)
        free = self._free_part(drive)
        done = self._play(handle, drive, free)
        if done and free < 1.0 and FAULT != "sleeps_in_front":         # stands there trying, and goes on when the way is free
            mine, patience = self.serial, self.t + plan.RULES["blocked_path_wait_s"]
            while self.orders.get("blocked") and self.t < patience and self.serial == mine and not handle.is_cancel_requested:
                time.sleep(0.01)
            if not self.orders.get("blocked") and self.serial == mine:
                free, done = 1.0, self._play(handle, self._drive().goal(p.position.x + aside, p.position.y, yaw))
        if done and free == 1.0:
            handle.succeed()
        elif handle.is_cancel_requested:
            handle.canceled()
        else:
            self._rest(1.0)
            handle.abort()
        return NavigateToPose.Result()

    def _dock(self, handle):
        s, short = DOCK["staging"], 0.04 if FAULT == "poor_docking" else 0.0
        handle.publish_feedback(DockRobot.Feedback(state=1))
        drive = self._drive().goal(s["x"], s["y"], s["yaw"]).wait(0.3)
        free = self._free_part(drive)
        ok = self._play(handle, drive, free) and free == 1.0
        handle.publish_feedback(DockRobot.Feedback(state=2))
        if ok and not self.orders.get("dock_fails"):
            ok = self._play(handle, self._drive().straight(0.7 - short, speed=0.15).wait(0.5))
            if ok:
                handle.succeed()
                return DockRobot.Result(success=True)
        self._rest(1.0)
        handle.abort()
        return DockRobot.Result(success=False, error_code=DockRobot.Result.FAILED_TO_DETECT_DOCK)

    def _undock(self, handle):
        if self._play(handle, self._drive().straight(-0.7).wait(0.3)):
            handle.succeed()
            return UndockRobot.Result(success=True)
        handle.abort()
        return UndockRobot.Result(success=False)

    def _verify(self, handle):
        room = int(handle.request.room)
        self._rest(0.6)
        near = [n for n, r in LAYOUT["rooms"].items() if math.dist(self.pose[:2], (r["stop"]["x"], r["stop"]["y"])) < 0.4]
        seen = self.orders.get("tags", {}).get(str(near[0]), LAYOUT["rooms"][near[0]]["tag_id"]) if near else None
        if FAULT == "blind_at_103" and near == [103]:
            seen = None
        right = seen is not None and (seen == LAYOUT["rooms"][room]["tag_id"] or FAULT == "any_tag")
        handle.succeed()
        return VerifyRoom.Result(verified=right, seen_tag_id=-1 if seen is None else int(seen), frames_agreed=5 if right else 0)

    def _relocalise(self, request, response):
        self._rest(8.0)               # about one turn on the spot
        response.success = True
        return response


def main():
    options = argparse.ArgumentParser()
    options.add_argument("--clock", type=float, default=6.0)
    options.add_argument("--alone", action="store_true", help="only the clock and the sensors: no actions")
    options.add_argument("--sensors", action="store_true", default=bool(os.environ.get("STAND_IN_SENSORS")))
    a = options.parse_args()
    rclpy.init()
    robot = StandIn(a.clock, a.sensors, a.alone)
    executor = MultiThreadedExecutor(8)
    for node in (robot, robot.guard, *[o for o in robot.others if isinstance(o, Node)]):
        executor.add_node(node)
    threading.Thread(target=robot.live, daemon=True).start()
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
