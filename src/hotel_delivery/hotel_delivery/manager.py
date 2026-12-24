"""The delivery manager: joins the state machine to ROS. The decisions are all in machine.py."""
import sys

from hotel_interfaces.msg import Cargo, CargoItem, DeliveryState
from hotel_interfaces.srv import OrderAction, RobotAction, SubmitOrder
from hotel_layout import layout, service
from rclpy.clock import Clock, ClockType
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy

from .machine import Machine
from .order_log import LogInUse, OrderLog, folder
from .orders import Refused
from .ros_robot import RosRobot
from .rules import Places, Rules
from .run import run

LATCHED = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)


class Manager(Node):
    def __init__(self):
        super().__init__("delivery_manager")
        rules = Rules.from_service(service())
        self.log = OrderLog(folder(), wait_s=5.0)
        if self.log.set_aside:
            self.get_logger().error(f"The order log was damaged. It is kept as {self.log.set_aside}, and a new one was started.")
        self.states = self.create_publisher(DeliveryState, "/delivery/state", LATCHED)
        self.cargo = self.create_publisher(Cargo, "/delivery/cargo", LATCHED)
        self.shown = None
        self.last, self.shift = 0.0, 0.0
        self.robot = RosRobot(self, rules)
        self.machine = Machine(rules, Places.from_layout(layout()), self.log, self.robot, self.now, self.publish,
                               self.get_logger().info)
        self.create_service(SubmitOrder, "/submit_order", self.submit)
        self.create_service(OrderAction, "/order_action", self.act)
        self.create_service(RobotAction, "/robot_action", self.act_on_robot)
        # Real time, so that people still hear from us when the simulation is slow or has not started.
        steady = Clock(clock_type=ClockType.STEADY_TIME)
        self.create_timer(0.05, self.step, clock=steady)
        self.create_timer(0.5, self.publish, clock=steady)
        self.publish()
        self.get_logger().info(f"Orders are kept in {self.log.path}. Last known state: {self.machine.trip.state}.")

    def now(self):
        """The robot's clock in seconds. It never goes back, even when a simulation is restarted under us."""
        seconds = self.robot.seconds() + self.shift
        if seconds < self.last:
            self.shift += self.last - seconds
            seconds = self.last
        self.last = seconds
        return seconds

    def step(self):
        if self.robot.seconds() <= 0.0:
            return                      # simulation time has not started
        self.robot.poll()
        for event in self.robot.events():
            getattr(self.machine, event[0])(*event[1:])
        self.machine.tick()

    def publish(self):
        view = self.machine.view()
        self.states.publish(DeliveryState(stamp=self.get_clock().now().to_msg(), **{
            key: float(value) if key in ("distance_remaining", "eta", "pickup_seconds_left") else value
            for key, value in view.items()}))
        bay = self.machine.trip.bay
        if bay != self.shown:
            order = self.log.order(bay) if bay else None
            self.cargo.publish(Cargo(order_id=bay, items=[CargoItem(id=n, count=c) for n, c in order.items] if order else []))
            self.shown = bay

    # -------------------------------------------------------------- services

    def submit(self, request, response):
        try:
            order = self.machine.submit(request.room, [{"id": item.id, "count": item.count} for item in request.items])
            response.accepted, response.order_id = True, order.id
        except Refused as refusal:
            response.accepted, response.code, response.message = False, refusal.code, refusal.message
        return response

    def act(self, request, response):
        return self._try(response, self.machine.act, request.order_id, request.action)

    def act_on_robot(self, request, response):
        def retry():
            if request.action != "retry_docking":
                raise Refused("not_allowed_now", "That is not something Wren can do.")
            self.machine.retry_docking()
        return self._try(response, retry)

    @staticmethod
    def _try(response, call, *args):
        try:
            call(*args)
            response.success = True
        except Refused as refusal:
            response.success, response.code, response.message = False, refusal.code, refusal.message
        return response


def main():
    try:
        run(Manager)
    except LogInUse as error:
        print(f"delivery_manager: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
