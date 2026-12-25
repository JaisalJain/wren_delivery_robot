"""Models the two corridor cabinets and saves assets/props/cabinet/cabinet.blend.

    tools/render blender/props/cabinet/build.py [--glb]

Both share posts, feet, top and door construction. `a` has two drawers over four reeded doors; `b` has a reeded pair between two
doors of book-matched veneer. --glb also writes cabinet_a.glb and cabinet_b.glb from the real-time versions.
"""
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit  # noqa: E402
import yaml  # noqa: E402

sys.path.append(str(kit.ROOT / "blender/world"))
from design import STONE_Z  # noqa: E402       the stone beside the runner lies a little lower than the pile

OUT = kit.ROOT / "assets/props/cabinet/cabinet.blend"
BOX = next(f for f in yaml.safe_load((kit.ROOT / "config/hotel_layout.yaml").read_text())["furniture"] if f["name"] == "cabinet_north")
W, D, H = (round(v, 4) for v in (BOX["x"][1] - BOX["x"][0], BOX["y"][1] - BOX["y"][0], BOX["height"]))

STONE = .025                                    # thickness of the marble
POST, POST_X, POST_Y = .038, W / 2 - .008, -D + .010        # corner posts: size, outer side face, front face
RAIL_Y, DOOR_Y = POST_Y + .006, POST_Y + .008   # rails and doors lie back from the posts, so knobs stay inside the box
KNOB_OUT = .017
FLOOR_GAP, SKIRTING = .125, .018                # the case clears the skirting; the back feet stand in front of it, on the stone
CASE_TOP = H - STONE - .0070
BOTTOM_RAIL, TOP_RAIL, MULLION, GAP = .032, .022, .016, .002
STILE, REED = .026, .0112                       # door frame width; width of one reed
IN = POST_X - POST                              # half the opening between the posts

KNOB = [(.0050, -.001, 0), (.0072, .0000, 0), (.0074, .0010, 1), (.0068, .0017, 0), (.0042, .0021, 0), (.0034, .0032, 0), (.0033, .0052, 0), (.0042, .0072, 0),
        (.0066, .0092, 0), (.0078, .0112, 0), (.0079, .0128, 0), (.0073, .0146, 1), (.0062, .0157, 0), (.0040, .0166, 0), (.0000, .0170, 0)]
HINGE = [(.0000, -.0232, 0), (.0016, -.0230, 0), (.0024, -.0218, 0), (.0018, -.0206, 1), (.0030, -.0200, 1), (.0030, -.0068, 1), (.0026, -.0066, 1), (.0030, -.0064, 0),
         (.0030, .0064, 1), (.0026, .0066, 1), (.0030, .0068, 0), (.0030, .0200, 1), (.0018, .0206, 1), (.0024, .0218, 0), (.0016, .0230, 0), (.0000, .0232, 0)]


class Cabinet:
    def __init__(self, variant, live):
        self.name, self.live = f"cabinet_{variant}" + ("" if live else "_fine"), live
        self.solid, self.reeds, self.veneer, self.stone, self.metal = (kit.Skin(f"{variant}{k}", live) for k in "srvtm")
        self.rng = np.random.default_rng(ord(variant))

    # ---- what both share
    def post(self, side, back):
        x0, x1 = sorted((side * POST_X, side * (POST_X - POST)))
        y0, y1 = (-SKIRTING - POST, -SKIRTING) if back else (POST_Y, POST_Y + POST)
        round_, slim = (.003 if back else .015), .0016
        radii = (round_ if side < 0 else slim, round_ if side > 0 else slim, slim, slim)
        n = 5 if self.live else 14
        off = self.solid.rng.uniform(0, 12), self.solid.rng.uniform(0, 12)

        def ring(z, grow=0.0):
            """The two inner faces of the foot taper; the outer ones stay upright."""
            k = .014 * max(0.0, 1 - z / (FLOOR_GAP - .008))
            a0, a1 = (x0, x1 - k) if side < 0 else (x0 + k, x1)
            p, _ = kit.outline(a0, a1, y0 + (k if back else 0), y1 - (0 if back else k), radii, n, grow)
            return np.column_stack([p, np.full(len(p), z)])
        low = STONE_Z if back else 0.0
        rows = [ring(z) for z in (low + .0005, FLOOR_GAP - .008, CASE_TOP)]
        q = np.vstack([rows[-1], rows[-1][:1]])
        run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
        self.solid.rings(rows, [[(u + off[0], r[0][2] + off[1]) for u in run] for r in rows])
        shoe = [(0, .0009, 0), (.0004, .0022, 1), (.0024, .0028, 0), (.0070, .0028, 1), (.0084, .0016, 0), (.0400, .0014, 0), (.0412, .0022, 1), (.0420, .0026, 0),
                (.0440, .0026, 1), (.0450, .0019, 0), (.0454, .0004, 0), (.0454, -.0004, 0)]
        shoe = [(z + (low if z < .008 else 0), g, k) for z, g, k in shoe]
        self.metal.rings([ring(z, g) for z, g, _ in shoe], [[(z + .1 * side, u) for u in run] for z, _, _ in shoe], [q[2] for q in shoe])

    def carcass(self):
        b = self.solid.board
        for s in (-1, 1):
            self.post(s, False), self.post(s, True)
            side = lambda a, c: sorted((s * a, s * c))
            y0, y1 = POST_Y + POST, -SKIRTING - POST
            hide = "yY" + ("X" if s < 0 else "x")
            for z0, z1 in ((FLOOR_GAP, FLOOR_GAP + .050), (CASE_TOP - .046, CASE_TOP)):
                (xa, xb) = side(POST_X - .006, POST_X - .030)
                b((xa, y0 - .001, z0), (xb, y1 + .001, z1), grain=1, skip=hide + ("Z" if z0 > .5 else ""))
            (xa, xb) = side(POST_X - .013, POST_X - .022)
            self.veneer.board((xa, y0 - .002, FLOOR_GAP + .046), (xb, y1 + .002, CASE_TOP - .042), r=0, skip=hide + "zZ", off=(.3 + .3 * s, .4))
            (xa, xb) = side(POST_X - .004, POST_X - .030)
            b((xa, -SKIRTING - .001, FLOOR_GAP), (xb, 0, CASE_TOP), skip=hide + "Z")               # scribed to the panelling
        b((-IN - .001, RAIL_Y, FLOOR_GAP), (IN + .001, RAIL_Y + .022, FLOOR_GAP + BOTTOM_RAIL), grain=0, skip="xXY")
        b((-IN - .001, RAIL_Y, CASE_TOP - TOP_RAIL), (IN + .001, RAIL_Y + .022, CASE_TOP), grain=0, skip="xXYZ")
        # The inside, seen only as darkness in the gaps, and the bottom board
        self.veneer.board((-IN - .004, DOOR_Y + .024, FLOOR_GAP + .004), (IN + .004, -.004, CASE_TOP - .004), grain=0, r=0, skip="xXYZ")
        self.back()

    def back(self):
        if not self.live:
            self.solid.board((-IN - .02, -.012, FLOOR_GAP), (IN + .02, -.002, CASE_TOP), r=0)

    def top(self, along):
        """The marble: eased edge, front corners rounded like the posts, veins that run on over the edge."""
        n = 6 if self.live else 24
        arc = lambda r, m: [(r - r * np.sin(a), -(r - r * np.cos(a))) for a in np.linspace(0, np.pi / 2, m)]
        rise = [(i, H + z) for i, z in arc(.0045, 4 if self.live else 9)]
        rise += [(i, H - STONE - z) for i, z in arc(.0020, 2 if self.live else 5)[::-1]] + [(.020, H - STONE)]
        rows, uvs, run, last = [], [], 0.0, None
        for i, z in rise:
            corners = (.016, .016, .0025, .0025)
            p, out = kit.outline(-W / 2 + i, W / 2 - i, -D + i, -i, [max(r - i, .0002) for r in corners], n, like=corners)
            run += 0 if last is None else float(np.hypot(i - last[0], z - last[1]))
            last = (i, z)
            rows.append(np.column_stack([p, np.full(len(p), z)]))
            q = rows[0][:, :2] + out * run
            uvs.append(np.vstack([q, q[:1]]) + (0, along))
        self.stone.rings(rows[::-1], uvs[::-1])
        self.stone.cap(rows[0], uvs[0][:-1])
        p, _ = kit.outline(-POST_X - .0015, POST_X + .0015, POST_Y - .0015, -.004, (.0165, .0165, .001, .001), n)
        q = np.vstack([p, p[:1]])
        run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
        self.metal.rings([np.column_stack([p, np.full(len(p), z)]) for z in (CASE_TOP, H - STONE + .0003)], [[(k, u) for u in run] for k in (0, .0073)])
        self.metal.cap(np.column_stack([p, np.full(len(p), CASE_TOP)])[::-1], [(x, y) for x, y in p[::-1]])

    # ---- fronts
    def door(self, x0, x1, z0, z1, hinge, knob_z, reeded, leaf=0.0):
        """Framed and panelled: stiles run through, rails between them, a panel of reeds or of book-matched veneer."""
        y = DOOR_Y + self.rng.uniform(-.0003, .0003)                     # hung by hand, so no two are quite level
        z0, z1 = z0 + self.rng.uniform(-.0002, .0002), z1 + self.rng.uniform(-.0003, .0001)
        b, t = self.solid.board, .021
        b((x0, y, z0), (x0 + STILE, y + t, z1), r=.0011, skip="YzZ")
        b((x1 - STILE, y, z0), (x1, y + t, z1), r=.0011, skip="YzZ")
        for lo, hi in ((z0, z0 + STILE + .004), (z1 - STILE, z1)):
            b((x0 + STILE - .0002, y + .0002, lo), (x1 - STILE + .0002, y + t, hi), grain=0, r=.0011, skip="xXY" + ("z" if lo == z0 else "Z"))
        px0, px1, pz0, pz1 = x0 + STILE, x1 - STILE, z0 + STILE + .004, z1 - STILE
        if reeded:
            n = round((px1 - px0) / REED)
            p, h, m = (px1 - px0) / n, .0050, 5 if self.live else 16
            a = np.linspace(0, np.pi, m + 1)
            prof = [(px0, 0.0)]
            for i in range(n):
                c, half = px0 + (i + .5) * p, p / 2 - .0002
                prof += [(c - half * np.cos(q), h * np.sin(q) ** .9) for q in a]
            prof = np.array(prof + [(px1, 0.0)])
            run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(prof, axis=0), axis=1))])
            off = self.reeds.rng.uniform(0, 12), self.reeds.rng.uniform(0, 12)
            face = lambda z: np.column_stack([prof[:, 0], y + .0066 - prof[:, 1], np.full(len(prof), z)])
            self.reeds.rings([face(pz0 - .001), face(pz1 + .001)], [[(u + off[0], z + off[1]) for u in run] for z in (pz0, pz1)], closed=False)
        else:
            mid = (px0 + px1) / 2                                       # the seam of two mirrored leaves falls in the middle
            self.veneer.board((px0 - .001, y + .0060, pz0 - .001), (px1 + .001, y + .012, pz1 + .001), r=0, skip="xXYzZ", off=(-mid + leaf, .35))
            for q0, q1, e0, e1, g in ((px0, px0 + .0045, pz0, pz1, 2), (px1 - .0045, px1, pz0, pz1, 2), (px0 + .003, px1 - .003, pz0, pz0 + .0045, 0),
                                      (px0 + .003, px1 - .003, pz1 - .0045, pz1, 0)):
                b((q0, y + .0022, e0), (q1, y + .0075, e1), grain=g, r=.0021, skip="Y" + ("zZ" if g == 2 else "xX"))
        s = 1 if hinge < 0 else -1                                      # the knob sits on the stile away from the hinges
        kx = (x1 - STILE / 2) if s > 0 else (x0 + STILE / 2)
        self.knob(kx, y, knob_z)
        for z in (z0 + .085, z1 - .085):
            self.metal.turned(HINGE[::1], 8 if self.live else 28, (x0 - GAP / 2 if s > 0 else x1 + GAP / 2, y + .0002, z))

    def knob(self, x, y, z):
        prof = [q for i, q in enumerate(KNOB) if not (self.live and i in (3, 6, 10))]
        self.metal.turned(kit.bezier(prof, 1 if self.live else 4), 16 if self.live else 64, (x, y, z), "y")

    def drawer(self, x0, x1, z0, z1, off):
        """One board runs through both drawers, so the grain carries on across the middle."""
        y = DOOR_Y + self.rng.uniform(-.0003, .0003)
        self.veneer.board((x0 + .003, y + .0012, z0 + .003), (x1 - .003, y + .018, z1 - .003), grain=0, r=0, skip="xXYzZ", off=off)
        for lo, hi, g in (((x0, z0), (x1, z0 + .0040), 0), ((x0, z1 - .0040), (x1, z1), 0), ((x0, z0 + .0030), (x0 + .0040, z1 - .0030), 2),
                          ((x1 - .0040, z0 + .0030), (x1, z1 - .0030), 2)):
            self.solid.board((lo[0], y - .0010, lo[1]), (hi[0], y + .018, hi[1]), grain=g, r=.0016, skip="Y")
        for k in (.22, .78):
            self.knob(x0 + (x1 - x0) * k, y + .0012, (z0 + z1) / 2)

    def front_a(self):
        lo, hi, mid = FLOOR_GAP + BOTTOM_RAIL, CASE_TOP - TOP_RAIL, CASE_TOP - TOP_RAIL - .112
        half = MULLION / 2
        self.solid.board((-half, RAIL_Y, lo - .001), (half, RAIL_Y + .022, hi + .001), skip="YzZ")
        for s in (-1, 1):
            x0, x1 = sorted((s * half, s * IN))
            self.solid.board((x0 - .0002, RAIL_Y + .0002, mid - .014), (x1 + .0002, RAIL_Y + .022, mid), grain=0, skip="xXY")
            x0, x1 = x0 + GAP, x1 - GAP
            self.drawer(x0, x1, mid + GAP, hi - GAP, (1.55, .60))
            c = (x0 + x1) / 2
            self.door(x0, c - GAP / 2, lo + GAP, mid - .014 - GAP, -1, .455, True)
            self.door(c + GAP / 2, x1, lo + GAP, mid - .014 - GAP, 1, .455, True)

    def front_b(self):
        lo, hi, wing = FLOOR_GAP + BOTTOM_RAIL, CASE_TOP - TOP_RAIL, .268
        for s in (-1, 1):
            m0, m1 = sorted((s * (IN - wing), s * (IN - wing - MULLION)))
            self.solid.board((m0, RAIL_Y, lo - .001), (m1, RAIL_Y + .022, hi + .001), skip="YzZ")
            x0, x1 = sorted((s * IN, s * (IN - wing)))
            self.door(x0 + GAP, x1 - GAP, lo + GAP, hi - GAP, s, .500, False, leaf=.3 if s > 0 else .9)
        x = IN - wing - MULLION - GAP
        self.door(-x, -GAP / 2, lo + GAP, hi - GAP, -1, .500, True)
        self.door(GAP / 2, x, lo + GAP, hi - GAP, 1, .500, True)

    def make(self, coll, along):
        self.carcass()
        self.top(along)
        load = lambda n: [kit.hm.load(n)[n]]
        self.solid.make(self.name + "_frame", coll, load("walnut_solid"), 50)
        self.reeds.make(self.name + "_reeds", coll, load("walnut_flute"), 60)
        self.veneer.make(self.name + "_panels", coll, load("walnut_veneer"), 30)
        self.stone.make(self.name + "_top", coll, load("marble_green_bookmatch"), 50)
        self.metal.make("metal_" + self.name, coll, kit.brass(self.live), 40)


def main():
    kit.start(OUT)
    done = {}
    for variant, along in (("a", .52), ("b", 1.02)):
        for live in (True, False):
            c = kit.collection(variant if live else variant + "_fine",
                               f"Corridor cabinet {variant}, {W} x {D} x {H} m. Origin: middle of its back, on the floor. "
                               + ("Real-time version." if live else "For path-traced pictures."))
            cab = Cabinet(variant, live)
            getattr(cab, "front_" + variant)()
            cab.make(c, along)
            done[c.name] = c
    kit.finish(OUT, done.values())
    if "--glb" in sys.argv:
        for v in "ab":
            kit.hm.to_baked(done[v].objects)
        kit.slim_pictures(1024)
        for v in "ab":
            kit.write_glb(OUT.parent / f"cabinet_{v}.glb", list(done[v].objects))


main()
