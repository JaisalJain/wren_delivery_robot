"""Shared by the simulation tests: puts the robot somewhere, looks through its camera, and asks for a room check."""
import math
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import rclpy
from action_msgs.msg import GoalStatus
from apriltag_msgs.msg import AprilTagDetectionArray
from geometry_msgs.msg import PoseStamped, Twist
from rclpy.action import ActionClient
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CameraInfo, Image

from hotel_gazebo.world import World
from hotel_interfaces.action import VerifyRoom
from hotel_layout import config, layout
from hotel_perception.tags import Camera, read

STATUS = {GoalStatus.STATUS_SUCCEEDED: "succeeded", GoalStatus.STATUS_ABORTED: "aborted", GoalStatus.STATUS_CANCELED: "cancelled"}


def seconds(stamp):
    return stamp.sec + stamp.nanosec * 1e-9


def yaw_of(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def offset(pose, ahead=0.0, left=0.0, turn=0.0):
    """A pose moved in its own frame. turn in radians."""
    c, s = math.cos(pose["yaw"]), math.sin(pose["yaw"])
    return {"x": pose["x"] + ahead * c - left * s, "y": pose["y"] + ahead * s + left * c, "yaw": pose["yaw"] + turn}


def expected(tag, pose):
    """Where a tag should appear to a robot at `pose`: position in the optical frame, and the tag's turn about the vertical."""
    r = config()["robot"]
    c, s = math.cos(pose["yaw"]), math.sin(pose["yaw"])
    dx, dy = tag["x"] - pose["x"] - r["camera_forward"] * c, tag["y"] - pose["y"] - r["camera_forward"] * s
    return (dx * s - dy * c, r["camera_height"] - tag["z"], dx * c + dy * s), wrap(tag["facing"] + math.pi - pose["yaw"])


def turn_of(reading):
    """The measured counterpart of the angle from expected(): the tag's turn about the vertical, seen from the camera."""
    nx, _, nz = np.array(reading.rotation)[:, 2]
    return math.atan2(nx, -nz)


class Driver(Node):
    def __init__(self, name="tester"):
        super().__init__(name, parameter_overrides=[Parameter("use_sim_time", value=True)])
        group = ReentrantCallbackGroup()
        self.camera = self.picture = self.pose = None
        self.pose_stamp = 0.0
        self.track, self.seen = [], []            # true poses, and (stamp, [Reading]) per picture
        self.keep_track = False
        self.create_subscription(CameraInfo, "/camera/camera_info", self._on_info, qos_profile_sensor_data, callback_group=group)
        self.picture_sub = self.create_subscription(Image, "/camera/image_raw", self._on_picture, qos_profile_sensor_data, callback_group=group)
        self.create_subscription(AprilTagDetectionArray, "/detections", self._on_detections, 50, callback_group=group)
        self.create_subscription(PoseStamped, "/ground_truth/pose", self._on_pose, 50, callback_group=group)
        self.wheels = self.create_publisher(Twist, "/cmd_vel", 10)
        self.world = World()
        self.checker = ActionClient(self, VerifyRoom, "/verify_room", callback_group=group)
        self.executor_ = MultiThreadedExecutor(num_threads=6)
        self.executor_.add_node(self)
        threading.Thread(target=self.executor_.spin, daemon=True).start()

    def _on_info(self, msg):
        self.camera = Camera.from_info(msg)

    def _on_picture(self, msg):
        self.picture = msg

    def _on_pose(self, msg):
        p = msg.pose.position
        self.pose = {"x": p.x, "y": p.y, "yaw": yaw_of(msg.pose.orientation)}
        self.pose_stamp = seconds(msg.header.stamp)
        if self.keep_track:
            self.track.append((self.pose_stamp, p.x, p.y, self.pose["yaw"]))

    def _on_detections(self, msg):
        if self.camera:
            readings = [read(d, self.camera, layout()["tag_size"]) for d in msg.detections]
            self.seen.append((seconds(msg.header.stamp), [r for r in readings if r]))

    def now(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def until(self, condition, limit=20.0):
        """Waits in real time. Returns whether the condition came true."""
        end = time.monotonic() + limit
        while time.monotonic() < end:
            if condition():
                return True
            time.sleep(0.01)
        return False

    def ready(self, limit=60.0):
        ok = (self.until(lambda: self.picture and self.pose and self.seen, limit)
              and self.checker.wait_for_server(limit))
        if not ok:
            raise RuntimeError("the simulation did not start: "
                               f"picture {self.picture is not None}, pose {self.pose is not None}, detections {len(self.seen)}")

    def put(self, model, x, y, z, yaw, tries=5):
        for left in reversed(range(tries)):
            try:
                return self.world.move(model, x, y, yaw, z)
            except RuntimeError:
                if not left:
                    raise

    def place(self, pose, near=0.001):
        """Puts the robot at a pose and waits until it is there and a picture from there exists."""
        self.put("wren", pose["x"], pose["y"], 0, pose["yaw"])
        there = lambda: math.hypot(self.pose["x"] - pose["x"], self.pose["y"] - pose["y"]) < near and abs(wrap(self.pose["yaw"] - pose["yaw"])) < near
        if not self.until(there, 20.0):
            raise RuntimeError(f"the robot is at {self.pose}, not at {pose}")
        self.settled = self.pose_stamp + 0.15

    def look(self, pictures=10):
        """Readings from the next pictures taken after the last move."""
        fresh = lambda: [s for s in self.seen if s[0] > self.settled]
        if not self.until(lambda: len(fresh()) >= pictures, 20.0):
            raise RuntimeError("pictures stopped")
        frames = fresh()[:pictures]
        self.seen = self.seen[-20:]
        return [readings for _, readings in frames]

    def snapshot(self):
        self.until(lambda: seconds(self.picture.header.stamp) > self.settled)
        m = self.picture
        return cv2.cvtColor(np.frombuffer(m.data, np.uint8).reshape(m.height, m.width, 3), cv2.COLOR_RGB2BGR)

    def drive(self, forward=0.0, turn=0.0):
        t = Twist()
        t.linear.x, t.angular.z = float(forward), float(turn)
        self.wheels.publish(t)

    def ask(self, room):
        """Starts a room check. Returns the goal handle, or None if it was refused."""
        future = self.checker.send_goal_async(VerifyRoom.Goal(room=room))
        if not self.until(future.done, 10.0):
            raise RuntimeError("/verify_room did not answer")
        return future.result() if future.result().accepted else None

    def answer(self, handle, limit=30.0):
        future = handle.get_result_async()
        if not self.until(future.done, limit):
            raise RuntimeError("/verify_room gave no result")
        r = future.result()
        return {"status": STATUS.get(r.status, str(r.status)), "verified": r.result.verified, "seen": r.result.seen_tag_id,
                "agreed": r.result.frames_agreed}

    def verify(self, room):
        return self.answer(self.ask(room))


def stop_leftovers():
    """Gazebo can outlive its launcher. Left running, its robot would answer in the next simulation of the same run."""
    keep, pid = set(), os.getpid()
    while pid > 1:                                  # this program and whatever started it
        keep.add(pid)
        pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
    mark = f"GZ_PARTITION={os.environ['GZ_PARTITION']}".encode()

    def left():
        for folder in Path("/proc").glob("[0-9]*"):
            try:
                if int(folder.name) not in keep and mark in (folder / "environ").read_bytes().split(b"\0"):
                    yield int(folder.name)
            except OSError:
                pass

    for kind in (signal.SIGTERM, signal.SIGKILL):
        for pid in list(left()):
            try:
                os.kill(pid, kind)
            except ProcessLookupError:
                pass
        end = time.monotonic() + 5
        while time.monotonic() < end and list(left()):
            time.sleep(0.1)


def session(world_file, work, launch, extra=(), starts=3):
    """Starts the launch file, runs work(driver) once, and stops everything again.

    Only starting is tried again: with several simulations beginning at the same moment, a bridge sometimes never
    finds its Gazebo topic. Once work has begun, whatever happens counts.
    """
    for attempt in range(1, starts + 1):
        process = subprocess.Popen(["ros2", "launch", str(launch), f"world_file:={world_file}", *extra])
        rclpy.init()
        driver = Driver()
        try:
            try:
                driver.ready()
            except RuntimeError as problem:
                print(f"start {attempt} of {starts}: {problem}", flush=True)
                if attempt == starts:
                    raise
                continue
            return work(driver)
        finally:
            driver.executor_.shutdown(timeout_sec=2)
            driver.destroy_node()
            rclpy.try_shutdown()
            process.send_signal(signal.SIGINT)
            try:
                process.wait(20)
            except subprocess.TimeoutExpired:
                process.kill()
            stop_leftovers()
