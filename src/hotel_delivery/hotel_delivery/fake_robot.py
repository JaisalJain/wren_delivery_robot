"""A pretend robot: the same actions, TF and battery as the real one, without Gazebo or Nav2.

It drives where it is told at a believable speed, and misbehaves when asked to. Every switch is a ROS parameter that can be
changed while it runs, for example:

    ros2 param set /fake_robot way_out blocked       until it is set back to normal
    ros2 param set /fake_robot tag wrong:2           only the next two times

| Parameter      | Values                                                                                          |
| -------------- | ----------------------------------------------------------------------------------------------- |
| tag            | normal, wrong (another room's), none, lie (says verified, with another room's tag), reject, hang |
| way_out        | normal, blocked (half-way), lie (says it arrived, does not move), reject, hang                   |
| way_home       | the same                                                                                        |
| docking        | normal, fail, lie, reject, hang                                                                 |
| undocking      | normal, fail, lie, reject, hang                                                                 |
| relocalising   | normal, fail, hang                                                                              |
| speed          | how many times faster than real time everything runs (only at start)                            |
| start          | dock, or a room number to start in front of that door (only at start)                           |

hang: accepts the goal, does nothing, and ignores a request to cancel.
"""
import math

from builtin_interfaces.msg import Time
from geometry_msgs.msg import PoseStamped, TransformStamped
from hotel_interfaces.action import VerifyRoom
from hotel_layout import config, layout
from nav2_msgs.action import DockRobot, NavigateToPose, UndockRobot
from nav_msgs.msg import Odometry
from rcl_interfaces.msg import SetParametersResult
from rclpy.action import ActionServer, CancelResponse, GoalResponse
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.node import Node
from rclpy.task import Future
from rosgraph_msgs.msg import Clock
from sensor_msgs.msg import BatteryState
from std_srvs.srv import Trigger
from tf2_ros import StaticTransformBroadcaster, TransformBroadcaster

from .fake_motion import Drive, Spin, route, turn_between
from .rules import Places, Pose
from .run import run

PERIOD = 0.02           # s of real time between steps
PATIENCE = 8.0          # s that a blocked robot waits before Nav2 would give up
SEE_TAG = 0.30, 0.25    # m and rad off the stop position from which the tag can still be read
SWITCHES = {
    "tag": ("normal", "wrong", "none", "lie", "reject", "hang"),
    "way_out": ("normal", "blocked", "lie", "reject", "hang"),
    "way_home": ("normal", "blocked", "lie", "reject", "hang"),
    "docking": ("normal", "fail", "lie", "reject", "hang"),
    "undocking": ("normal", "fail", "lie", "reject", "hang"),
    "relocalising": ("normal", "fail", "hang")}


class Switch:
    """One way of misbehaving, for ever or a number of times."""

    def __init__(self, name, text):
        self.how, _, times = str(text).partition(":")
        if self.how not in SWITCHES[name]:
            raise ValueError(f"{name}: use one of {', '.join(SWITCHES[name])}, with :N for only N times")
        self.times = int(times) if times else math.inf

    def use(self):
        if self.times <= 0:
            return "normal"
        self.times -= 1
        return self.how


class FakeRobot(Node):
    def __init__(self):
        super().__init__("fake_robot")
        self.places, self.building = Places.from_layout(layout()), config()["building"]
        self.speed_up = float(self.declare_parameter("speed", 1.0).value)
        start = str(self.declare_parameter("start", "dock").value)
        self.pose = self.places.docked if start == "dock" else self.places.stops[int(start)]
        self.switches = {n: Switch(n, self.declare_parameter(n, "normal").value) for n in SWITCHES}
        self.add_on_set_parameters_callback(self.changed)
        self.time, self.steps, self.energy = 1.0, 0, 0.92
        self.motion, self.moved, self.mover = None, None, None
        self.sleepers = []
        self.block = {}                 # way -> where the robot stood when it met the obstacle

        self.clock = self.create_publisher(Clock, "/clock", 10)
        self.battery = self.create_publisher(BatteryState, "/battery", 10)
        self.odom = self.create_publisher(Odometry, "/odom", 10)
        self.truth = self.create_publisher(PoseStamped, "/ground_truth/pose", 10)
        self.tf = TransformBroadcaster(self)
        self.fixed = StaticTransformBroadcaster(self)
        still = TransformStamped()
        still.header.frame_id, still.child_frame_id, still.transform.rotation.w = "map", "odom", 1.0
        self.fixed.sendTransform(still)

        group = ReentrantCallbackGroup()
        for kind, name, switch, act in ((NavigateToPose, "navigate_to_pose", None, self.navigate),
                                        (VerifyRoom, "verify_room", "tag", self.verify),
                                        (DockRobot, "dock_robot", "docking", self.dock),
                                        (UndockRobot, "undock_robot", "undocking", self.undock)):
            ActionServer(self, kind, f"/{name}", act, callback_group=group, cancel_callback=self.may_cancel,
                         goal_callback=lambda goal, switch=switch: self.may_start(goal, switch))
        self.create_service(Trigger, "/relocalise", self.relocalise, callback_group=group)
        self.now_using = {}             # what the switch said when the goal was accepted
        self.create_timer(PERIOD, self.step)
        self.get_logger().info(f"Pretend robot at {start}, {self.speed_up:g} times real time.")

    # ------------------------------------------------------------ switches

    def changed(self, parameters):
        try:
            for p in parameters:
                if p.name in SWITCHES:
                    self.switches[p.name] = Switch(p.name, p.value)
                    self.block.pop(p.name, None)
        except ValueError as error:
            return SetParametersResult(successful=False, reason=str(error))
        return SetParametersResult(successful=True)

    def may_start(self, goal, switch):
        if switch is None:              # navigation: which way depends on where it is going
            to = goal.pose.pose.position
            switch = "way_home" if math.hypot(to.x - self.places.staging.x, to.y - self.places.staging.y) < 0.3 else "way_out"
        how = self.switches[switch].use()
        if how == "reject":
            return GoalResponse.REJECT
        self.now_using[type(goal)] = (switch, how)
        return GoalResponse.ACCEPT

    def may_cancel(self, handle):
        return CancelResponse.REJECT if getattr(handle, "deaf", False) else CancelResponse.ACCEPT

    # ------------------------------------------------------------ time and movement

    def stamp(self):
        return Time(sec=int(self.time), nanosec=int(self.time % 1 * 1e9))

    def step(self):
        left = PERIOD * self.speed_up
        while left > 1e-9:
            dt = min(left, 0.05)
            left -= dt
            self.time += dt
            self.energy = min(1.0, self.energy + dt / 3600) if self.at_dock() else max(0.05, self.energy - dt / 14400)
            if self.motion is not None:
                if self.mover is not None and self.mover.is_cancel_requested:
                    self.motion.stopping = True
                self.pose = self.motion.step(dt)
                if self.motion.done:
                    self.finish_motion("cancelled" if self.motion.stopping else "arrived")
        for item in list(self.sleepers):
            until, future, handle = item
            if self.time >= until or (handle is not None and handle.is_cancel_requested):
                self.sleepers.remove(item)
                future.set_result("cancelled" if self.time < until else "over")
        self.report()

    def finish_motion(self, how):
        moved, self.motion, self.moved, self.mover = self.moved, None, None, None
        if moved is not None:
            moved.set_result(how)

    def move(self, motion, handle=None):
        """The newest movement wins; the one before it hears that it was replaced."""
        self.finish_motion("replaced")
        self.motion, self.mover, self.moved = motion, handle, Future(executor=self.executor)
        return self.moved

    def sleep(self, seconds, handle=None):
        future = Future(executor=self.executor)
        self.sleepers.append((self.time + seconds, future, handle))
        return future

    async def hang(self, handle):
        handle.deaf = True
        await Future(executor=self.executor)

    def at_dock(self):
        return self.pose.distance(self.places.docked) < 0.02

    def report(self):
        self.steps += 1
        now = self.stamp()
        self.clock.publish(Clock(clock=now))
        t = TransformStamped()
        t.header.stamp, t.header.frame_id, t.child_frame_id = now, "odom", "base_footprint"
        t.transform.translation.x, t.transform.translation.y = self.pose.x, self.pose.y
        t.transform.rotation.z, t.transform.rotation.w = math.sin(self.pose.yaw / 2), math.cos(self.pose.yaw / 2)
        self.tf.sendTransform(t)
        true = PoseStamped()
        true.header.stamp, true.header.frame_id = now, "map"
        true.pose.position.x, true.pose.position.y, true.pose.orientation = self.pose.x, self.pose.y, t.transform.rotation
        self.truth.publish(true)
        odom = Odometry(header=t.header, child_frame_id="base_footprint")
        odom.pose.pose = true.pose
        odom.twist.twist.linear.x = self.motion.speed if self.motion else 0.0
        self.odom.publish(odom)
        if self.steps % 10 == 0:
            charging = self.at_dock()
            battery = BatteryState(percentage=self.energy, current=2.0 if charging else -1.5, voltage=24.0, present=True)
            battery.header.stamp = now
            battery.power_supply_status = (BatteryState.POWER_SUPPLY_STATUS_CHARGING if charging
                                           else BatteryState.POWER_SUPPLY_STATUS_DISCHARGING)
            self.battery.publish(battery)

    # ------------------------------------------------------------ actions

    def drive(self, goal, limit=math.inf):
        return Drive(self.pose, route(self.pose, goal, self.building), goal.yaw, self.places.max_speed, limit)

    @staticmethod
    def close(handle, how, result):
        """Ends a goal the way Nav2 does."""
        if handle.is_active:
            if how == "cancelled" and handle.is_cancel_requested:
                handle.canceled()
            elif how == "arrived":
                handle.succeed()
            else:
                handle.abort()
        return result

    async def navigate(self, handle):
        way, how = self.now_using[NavigateToPose.Goal]
        to, q = handle.request.pose.pose.position, handle.request.pose.pose.orientation
        goal = Pose(to.x, to.y, 2 * math.atan2(q.z, q.w))
        if how == "hang":
            await self.hang(handle)
        if how == "lie":
            return self.close(handle, "arrived", NavigateToPose.Result())
        motion = self.drive(goal)
        if how == "blocked":
            met = self.block.get(way)
            motion = self.drive(goal, 0.0 if met and self.pose.distance(met) < 0.5 else motion.length / 2)
        else:
            self.block.pop(way, None)
        going = self.move(motion, handle)
        while not going.done():
            handle.publish_feedback(NavigateToPose.Feedback(distance_remaining=float(motion.left())))
            await self.sleep(0.5)
        ended = going.result()
        if how == "blocked" and ended == "arrived":
            self.block[way] = self.pose
            ended = "cancelled" if await self.sleep(PATIENCE, handle) == "cancelled" else "blocked"
        return self.close(handle, ended, NavigateToPose.Result())

    async def verify(self, handle):
        _, how = self.now_using[VerifyRoom.Goal]
        if how == "hang":
            await self.hang(handle)
        wanted = self.places.tags.get(handle.request.room, -1)
        others = [tag for tag in self.places.tags.values() if tag != wanted]
        seen = next((self.places.tags[room] for room, stop in self.places.stops.items()
                     if self.pose.distance(stop) < SEE_TAG[0] and abs(turn_between(self.pose.yaw, stop.yaw)) < SEE_TAG[1]), -1)
        if how in ("wrong", "lie"):
            seen = others[0]
        elif how == "none":
            seen = -1
        right = seen == wanted or how == "lie"
        self.get_logger().info(f"Tag check for room {handle.request.room}: tag {seen} is in front of the camera.")
        handle.publish_feedback(VerifyRoom.Feedback(attempt=1))
        ended = await self.sleep(1.2 if right else 5.0, handle)
        result = VerifyRoom.Result(verified=right and ended == "over", seen_tag_id=seen, frames_agreed=5 if seen >= 0 else 0)
        return self.close(handle, "arrived" if ended == "over" else ended, result)

    async def dock(self, handle):
        _, how = self.now_using[DockRobot.Goal]
        if how == "hang":
            await self.hang(handle)
        if how == "lie":
            return self.close(handle, "arrived", DockRobot.Result(success=True))
        ended = "arrived"
        staging, docked = self.places.staging, self.places.docked
        if self.pose.distance(staging) > 0.05:
            ended = await self.move(self.drive(staging), handle)
        if ended == "arrived":
            line = [(self.pose.x, self.pose.y), (docked.x, docked.y)]
            ended = await self.move(Drive(self.pose, line, docked.yaw, 0.15, 0.4 if how == "fail" else math.inf), handle)
        ok = ended == "arrived" and how != "fail"
        return self.close(handle, "arrived" if ok else "failed" if ended == "arrived" else ended, DockRobot.Result(
            success=ok, error_code=0 if ok else DockRobot.Result.FAILED_TO_CHARGE))

    async def undock(self, handle):
        _, how = self.now_using[UndockRobot.Goal]
        if how == "hang":
            await self.hang(handle)
        if how == "fail":
            await self.sleep(2.0, handle)
            return self.close(handle, "failed", UndockRobot.Result(success=False, error_code=UndockRobot.Result.FAILED_TO_CONTROL))
        if how == "lie" or not self.at_dock():      # the real server also says success when it is not in the dock
            return self.close(handle, "arrived", UndockRobot.Result(success=True))
        staging = self.places.staging
        ended = await self.move(Drive(self.pose, [(self.pose.x, self.pose.y), (staging.x, staging.y)], staging.yaw, 0.15,
                                      back=True), handle)
        return self.close(handle, ended, UndockRobot.Result(success=ended == "arrived"))

    async def relocalise(self, request, response):
        how = self.switches["relocalising"].use()
        if how == "hang":
            await Future(executor=self.executor)
        ended = await self.move(Spin(self.pose))
        response.success = ended == "arrived" and how != "fail"
        response.message = "" if response.success else "position did not settle"
        return response


def main():
    run(FakeRobot)


if __name__ == "__main__":
    main()
