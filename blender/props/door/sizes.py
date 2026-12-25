"""Every size of the door set, in metres. Fitting sizes come from the floor plan and blender/world/props.yaml.

Local axes: the front faces -Y, y = 0 is the back plane of the recess, z = 0 the floor, x = 0 the middle of the opening.
The leaf has its own axes while it is modelled: x = 0 its middle, y = 0 its corridor face, z as above.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "blender/world"))
from design import CFG, JOINS, PROPS, SKIRT_TOP, STONE_Z  # noqa: E402,F401

_J, _D = JOINS["door"], CFG["doors"]
WIDE, HIGH = _D["leaf_width"], _D["leaf_height"]                    # clear opening
HALF = WIDE / 2
FRAME_X, FRAME_TOP, DEPTH = _J["frame"]["x"][1], _J["frame"]["z"][1], _J["frame"]["y"][1]
THICK, FACE_Y, GAP = _J["leaf"]["thickness"], _J["leaf"]["face_y"], _J["leaf"]["gap"]
HINGE_Y, HINGE_X = _J["open"]["hinge_y"], _J["open"]["hinge_x"]
PLATE_Z = _J["number_plate"]["z"]
LEVER_REACH = _J["in_front_of_wall"]["lever"]

ROOMS = {r["number"]: r["open"] for r in CFG["rooms"]}
SERVICE = {"linen_store": ("linen", "Linen")}

# ---- frame
FOOT = STONE_Z - .004               # the stone in the recess lies a little below z = 0, so the frame goes down to meet it
ARCHITRAVE = .0725                  # moulded part of the frame, measured from the opening
REBATE, REBATE_Y = .012, DEPTH - THICK - .005
STOP, STOP_Y = .012, FACE_Y + THICK + .0015

# ---- leaf
LW = WIDE - 2 * GAP
LZ0, LZ1 = .007, HIGH - GAP
STILE = .150
RAIL_LOCK = .155
LOCK_Z0 = .900                      # so that the middle of the upper panel falls on the number plate
UPPER = (LOCK_Z0 + RAIL_LOCK, 2 * PLATE_Z - LOCK_Z0 - RAIL_LOCK)
LOWER = (.222, LOCK_Z0)
STICKING = .0165                    # moulding between a stile and its panel
SUNK = .016                         # the panel lies this far behind the face of the stiles
EDGE = .0020                        # rounding of the leaf's outer edges
JOINT = .00035                      # hairline where two pieces of wood meet

# ---- fittings
BACKSET = STILE / 2
LEVER_Z = LOCK_Z0 + RAIL_LOCK / 2
READER_Z = LEVER_Z + .125
SPY_Z = PLATE_Z - .098
PLATE = (.118, .072, .0030)
HINGES = (.24, .87, 1.50, 1.96)
