"""Models the low lobby table and the rug under it, and saves assets/props/lobby_table_rug/lobby_table_rug.blend.

    tools/render blender/props/lobby_table_rug/build.py

Table: lobby_table in config/hotel_layout.yaml. The rug is the hand-knotted one of materials_fabric, a size narrower: whole repeats are
left out of its field, where the pattern joins best, so its border keeps its true width.
"""
import math
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sofa"))
import soft  # noqa: E402

kit = soft.kit
OUT = kit.ROOT / "assets/props/lobby_table_rug/lobby_table_rug.blend"
W, D, H = soft.size("lobby_table")
RUG, RUG_BACK, PILE = (3.6, 2.6), 1.040, .009        # full size of the pattern; its rear edge from the table's middle, in front of the floor lamp


def slab(s, w, d, z0, z1, corner=.010, ease=.004):
    """A stone slab with eased edges; its underside stays open to the frame."""
    arc = [(ease * (1 - math.sin(a)), ease * (1 - math.cos(a))) for a in np.linspace(0, math.pi / 2, 4)]
    rows = [(.012, z0), (.002, z0), (0, z0 + .002)] + [(i, z1 - k) for i, k in arc[::-1]]
    P, U, run, last = [], [], 0.0, None
    for i, z in rows[::-1]:
        q, out = kit.outline(-w / 2 + i, w / 2 - i, -d / 2 + i, d / 2 - i, (corner - min(i, corner * .5),) * 4, 5, like=(1,) * 4)
        run += 0 if last is None else math.hypot(i - last[0], z - last[1])
        last = (i, z)
        P.append(np.column_stack([q, np.full(len(q), z)]))
        U.append(P[0][:, :2] + out * run + (0, .9))
    s.rings(P[::-1], [np.vstack([u, u[:1]]) for u in U[::-1]])
    s.cap(P[0], U[0])


def leg(s, x, y, rows, slot=0, r=.004, off=(0, 0)):
    """A square leg from rows of (height, half its width)."""
    P = [np.column_stack([(q := kit.outline(x - w, x + w, y - w, y + w, (r,) * 4, 2, like=(1,) * 4)[0]), np.full(len(q), z)]) for z, w in rows]
    s.rings(P, [[(u + off[0], z + off[1]) for u in np.linspace(0, 8 * w, len(P[0]) + 1)] for z, w in rows], [slot] * len(rows))
    s.cap(P[-1], P[-1][:, :2]), s.cap(P[0][::-1], P[0][::-1, :2])


def table(coll):
    wood, metal, stone = kit.Skin("tw", True), kit.Skin("tm", True), kit.Skin("ts", True)
    top, strip, apron = H - .026, .005, .046
    slab(stone, W, D, top, H)
    metal.board((-W / 2 + .010, -D / 2 + .010, top - strip), (W / 2 - .010, D / 2 - .010, top + .0005), grain=0, r=.001, skip="Z", edge=1)
    z = top - strip
    x, y = W / 2 - .034, D / 2 - .034
    for s in (-1, 1):
        wood.board((-x, s * y - .010, z - apron), (x, s * y + .010, z), grain=0, r=.002, steps=2)
        wood.board((s * x - .010, -y, z - apron), (s * x + .010, y, z), grain=1, r=.002, steps=2)
        for t in (-1, 1):
            leg(wood, s * x, t * y, [(.046, .0135), (z - apron - .004, .0185), (z, .0185)], off=(wood.rng.uniform(0, 9), wood.rng.uniform(0, 9)))
            leg(metal, s * x, t * y, [(0, .0125), (.001, .0135), (.046, .0145), (.047, .0140)], r=.003)
        metal.rod([(s * x, -y + .010, .100), (s * x, 0, .100), (s * x, y - .010, .100)], .0060, 10)
    metal.rod([(-x, 0, .100), (0, 0, .100), (x, 0, .100)], .0060, 10, side=(0, 1, 0))
    stone.make("lobby_table_top", coll, [kit.hm.load("marble_green_bookmatch")["marble_green_bookmatch"]], 50)
    wood.make("lobby_table_frame", coll, [kit.hm.load("walnut_solid")["walnut_solid"]], 40)
    metal.make("metal_lobby_table", coll, kit.brass(True), 40)


def join(least=.46, most=.62):
    """Where to leave a strip out of the pattern so that both sides of the join match: (start, end) as shares of its width."""
    im = bpy.data.images.load(str(kit.ROOT / "assets/props/materials_fabric/textures/rug_albedo.jpg"))
    w, h = im.size
    px = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(px)
    bpy.data.images.remove(im)
    k, a = 4, px.reshape(h, w, 4)[..., :3]
    a = a[:h // k * k, :w // k * k].reshape(h // k, k, w // k, k, 3).mean((1, 3))
    n, reach, best = len(a), 8, (9, 0, 0)
    for cut in range(round(least / RUG[1] * n), round(most / RUG[1] * n)):
        for v in range(round(.22 * n), round(.78 * n) - cut):
            miss = float(np.abs(a[v - reach:v + reach] - a[v + cut - reach:v + cut + reach]).mean())
            best = min(best, (miss, v, v + cut))
    print(f"rug: join at {best[1] / n:.3f} and {best[2] / n:.3f}, mean difference {best[0]:.3f}")
    return best[1] / n, best[2] / n


def rug(coll):
    s, f, rng = kit.Skin("rug", True), soft.Cloth("fringe", True), np.random.default_rng(4)
    a, b = join()
    deep = RUG[1] * (1 - (b - a))
    front, x1 = RUG_BACK - deep, RUG[0] / 2
    high = lambda x, y: PILE + soft.wander(np.stack([x, y, 0 * x], -1), .9, .0011, 7)
    xs = np.concatenate([[-x1], np.linspace(-x1 + .006, x1 - .006, 34), [x1]])
    for lo, hi, first in ((0, a * RUG[1], True), (a * RUG[1], deep, False)):
        ys = np.concatenate([[0.0], np.linspace(.006, hi, 10)]) if first else np.concatenate([np.linspace(lo, hi - .006, 13), [hi]])
        X, Y = np.meshgrid(xs, ys)
        Z = high(X, Y)
        Z[:, [0, -1]] *= .45
        Z[0 if first else -1] *= .45
        s.rings(np.stack([X, Y + front, Z], -1), np.stack([X / RUG[0] + .5, (Y if first else Y + (b - a) * RUG[1]) / RUG[1]], -1), closed=False)
        for k, end in ((0, first), (-1, not first)):
            if end:                                             # the bound edges, down to the floor
                e = np.stack([X[k], Y[k] + front, Z[k]], -1)
                p, u = [e * (1, 1, 0), e], np.stack([X[k] / RUG[0] + .5, np.full(len(xs), .001 if first else .999)], -1)
                s.rings(p if first else [q[::-1] for q in p], [u, u] if first else [u[::-1]] * 2, closed=False)
        for k in (0, -1):
            e = np.stack([X[:, k], Y[:, k] + front, Z[:, k]], -1)
            u = np.stack([np.full(len(ys), .001 if k == 0 else .999), Y[:, k] / RUG[1]], -1)
            p = [e * (1, 1, 0), e]
            s.rings(p if k else [q[::-1] for q in p], [u if k else u[::-1]] * 2, closed=False)
    n = round(deep / .0145)
    for side in (-1, 1):                                        # knotted tassels at the short ends
        for y in np.linspace(front + .006, RUG_BACK - .006, n):
            t = np.array([side, rng.normal(0, .16), 0])
            t /= np.linalg.norm(t)
            o, long = np.array([-t[1], t[0], 0]), rng.uniform(.050, .062)
            rows = [np.array([side * (x1 - .002), y, 0]) + t * long * q + np.outer((-1, 0, 1), o * w) + np.outer((0, 1, 0), (0, 0, z))
                    for q, w, z in ((0, .0024, .0052), (.35, .0030, .0036), (1, .0052, .0018))]
            f.rings(np.array(rows)[:, ::-1], [[(y * 2 + k * .01, q * .12) for k in range(3)] for q in (0, .35, 1)], closed=False)
    s.make("rug_lobby", coll, [soft.fabric("fabric_rug_lobby")], 60, weigh=False)
    f.make("rug_lobby_fringe", coll, [soft.fabric("fabric_linen_curtain")], 80, weigh=False)


if __name__ == "__main__":
    kit.start(OUT)
    done = [kit.collection("table", f"Low table, {W} x {D} x {H} m. Origin: its middle, on the floor."),
            kit.collection("rug", "Lobby rug. Origin: where the middle of the low table stands, on the floor.")]
    table(done[0]), rug(done[1])
    kit.finish(OUT, done)
