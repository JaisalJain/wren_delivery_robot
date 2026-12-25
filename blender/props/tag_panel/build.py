"""Models the tag panel and its little lamp, and saves assets/props/tag_panel/tag_panel.blend and .glb.

    python3 blender/props/tag_panel/make_textures.py        (once, for the print)
    tools/render blender/props/tag_panel/build.py

Collections: tag_panel (real time), tag_panel_fine (path tracing), tag_panel_light (the lamp to use with either).
The printed tag is not part of the model; the world script puts it 0.5 mm in front of the sheet.
"""
import math
import sys
from pathlib import Path


import numpy as np
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit  # noqa: E402
from sizes import (ARM_Z, COVER, FACE, FRAME_W, FRONT, HALF, LAMP, MOUNT, OPEN, PLATE_H, PLATE_W, ROOT, SHEET, STRIP, TUBE_R, TUBE_Y,  # noqa: E402
                   TUBE_Z, WINDOW)

OUT = ROOT / "assets/props/tag_panel"
TEX = OUT / "textures"
# The lamp leans away from the wall and its beam ends just above the tag. That is what makes the light even: aimed at the print, the top
# of the tag would get four times as much as the bottom; so it is two and a half times, before the room's own light evens it further.
LUMENS, SPREAD, AIM, LIGHT_DROP = 55, 110, -30, .0056

# Section of the frame: (from its outer edge inwards, out from the wall, 1 for a narrow bevel). It stands off the wall on a thin
# batten, so that a line of shadow runs round it.
FRAME = [(.0024, .0000, 0), (.0024, .0028, 0), (.0004, .0028, 1), (.0000, .0033, 0), (.0000, .0208, 0), (.0003, .0226, 0), (.0011, .0240, 0), (.0022, .0248, 1),
         (.0031, FRONT, 0), (.0052, FRONT, 1), (.0057, .0246, 0), (.0058, .0236, 0), (.0062, .0229, 0), (.0072, .0221, 0), (.0086, .0217, 1), (.0095, .0217, 1),
         (FRAME_W, .0213, 0), (FRAME_W, .0203, 0)]
FRAME_LIVE = [0, 1, 2, 3, 4, 6, 8, 9, 11, 13, 14, 16, 17]
# Turned parts: (radius, height, 1 for a narrow bevel)
PLATE = [(0, 0, 0), (0, .0018, 1), (.0004, .0024, 0), (.0014, .0025, 0), (.0021, .0028, 1), (.0024, .0034, 1), (.0031, .0038, 0)]
BOSS = [(.0078, .0036, 0), (.0078, .0056, 1), (.0074, .0062, 0), (.0062, .0064, 0), (.0058, .0074, 0), (.0046, .0090, 0), (.0040, .0098, 1), (.0045, .0104, 1),
        (.0045, .0112, 1), (.0040, .0118, 0), (.0031, .0119, 0)]
SCREW = [(.0026, .0036, 0), (.0026, .0043, 1), (.0021, .0049, 0), (.0010, .0052, 0)]
STEM = [(.0060, TUBE_R + .0008, 0), (.0060, TUBE_R + .0022, 1), (.0056, TUBE_R + .0027, 0), (.0044, TUBE_R + .0036, 0), (.0037, TUBE_R + .0044, 1),
        (.0044, TUBE_R + .0050, 1), (.0044, TUBE_R + .0058, 1), (.0037, TUBE_R + .0064, 0), (.0031, TUBE_R + .0065, 0)]
_e = LAMP["width"] / 2
CAP = [(.0088, _e - .0052, 0), (.0094, _e - .0048, 1), (.0097, _e - .0044, 0), (.0097, _e - .0026, 1), (.0092, _e - .0019, 0), (.0070, _e - .0014, 0),
       (.0036, _e - .0012, 0), (.0030, _e - .0008, 1), (.0022, _e - .0002, 0), (.0009, _e, 0)]
ARM_R, BEND = .0031, .0190


def frame(live):
    s = kit.Shape()
    pr = [FRAME[i] for i in FRAME_LIVE] if live else [*FRAME[:4], *kit.smooth(FRAME[4:9], 3)[:-1], FRAME[8], *kit.smooth(FRAME[9:16], 3)[:-1], *FRAME[15:]]
    w, d, slot = (np.array([p[k] for p in pr]) for k in range(3))
    across = np.concatenate([[0], np.cumsum(np.hypot(np.diff(w), np.diff(d)))])
    joint = .00012                                  # the mitres are there, fine as a hair
    for k in range(4):
        a = k * math.pi / 2
        x, z = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)])          # along this side, and inwards
        end = HALF - w
        rows = [(-end, 0), (end, 0)] if live else [(-end, 1), (-end + joint * 2, 0), (end - joint * 2, 0), (end, 1)]
        pts, uv = [], []
        for t, dip in rows:
            q = np.outer(t, x) + np.outer(-HALF + w, z)
            pts.append(np.stack([q[:, 0], -(d - dip * joint * (d > .02)), q[:, 1]], -1))
            uv.append(np.stack([across + .07 * k, t + .4 * k], -1))
        s.grid(np.stack(pts).transpose(1, 0, 2), np.stack(uv).transpose(1, 0, 2), slot)
    return s


def the_print():
    """Mount, the cut edge of its window, and the sheet behind. One picture covers it all, laid flat."""
    s = kit.Shape()
    at = lambda h, y: np.array([(-h, y, -h), (h, y, -h), (h, y, h), (-h, y, h)])
    uv = lambda h: np.array([(-h, -h), (h, -h), (h, h), (-h, h)]) / (2 * COVER) + .5
    rings = [(COVER, FACE + MOUNT), (WINDOW, FACE + MOUNT), (SHEET, FACE)]
    s.grid([at(h, -y) for h, y in rings], [np.concatenate([uv(h), uv(h)[:1]]) for h, _ in rings], closed=True)
    s.cap(at(SHEET, -FACE), uv(SHEET))
    return s


def tube(s, live):
    """A bent sheet of brass 0.9 mm thick, open below, with rounded lips, a collar where the arm holds it, and turned ends."""
    n, a0 = 12 if live else 48, math.radians(OPEN)
    half = LAMP["width"] / 2 - .0050

    def arc(r, m, first=a0):
        t = np.linspace(first, 2 * math.pi - first, m + 1)
        return np.stack([-TUBE_Y + r * np.sin(t), TUBE_Z - r * np.cos(t)], -1)

    def strip(line, x, slots=None):
        s.grid([[(q, *p) for p in line] for q in x], None if slots is None else None, slots)

    def sheet(outer, inner, x, m, m2, edge):
        """Outside, one lip, inside, the other lip."""
        o, i = arc(outer, m), arc(inner, m2)[::-1]
        mid = lambda p, q, k: (p + q) / 2 + np.array([k * edge * math.cos(a0), -edge * math.sin(a0)])
        strip(o[::-1], x)
        strip(i[::-1], x)
        strip(np.stack([i[0], mid(o[-1], i[0], -1), o[-1]]), x)
        strip(np.stack([o[0], mid(o[0], i[-1], 1), i[-1]]), x)
    sheet(TUBE_R, TUBE_R - .0009, (half, -half), n, n // 2, .0003)
    # Collar: the same bend, thicker, its long edges eased
    c, r1 = .0062, TUBE_R + .0011
    e = math.radians(OPEN + 6)
    rows = [(c, TUBE_R - .0001), (c, r1 - .0004), (c - .0004, r1), (-c + .0004, r1), (-c, r1 - .0004), (-c, TUBE_R - .0001)]
    s.grid([[(x, *p) for p in arc(r, n, e)[::-1]] for x, r in rows], None, [0, 1, 0, 1, 0])
    for k in (0, -1):
        ring = np.array([(x, *arc(r, n, e)[k]) for x, r in rows])
        s.cap(ring if k == 0 else ring[::-1])
    seg = 16 if live else 64
    cap = CAP if live else kit.smooth(CAP, 3)
    for side in ("x", "-x"):
        s.turned(cap, seg, kit.axis(side, (0, -TUBE_Y, TUBE_Z)), top=True)
        inside = kit.axis("-x" if side == "x" else "x", (0, -TUBE_Y, TUBE_Z))
        s.turned([(.0088, -CAP[0][1], 0), (.0086, -CAP[0][1], 0)], seg, inside, top=True)


def fitting(live):
    s = kit.Shape()
    tube(s, live)
    up = kit.axis("z", (0, -TUBE_Y, TUBE_Z))
    out = lambda z: kit.axis("-y", (0, 0, z))
    fine = (lambda p: p) if live else (lambda p: kit.smooth(p, 3))
    s.turned(fine(STEM), 12 if live else 48, up)
    s.turned(fine(BOSS), 14 if live else 56, out(ARM_Z))
    s.rounded(kit.capsule(PLATE_W, PLATE_H, 9 if live else 33), PLATE if live else kit.smooth(PLATE, 3), out(ARM_Z))
    for k in (-1, 1):
        s.turned(fine(SCREW), 8 if live else 40, out(ARM_Z + k * (PLATE_H / 2 - .0072)), top=True)
    m = 8 if live else 32
    t = np.linspace(0, math.pi / 2, m)
    bend = np.stack([np.zeros(m), -TUBE_Y + BEND - BEND * np.sin(t), ARM_Z - BEND + BEND * np.cos(t)], -1)
    path = np.concatenate([[(0, -.0105, ARM_Z)], bend, [(0, -TUBE_Y, TUBE_Z + TUBE_R + .0050)]])
    s.pipe(path, ARM_R, 10 if live else 40)
    return s


def lens():
    """A strip of opal behind the opening of the tube."""
    s, h, x = kit.Shape(), math.sqrt((TUBE_R - .001) ** 2 - .0012 ** 2), LAMP["width"] / 2 - .0052
    z = TUBE_Z - .0012
    s.cap([(-x, -TUBE_Y + h, z), (x, -TUBE_Y + h, z), (x, -TUBE_Y - h, z), (-x, -TUBE_Y - h, z)])
    return s


def main():
    kit.new_file(OUT / "tag_panel.blend")
    live = kit.collection("tag_panel", "Real-time version. Origin: middle of the back, on the wall line. Front faces -Y.")
    fine = kit.collection("tag_panel_fine", "For path-traced pictures. Same outline and origin.")
    light = kit.collection("tag_panel_light", "The lamp itself, at light_0. Use it with either version.")
    paper = kit.pictured("tag_print", TEX, "tag_print")
    glow = kit.glowing("glow_tag_lens", 1.0, tuple(min(v, 2.5) for v in kit.warm(2700)))
    at = (0, -TUBE_Y, TUBE_Z - LIGHT_DROP)
    for c, is_live, end in ((live, True, ""), (fine, False, "_fine")):
        kit.add(c, "tag_print" + end, the_print(), [paper], sharp=20)
        kit.add(c, "metal_tag_frame" + end, frame(is_live), kit.brass(is_live), sharp=34)
        kit.add(c, "metal_tag_lamp" + end, fitting(is_live), kit.brass(is_live))
        kit.add(c, "glow_tag_lens" + end, lens(), [glow], weigh=False)
        kit.mark(c, "light_0" if is_live else "light_0.fine", at)
    ob, d = kit.lights._add(light, "lamp_tag_panel", "AREA", Matrix.Translation(at) @ Matrix.Rotation(math.radians(AIM), 4, "X"))
    d.shape, d.size, d.size_y, d.energy = "RECTANGLE", *STRIP, LUMENS * kit.lights.PER_LUMEN
    d.spread = math.radians(SPREAD)
    ob.visible_camera = False
    for c in (live, fine):
        box = np.array([o.matrix_basis @ v.co for o in c.objects if o.type == "MESH" for v in o.data.vertices])
        lamp = np.array([v.co for o in c.objects if "lamp" in o.name for v in o.data.vertices])
        print(c.name, "from", box.min(0).round(4), "to", box.max(0).round(4), "| lamp from", lamp.min(0).round(4), "to", lamp.max(0).round(4))
        assert lamp[:, 2].min() >= LAMP["lowest_z"] and -lamp[:, 1].min() <= LAMP["depth"] and np.ptp(lamp[:, 0]) <= LAMP["width"] + 1e-6
        frame_y = min(v.co.y for o in c.objects if "frame" in o.name for v in o.data.vertices)
        assert -frame_y <= FRONT + 1e-6
        print("back faces seen: %d of %d rays" % kit.facing(c, behind=lambda d: d[1] > -.05))
    kit.finish(OUT / "tag_panel.blend", (live, fine))
    kit.write_glb([live], OUT / "tag_panel.glb")


main()
