"""Models the window seat and the curtains, and saves assets/props/window_seat/window_seat.blend.

    tools/render blender/props/window_seat/build.py

alcove: bench, pad, leaning cushions and its two curtains. wing_curtains: the pair at the wing's end window. room_curtains_101
and _107: the pairs of those rooms. All sizes come from config/hotel_layout.yaml; positions follow blender/world/props.yaml.
"""
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sofa"))
import soft  # noqa: E402

sys.path.append(str(soft.kit.ROOT / "blender/world"))
from design import WINDOWS  # noqa: E402

kit, B = soft.kit, soft.SOLIDS
OUT = kit.ROOT / "assets/props/window_seat/window_seat.blend"


def curtain(cloth, metal, x0, x1, deep, high, folds, seed):
    """One drawn-back curtain on a short brass pole on the wall at y = 0: a full stack of cloth with shallow folds all round, so that the
    LiDAR sees it where its box is. deep: how far its box comes forward; folds: how many show on a metre."""
    rng = np.random.default_rng(seed)
    top, r, inset = high - .046, .030, .0045
    zs = np.array([.004, .08, .32, .62, .95, 1.35, 1.75, 2.1, 2.38, top - .13, top - .085, top - .04, top])
    w, d = x1 - x0 - 2 * inset, deep - 2 * inset - .002
    path = soft.loop(w, d, (r,) * 4, 400, 12)                       # the outline it fills, seen from above
    step = np.linalg.norm(np.roll(path, -1, 0) - path, axis=1)
    run = np.concatenate([[0], np.cumsum(step)])
    n = round(run[-1] * folds)                                      # folds, each of its own width
    cuts = np.concatenate([[0], np.cumsum(rng.uniform(.72, 1.28, n))])
    cuts *= run[-1] / cuts[-1]
    share = np.array([0, .10, .26, .42, .58, .74, .90])            # points over one fold: close together in its crease
    s = np.concatenate([a + (b - a) * share for a, b in zip(cuts, cuts[1:])])
    crease = np.tile(1 - np.sin(np.pi * share) ** .55, n)
    depth, drift = np.repeat(rng.uniform(.55, 1.0, (3, n)), len(share), axis=1), rng.uniform(-1, 1, (3, n))
    P = []
    for z in zs:
        k = np.clip(z / top, 0, 1) * 2
        i = min(int(k), 1)
        mix = lambda q: q[i] * (1 - (k - i)) + q[i + 1] * (k - i)
        at = (s + .010 * np.repeat(mix(drift), len(share)) * np.sin(np.pi * np.tile(share, n))) % run[-1]
        q = np.column_stack([np.interp(at, run, np.append(path[:, c], path[0, c])) for c in (0, 1)])
        a = np.column_stack([np.interp((at + .004) % run[-1], run, np.append(path[:, c], path[0, c])) for c in (0, 1)]) - q
        a /= np.linalg.norm(a, axis=1)[:, None]
        out = np.column_stack([a[:, 1], -a[:, 0]])
        full = np.interp(z, (0, .5, .9, 1.5, 2.2, top - .10, top - .06, top), (1, 1, .99, .93, .88, .82, .72, .78))        # drawn together under the heading
        amp = np.interp(z, (0, .3, .9, 2.2, top - .06, top), (.022, .020, .021, .019, .012, .015))
        q = (q - out * (amp * crease * mix(depth))[:, None]) * (full, 1 - (1 - full) * 1.6)
        P.append(np.column_stack([q + ((x0 + x1) / 2, -deep / 2 - .001), np.full(len(q), z)]))
    P = np.array(P)
    q = P[0]
    if (q[:, 0] * np.roll(q[:, 1], -1) - np.roll(q[:, 0], -1) * q[:, 1]).sum() < 0:
        P = P[:, ::-1]
    along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(np.vstack([P[3], P[3][:1]]), axis=0), axis=1))]) + rng.uniform(0, 3)
    cloth.rings(P, np.array([[(u * 2, z * 2) for u in along] for z in zs]))
    for ring, up in ((P[-1], True), (P[0], False)):                 # close the heading and the hem
        mid = ring.mean(0)
        rows = np.array([ring, mid + (ring - mid) * .02])
        rows = rows if up else rows[:, ::-1]
        cloth.rings(rows, np.array([[(*(c[:2] * 2),) for c in np.vstack([row, row[:1]])] for row in rows]))
    # Pole, finials, bracket, and a glider over each fold
    z, y, r = high - .016, -deep / 2, .0075
    ends = np.array([0, .004, .010, .016, .019, .022])
    knob = np.array([.002, .0085, .0120, .0095, .0060, r])
    xs = np.concatenate([x0 + .004 + ends, x1 - .004 - ends[::-1]])
    metal.rod([(x, y, z) for x in xs], np.concatenate([knob, knob[::-1]]), 10, side=(0, 1, 0))
    mid = (x0 + x1) / 2
    metal.rod([(mid, y, z), (mid, y / 2, z), (mid, -.003, z)], .0050, 8)
    metal.turned([(.016, .0005, 0), (.016, .003, 1), (.013, .0045, 0), (0, .0045, 0)], 14, (mid, 0, z), axis="y")
    for x in np.linspace(x0 + .036, x1 - .036, max(3, round((x1 - x0) / .06))):
        metal.rod([(x, y, z - .004), (x, y, (z + top) / 2), (x, y, top - .012)], .0016, 4)


def pair(cloth, metal, boxes, seed, folds):
    for k, (x0, x1, deep, high) in enumerate(boxes):
        curtain(cloth, metal, x0, x1, deep, high, folds, seed + k)


def hung(coll, name, boxes, seed, folds):
    cloth, metal = kit.Skin(name, True), kit.Skin(name + "m", True)
    pair(cloth, metal, boxes, seed, folds)
    cloth.make(name, coll, [soft.fabric("fabric_linen_curtain")], 65, weigh=False)
    metal.make("metal_" + name + "_poles", coll, kit.brass(True), 40, weigh=False)


def alcove(coll):
    b = B["alcove_bench"]
    wide, deep, high, mid = b["y1"] - b["y0"], b["x1"] - b["x0"], b["z1"], (b["y0"] + b["y1"]) / 2
    X, wood, veneer, cloth, pipes = wide / 2, kit.Skin("bench", True), kit.Skin("panels", True), soft.Cloth("pad", True), soft.Cloth("pipe", True)
    end, seat, face = .024, high - .078, -deep + .020
    for s in (-1, 1):                                       # low ends that hold the cushions, below the LiDAR's height
        a, c = sorted((s * X, s * (X - end)))
        wood.board((a, -deep + .006, 0), (c, 0, .555), r=.006, steps=2, skip="z")
    veneer.board((-X + end, face + .040, 0), (X - end, face + .050, .062), grain=0, r=0, skip="xXYzZ")
    x0, x1 = -X + end, X - end
    wood.board((x0, face - .004, seat - .022), (x1, 0, seat), grain=0, r=.003, skip="xXYz")
    wood.board((x0, face, .060), (x1, face + .022, .110), grain=0, r=.0015, skip="xXY")
    wood.board((x0, face, seat - .066), (x1, face + .022, seat - .022), grain=0, r=.0015, skip="xXYZ")
    marks = np.linspace(x0, x1, 5)
    for k, x in enumerate(marks):
        w = (.044, 0) if k == 0 else (0, .044) if k == 4 else (.022, .022)
        wood.board((x - w[1], face, .110), (x + w[0], face + .022, seat - .066), r=.0015, skip="YzZ")
    for k, (a, c) in enumerate(zip(marks, marks[1:])):
        a, c = a + (.044 if k == 0 else .022), c - (.044 if k == 3 else .022)
        veneer.board((a - .001, face + .010, .108), (c + .001, face + .016, seat - .064), r=0, skip="xXYzZ", off=(.3 * k, .2))
        for lo, hi, g in (((a, .110), (c, .116), 0), ((a, seat - .072), (c, seat - .066), 0), ((a, .116), (a + .006, seat - .072), 2), ((c - .006, .116), (c, seat - .072), 2)):
            wood.board((lo[0], face + .004, lo[1]), (hi[0], face + .012, hi[1]), grain=g, r=.0025, skip="Y")

    def sat(p):
        p, up = p.copy(), np.clip(p[..., 2] / .055, 0, 1.4)
        p[..., 2] += up * (soft.wander(p, .35, .0018, 5) - soft.dent(p, -.35, -.02, (.22, .20), .011) - soft.dent(p, .42, .03, (.20, .20), .006))
        return p
    d = deep - .016
    cloth.boxed(pipes, soft.Matrix.Translation((0, -.006 - d / 2, seat + .001)), 2 * (X - end) - .008, d, .050, .024, (.016,) * 4, sat, rows=6, band=3, per_m=15, pucker=.002)
    cloth.make("window_seat_pad", coll, [soft.fabric("fabric_mohair_moss")], 60, weigh=False)
    pipes.make("window_seat_piping", coll, [soft.fabric("fabric_mohair_moss")], 80, weigh=False)
    k = 0
    for name, s in (("south", -1), ("north", 1)):           # two square cushions side by side at each end, filling their box
        q = B[f"alcove_cushions_{name}"]
        y, near, far = -(q["x0"] + q["x1"]) / 2 + b["x0"], *sorted((abs(q["y0"] - mid), abs(q["y1"] - mid)))
        wide, tall, thick, puff = q["x1"] - q["x0"] - .018, q["z1"] - high - .012, (far - near - .034) / 2, .016
        for i, stuff in enumerate(("fabric_mohair_rust",) * 2):
            k += 1
            w = soft.Cloth(f"cushion{k}", True)

            def settle(p, k=k, tall=tall, wide=wide):       # corners stand up a little, the middle of the top edge gives way
                p, v = p.copy(), np.clip(2 * p[..., 1] / tall, 0, 1)
                p[..., 1] -= v ** 3 * .010 * (1 - np.clip(2 * p[..., 0] / wide, -1, 1) ** 4)
                p[..., 2] += np.clip(p[..., 2] / .08, 0, 1) * (soft.wander(p, .25, .0012, 70 + k) - .0015)
                return p
            x = far - .008 - i * (thick + .004)             # the second one leans into the first
            M = soft.leaning((s * x, y, high - .014 + tall / 2), 0, -90 * s, (-.8, 1.0)[i] * s)
            w.boxed(w, M, wide, tall - .004, thick, puff, (.026,) * 4, settle, rows=6, band=3, bulge=.004, per_m=26, corner=4, pipe=.0040, full=5, pucker=.003, off=(k * .37, k * .21))
            w.make(f"window_seat_cushion_{k}", coll, [soft.fabric(stuff)], 60, weigh=False)
    wood.make("window_seat_bench", coll, [kit.hm.load("walnut_solid")["walnut_solid"]], 40)
    veneer.make("window_seat_panels", coll, [kit.hm.load("walnut_veneer")["walnut_veneer"]], 40)
    boxes = [(q["y0"] - mid, q["y1"] - mid, q["x1"] - q["x0"], q["z1"]) for q in (B["alcove_curtain_south"], B["alcove_curtain_north"])]
    hung(coll, "alcove_curtains", boxes, 21, 17)


if __name__ == "__main__":
    kit.start(OUT)
    note = "Origin: on the wall line, at the floor. Front faces -Y."
    done = [kit.collection(n, f"{what} {note}") for n, what in (("alcove", "Window seat with cushions and curtains."), ("wing_curtains", "Curtains of the wing's end window."),
                                                                ("room_curtains_101", "Curtains of room 101."), ("room_curtains_107", "Curtains of room 107."))]
    alcove(done[0])
    at = WINDOWS["wing_end"]["along"]
    hung(done[1], "wing_curtains", [(q["x0"] - at, q["x1"] - at, q["y1"] - q["y0"], q["z1"]) for q in (B["wing_curtain_west"], B["wing_curtain_east"])], 33, 17)
    for room, axis, at, near, far, seed in ((101, "y", WINDOWS["room_101_window"]["along"], "south", "north", 45), (107, "x", WINDOWS["room_107_window"]["along"], "west", "east", 57)):
        boxes = [B[f"curtain_{room}_{side}"] for side in (near, far)]
        sign, deep = (1, "x") if room == 101 else (-1, "y")        # room 107 looks the other way
        spans = [sorted((sign * (q[axis + "0"] - at), sign * (q[axis + "1"] - at))) for q in boxes]
        hung(done[2 if room == 101 else 3], f"room_curtains_{room}", [(*span, q[deep + "1"] - q[deep + "0"], q["z1"]) for span, q in zip(spans, boxes)], seed, 17)
    kit.finish(OUT, done)
