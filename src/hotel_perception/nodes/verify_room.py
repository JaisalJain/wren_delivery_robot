#!/usr/bin/env python3
"""Answers "is this really room 105?" by reading the tag beside the door. Action: /verify_room.

`verified` is true only when the check in hotel_perception/room_check.py is satisfied. The other endings are:

    succeeded, verified false    another tag was read, or none was read clearly within `look_time`
    aborted                      pictures stopped coming, so nothing can be said
    cancelled                    the caller asked to stop
"""
import threading
import time
from collections import deque
from dataclasses import fields

import rclpy
from apriltag_msgs.msg import AprilTagDetectionArray
from rclpy.action import ActionServer, CancelResponse, GoalResponse
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup
from rclpy.executors import ExternalShutdownException, MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CameraInfo

from hotel_interfaces.action import VerifyRoom
from hotel_layout import layout
from hotel_perception.room_check import RoomCheck, Rules
from hotel_perception.tags import Camera, read


def seconds(stamp):
    return stamp.sec + stamp.nanosec * 1e-9


class VerifyRoomServer(Node):
    def __init__(self):
        super().__init__("verify_room")
        self.tag_of = {number: room["tag_id"] for number, room in layout()["rooms"].items()}
        self.tag_size = layout()["tag_size"]
        self.rules = Rules(**{f.name: self.declare_parameter(f.name, f.default).value for f in fields(Rules)})
        self.look_time = self.declare_parameter("look_time", 5.0).value          # simulated seconds
        self.silence = self.declare_parameter("silence", 2.0).value              # simulated seconds without a picture
        self.silence_real = self.declare_parameter("silence_real", 4.0).value    # real seconds, if the clock stops too

        self.changed = threading.Condition()    # guards everything below
        self.camera = None
        self.pictures = deque(maxlen=50)        # stamps of pictures the detector has not answered for yet
        self.check = None
        self.heard = 0.0                        # real time of the last usable picture

        pictures = MutuallyExclusiveCallbackGroup()
        self.create_subscription(CameraInfo, "camera/camera_info", self.on_picture, qos_profile_sensor_data, callback_group=pictures)
        self.create_subscription(AprilTagDetectionArray, "detections", self.on_detections, 10, callback_group=pictures)
        self.server = ActionServer(self, VerifyRoom, "verify_room", self.run, goal_callback=self.on_goal,
                                   cancel_callback=lambda _: CancelResponse.ACCEPT, callback_group=ReentrantCallbackGroup())

    def now(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def on_picture(self, info):
        with self.changed:
            self.camera = Camera.from_info(info)
            self.pictures.append(seconds(info.header.stamp))

    def on_detections(self, msg):
        with self.changed:
            stamp = seconds(msg.header.stamp)
            skipped = 0
            while self.pictures and self.pictures[0] <= stamp:
                skipped += self.pictures.popleft() < stamp
            if self.check is None or self.camera is None:
                return
            readings = [r for r in (read(d, self.camera, self.tag_size) for d in msg.detections) if r]
            before = self.check.last_fresh
            self.check.frame(stamp, self.now(), readings, missed=skipped > 0)
            if self.check.last_fresh != before:
                self.heard = time.monotonic()
            self.changed.notify_all()

    def on_goal(self, goal):
        if goal.room not in self.tag_of:
            self.get_logger().error(f"there is no room {goal.room}")
            return GoalResponse.REJECT
        with self.changed:
            if self.check is not None:
                self.get_logger().warning("already checking a room")
                return GoalResponse.REJECT
            self.check = RoomCheck(self.tag_of[goal.room], self.now(), self.rules)
            self.heard = time.monotonic()
        return GoalResponse.ACCEPT

    def run(self, goal):
        """Waits until the check has an answer, time runs out, pictures stop, or the caller cancels."""
        room, attempt, ending = goal.request.room, 0, None
        with self.changed:
            check = self.check
            while ending is None:
                now = self.now()
                last = check.last_fresh if check.last_fresh is not None else check.started
                if goal.is_cancel_requested:
                    ending = "cancelled"
                elif check.verified:
                    ending = "verified"
                elif check.refused:
                    ending = "wrong tag"
                elif now - last > self.silence or time.monotonic() - self.heard > self.silence_real:
                    ending = "no pictures"
                elif now - check.started > self.look_time:
                    ending = "not confirmed"
                else:
                    if attempt != check.attempt:
                        attempt = check.attempt
                        goal.publish_feedback(VerifyRoom.Feedback(attempt=min(attempt, 255)))
                    self.changed.wait(0.05)
            self.check = None
            result = VerifyRoom.Result(verified=ending == "verified", seen_tag_id=check.seen_tag_id,
                                       frames_agreed=check.frames_agreed)
        self.get_logger().info(f"room {room}: {ending}, tag seen {result.seen_tag_id}, {result.frames_agreed} pictures agreed")
        {"cancelled": goal.canceled, "no pictures": goal.abort}.get(ending, goal.succeed)()
        return result


def main():
    rclpy.init()
    executor = MultiThreadedExecutor(num_threads=4)
    executor.add_node(VerifyRoomServer())
    try:
        executor.spin()
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
