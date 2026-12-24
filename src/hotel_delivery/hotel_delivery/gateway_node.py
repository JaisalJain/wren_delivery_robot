"""Runs the web gateway and connects it to the delivery manager, the robot's position and its battery."""
import asyncio
import math
import os
import signal
import sys
import threading
import time

import rclpy
from hotel_interfaces.msg import CargoItem, DeliveryState
from hotel_interfaces.srv import OrderAction, RobotAction, SubmitOrder
from hotel_layout import ROOT, layout, service
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from rclpy.signals import SignalHandlerOptions

from .access import Access, Attempts, StaffSessions
from .gateway import make_app, make_server
from .order_log import OrderReader, folder
from .orders import Refused, check_items
from .ros_robot import WhereIsIt
from .rules import Rules
from .run import ignore_signals

LATCHED = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
SILENT_AFTER = 3.0      # s without news from the manager
APPEAR_WITHIN = 3.0     # s for the manager to be there at all; long enough for one that was just started again
ANSWER_WITHIN = 4.0     # s for it to answer a request. Together less than the 8 s that the pages wait
AWAY = "Wren cannot take requests at the moment. Please try again shortly."


def port():
    return int(os.environ.get("HOTEL_WEB_PORT") or 8080)


class Backend(Node):
    """ROS runs in its own thread. Everything the web side reads here is replaced whole, so no locks are needed."""

    def __init__(self, reader):
        super().__init__("web_gateway")
        self.rules, self.reader = Rules.from_service(service()), reader
        self.where = WhereIsIt(self)
        self.state, self.heard, self.seen = None, -math.inf, None
        self.loop, self.tell = None, lambda: None
        self.orders = self.create_client(SubmitOrder, "/submit_order")
        self.actions = self.create_client(OrderAction, "/order_action")
        self.robot_actions = self.create_client(RobotAction, "/robot_action")
        self.create_subscription(DeliveryState, "/delivery/state", self._heard, LATCHED)

    def _heard(self, message):
        before, self.state, self.heard = self.state, message, time.monotonic()
        if before is None or (before.state, before.order_id, before.detail) != (message.state, message.order_id, message.detail):
            self.tell()

    def listen(self, nudge):
        self.loop = asyncio.get_running_loop()
        self.tell = lambda: self.loop.call_soon_threadsafe(nudge)

    def robot(self):
        state = self.state
        pose = self.where.pose
        if pose is not None:
            self.seen = pose            # the last known place is better than none
        pose = pose or self.seen
        battery = self.where.battery
        answer = {"x": pose and pose.x, "y": pose and pose.y, "yaw": pose and pose.yaw,
                  "battery_percent": battery.percentage * 100 if battery else None}
        if state is None:               # not a word yet; the log knows what was happening
            trip = self.reader.trip()
            return {**answer, "state": trip.state, "room": trip.room, "order_id": trip.order_id, "distance_remaining": None,
                    "eta": None, "pickup_seconds_left": None, "detail": "Waiting for Wren to start."}
        return {**answer, "state": state.state, "room": state.room, "order_id": state.order_id,
                "distance_remaining": state.distance_remaining, "eta": state.eta,
                "pickup_seconds_left": state.pickup_seconds_left,
                "detail": "The delivery service is not answering. It restarts by itself." if self.silent() else state.detail}

    def silent(self):
        return time.monotonic() - self.heard > SILENT_AFTER

    async def _ask(self, client, request):
        loop = asyncio.get_running_loop()
        give_up = loop.time() + APPEAR_WITHIN
        # A manager that was killed still looks ready to ROS for a while, so it must also have been heard lately.
        while self.silent() or not client.service_is_ready():
            if loop.time() > give_up:
                self.get_logger().warning("Refused a request: the delivery manager is not there.")
                raise Refused("robot_unavailable", AWAY)
            await asyncio.sleep(0.05)
        answered = loop.create_future()

        def deliver(future):
            if not answered.done():
                answered.set_result(future.result())
        future = client.call_async(request)
        future.add_done_callback(lambda done: loop.call_soon_threadsafe(deliver, done))
        try:
            return await asyncio.wait_for(answered, ANSWER_WITHIN)
        except asyncio.TimeoutError:
            client.remove_pending_request(future)
            self.get_logger().warning("Refused a request: the delivery manager did not answer.")
            raise Refused("robot_unavailable", AWAY) from None

    async def submit(self, room, items):
        items = check_items(self.rules, items)      # before ROS, whose counts stop at 255
        answer = await self._ask(self.orders, SubmitOrder.Request(
            room=room, items=[CargoItem(id=name, count=count) for name, count in items]))
        if not answer.accepted:
            raise Refused(answer.code, answer.message)
        return answer.order_id

    async def act(self, order_id, action):
        answer = await self._ask(self.actions, OrderAction.Request(order_id=order_id, action=action))
        if not answer.success:
            raise Refused(answer.code, answer.message)

    async def act_on_robot(self, action):
        answer = await self._ask(self.robot_actions, RobotAction.Request(action=action))
        if not answer.success:
            raise Refused(answer.code, answer.message)


def main():
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)      # see below
    reader = OrderReader(folder())
    access = Access(ROOT / "config" / "access.local.yaml", sorted(layout()["rooms"]))
    backend = Backend(reader)
    app = make_app(backend, reader, access, StaffSessions(folder(), access.passcode_mark()), Attempts(), service(), layout(),
                   ROOT / "web" / "dist")
    server = make_server(app, port())
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: setattr(server, "should_exit", True))
    executor = SingleThreadedExecutor()
    executor.add_node(backend)

    def spin():
        try:
            executor.spin()
        except Exception as error:      # without ROS this process is useless; stop, and let the launch file restart it
            if not server.should_exit:
                print(f"web_gateway: {error!r}", file=sys.stderr)
        server.should_exit = True

    thread = threading.Thread(target=spin, daemon=True)
    thread.start()
    backend.get_logger().info(f"Web pages on port {port()}. Links for the rooms: ros2 run hotel_delivery room_links")
    try:
        server.run()                    # leaves with SystemExit if the port is taken
    finally:
        # The ROS thread must be over before Python ends, or it crashes on the way out.
        server.should_exit = True
        executor.shutdown(timeout_sec=1.0)
        thread.join(2.0)
        backend.destroy_node()
        rclpy.try_shutdown()
        ignore_signals()
    return 0


if __name__ == "__main__":
    sys.exit(main())
