#!/usr/bin/env python3
"""Tells the docking server where the dock's tag is, as `detected_dock_pose` in the odometry frame.

Clear readings from nearby are averaged (hotel_perception/dock_fix.py) and published once per picture that shows the tag,
stamped with the time of that picture, so the docking server notices when the tag is lost. The pose is the tag's own: x to
its right, y up, z out of the wall. How far in front of it the robot must stop is set in perception.launch.py.

The tag can be read from the other side of the lobby. Those readings are left out, because the docking server would drive
straight at the dock from wherever it is, through whatever stands between.
"""
import math
from collections import deque

import numpy as np
import rclpy
from apriltag_msgs.msg import AprilTagDetectionArray
from geometry_msgs.msg import PoseStamped
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rclpy.time import Time
from sensor_msgs.msg import CameraInfo
from tf2_ros import Buffer, TransformException, TransformListener

from hotel_layout import layout
from hotel_perception.dock_fix import DockFix
from hotel_perception.tags import Camera, read


def turned(q, v):
    """The vector v turned by the quaternion message q."""
    u, v = np.array([q.x, q.y, q.z]), np.array(v, float)
    return v + 2 * np.cross(u, np.cross(u, v) + q.w * v)


class DockTag(Node):
    def __init__(self):
        super().__init__("dock_tag")
        self.tag_id, self.tag_size = layout()["dock"]["tag_id"], layout()["tag_size"]
        self.fixed_frame = self.declare_parameter("fixed_frame", "odom").value
        self.min_margin = self.declare_parameter("min_margin", 12.0).value
        self.min_border_px = self.declare_parameter("min_border_px", 4.0).value      # a tag cut off by the edge seems turned by 20 degrees
        self.max_fit_px = self.declare_parameter("max_fit_px", 2.0).value
        self.max_distance = self.declare_parameter("max_distance", 1.8).value       # lens to tag; set in perception.launch.py
        self.camera, self.fix = None, DockFix()
        self.waiting = deque(maxlen=15)             # readings whose place in the odometry frame is not known yet
        self.frames = Buffer(node=self)
        self.listener = TransformListener(self.frames, self)
        self.create_subscription(CameraInfo, "camera/camera_info", self.on_info, qos_profile_sensor_data)
        self.create_subscription(AprilTagDetectionArray, "detections", self.on_detections, 10)
        self.publisher = self.create_publisher(PoseStamped, "detected_dock_pose", 1)
        self.create_timer(0.02, self.place)

    def on_info(self, info):
        self.camera = Camera.from_info(info)

    def on_detections(self, msg):
        if self.camera is None:
            return
        readings = [read(d, self.camera, self.tag_size) for d in msg.detections if d.id == self.tag_id]
        readings = [r for r in readings if r and r.hamming == 0 and r.margin >= self.min_margin and r.fit_px <= self.max_fit_px
                    and r.border_px >= self.min_border_px and r.distance <= self.max_distance]
        if len(readings) == 1:
            self.waiting.append((msg.header, readings[0]))
            self.place()

    def place(self):
        """Puts waiting readings into the odometry frame, as soon as it is known where the camera was when they were taken."""
        while self.waiting:
            header, reading = self.waiting[0]
            stamp = Time.from_msg(header.stamp)
            try:
                camera = self.frames.lookup_transform(self.fixed_frame, header.frame_id, stamp).transform
            except TransformException:
                if (self.get_clock().now() - stamp).nanoseconds > 0.5e9:
                    self.waiting.popleft()
                    continue
                return
            self.waiting.popleft()
            x, y, z = turned(camera.rotation, reading.position)
            normal = turned(camera.rotation, np.array(reading.rotation)[:, 2])
            self.fix.add(stamp.nanoseconds * 1e-9, x + camera.translation.x, y + camera.translation.y,
                         math.atan2(normal[1], normal[0]), reading.distance)
            self.publish(header.stamp, z + camera.translation.z)

    def publish(self, stamp, height):
        pose = PoseStamped()
        pose.header.stamp, pose.header.frame_id = stamp, self.fixed_frame
        p, q = pose.pose.position, pose.pose.orientation
        p.x, p.y, p.z = self.fix.x, self.fix.y, float(height)
        # Upright tag facing along +x, then turned about the vertical to where it faces.
        half = self.fix.facing / 2
        c, s = 0.5 * math.cos(half), 0.5 * math.sin(half)
        q.x, q.y, q.z, q.w = c - s, c + s, c + s, c - s
        self.publisher.publish(pose)


def main():
    rclpy.init()
    try:
        rclpy.spin(DockTag())
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
