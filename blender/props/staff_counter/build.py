"""Models the staff counter in the lobby and saves assets/props/staff_counter/staff_counter.blend and .glb.

    tools/render blender/props/staff_counter/build.py

Collections: staff_counter (real time) and staff_counter_fine (path tracing). The open place for things that wait to be loaded
lies above the LiDAR's height, so the robot meets one closed front.
"""
import math
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cabinet"))
import kit  # noqa: E402
import yaml  # noqa: E402

sys.path.append(str(kit.ROOT / "blender/world"))
import lights  # noqa: E402
from finishes import warm  # noqa: E402

OUT = kit.ROOT / "assets/props/staff_counter/staff_counter.blend"
BOX = next(f for f in yaml.safe_load((kit.ROOT / "config/hotel_layout.yaml").read_text())["furniture"] if f["name"] == "staff_counter")
W, D, H = (round(v, 4) for v in (BOX["x"][1] - BOX["x"][0], BOX["y"][1] - BOX["y"][0], BOX["height"]))

STONE = .030                                    # thickness of the marble
CASE_TOP = H - STONE - .0070
POST, POST_X, POST_Y = .050, W / 2 - .010, -D + .010            # posts: size, outer side face, front face
INNER = .560                                    # middle of the two inner posts
RAIL_Y, REED_Y = POST_Y + .006, POST_Y + .008   # rails, and the crests of the reeds
BOTTOM = (.185, .222)                           # bottom rail; below it the case steps back for feet and the brass rail
PLINTH_Y = -.360
DRAWERS = (.900, .982)                          # drawer fronts
NICHE = (.668, .980)                            # the open place in the middle: room for a bottle of 0.28 m
GAP, REED = .0025, .0190
FOOT_RAIL_Z, FOOT_RAIL_R = .118, .0125
NICHE_LM_PER_M = 150

KNOB = [(.0062, -.001, 0), (.0088, .0000, 0), (.0091, .0014, 1), (.0052, .0024, 0), (.0042, .0050, 0), (.0056, .0082, 0), (.0086, .0106, 0), (.0098, .0130, 0),
        (.0096, .0152, 1), (.0074, .0170, 0), (.0000, .0178, 0)]
COLLAR = [(.0230, .0000, 0), (.0230, .0040, 1), (.0218, .0052, 0), (.0170, .0060, 1), (.0162, .0120, 0), (.0150, .0132, 1), (FOOT_RAIL_R - .0003, .0136, 0)]
SHOE = [(.0009, .0020, 0), (.0012, .0028, 1), (.0024, .0032, 0), (.0500, .0032, 1), (.0512, .0024, 0), (.0516, .0004, 1), (.0516, -.0004, 0)]    # height, how far out
FOOT = [(.0000, .0000, 0), (.0560, .0000, 0), (.0565, .0010, 1), (.0565, .0050, 0), (.0555, .0062, 1), (.0480, .0070, 0), (.0120, .0085, 0), (.0070, .0110, 0), (.0060, .0150, 0)]


class Skin(kit.Skin):
    def lathe(self, profile, n, at, out, start=0.0):
        """A turned part whose axis points along `out`. profile: (radius, height, slot)."""
        out = np.array(out, float) / np.linalg.norm(out)
        a = np.cross(out, (0, 0, 1) if abs(out[2]) < .9 else (0, 1, 0))
        a /= np.linalg.norm(a)
        b, th = np.cross(out, a), start + np.arange(n) * 2 * math.pi / n
        r, h = np.array([p[0] for p in profile]), np.array([p[1] for p in profile])
        pts = np.array(at, float) + r[:, None, None] * (np.cos(th)[:, None] * a + np.sin(th)[:, None] * b) + h[:, None, None] * out
        along = np.concatenate([[0], np.cumsum(np.hypot(np.diff(r), np.diff(h)))])
        g = np.meshgrid(along, np.linspace(0, 2 * math.pi * r.max(), n + 1), indexing="ij")
        self.rings(pts, np.stack(g, -1), [p[2] if len(p) > 2 else 0 for p in profile])

    def ring_stack(self, rows, flags=None, cap=False, lying=False):
        """Closed outlines above one another, with UVs that run round and up. lying: the grain runs round instead of up."""
        rows = [np.asarray(r, float) for r in rows]
        q = np.vstack([rows[0], rows[0][:1]])
        run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
        up = np.concatenate([[0], np.cumsum([np.linalg.norm(b - a, axis=1).mean() for a, b in zip(rows, rows[1:])])])
        off = self.rng.uniform(0, 12), self.rng.uniform(0, 12)
        self.rings(rows, [[((v + off[0], u + off[1]) if lying else (u + off[0], v + off[1])) for u in run] for v in up], flags)
        if cap:
            self.cap(rows[-1], [(p[0] + off[0], p[1] + off[1]) for p in rows[-1]])

    def reeds(self, x0, x1, z0, z1, crest, pitch, high, steps):
        """Half-round reeds side by side, seen from the front."""
        n = max(1, round((x1 - x0) / pitch))
        p, a, prof = (x1 - x0) / n, np.linspace(0, math.pi, steps + 1), [(x0, 0.0)]
        for i in range(n):
            c, half = x0 + (i + .5) * p, p / 2 - .0003
            prof += [(c - half * math.cos(q), high * math.sin(q) ** .9) for q in a]
        prof = np.array(prof + [(x1, 0.0)])
        run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(prof, axis=0), axis=1))])
        off = self.rng.uniform(0, 12), self.rng.uniform(0, 12)
        self.rings([np.column_stack([prof[:, 0], crest + high - prof[:, 1], np.full(len(prof), z)]) for z in (z0, z1)],
                   [[(u + off[0], z + off[1]) for u in run] for z in (z0, z1)], closed=False)


def glow(name, strength, colour, base=(.02, .02, .02), rough=.35):
    m = bpy.data.materials.new(name)
    p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Base Color"].default_value, p.inputs["Roughness"].default_value = (*base, 1), rough
    p.inputs["Emission Color"].default_value, p.inputs["Emission Strength"].default_value = (*colour, 1), strength
    return m


def marble_top(stone, metal, live, corner=.022):
    """One slab with an eased edge, on a brass strip that leaves a line of shadow."""
    n = 6 if live else 20
    arc = lambda r, m: [(r - r * np.sin(a), -(r - r * np.cos(a))) for a in np.linspace(0, np.pi / 2, m)]
    rise = [(i, H + z) for i, z in arc(.0050, 4 if live else 9)] + [(i, H - STONE - z) for i, z in arc(.0024, 2 if live else 5)[::-1]] + [(.024, H - STONE)]
    rows, uvs, run, last = [], [], 0.0, None
    for i, z in rise:
        radii = (corner, corner, .0025, .0025)
        p, out = kit.outline(-W / 2 + i, W / 2 - i, -D + i, -i, [max(r - i, .0002) for r in radii], n, like=radii)
        run += 0 if last is None else float(np.hypot(i - last[0], z - last[1]))
        last = (i, z)
        rows.append(np.column_stack([p, np.full(len(p), z)]))
        q = rows[0][:, :2] + out * run
        uvs.append(np.vstack([q, q[:1]]) + (0, .75))
    stone.rings(rows[::-1], uvs[::-1])
    stone.cap(rows[0], uvs[0][:-1])
    p, _ = kit.outline(-POST_X - .0015, POST_X + .0015, POST_Y - .0015, -.004, (.0165, .0165, .001, .001), n)
    metal.ring_stack([np.column_stack([p, np.full(len(p), z)]) for z in (CASE_TOP, H - STONE + .0003)])


def build(coll, live):
    solid, reeds, veneer, stone, metal, screen, light, body = (Skin(k, live) for k in ("s", "r", "v", "m", "b", "g", "l", "t"))
    b, end = solid.board, "" if live else "_fine"
    steps = 7 if live else 18

    # Posts, their brass shoes, and the rail between them for a foot
    posts = [(-POST_X, -POST_X + POST), (-INNER - POST / 2, -INNER + POST / 2), (INNER - POST / 2, INNER + POST / 2), (POST_X - POST, POST_X)]
    for k, (x0, x1) in enumerate(posts):
        radii = (.016 if k == 0 else .003, .016 if k == 3 else .003, .002, .002)
        at = lambda z, grow=0.0: np.column_stack([(q := kit.outline(x0, x1, POST_Y, POST_Y + POST, radii, 4 if live else 14, grow)[0]), np.full(len(q), z)])
        solid.ring_stack([at(.0005), at(CASE_TOP)])
        metal.ring_stack([at(z, g) for z, g, _ in SHOE], [q[2] for q in SHOE])
    for (_, x0), (x1, _) in zip(posts, posts[1:]):
        y = POST_Y + POST / 2
        metal.rod([(x0 + .004, y, FOOT_RAIL_Z), ((x0 + x1) / 2, y, FOOT_RAIL_Z), (x1 - .004, y, FOOT_RAIL_Z)], FOOT_RAIL_R, 14 if live else 48, side=(0, 1, 0))
        for x, s in ((x0, 1), (x1, -1)):
            metal.lathe(COLLAR, 16 if live else 56, (x, y, FOOT_RAIL_Z), (s, 0, 0))

    # Plinth, ends and rails
    b((-POST_X + .006, PLINTH_Y, 0), (POST_X - .006, -.004, BOTTOM[0] + .002), grain=0, skip="zZY")
    for s in (-1, 1):
        side = lambda a, c: sorted((s * a, s * c))
        for z0, z1 in ((BOTTOM[0], BOTTOM[0] + .060), (CASE_TOP - .052, CASE_TOP)):
            xa, xb = side(POST_X - .006, POST_X - .030)
            b((xa, POST_Y + POST - .001, z0), (xb, -.045, z1), grain=1, skip="yY")
        xa, xb = side(POST_X - .004, POST_X - .030)
        b((xa, -.046, BOTTOM[0]), (xb, 0, CASE_TOP), skip="Y")
        xa, xb = side(POST_X - .014, POST_X - .024)
        veneer.board((xa, POST_Y + POST - .002, BOTTOM[0] + .056), (xb, -.044, CASE_TOP - .048), r=0, skip="yYzZ", off=(.3 + .3 * s, .4))
    y0, y1 = RAIL_Y, RAIL_Y + .024
    for (_, x0), (x1, _) in zip(posts, posts[1:]):
        middle = x0 < 0 < x1
        x0, x1 = x0 - .0004, x1 + .0004
        b((x0, y0, BOTTOM[0]), (x1, y1, BOTTOM[1]), grain=0, skip="xX")
        b((x0, y0, NICHE[1]), (x1, y1, CASE_TOP), grain=0, skip="xXZ")
        low = (NICHE[0] - .040, NICHE[0]) if middle else (DRAWERS[0] - .020, DRAWERS[0])
        b((x0, y0, low[0]), (x1, y1, low[1]), grain=0, skip="xX")
        # Two reeded doors, without handles, so that the front reads as one piece; behind them darkness
        mid, z0, z1 = (x0 + x1) / 2, BOTTOM[1] + GAP, low[0] - GAP
        for a, c in ((x0 + GAP, mid - .001), (mid + .001, x1 - GAP)):
            reeds.reeds(a, c, z0, z1, REED_Y, REED, .0078, steps)
        veneer.board((x0, REED_Y + .0098, BOTTOM[1] - .004), (x1, REED_Y + .016, low[0] + .004), r=0, skip="xXYzZ")
        if middle:
            continue
        veneer.board((x0, REED_Y + .022, DRAWERS[0] - .004), (x1, REED_Y + .028, DRAWERS[1] + .004), r=0, skip="xXYzZ")
        for a, c in ((x0 + GAP, mid - .001), (mid + .001, x1 - GAP)):
            z0, z1, e, y = DRAWERS[0] + GAP, NICHE[1] - GAP, .0045, REED_Y
            veneer.board((a + .003, y + .0014, z0 + .003), (c - .003, y + .020, z1 - .003), grain=0, r=0, skip="xXYzZ", off=(1.55, .60 + (a > 0) * .7))
            for p, q, g in (((a, z0), (c, z0 + e), 0), ((a, z1 - e), (c, z1), 0), ((a, z0 + e - .001), (a + e, z1 - e + .001), 2), ((c - e, z0 + e - .001), (c, z1 - e + .001), 2)):
                b((p[0], y - .0010, p[1]), (q[0], y + .020, q[1]), grain=g, r=.0016, skip="Y")
            metal.lathe(KNOB if live else kit.bezier(KNOB, 3), 16 if live else 56, ((a + c) / 2, y + .0014, (z0 + z1) / 2), (0, -1, 0))

    # The open place in the middle, lined with veneer, lit from behind its upper rail
    x, back, top = INNER - POST / 2 + .0004, -.050, NICHE[1] + .018
    front = RAIL_Y + .012
    c = lambda *p: np.array(p, float)
    veneer.cap(c((-x, back, NICHE[0]), (x, back, NICHE[0]), (x, back, top), (-x, back, top)), [(-x, 0), (x, 0), (x, .33), (-x, .33)])
    veneer.cap(c((-x, front, NICHE[0]), (x, front, NICHE[0]), (x, back, NICHE[0]), (-x, back, NICHE[0])), [(2, -x), (2, x), (2.42, x), (2.42, -x)])
    veneer.cap(c((-x, back, top), (x, back, top), (x, front, top), (-x, front, top)), [(3, -x), (3, x), (3.42, x), (3.42, -x)])
    veneer.cap(c((-x, front, NICHE[0]), (-x, back, NICHE[0]), (-x, back, top), (-x, front, top)), [(4, 0), (4.42, 0), (4.42, .33), (4, .33)])
    veneer.cap(c((x, back, NICHE[0]), (x, front, NICHE[0]), (x, front, top), (x, back, top)), [(5, 0), (5.42, 0), (5.42, .33), (5, .33)])
    w, y = .010, RAIL_Y + .034
    light.cap(c((-x + .03, y + w, top - .001), (x - .03, y + w, top - .001), (x - .03, y, top - .001), (-x + .03, y, top - .001)), [(0, 0), (1, 0), (1, 1), (0, 1)])

    marble_top(stone, metal, live)

    # The tablet with the staff page, on a brass foot
    tilt, turn, at = math.radians(20), math.radians(-12), np.array((-.74, -.22, H))
    turned = lambda p: at + np.array([p[0] * math.cos(turn) - p[1] * math.sin(turn), p[0] * math.sin(turn) + p[1] * math.cos(turn), p[2]])
    metal.lathe(FOOT if live else kit.bezier(FOOT, 3), 24 if live else 72, at, (0, 0, 1))
    metal.rod([at + (0, 0, .012), at + (0, 0, .070), at + (0, 0, .150)], .0058, 12 if live else 32)
    on = lambda u, v, d: turned((u, -.012 - d * math.cos(tilt) + v * math.sin(tilt), .150 + v * math.cos(tilt) + d * math.sin(tilt)))     # d: towards whoever reads it
    plate = lambda w, h, d, r: np.array([on(u, v, d) for u, v in kit.outline(-w / 2, w / 2, -h / 2, h / 2, (r,) * 4, 4 if live else 12)[0]])
    body.ring_stack([plate(.246, .176, -.0074, .010), plate(.250, .180, -.0062, .012), plate(.250, .180, -.0010, .012), plate(.248, .178, 0, .011)], cap=True)
    rim = plate(.246, .176, -.0074, .010)[::-1]
    body.cap(rim, rim[:, [0, 2]])
    hw, hh = .1175, .0825
    screen.cap(np.array([on(u, v, .0004) for u, v in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))]), [(0, 0), (1, 0), (1, 1), (0, 1)])

    load = lambda n: [kit.hm.load(n)[n]]
    solid.make("staff_counter_frame" + end, coll, load("walnut_solid"), 50)
    reeds.make("staff_counter_reeds" + end, coll, load("walnut_flute"), 60)
    veneer.make("staff_counter_panels" + end, coll, load("walnut_veneer"), 30)
    stone.make("staff_counter_top" + end, coll, load("marble_green_bookmatch"), 50)
    metal.make("metal_staff_counter" + end, coll, kit.brass(live), 40)
    body.make("metal_staff_tablet" + end, coll, load("steel_dark"), 40)
    screen.make("glow_staff_screen" + end, coll, [glow("glow_staff_screen" + end, 1.0, (.0008, .0006, .0004), (.008, .007, .006), .12)], weigh=False)
    lamp = tuple(min(v, 2.5) for v in warm(2700))
    strength = 1.0 if live else NICHE_LM_PER_M / w / math.pi * lights.PER_LUMEN
    light.make("glow_counter_niche" + end, coll, [glow("glow_counter_niche" + end, strength, lamp if live else warm(2700))], weigh=False)


def main():
    kit.start(OUT)
    done = []
    for name, live in (("staff_counter", True), ("staff_counter_fine", False)):
        c = kit.collection(name, f"Staff counter, {W} x {D} x {H} m. Origin: middle of its back, on the floor. Front faces -Y. "
                           + ("Real-time version." if live else "For path-traced pictures."))
        build(c, live)
        done.append(c)
    kit.finish(OUT, done)
    kit.hm.to_baked([o for o in done[0].objects if not o.name.startswith("glow")])
    kit.slim_pictures(1024)
    kit.write_glb(OUT.with_suffix(".glb"), list(done[0].objects))


if __name__ == "__main__":
    main()
