"""Runs one node until it is asked to stop."""
import signal

import rclpy
from rclpy.executors import SingleThreadedExecutor
from rclpy.signals import SignalHandlerOptions


def run(make_node):
    """ROS's own signal handling closes everything at once, even under a callback that is still working, and now and then
    that crashes. Here a signal is only noted: the callback ends first, and then things are closed in order. It also
    makes the second Ctrl+C harmless, which always comes under a launch file."""
    asked = []
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: asked.append(True))
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    try:
        node = make_node()
        executor = SingleThreadedExecutor()
        executor.add_node(node)
        while not asked:
            executor.spin_once(timeout_sec=0.5)
        executor.shutdown(timeout_sec=1.0)
        node.destroy_node()
    finally:
        rclpy.try_shutdown()
        ignore_signals()


def ignore_signals():
    """For the very end: Python hands signals back to the system while it closes, and a late Ctrl+C would count as a crash."""
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, signal.SIG_IGN)
