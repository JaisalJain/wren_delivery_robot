"""The pieces of a door set: frame, leaf and fittings. Shapes only; build.py puts them together."""
import math

from mathutils import Vector

from joinery import Part
from sizes import (ARCHITRAVE, BACKSET, DEPTH, EDGE, FACE_Y, FOOT, FRAME_TOP, FRAME_X, HALF, HIGH, HINGES, JOINT, LEVER_Z, LOCK_Z0, LOWER,
                   LW, LZ0, LZ1, PLATE, PLATE_Z, RAIL_LOCK, READER_Z, REBATE, REBATE_Y, SKIRT_TOP, SPY_Z, STICKING, STILE, STOP, STOP_Y, SUNK,
                   THICK, UPPER)


def arc(cx, cy, rx, ry, a0, a1, n):
    """Points on a quarter ellipse, angles in degrees."""
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


# ---------------------------------------------------------------- frame
A = ARCHITRAVE
FRONT = [*arc(.0105, .0175, .0105, .0105, 180, 270, 6), (.0107, .0088), (.0110, .0094), (.0132, .0094), (.0135, .0088), (.0135, .0070), (.0139, .0066),
         (.0550, .0066), (.0555, .0063), (.0555, .0049), *arc(.0555, -.0006, .0095, .0052, 88, 8, 5), (.0660, .0005), (.0665, 0), (A, 0)]


def frame(seed, is_open):
    """Architrave mitred round the opening, plain boards outside it, and blocks at the foot that carry the moulding."""
    p = Part(seed)
    top = HIGH + A
    path = [(-HALF, SKIRT_TOP), (-HALF, HIGH), (HALF, HIGH), (HALF, SKIRT_TOP)]
    if is_open:
        back = [(A, DEPTH), (REBATE + .0015, DEPTH), (REBATE + .0004, DEPTH - .0004), (REBATE, DEPTH - .0015), (REBATE, REBATE_Y), (.0008, REBATE_Y),
                (.0002, REBATE_Y - .0002), (0, REBATE_Y - .0008)]
    else:
        back = [(A, DEPTH), (.0015, DEPTH), (0, DEPTH - .0015), (0, STOP_Y + .02), (-STOP + .001, STOP_Y + .02), (-STOP, STOP_Y + .019), (-STOP, STOP_Y + .001),
                (-STOP + .001, STOP_Y), (0, STOP_Y)]
    p.sweep(path, back + FRONT, False, 1)
    for s in (-1, 1):
        x = sorted((s * (HALF + A), s * FRAME_X))
        near, far = ("X", "x") if s < 0 else ("x", "X")
        p.board((x[0], 0, FOOT), (x[1], DEPTH, FRAME_TOP), r=.0008, soft={near + "y": JOINT, near + "Y": JOINT, far + "y": .0012}, drop="zZ" + far)
        x = sorted((s * HALF, s * (HALF + A)))
        inner, outer = ("X", "x") if s < 0 else ("x", "X")
        soft = {inner + "y": .0025, inner + "Z": .0012, "yZ": .0012, outer + "y": JOINT}
        if is_open:
            p.board((x[0], 0, FOOT), (x[1], REBATE_Y, SKIRT_TOP), r=.0008, soft=soft, drop="z" + outer)
            q = sorted((s * (HALF + REBATE), s * (HALF + A)))
            p.board((q[0], REBATE_Y - .001, FOOT), (q[1], DEPTH, SKIRT_TOP), r=.0008, drop="zy" + outer)
        else:
            p.board((x[0], 0, FOOT), (x[1], DEPTH, SKIRT_TOP), r=.0008, soft=soft, drop="z" + outer)
            q = sorted((s * (HALF + .001), s * (HALF - STOP)))
            p.board((q[0], STOP_Y, FOOT), (q[1], STOP_Y + .02, SKIRT_TOP), r=.001, drop="z")
    p.board((-HALF - A, 0, top), (HALF + A, DEPTH, FRAME_TOP), grain="X", r=.0008, soft={"yz": JOINT, "xy": JOINT, "Xy": JOINT, "yZ": .0012}, drop="xXzZ")
    return p


def threshold(y0, y1):
    """A slim brass saddle with fine grooves against slipping."""
    p = Part(5)
    h, foot, s = .0040, FOOT, .011
    prof = [(y0, foot), (y0, foot + .0050), (y0 + .0006, foot + .0056), (y0 + s, h - .0002), (y0 + s + .0012, h)]
    mid = (y0 + y1) / 2
    for k in (-2, -1, 0, 1, 2):
        c = mid + k * .012
        prof += [(c - .0011, h), (c - .0004, h - .0008), (c + .0004, h - .0008), (c + .0011, h)]
    prof += [(y0 + y1 - y, z) for y, z in prof[:5][::-1]]
    xs = (-HALF + .0004, HALF - .0004)
    run, rows, uv = 0.0, [], []
    for i, (y, z) in enumerate(prof):
        run += math.dist(prof[i - 1], (y, z)) if i else 0
        rows.append([(x, y, z) for x in xs])
        uv.append([(run + .1, x + 1) for x in xs])
    p.grid(rows, uv, "brass_aged")
    return p


# ---------------------------------------------------------------- leaf, in its own axes
STICK = [(0, 0), (JOINT, JOINT), (JOINT, .0022), (.0021, .0022), *arc(.0021, .0125, .0112, .0100, -84, 0, 7), (.0133, .0138), (.0136, .0141), (.0150, .0141),
         (.0154, .0145), (.0154, SUNK), (STICKING + .001, SUNK)]
BEAD = [(STICKING - .0012 + x, SUNK - d) for x, d in ((0, -.0004), (.0001, .0010), (.0006, .0017), (.0013, .0020), (.0020, .0017), (.0025, .0010), (.0026, -.0004))]


def openings():
    x = LW / 2 - STILE
    return [(-x, x, *LOWER), (-x, x, *UPPER)]


def leaf(seed, pair):
    """Stiles, rails and two sunk panels, finished on both faces. pair: which half of the veneer picture the panels are cut from."""
    p, x = Part(seed), LW / 2 - STILE
    out = {"xy": EDGE, "xY": EDGE, "xz": EDGE, "xZ": EDGE, "yz": EDGE, "Yz": EDGE, "yZ": EDGE, "YZ": EDGE}
    p.board((-LW / 2, 0, LZ0), (-x, THICK, LZ1), r=JOINT, soft=out)
    out = {k.replace("x", "X"): v for k, v in out.items()}
    p.board((x, 0, LZ0), (LW / 2, THICK, LZ1), r=JOINT, soft=out)
    for z0, z1, ends in ((LZ0, LOWER[0], "z"), (LOCK_Z0, LOCK_Z0 + RAIL_LOCK, ""), (UPPER[1], LZ1, "Z")):
        soft = {"y" + e: EDGE for e in ends} | {"Y" + e: EDGE for e in ends}
        p.board((-x, 0, z0), (x, THICK, z1), grain="X", r=JOINT, soft=soft, drop="xX")
    # Both panels come from one flitch, so the figure runs on from the lower to the upper one. The seam is in the middle.
    u, v = .30 + .60 * pair, p.rng.uniform(0, 12)
    for x0, x1, z0, z1 in openings():
        path = [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]
        for y, deep in ((0, 1), (THICK, -1)):
            p.sweep(path, STICK, True, 1, y=y, deep=deep)
        a, b, c, d = x0 + STICKING, x1 - STICKING, z0 + STICKING, z1 - STICKING
        for y, q, k in ((SUNK, [(a, c), (b, c), (b, d), (a, d)], 0), (THICK - SUNK, [(b, c), (a, c), (a, d), (b, d)], 0 if pair else .6)):
            sign = 1 if y == SUNK else -1
            p.face([(m, y, n) for m, n in q], [(sign * m + u + (k if pair == 0 else -.6 * (sign < 0)), n + v) for m, n in q], "walnut_veneer")
    return p


def inlay():
    """The brass bead between panel and moulding, both faces."""
    p = Part(6)
    for x0, x1, z0, z1 in openings():
        for y, deep in ((0, 1), (THICK, -1)):
            p.sweep([(x0, z0), (x1, z0), (x1, z1), (x0, z1)], BEAD, True, 1, y=y, deep=deep, mat="brass_aged", wood=False)
    return p


# ---------------------------------------------------------------- fittings
ROSE = [(.0270, -.0002), (.0270, .0030), (.0268, .0036), (.0262, .0040), (.0225, .0046), (.0220, .0043), (.0214, .0043), (.0209, .0048), (.0165, .0064), (.0130, .0084),
        (.0117, .0102), (.0115, .0128), (.0109, .0134), (.0098, .0136)]


def lever(p, h, face, out):
    """One lever with its rose. h: the side the hinges are on, which is where the lever points; out: -1 corridor face, 1 room face."""
    c = Vector((-h * (LW / 2 - BACKSET), face, LEVER_Z))
    axis = Vector((0, out, 0))
    p.turned(ROSE, c, axis, n=44)
    reach, bend, length = .0505, .0165, .1180
    st = []
    along = Vector((h, 0, 0))
    up = Vector((0, 0, 1))
    for d, r in ((.0120, .0089), (.0160, .0086), (.0240, .0084), (reach - bend, .0085)):
        st.append((c + axis * d, axis, up, r, r))
    n = 7
    for i in range(1, n + 1):
        a = math.pi / 2 * i / n
        q = c + axis * (reach - bend + bend * math.sin(a)) + along * (bend - bend * math.cos(a))
        k = i / n
        st.append((q, axis * math.cos(a) + along * math.sin(a), up, .0085 + .0012 * k, .0085 - .0018 * k))
    # The grip: a flat oval that swells under the fingers, dips a little and leans back to the door at its tip
    for i in range(1, 10):
        k = i / 9
        s = bend + (length - bend - .009) * k
        swell = math.sin(math.pi * min(1, k * 1.05)) ** 1.0
        dip, back = -.0022 * math.sin(math.pi * k), -.0050 * max(0, k - .45) ** 2 / .3025
        q = c + axis * (reach + back) + along * s + up * dip
        t = along + up * (-.0022 * math.pi * math.cos(math.pi * k) / length) + axis * (-.0100 * max(0, k - .45) / .3025 / length)
        st.append((q, t, up, .0097 + .0016 * swell - .0002 * k, .0067 + .0008 * swell - .0006 * k))
    q0, t0, _, a0, b0 = st[-1]
    t0 = Vector(t0).normalized()
    for ang in (14, 28, 42, 56, 69, 80, 88):                                    # the tip is a full, soft round
        a = math.radians(ang)
        st.append((q0 + t0 * (.0092 * math.sin(a)), t0, up, a0 * math.cos(a) ** .9, b0 * math.cos(a) ** .9))
    st.append((q0 + t0 * .0092, t0, up, 2e-5, 2e-5))
    p.bar(st, n=20)


READER_RING = [(.0230, -.0002), (.0230, .0026), (.0228, .0032), (.0222, .0036), (.0206, .0036), (.0201, .0033), (.0199, .0027), (.0199, .0012)]
READER_GLASS = [(.0200, .0016), (.0193, .0022), (.0186, .0024), (.0100, .0025), (0, .0025)]
TURN = [(.0230, -.0002), (.0230, .0026), (.0228, .0032), (.0222, .0036), (.0150, .0044), (.0120, .0050), (0, .0050)]
SPY_RING = [(.0088, -.0002), (.0088, .0012), (.0085, .0017), (.0079, .0019), (.0062, .0019), (.0057, .0015), (.0055, .0006)]
SPY_GLASS = [(.0056, .0004), (.0046, .0012), (.0030, .0017), (.0014, .0019), (0, .0020)]


def handles(h):
    """All bare brass that is fixed to the leaf. Returns (brass, other fittings)."""
    m, o = Part(7), Part(8)
    x = -h * (LW / 2 - BACKSET)
    lever(m, h, 0, -1)
    lever(m, h, THICK, 1)
    front, back = (0, -1, 0), (0, 1, 0)
    m.turned(READER_RING, (x, 0, READER_Z), front, n=40)
    o.turned(READER_GLASS, (x, 0, READER_Z), front, n=36, mat="door_glass")
    # The mark that says "hold your card here": three small arcs, printed on the glass
    for r in (.0022, .0045, .0068):
        rows = [[(x - .0036 + q * math.cos(a), -.00254, READER_Z + q * math.sin(a)) for a in [math.radians(-42 + 84 * i / 10) for i in range(11)]] for q in (r + .00035, r - .00035)]
        o.grid(rows, [[(c[0], c[2]) for c in row] for row in rows], "door_ink")
    m.turned(SPY_RING, (0, SUNK, SPY_Z), front, n=28)
    o.turned(SPY_GLASS, (0, SUNK, SPY_Z), front, n=20, mat="door_glass")
    # Room side: a turn that locks the door, and a cover over the spy hole
    m.turned(TURN, (x, THICK, READER_Z), back, n=40)
    m.board((x - .0042, THICK + .004, READER_Z - .0150), (x + .0042, THICK + .0185, READER_Z + .0150), mat="brass_aged", r=.0020, seg=2, drop="y")
    m.turned([(.0110, -.0002), (.0110, .0022), (.0106, .0028), (.0098, .0032), (0, .0036)], (0, THICK - SUNK, SPY_Z), back, n=28)
    # Lock plate in the edge, with latch and bolt
    e = -h * LW / 2
    lo, hi = sorted((e, e - h * .0006))
    m.board((lo, THICK / 2 - .011, LEVER_Z - .105), (hi, THICK / 2 + .011, LEVER_Z + .135), mat="brass_aged", r=.0004, seg=1, drop="X" if h < 0 else "x")
    for z0, z1, d in ((LEVER_Z - .012, LEVER_Z + .012, .0100), (READER_Z - .014, READER_Z + .014, .0016)):
        lo, hi = sorted((e, e - h * d))
        m.board((lo, THICK / 2 - .007, z0), (hi, THICK / 2 + .007, z1), mat="brass_aged", r=.0012, drop="X" if h < 0 else "x")
    # A strip that drops to the threshold and keeps out light
    o.board((-LW / 2 + .004, THICK / 2 - .008, LZ0 - .0034), (LW / 2 - .004, THICK / 2 + .008, LZ0 + .001), grain="X", mat="rubber_black", r=.0006, seg=1, drop="Z")
    return m, o


def hinges(h):
    """Hinges and strike plate of a door that stands open. In the axes of the opening; h: the side of the hinges."""
    p = Part(9)
    x, s = h * (HALF + REBATE), -h
    for z in HINGES:
        lo, hi = sorted((x, x + s * .0006))
        p.board((lo, REBATE_Y + .012, z - .051), (hi, DEPTH - .001, z + .051), mat="brass_aged", r=.0004, seg=1)
        pin = (h * (HALF + REBATE - .0062), DEPTH - .0015)
        for k in range(5):
            a, b = z - .051 + k * .0204, z - .051 + (k + 1) * .0204 - .0004
            p.turned([(0, 0), (.0056, 0), (.0062, .0006), (.0062, b - a - .0006), (.0056, b - a), (0, b - a)], (*pin, a), (0, 0, 1), n=14)
        for t, d in ((z + .051, 1), (z - .051, -1)):
            p.turned([(.0050, 0), (.0056, .0012), (.0050, .0030), (.0028, .0042), (0, .0046)], (*pin, t), (0, 0, d), n=14)
    x = -h * (HALF + REBATE)
    y = REBATE_Y + THICK / 2 + .003
    lo, hi = sorted((x, x + h * .0006))
    p.board((lo, y - .012, LEVER_Z - .035), (hi, y + .012, LEVER_Z + .155), mat="brass_aged", r=.0004, seg=1)
    return p


def strike_holes(h):
    """The dark mouths in the strike plate."""
    p = Part(10)
    x, y = -h * (HALF + REBATE - .0007), REBATE_Y + THICK / 2 + .003
    for z0, z1 in ((LEVER_Z - .014, LEVER_Z + .014), (READER_Z - .016, READER_Z + .016)):
        q = [(x, y - .008, z0), (x, y + .008, z0), (x, y + .008, z1), (x, y - .008, z1)]
        q = q if h > 0 else q[::-1]
        p.face(q, [(c[1], c[2]) for c in q], "rubber_black")
    return p


PLATE_AT = (0, SUNK, PLATE_Z)
assert PLATE[2] < SUNK and FACE_Y > 0
