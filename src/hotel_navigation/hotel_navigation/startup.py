"""Starts Nav2's lifecycle managers when their nodes are ready for them, and sees the start through.

A manager waits for the answer to each of its requests, for ever. A node that has only just been created may answer before it knows where
to send the answer; then it is lost, nobody says so, and the robot never moves. So the managers come last, when every node has answered once,
and a watch brings up whatever is left behind all the same (scripts/startup_watch).
"""
import json

from launch.actions import RegisterEventHandler
from launch.event_handlers import OnProcessExit
from launch_ros.actions import Node

AUTOSTART = True            # the test of a start that gets stuck turns it off: test/check_start.py


def managers(**settings):
    """The lifecycle managers of one launch file. settings: by manager, its parameters, among them node_names in the order of their start."""
    groups = json.dumps({name: more["node_names"] for name, more in settings.items()})
    # Both watch over the clock on the wall: they must also work before the simulation's clock runs.
    role = lambda what: Node(package="hotel_navigation", executable="startup_watch", name=f"startup_{what}", output="screen",
                             arguments=[what, groups], parameters=[{"use_sim_time": False}])
    ready = role("ready")
    then = [Node(package="nav2_lifecycle_manager", executable="lifecycle_manager", name=name, output="screen",
                 parameters=[{"use_sim_time": True, "autostart": AUTOSTART, **more}]) for name, more in settings.items()]
    return [RegisterEventHandler(OnProcessExit(target_action=ready, on_exit=[*then, role("watch")])), ready]
