"""The robot as the state machine sees it, made from Nav2, the docking server, the room check, TF and the battery."""
import math
import time
from collections import deque

from action_msgs.msg import GoalStatus
from action_msgs.srv import CancelGoal
from hotel_interfaces.action import VerifyRoom
from nav2_msgs.action import DockRobot, NavigateToPose, UndockRobot
from rclpy.action import ActionClient
from rclpy.duration import Duration
from rclpy.qos import qos_profile_sensor_data
from rclpy.time import Time
from sensor_msgs.msg import BatteryState
from std_srvs.srv import Trigger
from tf2_ros import Buffer, TransformException, TransformListener

from .rules import Pose

DOCK_ID, DOCK_TYPE = "home", "wren_dock"
CHARGING_ABOVE = 0.5        # A
POSE_AGE = 2.0              # s: an older position is not known any more
BATTERY_AGE = 10.0          # s
FIND_SERVERS = 3.0          # s of real time for servers to be discovered after a start

SERVERS = {"drive": (NavigateToPose, "/navigate_to_pose"), "verify": (VerifyRoom, "/verify_room"),
           "dock": (DockRobot, "/dock_robot"), "undock": (UndockRobot, "/undock_robot")}


class WhereIsIt:
    """Position and battery, each None when it has not been heard lately. Also used by the web gateway."""

    def __init__(self, node, on_battery=lambda: None):
        self.node = node
        self.buffer = Buffer(cache_time=Duration(seconds=5.0), node=node)
        self.listener = TransformListener(self.buffer, node)
        self.battery, self._battery_at, self._on_battery = None, 0.0, on_battery
        node.create_subscription(BatteryState, "/battery", self._heard_battery, qos_profile_sensor_data)

    def seconds(self):
        return self.node.get_clock().now().nanoseconds / 1e9

    def _heard_battery(self, message):
        self.battery, self._battery_at = message, self.seconds()
        self._on_battery()

    @property
    def pose(self):
        try:
            found = self.buffer.lookup_transform("map", "base_footprint", Time())
        except TransformException:
            return None
        stamp = found.header.stamp
        if abs(self.seconds() - stamp.sec - stamp.nanosec / 1e9) > POSE_AGE:
            return None
        at, turn = found.transform.translation, found.transform.rotation
        return Pose(at.x, at.y, 2 * math.atan2(turn.z, turn.w))

    @property
    def charging(self):
        if self.battery is None or abs(self.seconds() - self._battery_at) > BATTERY_AGE:
            return None
        return self.battery.current > CHARGING_ABOVE


class RosRobot(WhereIsIt):
    """Results are put in a queue and handed over by `events`, so the state machine only ever runs in one place."""

    def __init__(self, node, rules):
        super().__init__(node)
        self.rules = rules
        self.clients = {name: ActionClient(node, kind, path) for name, (kind, path) in SERVERS.items()}
        self.cancellers = {name: node.create_client(CancelGoal, f"{path}/_action/cancel_goal")
                           for name, (_, path) in SERVERS.items()}
        self.relocaliser = node.create_client(Trigger, "/relocalise")
        self.queue = deque()
        self.token = None               # the only action that still matters
        self.waiting = None             # (action, target, since): not sent yet, its server is not there
        self.handle = None
        self.cancelled = False
        self.stopping = None

    # ---------------------------------------------------------- for the state machine

    def start(self, token, action, target=None):
        self.token, self.handle, self.cancelled, self.waiting = token, None, False, None
        if action == "stop":
            self.stopping = {"since": time.monotonic(), "asked": set(), "answered": set()}
        else:
            self.stopping = None
            self.waiting = (action, target, self.seconds())
        self.poll()

    def cancel(self, token):
        if token != self.token:
            return
        self.cancelled = True
        if self.waiting is not None:
            self.waiting = None
            self._end(token, False, "cancelled before it was sent")
        elif self.handle is not None:
            self.handle.cancel_goal_async()

    # ---------------------------------------------------------- for the node

    def events(self):
        """Everything that happened since the last call, as (kind, token, ...)."""
        while self.queue:
            yield self.queue.popleft()

    def poll(self):
        if self.stopping is not None:
            self._stop_everything()
        if self.waiting is None:
            return
        action, target, since = self.waiting
        client = self.relocaliser if action == "relocalise" else self.clients[action]
        ready = client.service_is_ready() if action == "relocalise" else client.server_is_ready()
        if ready:
            self.waiting = None
            self._send(self.token, action, client, target)
        elif self.seconds() - since > self.rules.server_wait_s:
            self.waiting = None
            self._end(self.token, False, "its server is not running")

    def _stop_everything(self):
        """Cancels goals left over from a manager that was killed. A request without an id cancels all of them."""
        token, state = self.token, self.stopping
        for name, client in self.cancellers.items():
            if name not in state["asked"] and client.service_is_ready():
                state["asked"].add(name)
                client.call_async(CancelGoal.Request()).add_done_callback(
                    lambda _, name=name: state["answered"].add(name))
        waited = time.monotonic() - state["since"]
        if len(state["answered"]) == len(self.cancellers) or waited > FIND_SERVERS and state["asked"] == state["answered"] \
                or waited > 2 * FIND_SERVERS:
            self.stopping = None
            self._end(token, True, "")

    def _send(self, token, action, client, target):
        if action == "relocalise":
            client.call_async(Trigger.Request()).add_done_callback(
                lambda future: self._end(token, future.result().success, future.result().message))
            return
        goal = self._goal(action, target)
        feedback = None
        if action == "drive":
            feedback = lambda message: self.queue.append(("progress", token, message.feedback.distance_remaining))
        client.send_goal_async(goal, feedback_callback=feedback).add_done_callback(
            lambda future: self._answered(token, action, future.result()))

    def _goal(self, action, target):
        if action == "drive":
            goal = NavigateToPose.Goal()
            goal.pose.header.frame_id = "map"
            goal.pose.header.stamp = self.node.get_clock().now().to_msg()
            goal.pose.pose.position.x, goal.pose.pose.position.y = float(target.x), float(target.y)
            goal.pose.pose.orientation.z = math.sin(target.yaw / 2)
            goal.pose.pose.orientation.w = math.cos(target.yaw / 2)
            return goal
        if action == "verify":
            return VerifyRoom.Goal(room=target)
        if action == "dock":
            return DockRobot.Goal(use_dock_id=True, dock_id=DOCK_ID, dock_type=DOCK_TYPE, navigate_to_staging_pose=True,
                                  max_staging_time=float(self.rules.dock_timeout_s) / 3)
        return UndockRobot.Goal(dock_type=DOCK_TYPE, max_undocking_time=float(self.rules.undock_timeout_s) * 2 / 3)

    def _answered(self, token, action, handle):
        if not handle.accepted:
            return self._end(token, False, "rejected")
        if token != self.token or self.cancelled:
            handle.cancel_goal_async()          # accepted only after we had stopped wanting it
        if token == self.token:
            self.handle = handle
        handle.get_result_async().add_done_callback(lambda future: self._ended(token, action, future.result()))

    def _ended(self, token, action, answer):
        result, done = answer.result, answer.status == GoalStatus.STATUS_SUCCEEDED
        if action == "verify":
            return self._end(token, done and result.verified, f"verified={result.verified}", result.seen_tag_id)
        ok = done and (action == "drive" or result.success)
        self._end(token, ok, f"status {answer.status}, error {result.error_code} {result.error_msg}".strip())

    def _end(self, token, ok, why, tag=None):
        self.queue.append(("finished", token, ok, why, tag))
