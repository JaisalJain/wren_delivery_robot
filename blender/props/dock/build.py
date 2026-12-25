"""Models Wren's dock and saves assets/props/dock/dock.blend and .glb.

    tools/render blender/props/dock/build.py

Collections: dock (real time) and dock_fine (path tracing). The printed tag is not part of the model: the world script puts it in
front of the plain sheet in the middle. Wren charges from the two brass strips in the floor, never from the panel.
"""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "staff_counter"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cabinet"))
import kit  # noqa: E402
import yaml  # noqa: E402
from importlib import util  # noqa: E402

_s = util.spec_from_file_location("counter", Path(__file__).resolve().parents[1] / "staff_counter/build.py")
counter = util.module_from_spec(_s)
_s.loader.exec_module(counter)
Skin, glow, warm, lights = counter.Skin, counter.glow, counter.warm, counter.lights

OUT = kit.ROOT / "assets/props/dock/dock.blend"
PANEL = kit.ROOT / "assets/props/tag_panel/tag_panel.blend"
CFG = yaml.safe_load((kit.ROOT / "config/hotel_layout.yaml").read_text())
WREN = json.loads((kit.ROOT / "assets/robot/wren.json").read_text())["charging"]
BOX, POSE, TAG_Z = CFG["dock"]["back_panel"], CFG["dock"]["docked_pose"], CFG["tags"]["height"]
W, D, H = (round(v, 4) for v in (BOX["y"][1] - BOX["y"][0], BOX["x"][1] - BOX["x"][0], BOX["height"]))
REST_Y = -(POSE["x"] - BOX["x"][0])             # where the middle of Wren rests, in front of the wall
FRAME_Y = -D                                    # the tag panel's own back stands on the front of the box

STONE = .022
CASE_TOP = H - STONE - .0060
SIDE_X, FACE_Y = W / 2 - .008, -D + .008
ARCH, SPRING, SILL = .280, .385, .110           # radius of the arch, height where it begins, height of the sill
FIELD_Y = -D + .017                             # crests of the reeds behind the arch
LAMP_Y, LAMP_Z, LAMP_R, LAMP_HALF, OPEN = -D - .067, .6790, .0090, .130, 50     # lamp: middle of its tube, half its length, half its opening in degrees
LAMP_LM, LEAN = 95, 30                          # lumens, and how far it leans away from the wall
STRIP = (.032, .220)                            # charging strips: wider than Wren's shoes by its largest error at the dock
LINE = (.085, .090)                             # outline round the robot: distance and corner radius
FLUSH = .0006                                   # brass in stone, polished level: just enough that the two do not flicker


def arch(r, n):
    """From the right foot of the opening up, over and down to the left foot."""
    t = np.linspace(0, math.pi, n + 1)
    return np.array([(r, SILL), *[(r * math.cos(q), SPRING + r * math.sin(q)) for q in t], (-r, SILL)])


def lamp(metal, light, live):
    """A bent sheet of brass, open below, on two short arms."""
    n, a0 = 12 if live else 40, math.radians(OPEN)
    half = LAMP_HALF
    arc = lambda r, m: (lambda t: np.stack([LAMP_Y + r * np.sin(t), LAMP_Z - r * np.cos(t)], -1))(np.linspace(a0, 2 * math.pi - a0, m + 1))
    loop = np.vstack([arc(LAMP_R, n), arc(LAMP_R - .0010, n)[::-1]])
    metal.ring_stack([[(x, *p) for p in loop] for x in (-half, half)])
    for s in (-1, 1):
        cap = [(LAMP_R - .0010, -.0040, 0), (LAMP_R + .0008, -.0040, 0), (LAMP_R + .0012, -.0032, 1), (LAMP_R + .0012, .0010, 0), (LAMP_R + .0004, .0022, 1), (.0030, .0030, 0), (0, .0032, 0)]
        metal.lathe([(0, -.0040, 0)] + cap, 16 if live else 56, (s * half, LAMP_Y, LAMP_Z), (s, 0, 0))
        x, z0, y0 = s * .080, .7000, FACE_Y
        boss = [(.0125, .0000, 0), (.0125, .0022, 1), (.0115, .0034, 0), (.0060, .0046, 0), (.0044, .0080, 1), (.0032, .0090, 0)]
        metal.lathe(boss if live else kit.bezier(boss, 3), 16 if live else 56, (x, y0 + .0004, z0), (0, -1, 0))
        t, r = np.linspace(0, math.pi / 2, 6 if live else 20), z0 - LAMP_Z - LAMP_R + .001
        bend = [(x, LAMP_Y + r - r * math.sin(q), z0 - r + r * math.cos(q)) for q in t]
        metal.rod([(x, y0 - .006, z0), *bend], .0032, 10 if live else 32)
    lean, w, hx = math.radians(LEAN), .0080, half - .006
    p = [(x, LAMP_Y + k * w / 2 * math.cos(lean), LAMP_Z + .001 + k * w / 2 * math.sin(lean)) for x, k in ((-hx, 1), (hx, 1), (hx, -1), (-hx, -1))]
    light.cap(np.array(p), [(0, 0), (1, 0), (1, 1), (0, 1)])
    return w


def tag_panel(coll, live, end):
    """The same print in the same brass frame as beside the guest rooms' doors."""
    names = [n + end for n in ("tag_print", "metal_tag_frame")]
    with bpy.data.libraries.load(str(PANEL), link=True, relative=True) as (_, dst):
        dst.objects = list(names)
    for o, name in zip(dst.objects, ("dock_print", "metal_dock_frame")):
        me = o.data.copy()
        me.name = name + end
        me.transform(Matrix.Translation((0, FRAME_Y, TAG_Z)) @ o.matrix_basis)
        coll.objects.link(bpy.data.objects.new(name + end, me))


def floor_piece(metal, stone, live):
    """Two strips under Wren's shoes, and a thin line of green marble between brass threads round the place where it rests."""
    n = 6 if live else 20
    side = (WREN["y"][1] - WREN["y"][0]) / 2
    for s in (-1, 1):
        o = lambda g, z: np.column_stack([(p := kit.outline(s * side - STRIP[0] / 2, s * side + STRIP[0] / 2, REST_Y - STRIP[1] / 2, REST_Y + STRIP[1] / 2, (.006,) * 4, n, g)[0]),
                                          np.full(len(p), z)])
        metal.ring_stack([o(0, -.001), o(0, FLUSH - .0003), o(-.0006, FLUSH)], [0, 1], cap=True)
    hx, hy, r = CFG["robot"]["width"] / 2 + LINE[0], CFG["robot"]["length"] / 2 + LINE[0], LINE[1]
    ring = lambda g, z: np.column_stack([(p := kit.outline(-hx, hx, REST_Y - hy, REST_Y + hy, (r,) * 4, n + 2, g)[0]), np.full(len(p), z)])
    band = lambda skin, a, b: skin.ring_stack([ring(a, FLUSH), ring(b, FLUSH)])
    band(metal, .0, -.004), band(stone, -.004, -.022), band(metal, -.022, -.026)


def build(coll, live):
    solid, field, veneer, stone, metal, floor_metal, floor_stone, light = (Skin("dock" + k, live) for k in "sfvmbxyl")
    end, b = "" if live else "_fine", solid.board

    # Case: two sides back to the wall, a base, and the front board with its arch
    for s in (-1, 1):
        x0, x1 = sorted((s * SIDE_X, s * (SIDE_X - .022)))
        b((x0, FACE_Y + .018, 0), (x1, 0, CASE_TOP), skip="zZY")
    n = 20 if live else 64
    radii = (.010, .010, .001, .001)
    at = lambda z, g=0.0: np.column_stack([(p := kit.outline(-SIDE_X, SIDE_X, FACE_Y, -.050, radii, 4 if live else 14, g)[0]), np.full(len(p), z)])
    solid.ring_stack([at(.0005, .005), at(SILL - .014, .005), at(SILL - .010, .0025), at(SILL - .004, .002), at(SILL - .003, 0)], cap=True, lying=True)
    edge, reveal = arch(ARCH, n), FIELD_Y + .006
    up = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(edge, axis=0), axis=1))])
    solid.rings([[(x, y, z) for x, z in edge] for y in (FACE_Y, reveal)], [[(.02 * k, u) for u in up] for k in (0, 1)], closed=False)
    r0 = .010                                   # rounded outer edges of the front board
    outer = np.array([(SIDE_X - r0, SILL - .004)] + [
        ((SIDE_X - r0) * np.sign(math.cos(q)) if abs(math.cos(q)) * (CASE_TOP - SPRING) > math.sin(q) * (SIDE_X - r0) else math.cos(q) / math.sin(q) * (CASE_TOP - SPRING),
         min(CASE_TOP, SPRING + (SIDE_X - r0) * abs(math.tan(q)) if abs(math.cos(q)) > 1e-6 else CASE_TOP)) for q in np.linspace(0, math.pi, n + 1)] + [(-SIDE_X + r0, SILL - .004)])
    for s in (-1, 1):                           # one point of the outline falls exactly in each upper corner
        corner = np.array([s * (SIDE_X - r0), CASE_TOP])
        outer[np.argmin(np.linalg.norm(outer - corner, axis=1))] = corner
    uv = lambda ring: [(x, z) for x, z in ring]
    veneer.rings([[(x, FACE_Y, z) for x, z in ring] for ring in (outer, edge)], [uv(outer), uv(edge)], closed=False)
    for s in (-1, 1):                           # the rounded edges themselves
        t = np.linspace(0, math.pi / 2, 5 if live else 14)
        line = [(s * (SIDE_X - r0 + r0 * math.sin(q)), FACE_Y + r0 - r0 * math.cos(q)) for q in t] + [(s * SIDE_X, FACE_Y + .020)]
        line = line if s > 0 else line[::-1]
        run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(np.array(line), axis=0), axis=1))]) + (SIDE_X - r0 if s > 0 else -SIDE_X - .02)
        veneer.rings([[(*p, z) for p in line] for z in (SILL - .004, CASE_TOP)], [[(u, z) for u in run] for z in (SILL - .004, CASE_TOP)], closed=False)
    field.reeds(-ARCH - .004, ARCH + .004, SILL - .003, SPRING + ARCH + .003, FIELD_Y, .0112, .0050, 5 if live else 16)
    # Brass bead along the arch
    bead = [(-.0002, -.0002, 0), (-.0002, .0022, 0), (.0008, .0032, 1), (.0034, .0032, 0), (.0044, .0022, 1), (.0044, -.0002, 0)]       # away from the opening, out from the face
    rows = [[(x, FACE_Y - out, z) for x, z in np.vstack([arch(ARCH + g, n)])] for g, out, _ in bead]
    metal.rings(rows[::-1], [[(.002 * k, u) for u in up] for k in range(len(rows))], [q[2] for q in bead][::-1], closed=False)
    metal.ring_stack([at(SILL - .0032, -.004), at(SILL - .0032, .0008), at(SILL - .0008, .0008), at(SILL, 0), at(SILL, -.0165)])
    # What carries the panel: it stands off the reeds, so a shadow lies round it
    h = CFG["tags"]["panel_width"] / 2 - .010
    solid.board((-h, FRAME_Y + .0005, TAG_Z - h), (h, FIELD_Y + .003, TAG_Z + h), r=0, skip="Y")

    # Marble on a brass line
    arc = lambda r, m: [(r - r * np.sin(a), -(r - r * np.cos(a))) for a in np.linspace(0, np.pi / 2, m)]
    rise = [(i, H + z) for i, z in arc(.0045, 4 if live else 9)] + [(i, H - STONE - z) for i, z in arc(.0020, 2 if live else 5)[::-1]] + [(.016, H - STONE)]
    rows, uvs, run, last = [], [], 0.0, None
    for i, z in rise:
        radii = (.014, .014, .002, .002)
        p, out = kit.outline(-W / 2 + i, W / 2 - i, -D + i, -i, [max(r - i, .0002) for r in radii], 5 if live else 18, like=radii)
        run += 0 if last is None else float(np.hypot(i - last[0], z - last[1]))
        last = (i, z)
        rows.append(np.column_stack([p, np.full(len(p), z)]))
        q = rows[0][:, :2] + out * run
        uvs.append(np.vstack([q, q[:1]]) + (0, 1.35))
    stone.rings(rows[::-1], uvs[::-1])
    stone.cap(rows[0], uvs[0][:-1])
    strip = lambda z: np.column_stack([(p := kit.outline(-SIDE_X - .001, SIDE_X + .001, FACE_Y - .001, -.002, (.011, .011, .001, .001), 4 if live else 14)[0]), np.full(len(p), z)])
    metal.ring_stack([strip(CASE_TOP), strip(H - STONE + .0003)])

    w = lamp(metal, light, live)
    floor_piece(floor_metal, floor_stone, live)
    tag_panel(coll, live, end)
    load = lambda n: [kit.hm.load(n)[n]]
    solid.make("dock_case" + end, coll, load("walnut_solid"), 40)
    field.make("dock_reeds" + end, coll, load("walnut_flute"), 60)
    veneer.make("dock_front" + end, coll, load("walnut_veneer"), 40)
    stone.make("dock_top" + end, coll, load("marble_green_bookmatch"), 50)
    metal.make("metal_dock" + end, coll, kit.brass(live), 40)
    floor_metal.make("metal_dock_floor" + end, coll, kit.brass(live), 40)
    floor_stone.make("dock_floor_line" + end, coll, load("marble_green"), 40)
    lm = LAMP_LM / (w * 2 * (LAMP_HALF - .006)) / math.pi * lights.PER_LUMEN
    light.make("glow_dock_lens" + end, coll, [glow("glow_dock_lens" + end, 1.0 if live else lm, tuple(min(v, 2.5) for v in warm(2700)) if live else warm(2700))], weigh=False)


def main():
    kit.start(OUT)
    done = []
    for name, live in (("dock", True), ("dock_fine", False)):
        c = kit.collection(name, f"Wren's dock, {W} x {D} x {H} m, with the strips in the floor before it. Origin: middle of its back, on the floor. "
                           "Front faces -Y. " + ("Real-time version." if live else "For path-traced pictures."))
        build(c, live)
        done.append(c)
    kit.finish(OUT, done)
    kit.hm.to_baked([o for o in done[0].objects if not o.name.startswith("glow")])
    kit.slim_pictures(1024)
    kit.write_glb(OUT.with_suffix(".glb"), list(done[0].objects))


main()
