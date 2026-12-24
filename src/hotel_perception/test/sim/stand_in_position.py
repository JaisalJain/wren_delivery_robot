#!/usr/bin/env python3
"""Stands in for AMCL while testing the dock without navigation: map -> odom.

It comes from the true pose, made wrong by `position_error` (x m, y m, turn degrees), as an imperfect position estimate
would be. Test only, and never beside the real AMCL.
"""
import math

import rclpy
from geometry_msgs.msg import PoseStamped, TransformStamped
from nav_msgs.msg import Odometry
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from tf2_ros import TransformBroadcaster


def yaw_of(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


class StandInPosition(Node):
    def __init__(self):
        super().__init__("stand_in_position")
        self.declare_parameter("position_error", [0.0, 0.0, 0.0])
        self.truth = None
        self.frames = TransformBroadcaster(self)
        self.create_subscription(PoseStamped, "/ground_truth/pose", self.on_truth, 10)
        self.create_subscription(Odometry, "/odom", self.on_odom, 10)

    def on_truth(self, msg):
        p = msg.pose.position
        self.truth = p.x, p.y, yaw_of(msg.pose.orientation)

    def on_odom(self, msg):
        if self.truth is None:
            return
        ex, ey, turn = self.get_parameter("position_error").value
        p, a = msg.pose.pose.position, self.truth[2] + math.radians(turn) - yaw_of(msg.pose.pose.orientation)
        t = TransformStamped()
        t.header.stamp, t.header.frame_id, t.child_frame_id = msg.header.stamp, "map", "odom"
        t.transform.translation.x = self.truth[0] + ex - (p.x * math.cos(a) - p.y * math.sin(a))
        t.transform.translation.y = self.truth[1] + ey - (p.x * math.sin(a) + p.y * math.cos(a))
        t.transform.rotation.z, t.transform.rotation.w = math.sin(a / 2), math.cos(a / 2)
        self.frames.sendTransform(t)


def main():
    rclpy.init()
    try:
        rclpy.spin(StandInPosition())
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
