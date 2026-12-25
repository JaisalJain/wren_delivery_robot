"""Finishes and mouldings of the hotel: every size that is not a floor-plan dimension.

The floor plan itself comes from config/hotel_layout.yaml through tools/layout.py. Metres throughout.
Profiles are lists of (d, z): d is how far a point stands in front of the wall line, z its height.
"""
import sys
from pathlib import Path

try:
    import yaml
except ModuleNotFoundError:         # Blender's own Python lacks it; the system's copy goes last, so nothing else is shadowed
    sys.path.append("/usr/lib/python3/dist-packages")
    import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from layout import derive, load  # noqa: E402

CFG = load()
PLAN = derive(CFG)
PROPS = yaml.safe_load((Path(__file__).with_name("props.yaml")).read_text())
for _p in PROPS["placements"]:      # YAML reads a bare `on` as True
    _p["at"] = {("on" if k is True else k): v for k, v in _p["at"].items()}
JOINS = PROPS["joins"]

CEILING = PLAN["ceiling_height"]
STONE_Z = -0.004            # travertine beside the runner sits this much below the pile
PLASTER_D = -0.010          # plaster face behind the panelling crests

# ---- panelling
SKIRT_TOP, DADO_TOP = 0.120, 1.050
FLUTE_PITCH, FLUTE_GAP, FLUTE_DEEP, FLUTE_STEPS = 0.030, 0.004, 0.008, 8
CAP_Z = 0.996               # flutes end here, under a plain walnut band
RAIL = 0.012                # height of the brass rail that finishes the dado
STILE = 0.045               # plain corner post, each side of an outside corner

SKIRTING = [(0.0150, -0.0140), (0.0150, 0.0920), (0.0142, 0.0945), (0.0120, 0.0960), (0.0120, 0.0990), (0.0112, 0.1040),
            (0.0088, 0.1090), (0.0060, 0.1130), (0.0045, 0.1165), (0.0040, 0.1190), (0.0025, 0.1200), (-0.0140, 0.1200)]
CAP = [(-0.0090, 0.9960), (-0.0045, 0.9960), (-0.0030, 0.9975), (-0.0030, 1.0360), (-0.0042, 1.0380), (-0.0090, 1.0380)]
RAILING = [(-0.0090, 1.0380), (-0.0035, 1.0380), (-0.0018, 1.0388), (-0.0010, 1.0405), (-0.0010, 1.0475), (-0.0018, 1.0492),
           (-0.0035, 1.0500), (-0.0130, 1.0500)]


def _cornice(back):
    """Plaster moulding between wall and ceiling, written down from the ceiling so it follows its height."""
    p = [(back, -.0850), (-.0010, -.0850), (.0010, -.0830), (.0010, -.0765), (.0040, -.0740), (.0085, -.0690), (.0150, -.0600),
         (.0230, -.0525), (.0320, -.0470), (.0420, -.0425), (.0500, -.0370), (.0550, -.0300), (.0575, -.0220), (.0590, -.0180),
         (.0640, -.0170), (.0660, -.0155), (.0660, .0010)]
    return [(max(d, back), CEILING + z) for d, z in p]


CORNICE, ROOM_CORNICE = _cornice(PLASTER_D), _cornice(0.0)

# ---- door casing: (w, d), w measured outwards from the edge of the recess, d in front of the wall line
CASING_W = 0.060
CASING = [(0.0000, -0.0060), (0.0004, -0.0035), (0.0017, -0.0014), (0.0040, 0.0000), (0.0360, 0.0000), (0.0378, -0.0008),
          (0.0388, -0.0030), (0.0420, -0.0030), (0.0430, -0.0010), (0.0445, 0.0000), (0.0560, 0.0000), (0.0584, -0.0010),
          (0.0596, -0.0030), (0.0600, -0.0060), (0.0600, -0.0140)]
DOOR_FORWARD = 0.023        # closed doors: frame this far in front of the layout's line, deepest panel as far behind it, so the LiDAR's map stays true
RECESS_HEAD = JOINS["door"]["frame"]["z"][1]

# ---- ceiling
CEIL = PROPS["ceiling"]
TRAY = CEIL["rise"]
# Moulding round a coffer, from the flat underside up to the tray. d points to the middle of the opening, z from the ceiling up.
COFFER = [(d, CEILING + z) for d, z in (
    (-.0300, .0000), (-.0300, .0050), (-.0285, .0068), (-.0255, .0075), (-.0215, .0095), (-.0160, .0140), (-.0110, .0200),
    (-.0060, .0255), (-.0020, .0285), (.0000, .0300), (.0000, .0850), (-.0012, .0875), (-.0040, .0885), (-.0180, .0885),
    (-.0180, .0620), (-.1040, .0620), (-.1040, TRAY - .040), (-.1017, TRAY - .025), (-.0950, TRAY - .0125),
    (-.0845, TRAY - .0045), (-.0690, TRAY))]        # stops short of the middle of the beam, where the next one begins
LED_D, LED_Z, LED_W = -0.066, CEILING + 0.066, 0.012

# ---- floor
RUNNER_HALF = 0.900
RUNNER_FROM_LOBBY, RUNNER_FROM_WINDOW = 0.120, 0.380     # bare stone left at its two ends (see materials_fabric)
SLAB_L, SLAB_GAP, SLAB_BEVEL = 1.200, 0.0020, 0.0009
THRESHOLD = 0.020           # brass strip where the lobby floor meets the runner

# ---- windows: position along the wall, width, sill and head, panes across and up
WINDOWS = {
    "wing_end": dict(along=21.8, width=1.76, sill=0.16, head=2.52, panes=(2, 3)),
    "alcove": dict(along=9.4, width=1.92, sill=0.62, head=2.52, panes=(3, 2)),
    "room_101_window": dict(along=4.925, width=1.75, sill=0.42, head=2.50, panes=(2, 2)),
    "room_107_window": dict(along=26.925, width=1.95, sill=0.42, head=2.50, panes=(2, 2)),
}
WIN_FRAME, WIN_BAR, WIN_GLASS_D = 0.055, 0.028, -0.012

# ---- pictures of the surroundings, for reflections: turn of a square 90 degree camera for each side of the cube, in degrees
SIDES = {"east": (90, 0, -90), "west": (90, 0, 90), "north": (90, 0, 0), "south": (90, 0, 180), "up": (180, 0, 0), "down": (0, 0, 0)}
