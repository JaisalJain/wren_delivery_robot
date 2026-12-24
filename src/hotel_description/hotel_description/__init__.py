"""Wren's model, ready to use.

    from hotel_description import urdf, sdf
    urdf()     # frames and simple shapes, for robot_state_publisher and RViz
    sdf()      # physics and sensors, for Gazebo
"""
from pathlib import Path

import xacro
from ament_index_python.packages import get_package_share_directory
from hotel_layout import ROOT

NAME = "wren"


def _expand(name, **options):
    path = Path(get_package_share_directory("hotel_description")) / "urdf" / name
    mappings = {"layout": str(ROOT / "config" / "hotel_layout.yaml"), **options}
    return xacro.process_file(str(path), mappings=mappings).toxml()


def urdf():
    return _expand("wren.urdf.xacro")


def sdf():
    return _expand("wren.sdf.xacro")
