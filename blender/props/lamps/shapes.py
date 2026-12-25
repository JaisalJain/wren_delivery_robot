"""Shapes of the hotel's portable lamps: turned brass, travertine and linen shades. Metres, z up, standing on z = 0, front -Y.

All four share the same parts at different sizes: a travertine body or foot, brass collars, one lampholder with a turn key, a
three-armed carrier and a tapered shade. Two levels of detail share every outline: `fine` for path-traced pictures, `live` for
the real-time hotel.
"""
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cabinet"))
import kit  # noqa: E402

MM = .001
# hold: height of the lampholder's base. size: of the holder and bulb. shade: bottom and top height, bottom and top radius.
# cable: how far behind the lamp its cable ends. lumens: what its bulb gives. through: part of the light the lining lets out.
LAMPS = {
    "table": dict(hold=234, size=1.0, shade=(262, 477, 150, 112), cable=145, lumens=300, through=.15),
    "bedside": dict(hold=166, size=.80, shade=(188, 348, 109, 82), cable=128, lumens=200, through=.14),
    "counter": dict(hold=252, size=.80, shade=(274, 414, 152, 124), cable=150, lumens=260, through=.14),
    "floor": dict(hold=1307, size=1.0, shade=(1335, 1600, 212, 164), cable=330, lumens=480, through=.21),
}
BULB_UP = 61                                    # the bulb's neck above the holder's base, before scaling
# Turned profiles in millimetres: radius, height, 1 where the next piece is a narrow bevel
FOOT = [(69, 0, 0), (74.2, 0, 1), (75, .8, 0), (75, 5.6, 1), (74.2, 6.4, 0), (66, 6.8, 0), (64.6, 7.4, 0), (64, 9, 0), (63.2, 11.4, 1), (61.8, 12.3, 0), (46, 13.0, 0),
        (44, 13.6, 0), (43.2, 15, 1), (42.2, 16, 0), (30, 16.2, 0)]
URN = [(28, 15.8), (32.6, 15.8), (34.0, 17.2), (36.6, 30), (42.2, 52), (48.6, 78), (53.0, 103), (54.2, 121), (52.2, 138), (46, 152), (36.5, 162), (27, 168), (22, 170.2), (19, 170.8)]
COLLAR = [(18, -.4, 0), (25.2, -.2, 1), (26.2, .8, 0), (26.2, 3.0, 1), (25.2, 4.0, 0), (18.5, 5.2, 0), (13, 8.2, 0), (10, 13.2, 0), (8.6, 21, 0), (8, 32, 0)]
HOLDER = [(8, -22, 0), (8.2, -19, 0), (10.6, -17.4, 1), (11.4, -15.8, 0), (11.4, -13.8, 1), (10.6, -12.2, 0), (8.2, -10.6, 0), (8.2, -4, 0), (9.6, 1, 0), (14, 5, 0),
          (20, 9, 1), (21.4, 11, 0), (21.4, 15, 1), (20.4, 17, 0), (20, 18, 0), (20, 38, 0), (23, 38.4, 1), (23.6, 39, 0), (23.6, 41, 1), (23, 41.6, 0), (20, 42, 0),
          (20, 60, 1), (19.2, 61, 0), (17, 61.4, 0), (16.4, 57, 0)]
BULB = [(13.4, -3), (13.6, 4), (14.6, 11), (17.6, 20), (22.4, 31), (26.8, 43), (29.4, 55), (30, 65), (29, 76), (25.8, 87), (20, 96.5), (12.4, 102.6), (5, 105), (0, 105.4)]
KEY = [(1.5, 0, 0), (1.5, 8, 0), (3.2, 9, 1), (4.2, 10.4, 0), (4.4, 12.4, 0), (4.2, 14.6, 1), (3.2, 16, 0), (0, 16.6, 0)]
BUTTON = [(14, 0, 0), (14.4, .4, 0), (14.4, 2.2, 1), (13.8, 3.2, 0), (11.6, 5.2, 0), (8, 7.4, 0), (4, 8.6, 0), (0, 9, 0)]
KNOP = [(8, -20), (14, -19), (17.6, -13), (19, -4), (19, 4), (17.6, 13), (14, 19), (8, 20)]
RING = [(8, -2.6, 0), (15.4, -2.4, 1), (16.2, -1.6, 0), (16.2, .2, 1), (15.4, 1, 0), (12.6, 1.8, 0), (10.4, 4.2, 0), (9.2, 8.6, 0), (8, 9.6, 0)]
HEM, HEM_T, LINING, CLOTH = .0095, .0008, .0004, .5         # turned-over edge: depth and thickness; paper behind the cloth; metres of cloth in a picture
FOLD = [(.00012, 1.0), (.00045, .975), (.0008, .91), (.0008, .57), (.0008, .17), (.0007, .07), (.0004, .012), (0, 0),
        (-.0004, .012), (-.0007, .07), (-.0008, .17), (-.0008, .5), (-.0008, .69), (-.00045, .76), (-.00012, .79)]
BACK = math.pi / 2                              # the shade's seam looks at the wall


def disc(r, h):
    """A travertine foot with softened edges."""
    return [(r - 9, 0), (r - 1.6, 0), (r, 1.6), (r, h - 6), (r - .7, h - 3), (r - 2.6, h - .9), (r - 6, h), (r * .28, h)]


def scaled(profile, k=1.0, z=0.0, thin=None, flip=False):
    """Millimetres to metres, scaled, lifted by z millimetres. thin: indices that the live version can do without."""
    p = [q for i, q in enumerate(profile) if not (thin and i in thin)]
    p = [(q[0] * k * MM, ((-q[1] if flip else q[1]) * k + z) * MM, q[2] if len(q) > 2 else 0) for q in p]
    if flip:                                    # a bevel flag belongs to the piece that follows it
        p = p[::-1]
        p = [(r, h, p[i + 1][2] if i + 1 < len(p) else 0) for i, (r, h, _) in enumerate(p)]
    return p


def lamp(name, live):
    """Returns the skins of one lamp: brass, stone and cable, and the height of its light."""
    L, S, t = LAMPS[name], kit.Skin, 1 if live else 4
    metal, stone, cable = S(name + "m", live), S(name + "s", live), S(name + "c", live)
    n = lambda few, many: few if live else many

    def brass(profile, few=24, at=(0, 0, 0), axis="z"):
        metal.turned(kit.bezier(profile, t), n(few, 4 * few), at, axis)

    def rock(profile, few=40, times=2):
        stone.turned(kit.bezier(profile, times if live else 6), n(few, 160), off=(stone.rng.uniform(0, 2), stone.rng.uniform(.1, .9)), uv_along=True)
    size, hold = L["size"], L["hold"]
    if name in ("table", "bedside"):
        k = 1.0 if name == "table" else .72
        brass(scaled(FOOT, k, thin=live and (6, 7, 11)), 40)
        rock(scaled(URN, k))
        neck = 170.6 * k
        brass(scaled(COLLAR, max(k, .8), neck), 26)
        stem, r, foot_r = neck + 32 * max(k, .8), 8 * size, 75 * k
    else:
        big = name == "floor"
        r_foot, h, plate = (150, 34, 62) if big else (82, 26, 40)
        rock(scaled(disc(r_foot, h)), 56 if big else 44, 1)
        pole = 13 if big else 6.4
        up = [(plate - 4, h - .4, 0), (plate, h - .2, 0), (plate, h + 2.2, 1), (plate - 1, h + 3.2, 0), (plate * .62, h + 4.4, 0), (pole + 5, h + 6.4, 0),
              (pole + 1.6, h + 9.6, 0), (pole, h + 15.6, 0)]
        brass(scaled(up), 36)
        at = 1150 if big else 150
        k = 1.0 if big else .72
        if big:                                 # the pole steps down where its two lengths screw together
            brass(scaled([(13, 49.6, 0), (13, 760, 1), (14.2, 762, 0), (14.2, 772, 1), (13, 774, 0), (10, 777, 0), (9.2, 781, 0), (9.2, 1120, 0)]), 22)
        else:
            brass(scaled([(pole, h + 15, 0), (pole, at - 12, 0)]), 18)
        rock(scaled(KNOP, k, at), 26, 1)
        brass(scaled(RING, k, at + 20 * k), 22)
        brass(scaled(RING, k, at - 20 * k, flip=True), 22)
        stem, r, foot_r = at + 28 * k, 8 * size, r_foot
    brass([(r * MM, stem * MM, 0), (r * MM, (hold - 21 * size) * MM, 0)], 18)
    brass(scaled(HOLDER, size, hold, thin=live and (1, 6, 8, 13, 16, 19, 24)), 24)
    brass([(q[0] * MM * size, q[1] * MM * size, q[2]) for q in KEY], 10, (0, -20.4 * size * MM, (hold + 13.4 * size) * MM), "y")
    z0, z1, a0, a1 = (v * MM for v in L["shade"])
    for i in range(3):
        a = math.radians(90 + 60 + 120 * i)
        q = np.linspace(0, 1, n(3, 12))
        rad = 21 * size * MM + (radius(L, z0 + .006) - .0006 - 21 * size * MM) * q
        z = (hold + 40 * size) * MM + (z0 + .006 - (hold + 40 * size) * MM) * (3 * q**2 - 2 * q**3)
        metal.rod(np.stack([math.cos(a) * rad, math.sin(a) * rad, z], -1), .0013, n(5, 16), side=(-math.sin(a), math.cos(a), 0))
    flex(cable, metal, foot_r * MM, L["cable"] * MM, live, name == "floor")
    return metal, stone, cable, (hold + (BULB_UP + 60) * size) * MM


def flex(cable, metal, start, end, live, floor):
    """The cable leaves the foot at the back, wanders a little as cloth-covered flex does, and ends under a small brass button."""
    q = np.linspace(0, 1, 16 if live else 90)
    r = .0030
    y = start - .004 + (end - .010 - start + .004) * q
    x = (.026 if floor else .010) * np.sin(q * math.pi * 1.5) * q * (1.35 - q)
    z = r + .0032 * np.clip(1 - q / .16, 0, 1) ** 2 + .0013 * np.clip((q - .75) / .25, 0, 1) ** 2
    cable.rod(np.stack([x, y, z], -1), r, 8 if live else 24)
    turn = kit.bezier([(p[0] * MM, p[1] * MM, p[2]) for p in BUTTON], 1 if live else 5)
    metal.turned(turn, 20 if live else 72, (float(x[-1]), end, 0))
    metal.turned([(.0042, 0, 0), (.0042, .0150, 1), (.0038, .0156, 0), (.0029, .0156, 0)], 12 if live else 40, (float(x[-1]), end, .0043), "y")


def radius(L, z):
    z0, z1, a0, a1 = (v * MM for v in L["shade"])
    return a0 + (a1 - a0) * (z - z0) / (z1 - z0)


def cone(L, z, off, th, wobble=0.0):
    """Points on the shade at height z, `off` outside the cloth. Made by hand: it wanders by a fraction of a millimetre."""
    k = (z - L["shade"][0] * MM) / ((L["shade"][1] - L["shade"][0]) * MM)
    r = radius(L, z) + off + wobble * (.45 * np.sin(2 * th + 1.1 + 2 * k) + .3 * np.sin(3 * th - .7 - 3 * k) + .25 * np.sin(5 * th + 4 * k))
    return np.stack([r * np.cos(th), r * np.sin(th), np.full_like(th, z)], -1)


def around(L):
    return math.pi * (L["shade"][2] + L["shade"][3]) * MM


def shade_fine(skin, name, cut, n=360, rows=64, wobble=.0005):
    """One layer of linen on a paper lining, a hem folded over each edge and a lapped seam at the back. Each layer is a real
    sheet, so hems and seam look darker when lit, because light passes more of them. Slots: 0 linen, 1 lining."""
    L = LAMPS[name]
    z0, z1 = (v * MM for v in L["shade"][:2])
    th = BACK + np.arange(n) * 2 * math.pi / n
    u = np.linspace(0, around(L) / CLOTH, n + 1)
    cloth = lambda q, z: (cut[0] + q, cut[1] + (z - z0) / CLOTH)
    zs = np.linspace(z0 + .0006, z1 - .0006, rows)
    skin.rings([cone(L, z, 0, th, wobble) for z in zs], [[cloth(q, z) for q in u] for z in zs])
    zs = zs[::-1] + np.linspace(-.0003, .0003, rows)            # downwards, so it faces the bulb
    skin.rings([cone(L, z, -LINING, th, wobble) for z in zs], [[(q, z / CLOTH) for q in u] for z in zs], [1] * rows)
    for low in (True, False):
        edge, sign, fold = (z0, 1, FOLD[::-1]) if low else (z1, -1, FOLD)
        fold = [(o, s * HEM) for o, s in fold]
        run = np.concatenate([[0], np.cumsum([math.dist(p, q) for p, q in zip(fold, fold[1:])])])
        uneven = 1 + .03 * np.sin(3 * th + (1 if low else 2.2)) + .025 * np.sin(7 * th)
        pts, uv = [], []
        for (off, s), l in zip(fold, run):
            p = cone(L, edge + sign * s, off, th, wobble)
            p[:, 2] = edge + sign * s * uneven
            pts.append(p)
            uv.append([(q + (.31 if low else .67), l / CLOTH + (.13 if low else .55)) for q in u])
        skin.rings(pts, uv)
    half = .006 / (around(L) / 2 / math.pi)
    lap = BACK + np.linspace(-half, half, 9)
    lz = np.linspace(z0 + HEM, z1 - HEM, rows)
    skin.rings([cone(L, z, .0003, lap, wobble) for z in lz], [[(.8 + (q - BACK) * .3, z / CLOTH + .4) for q in lap] for z in lz], closed=False)


SPLIT, EDGE = .20, .004                         # the picture of a lit shade: inside below this line, outside above it


def shade_live(skin, name, quarter, n=60):
    """Closed shell of the same outline. The four lamps share one picture, a quarter each: U once round from the back, V down the
    inside and then up the outside."""
    L = LAMPS[name]
    z0, z1 = (v * MM for v in L["shade"][:2])
    th = BACK + np.arange(n) * 2 * math.pi / n
    h, H = HEM_T, HEM
    out = [(0, z0), (h, z0 + .0010), (h, z0 + H - .0006), (.0001, z0 + H), (.0001, z1 - H), (h, z1 - H + .0006), (h, z1 - .0010), (0, z1)]
    inn = [(0, z0), (-h, z0 + .0010), (-LINING, z0 + .0075), (-LINING, z1 - .0075), (-h, z1 - .0010), (0, z1)]
    u = np.linspace(EDGE, 1 - EDGE, n + 1)
    for prof, lo, hi, outside in ((out, SPLIT + EDGE, 1 - EDGE, True), (inn, EDGE, SPLIT - EDGE, False)):
        p = prof if outside else prof[::-1]
        rise = [(z - z0) / (z1 - z0) if outside else (z1 - z) / (z1 - z0) for _, z in p]
        skin.rings([cone(L, z, off, th) for off, z in p],
                   [[((q + quarter[0]) / 2, (lo + (hi - lo) * k + quarter[1]) / 2) for q in u] for k in rise])


def bulb(skin, name):
    L, live = LAMPS[name], skin.live
    p = scaled(BULB, L["size"], L["hold"] + BULB_UP * L["size"])
    skin.turned(p[::2] + p[-1:] * (len(p) % 2 == 0) if live else kit.bezier(p, 4), 18 if live else 72)
