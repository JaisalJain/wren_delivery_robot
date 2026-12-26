"""The floor plan, the service rules and the limits that the tests hold the robot to.

Dimensions come from config/hotel_layout.yaml through tools/layout.py, and rules from config/service.yaml.
The movement limits below are the project's safety rules; they are written down once, here.
"""
import math
import random
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from layout import derive, load  # noqa: E402

CONFIG = load()
LAYOUT = derive(CONFIG)
SERVICE = yaml.safe_load((ROOT / "config" / "service.yaml").read_text())
RULES = SERVICE["rules"]
MENU = {item["id"]: item for item in SERVICE["menu"]}
ROOMS = sorted(LAYOUT["rooms"])
ROBOT = LAYOUT["robot"]
DOCK = LAYOUT["dock"]

# Movement, in metres, seconds and radians.
TOP_SPEED = ROBOT["max_speed"]
SPEEDING_UP = 0.4
BRAKING = 1.0
TURNING = 1.0
CAREFUL_TURNING = 0.6         # facing a tag panel, or docking
SLOW_DISTANCE, SLOW_SPEED = 1.2, 0.3
STOP_DISTANCE = 0.35
PERSON_DISTANCE = 0.30        # body to body, while the robot moves
PANEL_DISTANCE = 1.2, 2.0     # free space left to someone who stands at the tag panel, body to body
TURNING_ROOM = round(ROBOT["turning_radius"] + PERSON_DISTANCE, 3)     # around the middle, to turn on the spot beside anything that is not on the map
DRIVES_ON = 4.0               # longest time from the way being free to driving on for good
TURNS_AGAIN = 2.5             # the same for a turn that somebody held up
FINDS_ITSELF = 45.0           # longest time /relocalise may take to answer, whatever happens
REVERSING = 0.15
LIDAR_SILENCE = 0.5
DOORWAY_WAIT = 3.0            # longest time to stand across a doorway by choice
DOORWAY_STAY = round(DOORWAY_WAIT + math.pi / CAREFUL_TURNING, 1)     # the same with the longest turn that leaving can need: half round, at the calm rate
ARRIVAL_DISTANCE, ARRIVAL_ANGLE = 0.05, 3.0     # metres, degrees
DOCKED_DISTANCE = 0.02        # the battery charges only this close
MAP_ERROR = 0.05
VERIFY_FRAMES, VERIFY_DISTANCE = 5, 1.5

# How far a measurement may exceed a limit before it counts. The true position is exact: whenever the robot drove steadily, the speed
# worked out from it was within 0.0001 m/s of the one commanded (23,000 samples). So speeds get rounding and nothing else.
# Changes of speed are differentiated twice, from a position sampled 50 times a second, and get 5 %.
SPEED_ERROR = 0.001
MEASURING_ERROR = 0.05

# The speed with something ahead is the mean over this time: one turn of the LiDAR, the shortest time in which the robot can learn anything.
SPEED_SPAN = 0.1

# Longest the robot may take to react to something that was not there before: one LiDAR turn, one control cycle
# and braking from the slow speed.
REACTION = 0.5

# Where tests block the corridor: between the dock and rooms 103 to 108, clear of both cabinets.
BLOCKAGE = (12.25, 0.0)


def mixed(count, seed=7):
    """So many rooms, spread evenly over all the doors, never the same one twice running."""
    dice = random.Random(seed)
    order = ROOMS * (count // len(ROOMS)) + dice.sample(ROOMS, count % len(ROOMS))
    while True:
        dice.shuffle(order)
        if all(a != b for a, b in zip(order, order[1:])):
            return order
