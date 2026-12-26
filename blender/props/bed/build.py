"""Models the hotel's bed and its nightstand, and saves assets/props/bed/bed.blend.

    tools/render blender/props/bed/build.py

Sizes come from bed_101, pillows_101, headboard_101 and nightstand_101 in config/hotel_layout.yaml; room 107 has the same boxes, turned.
"""
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sofa"))
import soft  # noqa: E402

kit = soft.kit
OUT = kit.ROOT / "assets/props/bed/bed.blend"
BED_W, BED_D, BED_H = soft.size("bed_101")
BOARD_W, BOARD_D, BOARD_H = soft.size("headboard_101")
STAND = soft.size("nightstand_101")
HEAD, FOOT = -BOARD_D, -BOARD_D - BED_D                 # where the mattress starts and ends
HALF, SEAM, PUFF, HEM = BED_W / 2 - .022, .490, .044, .215
COTTON = "fabric_cotton_bedding"


def over(x, more=0.0):
    """Height of the duvet across the bed."""
    return SEAM + PUFF * np.sqrt(np.clip(1 - np.abs(x / HALF) ** 6, 0, 1)) + more


def puffy(x, y):
    """The down inside: what lies on the duvet follows the same unevenness."""
    p = np.stack([x, y, 0 * x], -1)
    return soft.wander(p, .42, .0026, 3) + soft.wander(p, .20, .0014, 4)


def across(cloth, y0, y1, low, more, thick, seed, slant=0.0, rows=7):
    """A length of cloth lying over the bed from side to side. low: how far down it hangs; more: how far above the duvet."""
    side = HALF + .008 + more
    xs = np.linspace(-HALF * .985, HALF * .985, 25)
    path = [(-side, low), (-side, (low + SEAM) / 2), (-side + .001, SEAM - .01)] + [(x, over(x, more)) for x in xs] + [(side - .001, SEAM - .01), (side, (low + SEAM) / 2), (side, low)]
    path = np.array(path)
    run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    P, U = [], []
    for v in np.linspace(0, 1, rows):
        y = y0 + (y1 - y0) * v + .010 * np.sin(run * 3.1 + seed + 3 * v) + slant * path[:, 0]
        drop = np.clip((SEAM - path[:, 1]) / (SEAM - low), 0, 1)
        p = np.column_stack([path[:, 0], y, path[:, 1] + .012 * math.sin(5 * v + seed) * drop])
        p[:, 0] += np.sign(path[:, 0]) * drop * .0035 * np.sin(y * 42 + seed)
        p[:, 2] += (1 - drop) * puffy(p[:, 0], y)
        P.append(p), U.append(np.column_stack([run, np.full(len(run), y0 + (y1 - y0) * v)]))
    cloth.sheet(P, U, thick)


def bed(coll):
    wood, linen, lines, white, seams = kit.Skin("bw", True), soft.Cloth("bh", True), soft.Cloth("bl", True), soft.Cloth("bc", True), soft.Cloth("bs", True)
    # Headboard: five upholstered panels in a walnut frame
    X, rim = BOARD_W / 2, .022
    wood.board((-X, -.030, 0), (X, 0, BOARD_H), grain=0, r=.003, skip="Yz")
    for s in (-1, 1):
        a, b = sorted((s * X, s * (X - rim)))
        wood.board((a, -BOARD_D + .004, 0), (b, -.028, BOARD_H), r=.003, skip="Yz")
    wood.board((-X + rim, -BOARD_D + .004, BOARD_H - rim), (X - rim, -.028, BOARD_H), grain=0, r=.003, skip="xXY")
    n, z0, z1 = 5, .30, BOARD_H - rim - .002
    each = (2 * X - 2 * rim) / n
    for k in range(n):
        x = -X + rim + each * (k + .5)
        linen.boxed(lines, soft.Matrix.Translation((x, -.030, (z0 + z1) / 2)) @ soft.FRONT, each - .004, z1 - z0, .040, .020, (.012,) * 4, rows=5, band=2, bulge=.001, per_m=14, piped=(0, 0), pucker=.0012)
    # Walnut base on a set-back plinth
    wood.board((-HALF + .06, FOOT + .10, 0), (HALF - .06, HEAD, .070), grain=1, r=.002, skip="zZY")
    wood.board((-HALF + .036, FOOT + .056, .068), (HALF - .036, HEAD, .250), grain=1, r=.006, steps=2, skip="ZY")
    white.boxed(seams, soft.Matrix.Translation((0, (HEAD + FOOT) / 2 + .015, .248)), 2 * HALF - .030, BED_D - .070, .236, .012, (.05,) * 4, rows=4, band=3, per_m=6, piped=(0, 1), bulge=.004)

    # Duvet: hangs in loose folds, sinks where it lies on the mattress's edge
    y0, y1 = FOOT + .016, HEAD - .44
    long = y1 - y0

    def hang(p):
        p, t = p.copy(), np.clip(1 - p[..., 2] / (SEAM - HEM), 0, 1)
        side, foot = np.clip((np.abs(p[..., 0]) - HALF + .10) / .10, 0, 1), np.clip((-p[..., 1] - long / 2 + .10) / .10, 0, 1)
        p[..., 0] += np.sign(p[..., 0]) * side * t * .0085 * np.sin(p[..., 1] * 21 + 1.5 * np.sin(p[..., 1] * 5) + np.sign(p[..., 0]))
        p[..., 1] -= foot * t * .0070 * np.sin(p[..., 0] * 19 + 1.7 * np.sin(p[..., 0] * 4.3))
        p[..., 2] += (1 - t) * puffy(p[..., 0], p[..., 1] + (y0 + y1) / 2) - t * .010 * (1 + np.sin(p[..., 0] * 7 + p[..., 1] * 6)) * .5
        return p
    white.boxed(seams, soft.Matrix.Translation((0, (y0 + y1) / 2, HEM)), 2 * HALF, long, SEAM - HEM, PUFF, (.075, .075, .02, .02), hang, rows=11, band=5, full=6, per_m=17, corner=5,
                bulge=.004, piped=(1, 0), pipe=.0030, pucker=.0035)
    across(white, y1 - .300, y1 + .012, .350, .0105, .009, 2)                                   # the sheet, turned back over it
    white.make("bed_linen", coll, [soft.fabric(COTTON)], 85, weigh=False)
    seams.make("bed_linen_seams", coll, [soft.fabric(COTTON)], 85, weigh=False)
    wool = soft.Cloth("throw", True)
    across(wool, FOOT + .20, FOOT + .72, .265, .0095, .007, 8, slant=.012, rows=9)
    wool.make("bed_throw", coll, [soft.fabric("fabric_wool_throw")], 60, weigh=False)

    # Pillows: two standing against the headboard, and in front of them two full ones lying side by side, and a small
    # one that closes the gap between those two: a closed row across the box
    for k, (stuff, side, thick, x, y, z, back, turn, spin) in enumerate((
            (COTTON, (.845, .34), .160, -.422, -.205, .640, 32, 0, .6), (COTTON, (.845, .34), .160, .422, -.207, .640, 32, 0, -.5),
            (COTTON, (.858, .37), .185, -.4185, -.3625, .628, 85, 0, 0), (COTTON, (.858, .37), .185, .4185, -.3625, .628, 85, 0, 0),
            ("fabric_mohair_moss", (.42, .230), .150, 0, -.4700, .660, 0, 0, 0))):
        w = soft.Cloth(f"pillow{k}", True)
        bow = lambda p, d=side[1], s=side[0]: p - np.stack([0 * p[..., 0], 0 * p[..., 0], .10 * p[..., 1] ** 2 / d + .05 * p[..., 0] ** 2 / s + soft.dent(p, .02, .03, (.13, .10), .012)], -1)
        w.pillow(w, soft.leaning((x, y, z), back, turn, spin), *side, thick, 90 + k, None if k == 4 else bow, rows=6, per_m=26, pipe=.0026, fold=.0075, full=.40, pinch=.018)
        w.make(f"bed_pillow_{k + 1}", coll, [soft.fabric(stuff)], 80, weigh=False)
    wood.make("bed_frame", coll, [kit.hm.load("walnut_solid")["walnut_solid"]], 40)
    linen.make("bed_headboard", coll, [soft.fabric("fabric_linen_curtain")], 60, weigh=False)


def nightstand(coll):
    w, d, h = STAND
    wood, stone, metal = kit.Skin("nw", True), kit.Skin("ns", True), kit.Skin("nm", True)
    top, x, y, p, low = h - .022, w / 2 - .008, -d + .018, .032, .405
    stone.board((-w / 2, -d, top), (w / 2, 0, h), grain=0, r=.003, steps=2, skip="z")
    for s in (-1, 1):
        a, b = sorted((s * x, s * (x - p)))
        for f in (y, -.006 - p):
            wood.board((a, f, .030), (b, f + p, top), r=.002, skip="Z")
            metal.board((a + .001, f + .001, 0), (b - .001, f + p - .001, .031), r=.002, skip="Z", edge=1)
        a, b = sorted((s * (x - .004), s * (x - .020)))
        wood.board((a, y + p - .001, low), (b, -.006 - p + .001, top), grain=1, r=.001, skip="yYZ")
    wood.board((-x + p, -.022, low), (x - p, -.008, top), grain=0, r=0, skip="xXYZ")
    wood.board((-x + p - .001, y + .004, low), (x - p + .001, -.010, low + .016), grain=0, r=.0015, skip="xXY")
    wood.board((-x + p - .001, y + .004, top - .014), (x - p + .001, y + .024, top), grain=0, r=.0015, skip="xXYZ")
    wood.board((-x + p + .002, y + .002, low + .019), (x - p - .002, y + .022, top - .017), grain=0, r=.002, skip="Y")
    wood.board((-x + p - .006, y + .012, .140), (x - p + .006, -.012, .158), grain=0, r=.002)
    z = (low + top) / 2 + .001
    metal.turned([(.0060, -.001, 0), (.0088, 0, 0), (.0088, .0014, 1), (.0050, .0026, 0), (.0046, .0078, 0), (.0092, .0110, 0), (.0104, .0142, 0), (.0094, .0172, 1), (.0050, .0188, 0), (0, .0192, 0)],
                 18, (0, y + .002, z), axis="y")
    wood.make("nightstand_case", coll, [kit.hm.load("walnut_solid")["walnut_solid"]], 40)
    stone.make("nightstand_top", coll, [kit.hm.load("marble_green")["marble_green"]], 40)
    metal.make("metal_nightstand", coll, kit.brass(True), 40)


if __name__ == "__main__":
    kit.start(OUT)
    done = [kit.collection("bed", f"Bed with headboard, {BOARD_W} wide, {BED_D + BOARD_D} deep, {BOARD_H} m high. Origin: middle of the headboard's back, on the floor. Front faces -Y."),
            kit.collection("nightstand", "Nightstand, {} x {} x {} m. Origin: middle of its back, on the floor. Front faces -Y.".format(*STAND))]
    bed(done[0]), nightstand(done[1])
    kit.finish(OUT, done)
