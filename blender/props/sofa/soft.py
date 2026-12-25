"""Upholstery: cushions with a crown, a boxing band and piping, knife-edge pillows, sheets of cloth, and the frame of a sofa or armchair.

Used by the sofa, the armchairs, the window seat and the bed. Fabric UVs follow the shared library: 1 unit is 0.5 m, V along the cloth.
"""
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cabinet"))
import kit  # noqa: E402

sys.path.insert(1, str(kit.ROOT / "tools"))
from layout import derive, load  # noqa: E402

FABRICS = kit.ROOT / "assets/props/materials_fabric/materials_fabric.blend"
SOLIDS = {b["name"]: b for b in derive(load())["solids"]}
SEAT_TOP = SOLIDS["lobby_sofa"]["z1"]
FRONT = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0))).to_4x4()       # a cushion's own axes (across, up, out) on a front that looks at -Y


def size(name):
    b = SOLIDS[name]
    return round(b["x1"] - b["x0"], 4), round(b["y1"] - b["y0"], 4), round(b["z1"], 4)


def fabric(name):
    if name not in bpy.data.materials:
        with bpy.data.libraries.load(str(FABRICS), link=True, relative=True) as (_, dst):
            dst.materials = [name]
    return bpy.data.materials[name]


def wander(p, wave, high, seed):
    """Soft unevenness, about `high` metres, over distances of about `wave`."""
    rng, p = np.random.default_rng(seed), np.asarray(p, float)
    out = 0.0
    for _ in range(7):
        k = rng.normal(size=3)
        k *= 2 * math.pi / wave * rng.uniform(.6, 1.5) / np.linalg.norm(k)
        out = out + np.sin(p @ k + rng.uniform(0, 2 * math.pi))
    return high * out / 7 ** .5


def dent(p, x, y, wide, deep):
    return deep * np.exp(-(((p[..., 0] - x) / wide[0]) ** 2 + ((p[..., 1] - y) / wide[1]) ** 2))


def leaning(at, back=0.0, turn=0.0, spin=0.0):
    """Stands a cushion up at a point, leaning back, turned about the upright and spun in its own plane. Degrees."""
    r = math.radians
    return (Matrix.Translation(at) @ Matrix.Rotation(r(turn), 4, "Z") @ Matrix.Rotation(r(-back), 4, "X") @ FRONT @ Matrix.Rotation(r(spin), 4, "Z"))


def loop(w, d, radii, per_m, corner=3):
    """Rounded rectangle about 0, 0, anticlockwise, its straight sides divided evenly."""
    q, _ = kit.outline(-w / 2, w / 2, -d / 2, d / 2, radii, corner, like=(1,) * 4)
    q, out, c = q.reshape(4, -1, 2), [], corner
    for k in range(4):
        out += list(q[k])
        a, b = q[k][c], q[(k + 1) % 4][0]
        n = max(1, round(np.linalg.norm(b - a) * per_m))
        out += [a + (b - a) * i / n for i in range(1, n)]
    return np.array(out)


class Cloth(kit.Skin):
    """Collects cloth. Every shape is made about its own origin, bent by `bend`, then stood in place by the matrix."""

    def put(self, pts, uv, M, bend=None, closed=True):
        pts = np.asarray(pts, float)
        pts = bend(pts) if bend else pts
        m = np.array(M)
        self.rings(pts @ m[:3, :3].T + m[:3, 3], np.asarray(uv, float) * 2, closed=closed)

    def tube(self, path, r, M, bend=None, sides=4, closed=True, off=(0, 0)):
        """Piping along a path; its own length is V."""
        path = np.asarray(path, float)
        path = bend(path) if bend else path
        m = np.array(M)
        path = path @ m[:3, :3].T + m[:3, 3]
        p = np.vstack([path[-1:], path, path[:1]]) if closed else path
        t = np.gradient(p, axis=0)
        t = t[1:-1] if closed else t
        t /= np.linalg.norm(t, axis=1)[:, None]
        up = m[:3, 2]
        a = up - t * (t @ up)[:, None]
        a /= np.linalg.norm(a, axis=1)[:, None]
        b, ph = np.cross(t, a), np.arange(sides) * 2 * math.pi / sides + .3
        rows = path[:, None] + r * (np.cos(ph)[None, :, None] * a[:, None] + np.sin(ph)[None, :, None] * b[:, None])
        run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(np.vstack([path, path[:1]]), axis=0), axis=1))])
        if closed:
            rows = np.concatenate([rows, rows[:1]])
        uv = np.stack(np.meshgrid(run[:len(rows)], np.linspace(0, 2 * math.pi * r, sides + 1), indexing="ij")[::-1], -1)
        self.rings(rows, uv * 2 + np.array(off))

    def boxed(self, pipes, M, w, d, h, crown, radii, bend=None, rows=8, band=4, bulge=.006, per_m=24, corner=3, piped=(1, 1), pipe=.0045, full=2.3, off=(0, 0), pucker=0.0):
        """A cushion of two panels and a band between them. Its underside is flat at 0, the upper seam at h, the middle `crown` higher.
        pucker: how deep the cloth is drawn into small folds along its seams."""
        q = loop(w, d, radii, per_m, corner)
        c = np.vstack([q, q[:1]])
        run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))])
        t = np.roll(q, -1, 0) - np.roll(q, 1, 0)
        out = np.stack([t[:, 1], -t[:, 0]], -1) / np.linalg.norm(t, axis=1)[:, None]
        z, n = np.linspace(0, h, band + 1), round(run[-1] / .135)
        fold = pucker * np.sin(2 * math.pi * n * run[:-1] / run[-1] + 1.4 * np.sin(run[:-1] * 5.3 + 40 * w)) * (.65 + .35 * np.sin(run[:-1] * 3.1 + d * 30))
        self.put([np.column_stack([q + out * (bulge + .5 * fold[:, None]) * max(math.sin(math.pi * k / band), 0) ** .7, np.full(len(q), zz)]) for k, zz in enumerate(z)],
                 [[(u + off[0], zz + off[1]) for u in run] for zz in z], M, bend)
        s = 1 - np.linspace(0, 1, rows + 1) ** 1.45
        pts, uv = [], []
        for v in s:
            xy = q * v
            a, b = np.abs(2 * xy / (w, d)).T
            high = (np.clip(1 - a ** full, 0, 1) * np.clip(1 - b ** full, 0, 1)) ** .5 * (1 - v ** 14) ** .5
            far = (1 - v) * min(w, d) / 2
            pts.append(np.column_stack([xy, h + crown * high + 1.5 * fold * math.exp(-(far / .062) ** 2) * (1 - math.exp(-far / .018))]))
            uv.append(np.vstack([xy, xy[:1]]) + off)
        self.put(pts, uv, M, bend)
        self.put([np.column_stack([q[::-1] * v, np.zeros(len(q))]) for v in (1, 0)], [np.vstack([q[::-1], q[-1:]]) * v for v in (1, 0)], M, bend)
        for on, zz in zip(piped, (0, h)):
            if on:
                pipes.tube(np.column_stack([q + out * pipe * .45, np.full(len(q), zz)]), pipe, M, bend)

    def pillow(self, pipes, M, w, d, thick, seed, bend=None, rows=7, per_m=38, pinch=.05, pipe=.0036, fold=.004, full=.46):
        """A knife-edge pillow about its own middle: sides drawn in, corners sticking out, creases running into them."""
        q = loop(w, d, (.022,) * 4, per_m, 2)
        rng = np.random.default_rng(seed)
        start, count = rng.uniform(0, 6.28, 4), rng.uniform(7, 11, 4)
        s = 1 - np.linspace(0, 1, rows + 1) ** 1.35

        def side(sign, v):
            a, b = (2 * q * v / (w, d)).T
            xy = np.column_stack([a * w / 2 * (1 - pinch * (1 - b * b) * a * a), b * d / 2 * (1 - pinch * (1 - a * a) * b * b)])
            high = (np.clip(1 - a * a, 0, 1) * np.clip(1 - b * b, 0, 1)) ** full * (1 - v ** 12) ** .5
            z = thick / 2 * high
            for k, (sx, sy) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1))):
                r = np.hypot(sx - a, sy - b)
                z += fold * np.sin(count[k] * np.arctan2(sy - b, sx - a) + start[k] + sign) * np.exp(-((r - .32) / .22) ** 2) * (1 - v ** 8)
            return np.column_stack([xy, sign * z])
        for sign in (1, -1):
            P, U = [side(sign, v) for v in s], [np.vstack([q, q[:1]]) * v for v in s]
            if sign < 0:
                P, U = [p[::-1] for p in P], [u[::-1] for u in U]
            self.put(P, U, M, bend)
        pipes.tube(side(1, 1.0), pipe, M, bend)

    def bolster(self, pipes, M, long, r, seed, n=26, pipe=.0040):
        """A round cushion about its own middle, lying along its own z: flat gathered ends with a button, piping round their edges."""
        a, half = np.arange(n) * 2 * math.pi / n, long / 2
        ends = [(.0, -.006), (.10, -.0075), (.14, -.0020), (.45, .0045), (.80, .0040), (.95, .0010)]          # share of the radius, how far it swells out
        line = [(r * k, -half - out) for k, out in ends] + [(r, -half + .004)]
        line += [(r * (1 + .035 * math.sin(math.pi * k / 7)), -half + long * k / 7) for k in range(1, 7)] + [(x, -z) for x, z in line[::-1]]
        run = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(np.array(line), axis=0).T))])
        ring = lambda q, z: np.column_stack([q * np.cos(a), q * np.sin(a), z + 0 * a])
        folds = lambda q: 1 + .012 * np.sin(5 * a + seed) * (q / r) + .008 * np.sin(11 * a + 2 * seed) * (q / r)
        self.put([ring(q * folds(q), z) for q, z in line], [[(u, v) for u in np.linspace(0, 2 * math.pi * r, n + 1)] for v in run], M)
        for s in (-1, 1):
            pipes.tube(ring(r * .985 * folds(r), s * (half - .001)), pipe, M)

    def sheet(self, top, uv, thick, M=Matrix(), bend=None):
        """Cloth with a thickness: a grid of points seen from outside, (columns) x (rows) pointing out."""
        top = np.asarray(top, float)
        top = bend(top) if bend else top
        n = np.cross(np.gradient(top, axis=1), np.gradient(top, axis=0))
        n /= np.linalg.norm(n, axis=-1)[..., None]
        low, uv = top - n * thick, np.asarray(uv, float)
        self.put(top, uv, M, closed=False)
        self.put(low[:, ::-1], uv[:, ::-1], M, closed=False)
        for a, b, u in ((low[0], top[0], uv[0]), (top[-1], low[-1], uv[-1]), (top[:, 0], low[:, 0], uv[:, 0]), (low[:, -1], top[:, -1], uv[:, -1])):
            self.put([a, b], [u, u + (0, thick)], M, closed=False)


FOOT = [(.0125, .000, 0), (.0135, .0015, 1), (.0150, .028, 0), (.0146, .0290, 0)]              # brass shoe
STEM = [(.0142, .0285, 0), (.0155, .040, 0), (.0200, .075, 0), (.0238, .100, 0), (.0245, .108, 0), (.0215, .1125, 0)]


def feet(wood, metal, places, high, n=14):
    """Turned feet with brass shoes; the profile is stretched to the height needed."""
    k = (high + .004 - .0285) / (STEM[-1][1] - .0285)
    for x, y in places:
        metal.turned([(0, 0, 0), *FOOT, (0, .029, 0)], n, (x, y, 0))
        wood.turned([(0, .0285, 0)] + [(r, .0285 + (z - .0285) * k, 0) for r, z, _ in STEM] + [(0, .0285 + (STEM[-1][1] - .0285) * k, 0)], n, (x, y, 0), uv_along=True)


def seating(coll, name, w, d, h, cloth, seed, cushions=1, arm=.19, arm_top=.548, leg=.110, base=.250, frame=.050, soft=.066, crown=.046,
            lean=5.0, dents=(), scatter=(), shift=0.0, scale=1.0, throw=None, arm_round=.062, tight=0.0, rake=.014, bolsters=None):
    """A sofa or chair, its back along y = 0. dents: (x, depth from the front, how deep) where somebody sat.
    tight: depth of an upholstered back over the full width, flat enough for the LiDAR to see it where its box is; its front leans back by
    `rake` at the top. Without it the back has loose cushions. bolsters: (finish, length, radius) of the round cushions along the arms."""
    frame = tight - .020 if tight else frame
    rng = np.random.default_rng(seed)
    body, soft_, pipes = Cloth(name + "b", True), Cloth(name + "c", True), Cloth(name + "p", True)
    wood, metal = kit.Skin(name + "w", True), kit.Skin(name + "m", True)
    S = Matrix.Translation((0, shift, 0))
    fine = lambda rows: max(3, round(rows * scale))
    inner = w / 2 - arm

    # Frame: feet, front rail, arms, back
    feet(wood, metal, [(sx * (w / 2 - .062), shift + y) for sx in (-1, 1) for y in (-d + .065, -.065)], leg)
    body.board((-inner - .01, shift - d + .020, leg), (inner + .01, shift - .02, base), grain=1, r=.012, steps=2)
    long = d - .034 - frame
    for sx in (-1, 1):
        high = arm_top - .004 - leg
        flat = lambda p, sx=sx: p + np.stack([wander(p, .33, .0022, seed + 5 + sx), wander(p, .30, .0022, seed + 9 + sx), 0 * p[..., 0]], -1) \
            - np.stack([0 * p[..., 0], np.clip(p[..., 1] - high * .3, 0, 1) * .035 * np.sin(np.clip(p[..., 2] / long, 0, 1) * math.pi), 0 * p[..., 0]], -1)
        M = S @ Matrix.Translation((sx * (w / 2 - arm / 2 - .005), -frame - .008, leg + high / 2)) @ FRONT
        body.boxed(pipes, M, arm - .014, high, long, .009, (.012, .012, arm_round, arm_round), flat, rows=4, band=fine(8), bulge=.0035, per_m=20 * scale, corner=5, piped=(0, 1), pipe=.0042)
    tall, back = h - .030 - leg, (w - .014) / cushions
    for k in range(cushions if tight else 0):
        high = h - .015 - leg

        def upright(p, k=k):
            p, out = p.copy(), np.clip(p[..., 2] / (frame + .005), 0, 1)
            up = np.clip((p[..., 1] + leg + high / 2 - SEAT_TOP) / (h - SEAT_TOP), 0, 1)
            p[..., 2] -= out * (rake * up + .0012 + wander(p, .30, .0011, seed + 60 + k))
            p[..., 1] += np.clip(p[..., 1] / high * 2, 0, 1) ** 4 * .005 * np.cos(p[..., 0] / back * math.pi)
            return p
        inner_ = [.034 if s * (k - (cushions - 1) / 2) >= (cushions - 1) / 2 else .012 for s in (1, -1)]        # round only at the outer top corners
        soft_.boxed(pipes, S @ Matrix.Translation(((k - (cushions - 1) / 2) * back, -.005, leg + high / 2)) @ FRONT, back - (.002 if cushions > 1 else 0), high, frame + .005,
                    .009, (.010, .010, *inner_), upright, rows=fine(8), band=4, bulge=.004, per_m=24 * scale, corner=4, piped=(1, 1), pucker=.0026, full=4,
                    off=(rng.uniform(0, 3), rng.uniform(0, 3)))
    if not tight:
        body.boxed(pipes, S @ Matrix.Translation((0, -.005, leg + tall / 2)) @ FRONT, w - .014, tall, frame, .003, (.010, .010, .034, .034),
                   lambda p: p - np.stack([0 * p[..., 0], np.clip(p[..., 1], 0, 1) * .012 * np.cos(p[..., 0] / w * math.pi), 0 * p[..., 0]], -1),
                   rows=3, band=3, bulge=.004, per_m=9 * scale, piped=(0, 1))

    # Seat cushions, a little lower where somebody sat, the front edge giving way
    each = 2 * inner / cushions
    deep, thick, puff = d - frame - .034, SEAT_TOP - .049 - base, .048
    for k in range(cushions):
        x = -inner + each * (k + .5)
        mine = [(a - x, -deep / 2 + b, c) for a, b, c in dents if abs(a - x) < each / 2]

        def give(p, mine=mine, k=k):
            p, up = p.copy(), np.clip(p[..., 2] / thick, 0, 1.6)
            p[..., 2] += up * wander(p, .26, .0032, seed + 20 + k)
            for a, b, c in mine:
                p[..., 2] -= up * dent(p, a, b, (.21, .23), c)
                p[..., 1] -= up * dent(p, a, -deep / 2, (.22, .10), .006)          # the front bellies out below the knees
            p[..., 2] -= up * .009 * np.cos(np.clip(2 * p[..., 0] / each, -1, 1) * math.pi / 2)
            p[..., 0] += up * wander(p, .5, .0015, seed + 40 + k)
            return p
        soft_.boxed(pipes, S @ Matrix.Translation((x, -d + .014 + deep / 2, base + .001)), each - .010, deep, thick, puff, (.030, .030, .012, .012), give,
                    rows=fine(10), band=4, bulge=.009, per_m=29 * scale, pucker=.0042, off=(rng.uniform(0, 3), rng.uniform(0, 3)))

    # Back cushions, thicker below than above, with corners that stand up a little
    low = SEAT_TOP - .034                                          # they stand a little in the seat
    tall, a = h - .012 - low, math.radians(lean)
    for k in range(0 if tight else cushions):
        x = -inner + each * (k + .5)

        def slump(p, k=k):
            p, u, v = p.copy(), np.clip(2 * p[..., 0] / each, -1, 1), np.clip(p[..., 1] / tall + .5, 0, 1)
            p[..., 1] -= v ** 3 * (.024 * (1 - u ** 4) + .008 * (1 + np.sin(3.1 * u + seed + k)) / 2)
            p[..., 2] += np.clip(p[..., 2] / soft, 0, 1) * (.010 * (1 - v) * np.sin(math.pi * np.clip(v * 1.6, 0, 1)) + wander(p, .27, .0028, seed + 60 + k))
            p[..., 2] -= np.clip(p[..., 2] / soft, 0, 1) * dent(p, .03 * (-1) ** k, tall * .12, (.20, .10), .016)
            return p
        M = S @ leaning((x, -.005 - frame - .004 - tall * math.sin(a), low), lean) @ Matrix.Translation((0, tall / 2, 0))
        soft_.boxed(pipes, M, each - .012, tall, soft, crown, (.028,) * 4, slump, rows=fine(9), band=3, bulge=.008, per_m=27 * scale, piped=(0, 1), pucker=.0048,
                    off=(rng.uniform(0, 3), rng.uniform(0, 3)))

    velvet = fabric(cloth)
    body.make(name + "_frame", coll, [velvet], 50, weigh=False)
    soft_.make(name + "_cushions", coll, [velvet], 60, weigh=False)
    for k, (stuff, side, thick, at, back, turn, spin) in enumerate(scatter):
        c = Cloth(f"{name}{k}", True)
        bow = lambda p, side=side: p + np.stack([0 * p[..., 0], 0 * p[..., 0], -.35 * (p[..., 1] / side[1]) ** 2 * .05 - .012 * (p[..., 0] / side[0] * 2) ** 2], -1)
        c.pillow(c, S @ leaning(at, back, turn, spin), *side, thick, seed + k, bow, rows=fine(7))
        c.make(f"{name}_scatter_{k + 1}", coll, [fabric(stuff)], 75, weigh=False)
    if bolsters:
        stuff, long, r = bolsters
        c = Cloth(name + "r", True)
        for s in (-1, 1):
            c.bolster(c, S @ Matrix.Translation((s * (inner - r - .012), -frame - .018 - long / 2, SEAT_TOP - .012 + r)) @ Matrix.Rotation(math.radians(90), 4, "X")
                      @ Matrix.Rotation(s * .7, 4, "Z"), long, r, seed + s)
        c.make(name + "_bolsters", coll, [fabric(stuff)], 60, weigh=False)
    if throw:
        folded_throw(coll, name, w, d, arm, arm_top, leg, seed, S, *throw)
    pipes.make(name + "_piping", coll, [velvet], 80, weigh=False)
    wood.make(name + "_feet", coll, [kit.hm.load("walnut_solid")["walnut_solid"]], 40, weigh=False)
    metal.make("metal_" + name + "_shoes", coll, kit.brass(True), 40, weigh=False)


def folded_throw(coll, name, w, d, arm, arm_top, leg, seed, S, side, y, wide, drop):
    """A wool throw folded lengthways and laid over one arm, in two layers. drop: how far it hangs outside and inside."""
    c = Cloth(name + "t", True)
    for layer, (grow, wide_, more) in enumerate(((.012, wide, 0), (.021, wide * .93, -.035))):
        x1, top, r = w / 2 - .0, arm_top + grow * .6, .055
        x0 = x1 - arm + .003
        outside = [(x1 + .001, top - drop[0] - more), (x1 + .0005, top - r - .06)] + [(x1 - r + r * math.cos(t), top - r + r * math.sin(t)) for t in np.linspace(0, math.pi / 2, 5)]
        inside = [(x0 + r - r * math.sin(t), top - r + r * math.cos(t)) for t in np.linspace(0, math.pi / 2, 5)] + [(x0 - .001, top - drop[1] - more * .5)]
        path = np.array(outside + inside) - (.012 - grow, 0)
        n = 9
        P = np.zeros((len(path), n, 3))
        for j in range(n):
            v = j / (n - 1) - .5
            P[:, j, 0], P[:, j, 1], P[:, j, 2] = path[:, 0], y + v * wide_ + .006 * np.sin(np.arange(len(path)) * .7 + seed), path[:, 1] + .003 * math.sin(v * 9 + layer)
        P[..., 0] -= .002 + .0025 * (1 + np.sin(P[..., 1] * 45 + layer))
        if side < 0:
            P[..., 0] *= -1
            P = P[:, ::-1]
        run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
        c.sheet(P[:, ::-1], [[(j / (n - 1) * wide_, u) for j in range(n)] for u in run], .008, S)
    c.make(name + "_throw", coll, [fabric("fabric_wool_throw")], 60, weigh=False)
