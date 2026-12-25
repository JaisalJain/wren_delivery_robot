"""Sizes of the tag panel. What other parts of the hotel rely on is read from the layout file and blender/world/props.yaml."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.append("/usr/lib/python3/dist-packages")          # Blender's own Python has no yaml; last, so its numpy stays in use
import yaml  # noqa: E402
from layout import load  # noqa: E402

TAGS = load()["tags"]
FIT = yaml.safe_load((ROOT / "blender/world/props.yaml").read_text())["joins"]["tag_panel"]

HALF = TAGS["panel_width"] / 2
FACE = -FIT["plate_face_y"]             # sheet of paper, metres in front of the wall
FRONT = -FIT["frame_face_y"]            # front of the brass frame
CLEAR = FIT["clear_middle"] / 2         # nothing but plain paper inside this
TAG = TAGS["size"] * 10 / 8             # the printed square with its white margin
TAG_FACE = TAGS["panel_depth"]
LAMP = FIT["picture_light"]

FRAME_W = 0.0100                        # brass, seen from the front
MOUNT = 0.0014                          # thickness of the mount in front of the sheet
WINDOW = 0.0880                         # half the window in the mount, at its face; its edge is cut at 45 degrees
SHEET = WINDOW - MOUNT                  # and at the sheet
PLATE_MARK = 0.0822                     # half the square that the printing plate pressed into the paper
COVER = HALF - FRAME_W + 0.0012         # half the square that the picture of the print covers, a little of it under the frame

# Little lamp: a brass tube, open below, on an arm. y counts from the wall into the room
TUBE_R, TUBE_Y, TUBE_Z = 0.0085, 0.0670, 0.2265
OPEN = 52                               # degrees each side of straight down
ARM_Z = 0.2640                          # where the arm leaves its wall plate
PLATE_W, PLATE_H = 0.0240, 0.0520
STRIP = (0.1440, 0.0080)                # glowing strip, long and wide
