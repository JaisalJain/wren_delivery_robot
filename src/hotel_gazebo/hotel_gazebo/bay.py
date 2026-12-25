"""Lays an order out in Wren's bay, for the eye only.

Bottles stand on the left, the side without a shelf. Everything else goes on the right, under or on the half shelf, and then beside
the bottles. The space comes from assets/robot/wren.json. An item is drawn from its own GLB in assets/props/room_service_items, named by
its menu id, with its origin in the middle of its underside and its length along x; until that exists, as a simple shape of the same size.
"""
import itertools
import json
import math

from hotel_description.looks import plain_material, visual
from hotel_layout import ROOT

FOLDER = "assets/props/room_service_items"
SIZE = {                                    # length, width, height in metres: the most each finished item may take
    "water_still": (0.070, 0.070, 0.250), "water_sparkling": (0.070, 0.070, 0.250),
    "towel_bath": (0.240, 0.120, 0.120), "towel_hand": (0.140, 0.120, 0.045),
    "slippers": (0.250, 0.120, 0.065), "tea_box": (0.160, 0.100, 0.060),
    "soap_shampoo": (0.120, 0.060, 0.090), "kit_shaving": (0.120, 0.080, 0.045), "kit_dental": (0.110, 0.070, 0.030),
}
COLOUR = {"water_still": (0.62, 0.74, 0.80), "water_sparkling": (0.16, 0.40, 0.26), "towel_bath": (0.93, 0.91, 0.87),
          "towel_hand": (0.93, 0.91, 0.87), "slippers": (0.80, 0.74, 0.64), "tea_box": (0.30, 0.17, 0.09),
          "soap_shampoo": (0.85, 0.78, 0.62), "kit_shaving": (0.13, 0.16, 0.22), "kit_dental": (0.80, 0.72, 0.58)}
GAP = 0.002
AS_DRAWN, TURNED, ON_END = range(3)         # how a thing lies: its length along x, along y, or upright
ON_END_TOO = ("slippers", "tea_box", "kit_shaving", "kit_dental", "towel_hand")      # these may stand when nothing else fits
BOTTLES = ("water_still", "water_sparkling")


class Space:
    """A strip of the bay along x, filled from the back. Things stand in stacks, one stack in front of the other."""

    def __init__(self, bay, part):
        self.x, self.front = bay["x"]
        self.middle, self.width = sum(part["y"]) / 2, part["y"][1] - part["y"][0]
        self.floor, self.height = part["floor"], part["clear_height"]
        self.stacks = []                    # each: back edge, length, width, height used

    def _reaches(self, x, top):
        """Above 0.42 m the front leans back."""
        return x <= self.front - 0.65 * max(0.0, top - 0.42)

    def put(self, size, flat=True, on_end=False):
        """Middle of the underside for a thing of this size, and how it lies; None when it does not fit. Only a flat thing carries others."""
        a, b, c = size
        for way, (length, width, height) in ((ON_END, (c, b, a)),) if on_end else ((AS_DRAWN, (a, b, c)), (TURNED, (b, a, c))):
            for stack in self.stacks:
                x, base_length, base_width, used = stack
                top = used + height
                if length <= base_length and width <= base_width and top <= self.height and self._reaches(x + base_length, self.floor + top):
                    stack[3] = top if flat else self.height
                    return (x + base_length / 2, self.middle, self.floor + used), way
            if width <= self.width and height <= self.height and self._reaches(self.x + length, self.floor + height):
                self.stacks.append([self.x, length, width, height if flat else self.height])
                self.x += length + GAP
                return (self.stacks[-1][0] + length / 2, self.middle, self.floor), way
        return None


def lay_out(items):
    """items: menu id to count. Gives (menu id, middle of its underside, how it lies) for each thing. The largest go first; when that leaves
    one over, every other sequence is tried."""
    rest = sorted((i for i in items if i not in BOTTLES for _ in range(items[i])), key=lambda i: SIZE[i][0] * SIZE[i][1], reverse=True)
    for sequence in itertools.permutations(rest):
        placed = _place([i for i in BOTTLES for _ in range(items.get(i, 0))], sequence)
        if placed is not None:
            return placed
    raise ValueError("the bay is too small for " + ", ".join(f"{n} {i}" for i, n in items.items()))


def _place(bottles, rest):
    bay = json.loads((ROOT / "assets" / "robot" / "wren.json").read_text())["bay"]
    left, below, shelf = (Space(bay, bay[k]) for k in ("bottle_side", "shelf_side_floor", "shelf"))
    placed = []
    length, width, height = SIZE[BOTTLES[0]]
    for pair in (bottles[i:i + 2] for i in range(0, len(bottles), 2)):
        spot = left.put((length, 2 * width + GAP, height), flat=False)
        if spot is None:
            return None
        (x, y, z), _ = spot
        placed += [(bottle, (x, y + side * (width + GAP) / 2, z), AS_DRAWN) for bottle, side in zip(pair, (1, -1))]    # the outer place first
    for item in rest:
        spot = next(filter(None, (space.put(SIZE[item], item != "towel_bath", on_end) for on_end in (False, True)[:1 + (item in ON_END_TOO)]
                                  for space in (below, shelf, left))), None)
        if spot is None:
            return None
        placed.append((item, *spot))
    return placed


def _shape(name, geometry, colour, at, turn="0 0 0"):
    return (f'<visual name="{name}"><pose>{at[0]:.4f} {at[1]:.4f} {at[2]:.4f} {turn}</pose><cast_shadows>false</cast_shadows>'
            f'<geometry>{geometry}</geometry>{plain_material(colour)}</visual>')


def _cylinder(diameter, length):
    return f"<cylinder><radius>{diameter / 2}</radius><length>{length}</length></cylinder>"


def _simple(name, item, at, way):
    (length, width, height), (x, y, z), colour = SIZE[item], at, COLOUR[item]
    if item in BOTTLES:
        return [_shape(name, _cylinder(width, 0.165), colour, (x, y, z + 0.0825)),
                _shape(name + "_neck", _cylinder(0.028, 0.065), colour, (x, y, z + 0.1975)),
                _shape(name + "_cap", _cylinder(0.030, 0.020), (0.60, 0.47, 0.27), (x, y, z + 0.240))]
    if item == "towel_bath":
        return [_shape(name, _cylinder(height, length), colour, (x, y, z + height / 2), "1.5708 0 0" if way == TURNED else "0 1.5708 0")]
    size = ((length, width, height), (width, length, height), (height, width, length))[way]
    return [_shape(name, "<box><size>{} {} {}</size></box>".format(*size), colour, (x, y, z + size[2] / 2))]


def _finished(name, item, mesh, at, way):
    length, _, height = SIZE[item]
    if way == ON_END:
        return visual(name, {"mesh": mesh}, (at[0] + height / 2, at[1], at[2] + length / 2), f"0 {-math.pi / 2} 0")
    return visual(name, {"mesh": mesh}, at, f"0 0 {math.pi / 2 if way == TURNED else 0}")


def bay_visuals(items):
    """Everything in the bay as visuals placed in Wren's own origin."""
    visuals = []
    for i, (item, at, way) in enumerate(lay_out(items)):
        name, mesh = f"item_{i + 1}_{item}", f"{FOLDER}/{item}.glb"
        visuals += [_finished(name, item, mesh, at, way)] if (ROOT / mesh).is_file() else _simple(name, item, at, way)
    return visuals


def bay_sdf(items):
    """The same as the SDF model that Wren's display takes."""
    return f'<sdf version="1.9"><model name="bay"><link name="bay">{"".join(bay_visuals(items))}</link></model></sdf>'
