"""Delivery manager and web gateway. Each is started again if it stops, and carries on from the order log."""
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    again = {"output": "screen", "respawn": True, "respawn_delay": 2.0, "parameters": [{"use_sim_time": True}]}
    return LaunchDescription([
        Node(package="hotel_delivery", executable="delivery_manager", **again),
        Node(package="hotel_delivery", executable="web_gateway", **again),
    ])
