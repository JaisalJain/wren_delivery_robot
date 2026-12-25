"""Models the window seat and the curtains, and saves assets/props/window_seat/window_seat.blend.

    tools/render blender/props/window_seat/build.py

alcove: bench, pad, leaning cushions and its two curtains. wing_curtains: the pair at the wing's end window. room_curtains: the pair of
rooms 101 and 107, made to fit the boxes of both. All sizes come from config/hotel_layout.yaml; positions follow blender/world/props.yaml.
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
    """One drawn-back curtain hanging in folds from a short brass pole on the wall at y = 0. deep: how far its box comes forward."""
    rng = np.random.default_rng(seed)
    n, wide, top, thick = folds * 10, x1 - x0, high - .046, .004
    zs = np.array([.004, .10, .32, .62, .95, 1.3, 1.65, 1.95, 2.2, 2.38, top - .13, top - .085, top - .04, top])
    t = np.linspace(0, 1, n + 1)
    shift, size, sway = rng.uniform(-1.25, 1.25, (3, folds + 1)), rng.uniform(.42, 1.0, (3, folds + 1)), rng.uniform(-1, 1, (3, 3))
    P = []
    for z in zs:
        k = np.clip(z / top, 0, 1) * 2
        i = min(int(k), 1)
        mix = lambda q: q[i] * (1 - (k - i)) + q[i + 1] * (k - i)
        j = t * folds
        start = 2 * math.pi * (j + .16 * np.interp(j, np.arange(folds + 1), mix(shift)))
        near = np.interp(z, (0, .5, 2.2, top - .10, top - .06, top), (1, .92, .80, .52, .40, .46))              # drawn together under the heading
        amp = near * np.interp(j, np.arange(folds + 1), mix(size))
        spread = np.interp(z, (0, .4, 1.4, 2.3, top), (1, .95, .84, .92, .98))
        x = (t - .5) * spread * wide * .90 + .42 * wide / folds * near * .55 * np.sin(2 * start + .4) + .012 * mix(sway)[0] * (t - .2)
        y = np.sin(start) * amp
        y = np.sign(y) * np.abs(y) ** .82
        g = np.stack([np.gradient(x), np.gradient(y * deep / 2)], -1)
        g /= np.linalg.norm(g, axis=1)[:, None]
        front = np.stack([x, y * (deep / 2 - .010)], -1)
        back = front + np.stack([g[:, 1], -g[:, 0]], -1) * -thick
        q = np.vstack([front, back[::-1]])
        P.append(np.column_stack([q, np.full(len(q), z)]))
    P = np.array(P)
    for ax, (lo, hi) in enumerate(((x0 + .003, x1 - .003), (-deep + .004, -.006))):                              # stay inside the box
        a, b = P[..., ax].min(), P[..., ax].max()
        k = min(1.0, (hi - lo) / (b - a))
        P[..., ax] = (P[..., ax] - (a + b) / 2) * k + (lo + hi) / 2
    q = P[0]
    if (q[:, 0] * np.roll(q[:, 1], -1) - np.roll(q[:, 0], -1) * q[:, 1]).sum() < 0:
        P = P[:, ::-1]
    run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(np.vstack([P[4], P[4][:1]]), axis=0), axis=1))]) + rng.uniform(0, 3)
    cloth.rings(P, np.array([[(u * 2, z * 2) for u in run] for z in zs]))
    for ring, flip in ((P[-1], False), (P[0], True)):                                                             # close the hem and the heading, piece by piece
        m = len(ring) // 2
        for i in range(m - 1):
            quad = [ring[i], ring[i + 1], ring[2 * m - 2 - i], ring[2 * m - 1 - i]]
            quad = quad if (np.cross(quad[1] - quad[0], quad[3] - quad[0])[2] > 0) != flip else quad[::-1]
            cloth.cap(quad, [c[:2] * 2 for c in quad])
    # Pole, finials, bracket, and a glider over each fold
    z, y, r = high - .016, -deep / 2, .0075
    ends = np.array([0, .004, .010, .016, .019, .022])
    knob = np.array([.002, .0085, .0120, .0095, .0060, r])
    xs = np.concatenate([x0 + .004 + ends, x1 - .004 - ends[::-1]])
    metal.rod([(x, y, z) for x in xs], np.concatenate([knob, knob[::-1]]), 10, side=(0, 1, 0))
    mid = (x0 + x1) / 2
    metal.rod([(mid, y, z), (mid, y / 2, z), (mid, -.003, z)], .0050, 8)
    metal.turned([(.016, .0005, 0), (.016, .003, 1), (.013, .0045, 0), (0, .0045, 0)], 14, (mid, 0, z), axis="y")
    for x in np.linspace(x0 + .036, x1 - .036, folds):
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
    for name, s in (("south", -1), ("north", 1)):           # two cushions at each end
        q = B[f"alcove_cushions_{name}"]
        y, a, c = -(q["x0"] + q["x1"]) / 2 + b["x0"], *sorted((abs(q["y0"] - mid), abs(q["y1"] - mid)))
        for stuff, side, thick, x, lift, back, spin, slide in (("fabric_mohair_rust", (.40, .365), .105, c - .068, 0, 9, 2, .008), ("fabric_linen_curtain", (.345, .320), .090, a + .084, 0, 17, -4, -.022)):
            k += 1
            if s < 0:
                spin, slide, stuff = -spin, .4 * slide, {"fabric_mohair_rust": "fabric_linen_curtain"}.get(stuff, "fabric_mohair_rust")
            w = soft.Cloth(f"cushion{k}", True)
            up = high - .012 + side[1] / 2 * math.cos(math.radians(back))
            w.pillow(w, soft.leaning((s * x, y + slide, up), back, -90 * s, spin), *side, thick, 70 + k, rows=6, per_m=30)
            w.make(f"window_seat_cushion_{k}", coll, [soft.fabric(stuff)], 75, weigh=False)
    wood.make("window_seat_bench", coll, [kit.hm.load("walnut_solid")["walnut_solid"]], 40)
    veneer.make("window_seat_panels", coll, [kit.hm.load("walnut_veneer")["walnut_veneer"]], 40)
    boxes = [(q["y0"] - mid, q["y1"] - mid, q["x1"] - q["x0"], q["z1"]) for q in (B["alcove_curtain_south"], B["alcove_curtain_north"])]
    hung(coll, "alcove_curtains", boxes, 21, 4)


if __name__ == "__main__":
    kit.start(OUT)
    note = "Origin: on the wall line, at the floor. Front faces -Y."
    done = [kit.collection(n, f"{what} {note}") for n, what in (("alcove", "Window seat with cushions and curtains."), ("wing_curtains", "Curtains of the wing's end window."),
                                                                ("room_curtains", "Curtains of rooms 101 and 107."))]
    alcove(done[0])
    at = WINDOWS["wing_end"]["along"]
    hung(done[1], "wing_curtains", [(q["x0"] - at, q["x1"] - at, q["y1"] - q["y0"], q["z1"]) for q in (B["wing_curtain_west"], B["wing_curtain_east"])], 33, 5)
    one, two = WINDOWS["room_101_window"]["along"], WINDOWS["room_107_window"]["along"]
    s, n, w, e = (B[k] for k in ("curtain_101_south", "curtain_101_north", "curtain_107_west", "curtain_107_east"))
    in_ = max(one - s["y1"], n["y0"] - one, two - w["x1"], e["x0"] - two)
    out = min(one - s["y0"], n["y1"] - one, two - w["x0"], e["x1"] - two)
    hung(done[2], "room_curtains", [(a, b, s["x1"] - s["x0"], s["z1"]) for a, b in ((-out, -in_), (in_, out))], 45, 4)
    kit.finish(OUT, done)
