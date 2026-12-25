"""Tag detector, room check and docking server."""
import math
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from hotel_layout import config, layout
from launch import LaunchDescription
from launch_ros.actions import Node, SetParameter


def tag_parameters():
    """Every tag in the hotel, with its size and the name of its TF frame."""
    plan = layout()
    tags = {plan["dock"]["tag_id"]: "tag_dock"}
    tags.update({room["tag_id"]: f"tag_{number}" for number, room in plan["rooms"].items()})
    return {"family": config()["tags"]["family"].removeprefix("tag"), "size": plan["tag_size"],
            "tag.ids": list(tags), "tag.frames": list(tags.values()), "tag.sizes": [plan["tag_size"]] * len(tags)}


def dock_parameters():
    """The dock's place in the hotel, and where the docked robot stands as seen from the dock's tag."""
    dock = layout()["dock"]
    docked, staging, tag = dock["docked"], dock["staging"], dock["tag"]
    c, s = math.cos(docked["yaw"]), math.sin(docked["yaw"])
    ahead = lambda a, b: round((a["x"] - b["x"]) * c + (a["y"] - b["y"]) * s, 4)     # along the docked robot's heading
    aside = lambda a, b: round((a["y"] - b["y"]) * c - (a["x"] - b["x"]) * s, 4)     # to its left
    return {"docks": ["home"], "home.type": "wren_dock", "home.frame": "map",
            "home.pose": [docked["x"], docked["y"], docked["yaw"]], "home.id": "home",
            "wren_dock.staging_x_offset": ahead(staging, docked),
            "wren_dock.external_detection_translation_x": ahead(docked, tag),
            "wren_dock.external_detection_translation_y": aside(docked, tag)}


def dock_tag_parameters():
    """The dock's tag is used from the staging position inwards, with room for the robot to have stopped a little wrong."""
    dock = layout()["dock"]
    staging = math.dist((dock["staging"]["x"], dock["staging"]["y"]), (dock["tag"]["x"], dock["tag"]["y"])) - layout()["robot"]["camera_forward"]
    return {"max_distance": round(staging + 0.5, 3)}


def generate_launch_description():
    settings = Path(get_package_share_directory("hotel_perception")) / "config"
    return LaunchDescription([
        SetParameter("use_sim_time", True),
        Node(package="apriltag_ros", executable="apriltag_node", name="apriltag", output="screen",
             parameters=[str(settings / "apriltag.yaml"), tag_parameters()],
             remappings=[("image_rect", "/camera/image_raw"), ("detections", "/detections")]),
        Node(package="hotel_perception", executable="verify_room.py", name="verify_room", output="screen",
             parameters=[str(settings / "room_check.yaml")]),
        Node(package="hotel_perception", executable="dock_tag.py", name="dock_tag", output="screen",
             parameters=[dock_tag_parameters()]),
        # Its velocity joins the same chain as every other command, through the smoother and the collision monitor.
        Node(package="opennav_docking", executable="opennav_docking", name="docking_server", output="screen",
             parameters=[str(settings / "docking.yaml"), dock_parameters()],
             remappings=[("cmd_vel", "/cmd_vel_nav"), ("battery_state", "/battery")]),
        Node(package="nav2_lifecycle_manager", executable="lifecycle_manager", name="lifecycle_manager_docking", output="screen",
             parameters=[{"autostart": True, "node_names": ["docking_server"]}]),
    ])
