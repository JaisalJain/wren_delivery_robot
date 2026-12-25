"""Delivery manager and web gateway. Each is started again if it stops, and carries on from the order log."""
from launch import LaunchDescription
from launch_ros.actions import Node


# After a crash, Fast DDS can leave the next process listening on shared memory that the other nodes have already replaced, and then it
# never hears them. These two only exchange small messages, so they use UDP, which has nothing to leave behind.
NO_SHARED_MEMORY = {"FASTDDS_BUILTIN_TRANSPORTS": "UDPv4"}


def generate_launch_description():
    again = {"output": "screen", "respawn": True, "respawn_delay": 2.0, "parameters": [{"use_sim_time": True}],
             "additional_env": NO_SHARED_MEMORY}
    return LaunchDescription([
        Node(package="hotel_delivery", executable="delivery_manager", **again),
        Node(package="hotel_delivery", executable="web_gateway", **again),
    ])
