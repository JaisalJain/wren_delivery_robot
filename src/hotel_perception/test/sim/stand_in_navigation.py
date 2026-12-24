#!/usr/bin/env python3
"""Stands in for Nav2 while testing the dock: /navigate_to_pose.

It drives from corner to corner of the shortest free way through the floor plan and stops wrong by `arrival_error`
(ahead m, left m, turn degrees), as a real robot would. Only the docking that follows is under test.
"""
import heapq
import math
import time

import rclpy
from geometry_msgs.msg import Twist
from nav2_msgs.action import NavigateToPose
from rclpy.action import ActionServer, CancelResponse
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import ExternalShutdownException, MultiThreadedExecutor
from rclpy.node import Node
from rclpy.time import Time
from tf2_ros import Buffer, TransformListener

from hotel_layout import config, layout

def yaw_of(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def distance_to(solids, x, y):
    return min(math.hypot(max(b["x0"] - x, 0, x - b["x1"]), max(b["y0"] - y, 0, y - b["y1"])) for b in solids)


def way(solids, start, goal, room, step=0.1):
    """Corner points of a way through the free floor that keeps `room` metres from every solid."""
    free = {}

    def ok(x, y):
        key = round(x, 3), round(y, 3)
        if key not in free:
            free[key] = distance_to(solids, x, y) > room
        return free[key]

    def straight(a, b):
        n = max(2, int(math.dist(a, b) / 0.05))
        return all(ok(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(1, n))

    if straight(start, goal):
        return [goal]
    # Cells are counted from the goal, so the last one is exactly the goal.
    at = lambda c: (goal[0] + c[0] * step, goal[1] + c[1] * step)
    first = round((start[0] - goal[0]) / step), round((start[1] - goal[1]) / step)
    queue, cost, before = [(0.0, first)], {first: 0.0}, {first: None}
    while queue:
        spent, cell = heapq.heappop(queue)
        if cell == (0, 0):
            break
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            new, price = (cell[0] + dx, cell[1] + dy), spent + math.hypot(dx, dy)
            if ok(*at(new)) and price < cost.get(new, 1e9):
                cost[new], before[new] = price, cell
                heapq.heappush(queue, (price, new))
    else:
        return None
    cells, cell = [], (0, 0)
    while cell is not None:
        cells.append(at(cell))
        cell = before[cell]
    corners, here, rest = [], start, cells[::-1]
    while rest:                                     # keep only the points that are needed to see round corners
        k = max((i for i, p in enumerate(rest) if straight(here, p)), default=0)
        here, rest = rest[k], rest[k + 1:]
        corners.append(here)
    return corners


class StandInNavigation(Node):
    def __init__(self):
        super().__init__("stand_in_navigation")
        self.declare_parameter("arrival_error", [0.0, 0.0, 0.0])
        self.tf = Buffer()
        self.listener = TransformListener(self.tf, self)
        self.wheels = self.create_publisher(Twist, "/cmd_vel_nav", 10)
        self.solids = [b for b in layout()["walls"] + layout()["solids"] if b["z0"] < config()["robot"]["total_height"]]
        self.server = ActionServer(self, NavigateToPose, "/navigate_to_pose", self.go, callback_group=ReentrantCallbackGroup(),
                                   cancel_callback=lambda _: CancelResponse.ACCEPT)

    def where(self, frame):
        t = self.tf.lookup_transform(frame, "base_link", Time()).transform
        return t.translation.x, t.translation.y, yaw_of(t.rotation)

    def drive(self, forward, turn):
        t = Twist()
        t.linear.x, t.angular.z = float(forward), float(turn)
        self.wheels.publish(t)

    def go(self, goal):
        target = goal.request.pose
        yaw = yaw_of(target.pose.orientation)
        # The goal is in the map frame, like every dock pose.
        ahead, left, turn = self.get_parameter("arrival_error").value
        gx = target.pose.position.x + ahead * math.cos(yaw) - left * math.sin(yaw)
        gy = target.pose.position.y + ahead * math.sin(yaw) + left * math.cos(yaw)
        yaw += math.radians(turn)

        x, y, _ = self.where("map")
        corners = way(self.solids, (x, y), (gx, gy), layout()["robot"]["turning_radius"] + 0.08)
        result = NavigateToPose.Result()
        self.get_logger().info(f"from {x:.2f} {y:.2f} to {gx:.2f} {gy:.2f} by {[(round(a, 2), round(b, 2)) for a, b in corners or []]}")
        if corners is None:
            self.get_logger().error("no way there")
            goal.abort()
            return result
        done = self.follow(goal, corners) and self.face(goal, yaw)
        self.drive(0, 0)
        time.sleep(0.5)
        x, y, now = self.where("map")
        self.get_logger().info(f"stopped at {x:.2f} {y:.2f}, {math.degrees(now):.0f} deg, {'arrived' if done else 'cancelled'}")
        goal.succeed() if done else goal.canceled()
        return result

    def follow(self, goal, corners):
        """Drives to each corner in turn, turning on the spot when it points elsewhere."""
        for i, (gx, gy) in enumerate(corners):
            last, turning = i == len(corners) - 1, True
            while rclpy.ok():
                if goal.is_cancel_requested:
                    return False
                x, y, now = self.where("map")
                away, off = math.hypot(gx - x, gy - y), wrap(math.atan2(gy - y, gx - x) - now)
                if away < (0.02 if last else 0.1) or (away < 0.06 and abs(off) > 1.2):
                    break
                turning = abs(off) > (0.05 if turning else 0.8)
                if turning:
                    self.drive(0, math.copysign(min(0.8, 0.1 + abs(off)), off))
                else:
                    self.drive(min(0.4, 0.04 + 0.6 * away), max(-0.8, min(0.8, 1.5 * off)))
                time.sleep(0.03)
        return True

    def face(self, goal, yaw):
        while rclpy.ok() and not goal.is_cancel_requested:
            off = wrap(yaw - self.where("map")[2])
            if abs(off) < 0.01:
                return True
            self.drive(0, math.copysign(min(0.8, 0.03 + 0.8 * abs(off)), off))
            time.sleep(0.03)
        return False


def main():
    rclpy.init()
    executor = MultiThreadedExecutor(num_threads=4)
    executor.add_node(StandInNavigation())
    try:
        executor.spin()
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
