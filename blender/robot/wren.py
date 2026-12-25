"""Wren's shape. build(style) returns every part as {name: Geo}; nothing here touches the scene.

Axes: x forward, y left, z up, metres, origin on the floor midway between the driven wheels.
Sizes and sensor positions come from tools/layout.py. The side outline is the owner's drawing at three times its size.
"""
import json
import math
import subprocess
from pathlib import Path

import numpy as np

from shapes import (Geo, Loop, Plane, Wrap, fill, inlay, knots, lathe, loft, panel, rect, round_path, smooth, swap, text, tube, tunnel, unit)

ROOT = Path(__file__).resolve().parents[2]
R = json.loads(subprocess.run(["python3", "-c", "import sys, json; sys.path.insert(0, 'tools'); from layout import load, derive; "
                               "d = derive(load()); print(json.dumps(dict(d['robot'], rooms=sorted(d['rooms']))))"],
                              cwd=ROOT, capture_output=True, text=True, check=True).stdout)

HL, HW, H, TOP = R["length"] / 2, R["width"] / 2, R["body_height"], R["total_height"]
SCAN, CAM_X, CAM_Z = R["lidar_height"], R["camera_forward"], R["camera_height"]
# Second camera, behind the same glass: position, tilt below the horizon, and the angles it sees.
CONTACT = dict(y=0.060, length=0.050, width=0.014, clear=0.006)     # charging shoes underneath, centred on x = 0
DEPTH = dict(x=0.145, z=0.510, tilt=20.0, hfov=87.0, vfov=61.0)
SLOT = (SCAN - 0.012, SCAN + 0.012)          # opening in the turret for the LiDAR

WHEEL = dict(radius=0.075, width=0.034, y=0.179)
CASTER = dict(radius=0.030, x=0.205)

# Main lines
Z0 = 0.2125                                  # underside of the body
FRONT, BACK = 0.2124, -0.212                 # front face as drawn; back wall
TAIL = -0.225                                # the roof reaches past the back wall
THICK = 0.027                                # front and roof shell
SIDE = 0.162                                 # half width of the cabinet
GAP = 0.0013                                 # panel gap

LETTERS = "/usr/share/fonts/opentype/linux-libertine/LinLibertine_DR.otf"


class Hoop:
    """The front and the roof are one bent sheet: up the front, back over the screen, along the roof.

    u is the length along the sheet from its lower front edge, y is across. The centreline is the drawing's outline."""

    def __init__(self):
        rake = 0.65                                            # x lost per metre of height on the screen
        knee = (FRONT, CAM_Z - (FRONT - 0.199) / rake)
        roof = (0.199 - rake * (H - CAM_Z), H)
        p, _ = round_path([(FRONT, Z0 - 0.06), knee, roof, (TAIL - 0.06, H)], [0, 0.092, 0.088, 0], arc=40, step=0.001)
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
        u = np.arange(0, s[-1], 0.001)
        p = np.stack([np.interp(u, s, p[:, k]) for k in (0, 1)], 1)
        w = np.exp(-0.5 * (np.arange(-24, 25) / 7.0) ** 2); w /= w.sum()       # no sudden change of curvature
        q = np.stack([np.convolve(p[:, k], w, "valid") for k in (0, 1)], 1)
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
        self.p, self.s = q, s
        self.s = s - float(np.interp(Z0, q[:200, 1], s[:200]))
        self.end = float(np.interp(-TAIL, -q[-400:, 0], self.s[-400:]))
        t = unit(np.gradient(q, axis=0))
        self.n = np.stack([t[:, 1], -t[:, 0]], 1)
        self.u_roof = self.at_x(0.075)

    def at_z(self, z):
        k = int(np.argmax(self.p[:, 1] > H - 1e-4))
        return float(np.interp(z, self.p[:k, 1], self.s[:k]))

    def at_x(self, x):
        k = int(np.argmax(self.p[:, 1] > 0.5))
        return float(np.interp(-x, -self.p[k:, 0], self.s[k:]))

    def crown(self, u):
        """How far the edges fall back from the centreline."""
        return knots(u, [self.at_z(0.50), self.u_roof], [0.0085, 0.0016])

    def __call__(self, q, d=0.0):
        q = np.atleast_2d(q)
        u, y = q[:, 0], q[:, 1]
        p = np.stack([np.interp(u, self.s, self.p[:, k]) for k in (0, 1)], 1)
        n = unit(np.stack([np.interp(u, self.s, self.n[:, k]) for k in (0, 1)], 1))
        c = self.crown(u)
        h = d - c * (y / 0.165) ** 2
        pos = np.column_stack([p[:, 0] + n[:, 0] * h, y, p[:, 1] + n[:, 1] * h])
        return pos, unit(np.column_stack([n[:, 0], 2 * c * y / 0.165 ** 2, n[:, 1]]))


class Outline:
    """Closed outline given as many points; insets are taken along its own normals. For shapes that follow another part."""

    def __init__(self, p, soften=2):
        p = np.asarray(p, float)
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(np.vstack([p, p[:1]]), axis=0), axis=1))])
        n = int(s[-1] / 0.001)
        q = np.stack([np.interp(np.arange(n) * s[-1] / n, s, np.append(p[:, k], p[0, k])) for k in (0, 1)], 1)
        for _ in range(soften * 2):
            q = 0.25 * np.roll(q, 1, 0) + 0.5 * q + 0.25 * np.roll(q, -1, 0)
        if 0.5 * np.sum(q[:, 0] * np.roll(q[:, 1], -1) - np.roll(q[:, 0], -1) * q[:, 1]) < 0:
            q = q[::-1]
        t = unit(np.roll(q, -1, 0) - np.roll(q, 1, 0))
        turn = np.abs(np.arcsin(np.clip(np.roll(t, 2, 0)[:, 0] * np.roll(t, -2, 0)[:, 1] - np.roll(t, 2, 0)[:, 1] * np.roll(t, -2, 0)[:, 0], -1, 1)))
        # keep every point in the corners, few along the straights
        keep, last, acc = [], -99, 0.0
        for i in range(n):
            acc += turn[i]
            if acc > 0.25 or i - last >= 14:
                keep.append(i); last = i; acc = 0.0
        self.q, self.t = q[keep], t[keep]

    def pts(self, inset=0.0):
        return self.q + np.stack([-self.t[:, 1], self.t[:, 0]], 1) * inset


hoop = Hoop()


RIM = 0.1555          # top of the skirt; the tyres reach 0.150 and stay under it


def arch(x, y, z, W, h=0.022):
    """The skirt lifts a little over each driven wheel."""
    side = np.abs(y) > W * 0.9
    lift = h * smooth(1 - np.abs(x) / 0.118)
    return z + side * lift * float(knots(np.array([z]), [0.082, 0.146], [1.0, 0.0])[0])


def plan(L, W, z, lift=True):
    """Outline of the base seen from above: gently bowed ends, rounded corners, straight sides."""
    b = float(knots(np.array([L]), [0.205, 0.240, 0.267], [0.0085, 0.016, 0.024])[0])
    r = float(knots(np.array([L]), [0.205, 0.240, 0.267], [0.022, 0.040, 0.052])[0])
    rho = (W * W + b * b) / (2 * b)
    c0 = L - rho
    cx, cy = c0 + math.sqrt((rho - r) ** 2 - (W - r) ** 2), W - r
    phi = math.atan2(cy, cx - c0)
    a = np.linspace(-phi, phi, 17)
    front = np.stack([c0 + rho * np.cos(a), rho * np.sin(a)], 1)
    f = np.linspace(phi, math.pi / 2, 8)[1:]
    corner = np.stack([cx + r * np.cos(f), cy + r * np.sin(f)], 1)
    xs = np.concatenate([[0.1185], np.linspace(0.104, 0, 13)[:-1]])
    half = np.vstack([front, corner, np.stack([xs, np.full(len(xs), W)], 1), [[0, W]]])
    side_back = np.stack([-xs[::-1], np.full(len(xs), W)], 1)
    back = np.vstack([side_back, corner[::-1] * [-1, 1], (front * [-1, 1])[::-1], corner * [-1, -1],
                      np.stack([-xs, np.full(len(xs), -W)], 1), [[0, -W]], np.stack([xs[::-1], np.full(len(xs), -W)], 1),
                      corner[::-1] * [1, -1]])
    p = np.vstack([half, back])
    zz = arch(p[:, 0], p[:, 1], z, W) if lift else np.full(len(p), z)
    return np.column_stack([p, np.broadcast_to(zz, len(p))])


# ------------------------------------------------------------------ small parts

def screw(geo, surf, at, r=0.0032, angle=0.6, mat="metal_brass"):
    """Slotted countersunk screw, set flush in a surface."""
    p, n = surf(np.array([at]), 0.0)
    ex = unit(surf(np.array([at]) + [1e-4, 0], 0.0)[0] - p)[0]
    n = n[0]; ey = np.cross(n, ex)
    g = Geo()
    lathe(g, [(r, -0.0006), (r, 0.0004), (0.0, 0.0006)], [0, 0.0003, 0], mat, n=16, arc=2)
    c, s = math.cos(angle), math.sin(angle)
    panel(g, Plane((0, 0, 0.00062), (c, s, 0), (-s, c, 0)), rect(-r * 0.86, r * 0.86, -r * 0.13, r * 0.13, 1e-4, arc=1, step=1), fillet=5e-5,
          depth=0.0002, grid=None, seg=1, mat="dark")
    return geo.merge(g, matrix=np.stack([ex, ey, n], 1), offset=p[0])


def stitches(geo, surf, loop, inset, mat="thread", pitch=0.0062, length=0.0042, lift=0.0):
    """Saddle stitching: short raised threads that follow an outline."""
    p = loop.pts(inset)
    p = np.vstack([p, p[:1]])
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
    n = int(s[-1] / pitch)
    at = lambda v: np.stack([np.interp(v, s, p[:, k]) for k in (0, 1)], 1)
    for i in range(n):
        m = (i + 0.5) * s[-1] / n
        e = at(np.array([m - length / 2, m + length / 2]))
        d = unit(e[1] - e[0]); w = np.array([-d[1], d[0]]) * 0.00045
        q = np.array([e[0], e[0] + d * 0.0008 + w, e[1] - d * 0.0008 + w, e[1], e[1] - d * 0.0008 - w, e[0] + d * 0.0008 - w])
        c = surf(np.array([(e[0] + e[1]) / 2]), lift + 0.0005)
        base, nn = surf(q, lift + 0.00005)
        out = base - c[0]
        geo.add(np.vstack([base, c[0]]), np.vstack([unit(nn + 0.8 * unit(out)), c[1]]), np.zeros((7, 2)),
                [(j, (j + 1) % 6, 6) for j in range(6)], mat)
    return geo


def rail(metal, x0, x1, y, z, posts, foot, r=0.0026):
    """Low brass rail between two walls, on turned posts."""
    tube(metal, [(x0 + 0.001, y, z), (x1 - 0.001, y, z)], r, "metal_brass", n=12, caps=False)
    for x, sg in ((x0, 1), (x1, -1)):
        g = Geo()
        lathe(g, [(0.0074, 0), (0.0074, 0.0016), (0.0042, 0.0034), (0.0026, 0.0060)], [0, 0.0007, 0.001, 0], "metal_brass", n=20, arc=2)
        m = np.array([[0, 0, sg], [0, 1, 0], [-sg, 0, 0]], float)
        metal.merge(g, matrix=m, offset=(x, y, z))
    for x in posts:
        lathe(metal, [(0.0052, 0), (0.0052, 0.0014), (0.0019, 0.0032), (0.0019, z - foot - 0.0046), (0.0036, z - foot - 0.0030),
                      (0.0036, z - foot + 0.0022), (0.0, z - foot + 0.0040)], [0, 0.0006, 0.001, 0.001, 0.0012, 0.0014, 0],
              "metal_brass", n=14, arc=2, centre=(x, y, foot))


# ------------------------------------------------------------------ the robot

STYLES = {
    "stereo": dict(glass="dial", shell="ivory", cabinet="ivory", roof="walnut", skirt="tambour", turret="knurl"),
    "valise": dict(glass="slot", shell="ivory", cabinet="leather", roof="leather", skirt="leather_dark", turret="leather"),
    "coach": dict(glass="screen", shell="ivory", cabinet="open", roof="ivory", skirt="green", turret="lantern"),
}

BAY = dict(x0=-0.165, x1=0.146, z0=0.2165, z1=0.5190, wall=0.0068)


def bay_loop(inset_top=0.0):
    """Opening in the side, seen from the side: upright at the back, raked at the front like the screen."""
    d = 0.0365 + THICK + 0.0085 - 0.027                    # keeps the front cheek the same width along the rake
    x_at = lambda z: 0.199 - 0.65 * (z - CAM_Z) - 1.193 * (d + 0.012)
    z_knee = CAM_Z + (0.199 - 1.193 * (d + 0.012) - BAY["x1"]) / 0.65
    return Loop([(BAY["x0"], BAY["z0"]), (BAY["x1"], BAY["z0"]), (BAY["x1"], z_knee), (x_at(BAY["z1"]), BAY["z1"]), (BAY["x0"], BAY["z1"])],
                [0.012, 0.012, 0.05, 0.026, 0.012], step=0.02, arc=6)


def build(style="stereo", film=False):
    S = STYLES[style]
    P = {k: Geo() for k in ("body", "metal_body", "glass", "wheel", "metal_wheel", "caster", "turret", "metal_turret", "light_band")}
    body, metal, glass = P["body"], P["metal_body"], P["glass"]
    U = hoop

    # ---- shell: front, screen and roof in one bent sheet
    w0, w1 = 0.1662, 0.1712
    ua, ub = U.at_z(0.44), U.u_roof
    outer = Loop([(0.0, -w0), (ua, -w0), (ub, -w1), (U.end, -w1), (U.end, w1), (ub, w1), (ua, w0), (0.0, w0)],
                 [0.003, 0.5, 0.5, 0.036, 0.036, 0.5, 0.5, 0.003], step=0.013, arc=9)
    if S["glass"] == "dial":
        pane = rect(U.at_z(0.4055), U.at_z(0.5300), -0.140, 0.140, 0.020, step=0.012, arc=7)
    elif S["glass"] == "slot":
        pane = rect(U.at_z(0.4180), U.at_z(0.5245), -0.128, 0.128, 0.052, step=0.012, arc=12)
    else:
        pane = Loop([(U.at_z(0.385), -0.145), (U.at_x(0.088), -0.145), (U.at_x(0.088), 0.145), (U.at_z(0.385), 0.145)],
                    [0.048, 0.016, 0.016, 0.048], step=0.012, arc=9)
    top = rect(U.at_x(0.083), U.at_x(-0.199), -0.1455, 0.1455, 0.0215, step=0.014, arc=7)
    thick = 0.018 if S["cabinet"] == "open" else THICK
    holes = [Shift(pane, -0.0030)] + ([Shift(top, -0.0024)] if S["roof"] != "ivory" else [])
    panel(body, U, outer, holes, fillet=0.0105 if S["cabinet"] != "open" else 0.008, depth=thick, grid=(0.014, 0.026), mat=S["shell"], seg=5,
          back=True, back_fillet=0.006)
    inlay(metal, U, pane, -0.0027, -0.0002, height=0.0007, depth=0.005)
    panel(glass, U, pane, fillet=0.0008, depth=0.003, grid=(0.012, 0.02), mat="smoked_glass", seg=2)
    # what lies behind the glass
    panel(body, U, Shift(pane, -0.002), fillet=0.0005, depth=0.004, grid=(0.014, 0.03), mat="dark", lift=-0.0142, seg=1)
    lenses(body)
    if S["glass"] == "dial":
        dial(body, U)

    if S["roof"] != "ivory":
        panel(body, U, top, fillet=0.0009, depth=0.004, grid=(0.016, 0.03), mat=S["roof"], lift=-0.0009, seg=2, uv=swap)
        inlay(metal, U, top, -0.0021, -0.0003, height=0.0002, depth=0.005)

    # ---- cabinet: two sides and a wrapped back
    right = Plane((0, -SIDE, 0), (1, 0, 0), (0, 0, 1))
    bay = bay_loop()
    seam = BACK + 0.0215
    hug = U(np.stack([np.linspace(0.0015, U.at_x(seam), 160), np.full(160, SIDE)], 1), -(thick + 0.0015))[0][:, [0, 2]]
    cab = S["cabinet"]
    if cab != "open":
        side, brass = Geo(), Geo()
        frame = Outline(np.vstack([hug, [(seam, hug[-1, 1]), (seam, Z0), (hug[0, 0], Z0)]]))
        panel(side, right, frame, [bay], fillet=0.0018, depth=0.012, grid=0.03, mat=cab)
        if cab == "leather":
            stitches(side, right, frame, 0.0065)
            stitches(side, right, bay, -0.0055)
        lining(side, brass, right, bay)
        for at in ((seam + 0.0120, 0.2290), (seam + 0.0120, 0.5080), (0.1590, 0.2290)):
            screw(brass, right, at, angle=at[0] * 40 + at[1] * 9)
        for g, k in ((side, "body"), (brass, "metal_body")):
            P[k].merge(g); P[k].merge(g, mirror_y=True)
        back_wall(body, metal, seam, cab, H - thick - 0.0015)
    else:
        coach_frame(body, metal, right, hug, thick)
    interior(body, metal, bay, cab == "open")

    # ---- base
    base(P, S)
    turret(P, S)
    wheel(P)
    caster(P["caster"])
    lettering(body, S)
    body.merge(metal.take("dark"))                          # screw slots: only brass stays in the metal parts
    metal.tidy()
    return P


class Shift:
    """The same outline, moved in or out by a fixed amount."""

    def __init__(self, loop, by):
        self.loop, self.by = loop, by

    def pts(self, inset=0.0):
        return self.loop.pts(self.by + inset)


def lining(side, brass, right, bay):
    """Brass line, then the edge of the walnut boards."""
    inlay(brass, right, bay, 0.0003, 0.0021, height=0.0003, depth=0.004)
    inlay(side, right, bay, 0.0023, BAY["wall"], height=-0.0006, mat="walnut_solid", depth=0.003)


def interior(body, metal, bay, open_back):
    w, y1 = BAY["wall"], SIDE - 0.0010
    x0, x1, z0 = BAY["x0"] + w, BAY["x1"] - w, BAY["z0"] + w
    tunnel(body, bay, w, -y1, y1, "walnut", rows=2)
    # leather on the floor, half shelf on the right with its own leather
    zf = z0 + 0.0025
    m = rect(x0 + 0.005, x1 - 0.005, -0.1555, 0.1555, 0.008, step=0.03, arc=4)
    up = Plane((0, 0, zf), (1, 0, 0), (0, 1, 0))
    panel(body, up, m, fillet=0.0011, depth=0.0026, grid=0.04, mat="leather", seg=2)
    stitches(body, up, m, 0.0055)
    zs, t = 0.3700, 0.0130
    ya, yb = -0.1535, -0.0040
    lp = rect(x0 + 0.0006, x1 - 0.0006, ya, yb, 0.0012, step=0.05, arc=2)
    panel(body, Plane((0, 0, zs), (1, 0, 0), (0, 1, 0)), lp, fillet=0.0010, depth=t, grid=None, mat="walnut", seg=2, back=True, back_fillet=0.001,
          uv=swap)
    m2 = rect(x0 + 0.006, x1 - 0.006, ya + 0.010, yb - 0.006, 0.007, step=0.03, arc=4)
    sp = Plane((0, 0, zs + 0.0014), (1, 0, 0), (0, 1, 0))
    panel(body, sp, m2, fillet=0.0008, depth=0.0014, grid=None, mat="leather", seg=2)
    stitches(body, sp, m2, 0.0050)
    for y, sg in ((ya, -1), (yb, 1)):                       # brass nosing on both long edges
        e = Plane((0, y + sg * 0.0011, zs - t / 2), (sg * -1, 0, 0), (0, 0, 1))
        lo, hi = sorted((-sg * (x0 + 0.0012), -sg * (x1 - 0.0012)))
        panel(metal, e, rect(lo, hi, -t / 2 + 0.0004, t / 2 - 0.0002, 0.0008, step=1, arc=2), fillet=0.0006, depth=0.0015, grid=None,
              mat="metal_brass", seg=2)
    for x, sg in ((x0, 1), (x1, -1)):                       # shelf supports
        for y in (-0.125, -0.035):
            g = Geo()
            lathe(g, [(0.0058, 0), (0.0058, 0.0018), (0.0030, 0.0030), (0.0030, 0.0100), (0, 0.0106)], [0, 0.0006, 0.0008, 0.0008, 0],
                  "metal_brass", n=14, arc=2)
            metal.merge(g, matrix=np.array([[0, 0, sg], [0, 1, 0], [-sg, 0, 0]], float), offset=(x, y, zs - t - 0.0034))
    for y in (-0.1500, 0.1500):
        rail(metal, x0, x1, y, zf + 0.030, (x0 + (x1 - x0) / 3, x0 + (x1 - x0) * 2 / 3), zf)
    rail(metal, x0, x1, ya + 0.0050, zs + 0.0190, (x0 + (x1 - x0) / 2,), zs)


def lenses(body):
    """The two cameras. Everything here stays behind both lens centres, so neither can see the other."""
    g = Geo()
    lathe(g, [(0.0082, -0.0100), (0.0082, -0.0008), (0.0062, -0.0008), (0.0055, -0.0022)], [0, 0.0006, 0.0004, 0], "dark_metal", n=28, arc=2)
    lathe(g, [(0.0056, -0.0022), (0.0040, -0.0012), (0.0, -0.0008)], [0, 0.006, 0], "lens", n=24, arc=3)
    m = np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0]], float)
    body.merge(g, matrix=m, offset=(CAM_X, 0, CAM_Z))
    a = math.radians(DEPTH["tilt"])
    fwd, side, up = np.array([math.cos(a), 0, -math.sin(a)]), np.array([0, 1.0, 0]), np.array([math.sin(a), 0, math.cos(a)])
    m = np.stack([side, up, fwd], 1)
    d = Geo()
    face = Plane((0, 0, -0.0016), (1, 0, 0), (0, 1, 0))
    panel(d, face, rect(-0.036, 0.036, -0.0085, 0.0085, 0.008, step=0.05, arc=5), fillet=0.001, depth=0.008, grid=None, mat="dark_metal", seg=2)
    for x, r in ((-0.0250, 0.0046), (0.0, 0.0046), (0.0140, 0.0030), (0.0250, 0.0046)):
        lathe(d, [(r, -0.0016), (r, -0.0012), (r * 0.8, -0.0012)], [0, 0, 0], "dark", n=16, arc=1, centre=(x, 0, 0))
        lathe(d, [(r * 0.8, -0.0014), (r * 0.5, -0.0010), (0, -0.0008)], [0, 0.004, 0], "lens", n=16, arc=2, centre=(x, 0, 0))
    body.merge(d, matrix=m, offset=(DEPTH["x"], 0, DEPTH["z"]))


def dial(body, U):
    """A tuning scale printed under the lower edge of the glass: the hotel's rooms instead of radio stations."""
    rooms = R["rooms"]
    pitch = 0.0290
    low = Turned(U)
    def mark(y0, y1, z0, z1, parts=1):
        ys = np.linspace(y0, y1, parts + 1)
        p, n = low(np.array([(y, U.at_z(z0) + e) for e in (0, z1 - z0) for y in ys]), -0.0034)
        k = parts + 1
        body.add(p, n, np.zeros((len(p), 2)), [(j, j + 1, k + j + 1, k + j) for j in range(parts)], "print")
    first = -(len(rooms) - 1) / 2 * pitch
    mark(first - 0.4 * pitch, -first + 0.4 * pitch, 0.41255, 0.41290, 24)
    for i in range(-2, 5 * len(rooms) - 2):                 # a tall tick under every number
        y = first + i * pitch / 5
        mark(y - 0.00014, y + 0.00014, 0.4129, 0.4129 + (0.0029 if i % 5 == 0 else 0.0017))
    for i, n in enumerate(rooms):
        y = (i - (len(rooms) - 1) / 2) * pitch
        text(body, low, str(n), 0.0078, (y, U.at_z(0.4212)), "print", LETTERS, raised=0.0001, resolution=2)


class Turned:
    """The shell's surface with its coordinates swapped, so that lettering reads from the front: right is -> +y."""

    def __init__(self, surf):
        self.surf = surf

    def __call__(self, q, d=0.0):
        q = np.atleast_2d(q)
        return self.surf(np.stack([q[:, 1], q[:, 0]], 1), d)


def back_wall(body, metal, seam, mat, top):
    r = 0.0215
    a = np.linspace(0, math.pi / 2, 40)[1:]
    corner = np.stack([seam - r * np.sin(a), SIDE - r + r * np.cos(a)], 1)
    ys = np.linspace(SIDE - r, -(SIDE - r), 24)[1:-1]
    path = np.vstack([[seam - 0.0004, SIDE], corner, np.stack([np.full(len(ys), BACK), ys], 1), corner[::-1] * [1, -1], [seam - 0.0004, -SIDE]])
    w = Wrap(path)
    mid = w.length / 2
    whole = rect(GAP, w.length - GAP, Z0, top, 0.002, step=0.012, arc=2)
    door = rect(mid - 0.1080, mid + 0.1080, 0.2460, 0.4920, 0.013, step=0.03, arc=6)
    grid = (0.0048, 0.045)
    panel(body, w, whole, [door], fillet=0.0016, depth=0.010, grid=grid, mat=mat)
    slots = []
    for row in range(2):
        for i in range(15):
            s = mid + (i - 7) * 0.0110
            slots.append(rect(s - 0.0016, s + 0.0016, 0.2700 + row * 0.0290, 0.2700 + row * 0.0290 + 0.0230, 0.00155, step=1, arc=2))
    panel(body, w, Shift(door, GAP), slots, fillet=0.0012, depth=0.006, grid=0.05, mat=mat, seg=2)
    if mat == "leather":
        stitches(body, w, whole, 0.0065)
        stitches(body, w, door, 0.0070)
    panel(body, w, Shift(door, -0.004), fillet=0.0005, depth=0.002, grid=None, mat="dark", lift=-0.0075, seg=1)
    # lock, and hinges on the other side
    g = Geo()
    lathe(g, [(0.0088, -0.001), (0.0088, 0.0008), (0.0062, 0.0014), (0.0060, 0.0008), (0.0, 0.0010)], [0, 0.0005, 0.0004, 0.0003, 0], "metal_brass", n=28, arc=2)
    panel(g, Plane((0, 0, 0.00105), (1, 0, 0), (0, 1, 0)), rect(-0.0006, 0.0006, -0.0026, 0.0026, 0.0002, step=1, arc=1), fillet=5e-5, depth=2e-4, grid=None, mat="dark", seg=1)
    m = np.array([[0, 0, -1], [-1, 0, 0], [0, 1, 0]], float)
    metal.merge(g, matrix=m, offset=(BACK, -0.0925, 0.4000))
    for z in (0.2850, 0.4530):
        tube(metal, [(BACK - 0.0010, 0.1087, z - 0.014), (BACK - 0.0010, 0.1087, z), (BACK - 0.0010, 0.1087, z + 0.014)], 0.0026, "metal_brass", n=10)
    # leather pull for the staff
    for sg in (-1, 1):
        g = Geo()
        lathe(g, [(0.0062, 0), (0.0062, 0.0062), (0.0045, 0.0082), (0.0, 0.0086)], [0, 0.0015, 0.002, 0], "metal_brass", n=20, arc=3)
        metal.merge(g, matrix=m, offset=(BACK, sg * 0.0560, 0.5080))
    t = np.linspace(-1, 1, 25)
    bow = np.stack([BACK - 0.0045 - 0.0095 * (1 - t ** 4), t * 0.0600, np.full(25, 0.5080)], 1)
    strap(body, bow, 0.0085, 0.0017, "leather_dark")


def strap(geo, path, half, thick, mat):
    """Flat leather strap standing on edge: `half` up and down, `thick` to each side."""
    p = np.asarray(path, float)
    t = unit(np.gradient(p, axis=0))
    up = np.array([0, 0, 1.0])
    out = unit(np.cross(t, up))
    lp = rect(-half, half, -thick, thick, thick * 0.8, step=0.004, arc=2).pts(0)
    d = unit(np.roll(lp, -1, 0) - np.roll(lp, 1, 0))
    lp, d = np.vstack([lp, lp[:1]]), np.vstack([d, d[:1]])
    V, N, UV = [], [], []
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
    for i in range(len(p)):
        V.append(p[i] + lp[:, :1] * up + lp[:, 1:] * out[i])
        N.append(d[:, 1:] * up - d[:, :1] * out[i])
        UV.append(np.column_stack([np.full(len(lp), s[i]), lp[:, 0]]))
    k = len(lp)
    f = [(i * k + j, i * k + j + 1, (i + 1) * k + j + 1, (i + 1) * k + j) for i in range(len(p) - 1) for j in range(k - 1)]
    geo.add(np.vstack(V), np.vstack(N), np.vstack(UV), f, mat)
    for i, sg in ((0, -1), (-1, 1)):
        geo.add(V[i][:-1], np.repeat((t[i] * sg)[None], k - 1, 0), UV[i][:-1], [tuple(range(k - 1))], mat)


def coach_frame(body, metal, right, hug, thick):
    """Low tub and slim brass posts under a thin roof."""
    sill = 0.2850
    front = 0.1520
    side = Geo()
    f = [p for p in hug if p[1] < 0.500]
    top_x = f[-1][0]
    frame = Outline(np.vstack([f, [(top_x - 0.022, 0.500), (front, 0.415), (front, sill + 0.03), (front - 0.012, sill + 0.006), (front - 0.03, sill),
                                   (BACK + 0.0215, sill), (BACK + 0.0215, Z0), (f[0][0], Z0)]]), soften=6)
    panel(side, right, frame, fillet=0.003, depth=0.010, grid=0.03, mat="ivory", back=True, back_fillet=0.002)
    body.merge(side); body.merge(side, mirror_y=True)
    r = 0.0215
    a = np.linspace(0, math.pi / 2, 10)[1:]
    corner = np.stack([BACK + r - r * np.sin(a), SIDE - r + r * np.cos(a)], 1)
    path = np.vstack([[BACK + r, SIDE], corner, corner[::-1] * [1, -1], [BACK + r, -SIDE]])
    panel(body, Wrap(path), rect(0, Wrap(path).length, Z0, sill, 0.0015, step=0.012, arc=2), fillet=0.003, depth=0.010, grid=(0.006, 0.04), mat="ivory",
          back=True, back_fillet=0.002)
    for x, y in ((-0.196, 0.147), (0.02, 0.154), (-0.196, -0.147), (0.02, -0.154)):
        lathe(metal, [(0.0095, sill), (0.0095, sill + 0.004), (0.0055, sill + 0.009), (0.0050, 0.515), (0.0080, 0.527), (0.0080, H - thick)],
              [0, 0.001, 0.003, 0.003, 0.002, 0], "metal_brass", n=20, arc=3, centre=(x, y, 0))
    for sg in (1, -1):
        tube(metal, [(front - 0.02, sg * 0.154, 0.330), (-0.196, sg * 0.147, 0.330)], 0.0032, "metal_brass", n=10)
    tube(metal, [(-0.196, 0.147, 0.330), (-0.196, -0.147, 0.330)], 0.0032, "metal_brass", n=10)


def base(P, S):
    body, metal = P["body"], P["metal_body"]
    skirt = S["skirt"]
    lp = lambda path, radii, mat, geo=body, **k: loft(geo, path, radii, plan, mat, **k)
    lp([(0.192, 0.146, 0.1985), (0.2235, 0.1765, 0.1985), (0.2370, 0.1930, 0.1668), (0.2370, 0.1930, 0.1622), (0.2230, 0.1850, 0.1612)],
       [0, 0.0045, 0.007, 0.0018, 0], "ivory", arc=3)
    lp([(0.2230, 0.1850, 0.1616), (0.2230, 0.1850, RIM - 0.0004)], [0, 0], "dark")
    if skirt == "tambour":
        lp([(0.2220, 0.1840, RIM), (0.2492, 0.2008, RIM), (0.2498, 0.2014, RIM - 0.0052), (0.2470, 0.1985, RIM - 0.0058)], [0, 0.0014, 0.0012, 0], "walnut_solid", arc=3)
        tambour(body)
    else:
        lp([(0.2220, 0.1840, RIM), (0.2490, 0.2004, RIM), (0.2565, 0.2045, 0.0800), (0.2480, 0.1960, 0.0790)], [0, 0.004, 0.0025, 0],
           {"leather_dark": "leather_dark", "green": "green"}.get(skirt, "ivory"), arc=3)
    if skirt == "green":
        for z, l in ((0.1450, 0.2512), (0.1415, 0.2516)):
            loft(metal, [(l, 0.2006 + (0.145 - z) * 0.1, z), (l + 0.0008, 0.2014 + (0.145 - z) * 0.1, z - 0.0002), (l + 0.0009, 0.2015 + (0.145 - z) * 0.1, z - 0.0012),
                         (l, 0.2007 + (0.145 - z) * 0.1, z - 0.0014)], [0, 0.0002, 0.0002, 0], plan, "metal_brass", arc=1)
    loft(metal, [(0.2500, 0.1980, 0.0802), (0.2590, 0.2060, 0.0800), (0.2592, 0.2062, 0.0772), (0.2500, 0.1980, 0.0768)], [0, 0.0008, 0.0008, 0], plan,
         "metal_brass", arc=2)
    lp([(0.2500, 0.1980, 0.0768), (0.2630, 0.2040, 0.0762), (HL - 0.0002, HW - 0.0002, 0.0690), (HL - 0.0002, HW - 0.0002, 0.0530), (0.2620, 0.2020, 0.0455),
        (0.2520, 0.1960, 0.0455)], [0, 0.004, 0.006, 0.006, 0.003, 0], "rubber", arc=2)
    flat = lambda L, W, z: plan(L, W, z, lift=False)
    loft(body, [(0.2560, 0.1560, 0.0660), (0.2560, 0.1560, 0.0180), (0.2530, 0.1530, 0.0180), (0.2530, 0.1530, 0.0640)], [0, 0.001, 0.001, 0], flat, "dark", arc=1)
    # underside, just above the casters
    q, f = fill(plan(0.2535, 0.1535, 0.0640, lift=False)[:, :2], [], 0.08)
    body.add(np.column_stack([q, np.full(len(q), 0.0640)]), np.repeat([[0, 0, -1.0]], len(q), 0), q, f, "dark")
    # light band under the body; it reaches down to the shoulder, or one could see through Wren below it
    loft(P["light_band"], [(0.2000, 0.1520, 0.1980), (0.2098, 0.1594, 0.2014), (0.2098, 0.1594, 0.2104), (0.2000, 0.1520, 0.2118)], [0, 0.0024, 0.0024, 0], flat,
         "light_band", arc=2)
    # closes the body from below, so no light leaks up into it
    q, f = fill(plan(0.2070, 0.1575, 0.2122, lift=False)[:, :2], [], 0.08)
    body.add(np.column_stack([q, np.full(len(q), 0.2122)]), np.repeat([[0, 0, -1.0]], len(q), 0), q, f, "dark")
    # sprung charging shoes, hidden underneath: they meet the two brass strips in the floor under the dock
    for sg in (-1, 1):
        def shoe(L, W, z, sg=sg):
            a = np.linspace(-math.pi / 2, math.pi / 2, 7)
            end = np.stack([L - W + W * np.cos(a), W * np.sin(a)], 1)
            q = np.vstack([end, -end])
            return np.column_stack([q[:, 0], q[:, 1] + sg * CONTACT["y"], np.full(len(q), z)])
        L, W, low = CONTACT["length"] / 2, CONTACT["width"] / 2, CONTACT["clear"]
        loft(metal, [(L, W, low + 0.007), (L, W, low + 0.0035), (L - 0.0035, W - 0.003, low), (L - 0.0069, 0.0001, low)], [0, 0.001, 0.001, 0], shoe, "metal_brass", arc=1)
        for x in (-0.6 * L, 0.6 * L):
            tube(metal, [(x, sg * CONTACT["y"], low + 0.006), (x, sg * CONTACT["y"], 0.0645)], 0.0032, "metal_brass", n=10)


def tambour(body, slats=122):
    """Upright walnut slats around the base, like the sliding door of a record cabinet. Every slat is its own piece of wood."""
    profile = [(0.0, 0.0024), (0.035, 0.0006), (0.12, 0.00015), (0.30, 0.0), (0.70, 0.0), (0.88, 0.00015), (0.965, 0.0006), (1.0, 0.0024)]
    slope = [2.2, 1.1, 0.16, 0.05, -0.05, -0.16, -1.1, -2.2]
    rows = [(0.2494, 0.2008, RIM - 0.0052), (0.2562, 0.2043, 0.0800)]
    rings = []
    for L, W, z in rows:
        p = plan(L, W, z, lift=False)[:, :2]
        rings.append(np.vstack([p, p[:1]]))
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(rings[0], axis=0), axis=1))])
    place = np.arange(len(s))
    rng = np.random.default_rng(7)
    at = lambda q, u: np.stack([np.interp(np.interp(u % s[-1], s, place), place, q[:, k]) for k in (0, 1)], 1)
    for i in range(slats):
        V, N, UV = [], [], []
        shift = rng.uniform(0, 6, 2)
        for (L, W, z), q in zip(rows, rings):
            u = (i + np.array([a for a, _ in profile])) / slats * s[-1]
            t = unit(at(q, u + 2e-3) - at(q, u - 2e-3))
            out = np.stack([t[:, 1], -t[:, 0]], 1)
            p = at(q, u) - out * np.array([d for _, d in profile])[:, None]
            V.append(np.column_stack([p, arch(p[:, 0], p[:, 1], z, W)]))
            N.append(np.column_stack([out - t * np.array(slope)[:, None], np.full(len(p), 0.07)]))
            UV.append(np.column_stack([u, V[-1][:, 2]]) + shift)
        k = len(profile)
        body.add(np.vstack(V), np.vstack(N), np.vstack(UV), [(j, j + 1, k + j + 1, k + j) for j in range(k - 1)], "walnut_solid")


def turret(P, S):
    """A knob off a good amplifier, cut in two. The LiDAR looks out through the cut, all the way round."""
    t, m = P["turret"], P["metal_turret"]
    lo, hi = SLOT
    zb = H - 0.0014
    if S["turret"] == "knurl":
        lathe(m, [(0.0700, zb), (0.0700, zb + 0.0034), (0.0672, zb + 0.0056), (0.0664, zb + 0.0068)], [0, 0.0014, 0.001, 0], "metal_brass", n=72, arc=3)
        knurl(m, 0.0664, zb + 0.0068, 0.0634, lo - 0.0072)
        lathe(m, [(0.0634, lo - 0.0072), (0.0638, lo - 0.0060), (0.0634, lo), (0.0540, lo - 0.0002)], [0, 0.0006, 0.0014, 0], "metal_brass", n=72, arc=3)
    elif S["turret"] == "leather":
        lathe(m, [(0.0700, zb), (0.0700, zb + 0.0040), (0.0668, zb + 0.0050)], [0, 0.0014, 0], "metal_brass", n=72)
        lathe(t, [(0.0668, zb + 0.0040), (0.0672, zb + 0.008), (0.0630, lo - 0.0045), (0.0620, lo - 0.0040)], [0, 0.002, 0.002, 0], "leather_dark", n=72)
        lathe(m, [(0.0628, lo - 0.0045), (0.0630, lo - 0.0010), (0.0610, lo), (0.0540, lo - 0.0002)], [0, 0.0008, 0.0008, 0], "metal_brass", n=72)
    else:
        lathe(t, [(0.0690, zb), (0.0690, zb + 0.003), (0.0625, lo - 0.006), (0.0600, lo - 0.0050)], [0, 0.002, 0.002, 0], "ivory", n=72)
        lathe(m, [(0.0620, lo - 0.0058), (0.0626, lo - 0.0040), (0.0615, lo), (0.0540, lo - 0.0002)], [0, 0.001, 0.0012, 0], "metal_brass", n=72)
    lathe(t, [(0.0545, lo - 0.0004), (0.0530, lo - 0.0022), (0.0245, lo - 0.0022), (0.0235, lo), (0.0235, hi + 0.0012), (0.0560, hi + 0.0012)],
          [0, 0.0006, 0.001, 0, 0, 0], "dark", n=48, arc=2)
    # cap: brass edge, lacquered top set just below it
    lathe(m, [(0.0550, hi + 0.0014), (0.0560, hi + 0.0004), (0.0612, hi + 0.0004), (0.0608, hi + 0.0026)], [0, 0.0003, 0.0010, 0], "metal_brass", n=72, arc=2)
    if S["turret"] == "knurl":
        knurl(m, 0.0608, hi + 0.0026, 0.0592, TOP - 0.0052)
    else:
        lathe(m, [(0.0608, hi + 0.0026), (0.0592, TOP - 0.0052)], [0, 0], "metal_brass", n=72)
    lathe(m, [(0.0592, TOP - 0.0052), (0.0590, TOP - 0.0022), (0.0548, TOP - 0.0016), (0.0540, TOP - 0.0030)], [0, 0.0016, 0.0008, 0], "metal_brass", n=72, arc=3)
    lathe(t, [(0.0541, TOP - 0.0034), (0.0536, TOP - 0.0016), (0.0300, TOP - 0.0003), (0.0, TOP)], [0, 0.0008, 0.03, 0], "ivory", n=72, arc=3)


def knurl(geo, r0, z0, r1, z1, flutes=56, depth=0.0013):
    """Hollow flutes with a crisp ridge between them, running out just before each end."""
    f = np.array([0.0, 0.25, 0.5, 0.75, 1.0])
    a = ((np.arange(flutes)[:, None] + f) * 2 * math.pi / flutes).ravel()       # both sides of a ridge have their own point
    dip = np.tile(1 - (2 * f - 1) ** 2, flutes)
    lean = np.tile(4 * (2 * f - 1), flutes) * depth * flutes / (2 * math.pi)     # change of radius for each radian
    rad, tan = np.stack([np.cos(a), np.sin(a)], 1), np.stack([-np.sin(a), np.cos(a)], 1)
    V, N, UV = [], [], []
    for t, k in ((0, 0), (0.10, 1), (0.90, 1), (1, 0)):
        r, z = r0 + (r1 - r0) * t, z0 + (z1 - z0) * t
        V.append(np.column_stack([rad * (r - k * depth * dip)[:, None], np.full(len(a), z)]))
        N.append(np.column_stack([unit(rad - tan * (k * lean / r)[:, None]), np.full(len(a), 0.1)]))
        UV.append(np.column_stack([a * r, np.full(len(a), z)]))
    n = len(a)
    faces = [(i * n + 5 * j + k, i * n + 5 * j + k + 1, (i + 1) * n + 5 * j + k + 1, (i + 1) * n + 5 * j + k) for i in range(3) for j in range(flutes) for k in range(4)]
    geo.add(np.vstack(V), np.vstack(N), np.vstack(UV), faces, "metal_brass")


def wheel(P):
    """Driven wheel, centred on its axle. Only the lower part of the tyre shows."""
    g, m = P["wheel"], P["metal_wheel"]
    r, w = WHEEL["radius"], WHEEL["width"] / 2
    lathe(g, [(0.0540, -w + 0.003), (0.0570, -w + 0.0004), (0.0660, -w), (r, -w + 0.0060), (r, -0.0058), (r - 0.0014, -0.0050), (r, -0.0042), (r, 0.0042), (r - 0.0014, 0.0050),
              (r, 0.0058), (r, w - 0.0060), (0.0660, w), (0.0570, w - 0.0004), (0.0540, w - 0.003)],
          [0, 0, 0.004, 0.0055, 0, 0, 0, 0, 0, 0, 0.0055, 0.004, 0, 0], "rubber", n=48, arc=2, axis="y")
    for sg in (1, -1):
        d, b = Geo(), Geo()
        lathe(b, [(0.0548, w - 0.0034), (0.0536, w - 0.0022), (0.0510, w - 0.0024), (0.0500, w - 0.0040)], [0, 0.0006, 0.0006, 0], "metal_brass", n=48, arc=2, axis="y")
        lathe(d, [(0.0505, w - 0.0034), (0.0460, w - 0.0050), (0.0190, w - 0.0085), (0.0, w - 0.0085)], [0, 0.003, 0.004, 0], "dark_metal", n=40, arc=2, axis="y")
        lathe(b, [(0.0160, w - 0.0090), (0.0160, w - 0.0062), (0.0120, w - 0.0040), (0.0, w - 0.0034)], [0, 0.0010, 0.0030, 0], "metal_brass", n=28, arc=2, axis="y")
        g.merge(d, mirror_y=sg < 0); m.merge(b, mirror_y=sg < 0)


def caster(g):
    """Twin-wheel swivel caster; origin on the swivel axis at axle height, wheels trailing slightly."""
    r = CASTER["radius"]
    for y in (-0.0095, 0.0095):
        lathe(g, [(0.0, -0.0065), (0.0220, -0.0065), (r, -0.0040), (r, 0.0040), (0.0220, 0.0065), (0.0, 0.0065)], [0, 0, 0.003, 0.003, 0, 0], "rubber", n=20, arc=1,
              axis="y", centre=(-0.012, y, 0))
    tube(g, [(-0.012, -0.017, 0), (-0.012, 0.0, 0), (-0.012, 0.017, 0)], 0.0035, "dark_metal", n=12)
    lathe(g, [(0.0, 0.0318), (0.0170, 0.0318), (0.0170, 0.0360), (0.0, 0.0360)], [0, 0.001, 0.001, 0], "dark_metal", n=24, arc=2)
    tube(g, [(-0.012, 0, 0), (-0.004, 0, 0.0200), (0, 0, 0.0330)], 0.0026, "dark_metal", n=8)


def lettering(body, S):
    """The hotel's name on the left side, low and towards the back, where it reads from standing height. Filled dark: brass that mirrors
    a pale room cannot be read on ivory."""
    plane = Plane((-0.1280, 0.18475, 0.1827), (-1, 0, 0), unit((0, -0.0165, 0.0317)))
    text(body, plane, "The Solenne", 0.0185, (0, 0), "leather_dark", LETTERS, raised=0.0007, spacing=1.06, resolution=2)
