"""Builds the empty hotel from the floor plan: panelled walls, floors, coffered ceilings, windows and door recesses.

    import shell; shell.build(collection)

Every wall is worked out from the outline in tools/layout.py. The panelling crests stand exactly on the wall line and
everything else sits behind it, so what the robot's LiDAR sees agrees with the collision boxes. Doors, lamps and
furniture are separate props, placed by assemble.py.
"""
import math

import bpy
import numpy as np

import finishes
from design import (CAP, CAP_Z, CASING, CASING_W, CEIL, CEILING, CFG, COFFER, CORNICE, DADO_TOP, FLUTE_DEEP, FLUTE_GAP,
                    FLUTE_PITCH, FLUTE_STEPS, JOINS, LED_D, LED_W, LED_Z, PLAN, PLASTER_D, PROPS, RAIL, RAILING, RECESS_HEAD,
                    ROOM_CORNICE, RUNNER_FROM_LOBBY, RUNNER_FROM_WINDOW, RUNNER_HALF, SKIRTING, SLAB_BEVEL, SLAB_GAP, SLAB_L, STILE, STONE_Z, THRESHOLD, TRAY,
                    WIN_BAR, WIN_FRAME, WIN_GLASS_D, WINDOWS)
from meshkit import Atlas, Builder, Chart, cross2, extrude, rects, ring, sweep

B = CFG["building"]
LOB, COR, WING, ALC = B["lobby"], B["corridor"], B["wing"], B["alcove"]
HALF_DOOR, DEPTH = CFG["doors"]["recess_width"] / 2, CFG["doors"]["recess_depth"]
LAP = 0.006                 # trims cover the edges of what they frame by this much
SPOT_CELL, SPOT_HOLE = 0.060, 0.037

PARTS = {                   # what each part of the shell is made of
    "flutes": "walnut_flute", "joinery": "walnut_solid", "linings": "walnut_veneer", "reveals": "plaster_ivory", "metal_rail": "brass_aged",
    "metal_plates": "brass_aged", "plaster": "plaster_ivory", "ceiling": "plaster_ivory", "stone": "travertine_plain",
    "slabs": "travertine_slabs", "boards": "walnut_solid", "grout": "grout", "light_cove": "light_cove", "glass": "window_glass",
    "dark": "void"}


class Edge:
    """One straight wall of the outline. s runs along it, d into the room, z up."""

    def __init__(self, name, a, b, start):
        self.name, self.a, self.start = name, np.asarray(a, float), start
        v = np.asarray(b, float) - self.a
        self.len = float(np.linalg.norm(v))
        self.t = v / self.len
        self.r = np.array([self.t[1], -self.t[0]])
        self.doors, self.lifts, self.windows, self.holes = [], [], [], []
        self.convex0 = self.convex1 = False

    def xy(self, s, d=0.0):
        return self.a + self.t * s + self.r * d

    def at(self, s, d, z):
        return (*self.xy(s, d), z)

    def s_of(self, x, y):
        return float((np.array([x, y]) - self.a) @ self.t)

    def along(self, value):
        """s for a layout coordinate: x on walls that run east-west, y on the others."""
        k = 0 if abs(self.t[0]) > .5 else 1
        return (value - self.a[k]) * self.t[k]

    def box(self, b, s0, s1, d0, d1, z0, z1, grain="z", **kw):
        p, q = np.array(self.at(s0, d0, z0)), np.array(self.at(s1, d1, z1))
        g = 2 if grain == "z" else (0 if (abs(self.t[0]) > .5) == (grain == "s") else 1)
        b.box(np.minimum(p, q), np.maximum(p, q), grain=g, **kw)


def loop(points, names):
    out, s = [], 0.0
    for i, n in enumerate(names):
        e = Edge(n, points[i], points[(i + 1) % len(points)], s)
        s += e.len
        out.append(e)
    for i, e in enumerate(out):
        e.convex0 = cross2(out[i - 1].t, e.t) > 0
        e.convex1 = cross2(e.t, out[(i + 1) % len(out)].t) > 0
    return out


def main_edges():
    """The public rooms above door height: the outline without its door recesses."""
    x0, x1, xw, xe, xa = LOB["x"][0], LOB["x"][1], WING["x"][0], WING["x"][1], ALC["x"][0]
    n, s = COR["y"][1], COR["y"][0]
    pts = [(x0, LOB["y"][1]), (x1, LOB["y"][1]), (x1, n), (xw, n), (xw, ALC["y"][0]), (xa, ALC["y"][0]), (xa, ALC["y"][1]),
           (xw, ALC["y"][1]), (xw, WING["y"][1]), (xe, WING["y"][1]), (xe, s), (x1, s), (x1, LOB["y"][0]), (x0, LOB["y"][0])]
    E = loop(pts, ["lobby_north", "lobby_east_n", "north", "wing_west", "alcove_south", "alcove", "alcove_north", "wing_west_n",
                   "wing_end", "east", "south", "lobby_east_s", "lobby_south", "west"])
    by = {e.name: e for e in E}
    for r in CFG["rooms"]:
        by[r["wall"]].doors.append((by[r["wall"]].along(r["center"]), r["number"], r["open"]))
    for d in CFG["service_doors"]:
        by[d["wall"]].doors.append((by[d["wall"]].along(d["center"]), d["name"], False))
    lift = JOINS["lift_doors"]
    for p in PROPS["placements"]:
        if p["prop"] == "lift_doors":
            by["west"].lifts.append((by["west"].along(p["at"]["along"]), lift["opening"][0] / 2 + lift["frame_width"],
                                     lift["opening"][1] + lift["frame_width"]))
        if p["prop"] == "niche_sculpture":
            j, e = JOINS["niche_sculpture"], by[p["at"]["wall"]]
            c = e.along(p["at"]["along"])
            e.holes.append((c - j["opening"][0] / 2, c + j["opening"][0] / 2, j["sill_z"], j["sill_z"] + j["opening"][1]))
    for k in ("wing_end", "alcove"):
        by[k].windows.append(dict(WINDOWS[k], s=by[k].along(WINDOWS[k]["along"]), key=k))
    return E


def room_edges(r):
    (x0, x1), (y0, y1) = r["interior"]["x"], r["interior"]["y"]
    E = loop([(x0, y1), (x1, y1), (x1, y0), (x0, y0)], ["n", "e", "s", "w"])
    by = {e.name: e for e in E}
    front = by[{"north": "s", "south": "n", "east": "w"}[r["wall"]]]
    front.doors.append((front.along(r["center"]), r["number"], True))
    key = f"room_{r['number']}_window"
    side = by["w" if r["wall"] == "north" else "s"]
    side.windows.append(dict(WINDOWS[key], s=side.along(WINDOWS[key]["along"]), key=key))
    return E


def chains(edges, spans):
    """Joins wall pieces that meet at corners into continuous paths, so mouldings can be mitred round them.
    spans: for each edge a sorted list of (s0, s1). Returns [(points, closed)]."""
    out = []
    for e, sp in zip(edges, spans):
        for s0, s1 in sp:
            a, b = e.xy(s0), e.xy(s1)
            if out and s0 < 1e-6 and np.allclose(out[-1][-1], a):
                out[-1].append(b)
            else:
                out.append([a, b])
    if len(out) > 1 and np.allclose(out[-1][-1], out[0][0]):
        out[0] = out.pop()[:-1] + out[0]
    return [(c[:-1], True) if np.allclose(c[0], c[-1]) else (c, False) for c in out]


def free(length, blocks):
    """What is left of 0..length once the blocks (s0, s1) are taken out."""
    out, s = [], 0.0
    for a, b in sorted(blocks):
        if a > s + 1e-6:
            out.append((s, a))
        s = max(s, b)
    if s < length - 1e-6:
        out.append((s, length))
    return out


class Shell:
    def __init__(self, coll):
        self.coll, self.b = coll, {}

    def part(self, zone, part):
        key = (zone, part)
        if key not in self.b:
            self.b[key] = Builder(f"{zone}_{part}", finishes.get(PARTS[part]))
        return self.b[key]

    @staticmethod
    def zone(x, y):
        for r in CFG["rooms"]:
            if r["open"] and r["interior"]["x"][0] <= x <= r["interior"]["x"][1] and r["interior"]["y"][0] <= y <= r["interior"]["y"][1]:
                return f"room_{r['number']}"
        if x < LOB["x"][1]:
            return "lobby"
        return "corridor" if x < WING["x"][0] and y < COR["y"][1] + DEPTH + .01 else "wing"

    def zone_of(self, e, s):
        return self.zone(*e.xy(s, 0.01))

    # ------------------------------------------------------------ walls
    def flutes(self, zone, e, s0, s1, z0, z1, lap0, lap1):
        """Rounded reeds side by side. lap: how far the ground runs on past the first and last reed, into a corner."""
        b = self.part(zone, "flutes")
        n = max(1, round((s1 - s0) / FLUTE_PITCH))
        p = (s1 - s0) / n
        pts = [(s0 - lap0, -FLUTE_DEEP)] if lap0 else []
        for i in range(n):
            c, half = s0 + (i + .5) * p, (p - FLUTE_GAP) / 2
            for k in range(FLUTE_STEPS + 1):
                a = math.pi * k / FLUTE_STEPS
                pts.append((c - half * math.cos(a), -FLUTE_DEEP + FLUTE_DEEP * math.sin(a)))
        pts = [(s0 - lap0, -FLUTE_DEEP)] + pts[(1 if lap0 else 0):] + [(s1 + lap1, -FLUTE_DEEP)]
        q = np.array(pts)
        g = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(q, axis=0).T))])
        g *= .15 / (4 * g[-1] / n)                      # four reeds to a stave, so the wood changes between reeds
        du, dv, lo = .15 * b.rng.randrange(60), b.rng.uniform(0, 9), q[0, 0]
        b.grid([[e.at(s, d, z) for s, d in q] for z in (z0, z1)], [[(u + du, z + dv) for u in g] for z in (z0, z1)],
               Chart(q[-1, 0] - lo, z1 - z0), [[(s - lo, z - z0) for s, _ in q] for z in (z0, z1)])

    def dado(self, edges):
        spans = []
        for e in edges:
            blocks = [(c - HALF_DOOR - CASING_W, c + HALF_DOOR + CASING_W) for c, *_ in e.doors]
            blocks += [(c - h, c + h) for c, h, _ in e.lifts]
            blocks += [(w["s"] - w["width"] / 2, w["s"] + w["width"] / 2) for w in e.windows]
            sp = free(e.len, blocks)
            spans.append(sp)
            for s0, s1 in sp:
                a = STILE if s0 == 0 and e.convex0 else .004 if s0 == 0 else .002
                c = STILE if s1 == e.len and e.convex1 else .004 if s1 == e.len else .002
                la = 0.0 if a == STILE else .014 if s0 == 0 else .002
                lc = 0.0 if c == STILE else .014 if s1 == e.len else .002
                for u, v, f, g in self._cut(s0 + a, s1 - c, la, lc):
                    self.flutes(self.zone_of(e, (u + v) / 2), e, u, v, .112, CAP_Z + .002, f, g)
            for w in e.windows:                         # panelling under a window that starts above the skirting
                if w["sill"] > .3:
                    s0, s1 = w["s"] - w["width"] / 2, w["s"] + w["width"] / 2
                    self.flutes(self.zone_of(e, w["s"]), e, s0, s1, .112, w["sill"] + .002, 0, 0)
        for i, e in enumerate(edges):                   # plain posts on outside corners
            if not e.convex0:
                continue
            q, V, R = edges[i - 1], e.a, .004
            c = V - q.t * R - q.r * R
            arc = [c + R * (q.r * math.cos(k) + e.r * math.sin(k)) for k in np.linspace(0, math.pi / 2, 5)]
            side = lambda t, r, sign: [V + sign * t * STILE - r * FLUTE_DEEP, V + sign * t * STILE - r * .002, V + sign * t * (STILE - .002)]
            plan = side(q.t, q.r, -1) + arc + side(e.t, e.r, 1)[::-1]
            extrude(self.part(self.zone(*(V + (e.r + q.r) * .02)), "joinery"), plan, .112, CAP_Z + .002)
        for path, closed in chains(edges, spans):
            for zone, piece, shut in self._zones(path, closed):
                sweep(self.part(zone, "joinery"), piece, CAP, shut)
                sweep(self.part(zone, "metal_rail"), piece, RAILING, shut)

    @staticmethod
    def _cut(s0, s1, la, lc, longest=4.2):
        n = max(1, math.ceil((s1 - s0) / longest))
        reeds = round((s1 - s0) / FLUTE_PITCH)
        marks = [s0 + (s1 - s0) * round(reeds * k / n) / max(reeds, 1) for k in range(n + 1)] if n > 1 else [s0, s1]
        return [(marks[k], marks[k + 1], la if k == 0 else 0, lc if k == n - 1 else 0) for k in range(n)]

    def _zones(self, path, closed):
        """Hands each moulding to the part of the hotel it stands in. Paths are only divided on straight runs."""
        pts = [np.asarray(p, float) for p in path]
        if closed:
            pts = pts + [pts[0]]
        out, cur = [], [pts[0]]
        zone = None
        for a, b in zip(pts, pts[1:]):
            t = (b - a) / np.linalg.norm(b - a)
            r = np.array([t[1], -t[0]]) * .02
            cuts = [a, b]
            for line in (LOB["x"][1], WING["x"][0]):
                if (a[0] - line) * (b[0] - line) < -1e-9:
                    cuts.insert(1, a + t * abs(line - a[0]))
            cuts.sort(key=lambda p: (p - a) @ t)
            for u, v in zip(cuts, cuts[1:]):
                z = self.zone(*((u + v) / 2 + r))
                if zone is None:
                    zone = z
                straight = len(cur) < 2 or abs(cross2((cur[-1] - cur[-2]) / np.linalg.norm(cur[-1] - cur[-2]), t)) < 1e-6
                if z != zone and not straight and np.linalg.norm(v - u) > .6:      # round the corner first, then divide
                    u = u + t * .3
                    cur.append(u)
                    straight = True
                if z != zone and straight:
                    if len(cur) > 1:
                        out.append((zone, cur, False))
                    cur, zone = [u], z
                cur.append(v)
        if closed and not out:
            return [(zone, cur[:-1], True)]
        out.append((zone, cur, False))
        return out

    def plaster(self, edges, zone=None, back=PLASTER_D, z0=DADO_TOP - .004):
        for e in edges:
            a, c = (-back if e.convex0 else back), e.len - (-back if e.convex1 else back)
            holes = [(w - HALF_DOOR - CASING_W + LAP, w + HALF_DOOR + CASING_W - LAP, 0, RECESS_HEAD + CASING_W - LAP) for w, *_ in e.doors]
            if zone:
                holes = [(w - HALF_DOOR, w + HALF_DOOR, 0, RECESS_HEAD) for w, *_ in e.doors]
            holes += [(w - h + LAP, w + h - LAP, 0, top - LAP) for w, h, top in e.lifts]
            holes += [(w["s"] - w["width"] / 2 + LAP, w["s"] + w["width"] / 2 - LAP, w["sill"] + LAP, w["head"] - LAP) for w in e.windows]
            holes += e.holes
            n = max(1, math.ceil((c - a) / 4.4))
            marks = np.linspace(a, c, n + 1)
            for u, v in zip(marks, marks[1:]):
                b = self.part(zone or self.zone_of(e, (u + v) / 2), "plaster")
                top = CEILING - .080
                ch = Chart(v - u, top - z0)
                for p, q, y0, y1 in rects(u, v, z0, top, holes):
                    C = [(p, y0), (q, y0), (q, y1), (p, y1)]
                    b.quad(*[e.at(s, back, z) for s, z in C], [(e.start + s, z) for s, z in C], ch, [(s - u, z - z0) for s, z in C])

    def around(self, b, e, corners, profile, closed=False):
        """Frames an opening: runs a (w, d) profile along a path in the wall's own plane, mitred. w points to the left of travel."""
        P = [np.asarray(p, float) for p in corners]
        n = len(P)
        segs = [(P[i], P[(i + 1) % n]) for i in range(n if closed else n - 1)]
        T = [(q - p) / np.linalg.norm(q - p) for p, q in segs]
        prof = np.asarray(profile, float)
        g = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(prof, axis=0).T))])
        for k, (p, q) in enumerate(segs):
            t, L = T[k], float(np.linalg.norm(q - p))
            left = np.array([-t[1], t[0]])
            m0 = 0.0 if not closed and k == 0 else cross2(T[k - 1], t) / (1 + T[k - 1] @ t)
            nx = T[(k + 1) % len(T)]
            m1 = 0.0 if not closed and k == len(T) - 1 else -cross2(t, nx) / (1 + t @ nx)
            xa, xb = m0 * prof[:, 0], L + m1 * prof[:, 0]
            du, dv, lo = b.rng.uniform(0, 9), b.rng.uniform(0, 9), min(xa.min(), 0)
            rows, uv, lm = [], [], []
            for i, (w, d) in enumerate(prof):
                S = [p + t * x[i] + left * w for x in (xa, xb)]
                rows.append([e.at(s, d, z) for s, z in S])
                uv.append([(g[i] + du, x[i] + dv) for x in (xa, xb)])
                lm.append([(x[i] - lo, g[i]) for x in (xa, xb)])
            b.grid(rows, uv, Chart(max(xb.max(), L) - lo, g[-1]), lm)

    def recesses(self, edges):
        for e in edges:
            for c, number, _ in e.doors:
                zone = self.zone_of(e, c)
                h, H = HALF_DOOR, RECESS_HEAD
                self.around(self.part(zone, "joinery"), e, [(c - h, .112), (c - h, H), (c + h, H), (c + h, .112)], CASING)
                d0, d1 = CASING[0][1], -DEPTH - .004         # sides: walnut as high as the panelling, plaster above it
                for part, z0, z1 in (("linings", .112, DADO_TOP - RAIL), ("reveals", DADO_TOP, H)):
                    b = self.part(zone, part)
                    for sign in (-1, 1):
                        q = [(d0, z0), (d1, z0), (d1, z1), (d0, z1)]
                        q = q if sign < 0 else [q[1], q[0], q[3], q[2]]
                        k, v = b.rng.uniform(0, 9), b.rng.uniform(0, 9)
                        b.quad(*[e.at(c + sign * h, d, z) for d, z in q], [(-d * sign + k, z + v) for d, z in q],
                               Chart(d0 - d1, z1 - z0), [(d0 - d, z - z0) for d, z in q])
                for s0, s1 in ((c - h, c - h + .003), (c + h - .003, c + h)):
                    e.box(self.part(zone, "metal_rail"), s0, s1, d1, d0, DADO_TOP - RAIL, DADO_TOP, grain="d", bevel=.0008)
                b = self.part(zone, "reveals")
                # Head of the recess, with a round hole for its spotlight
                mid, k, v = -DEPTH / 2, b.rng.uniform(0, 9), b.rng.uniform(0, 9)
                ch = Chart(2 * h, d0 - d1)

                def head(poly):
                    poly = [(s, d) for s, d in poly]
                    P = [np.array(e.at(s, d, H)) for s, d in poly]
                    if np.cross(P[1] - P[0], P[2] - P[0])[2] > 0:
                        poly, P = poly[::-1], P[::-1]
                    b.quad(*P, [(d + k, s + v) for s, d in poly], ch, [(s - c + h, d - d1) for s, d in poly])
                cell = (c - SPOT_CELL, c + SPOT_CELL, mid - SPOT_CELL, mid + SPOT_CELL)
                for s0, s1, a, z in rects(c - h, c + h, d1, d0, [cell]):
                    head([(s0, a), (s1, a), (s1, z), (s0, z)])
                for quad in ring(c, mid, SPOT_CELL, SPOT_HOLE):
                    head(quad)

    def skirting(self, edges, zone=None):
        """Runs round everything, into the door recesses and up to the door frames."""
        pts, blocked = [], []
        for e in edges:
            pts.append(e.a)
            if not zone:
                for c, *_ in sorted(e.doors):
                    a, z = c - HALF_DOOR, c + HALF_DOOR
                    pts += [e.xy(a), e.xy(a, -DEPTH), e.xy(z, -DEPTH), e.xy(z)]
                    blocked.append((tuple(np.round(e.xy(a, -DEPTH), 5)), "all"))
        E = loop(pts, [str(i) for i in range(len(pts))])
        spans = []
        for f in E:
            if (tuple(np.round(f.a, 5)), "all") in blocked:
                spans.append([])
                continue
            out = []
            for e in edges:
                if abs(e.t @ f.t - 1) < 1e-9 and abs((f.a - e.a) @ e.r) < 1e-6:
                    o = e.s_of(*f.a)
                    out += [(c - h - o, c + h - o) for c, h, _ in e.lifts]
                    if zone:
                        out += [(c - HALF_DOOR - o, c + HALF_DOOR - o) for c, *_ in e.doors]
            spans.append(free(f.len, [b for b in out if b[1] > 0 and b[0] < f.len]))
        for path, closed in chains(E, spans):
            for z, piece, shut in ([(zone, path, closed)] if zone else self._zones(path, closed)):
                sweep(self.part(z, "joinery"), piece, SKIRTING, shut)

    def cornice(self, edges, zone=None):
        path = [e.a for e in edges]
        for z, piece, shut in ([(zone, path, True)] if zone else self._zones(path, True)):
            sweep(self.part(z, "ceiling"), piece, ROOM_CORNICE if zone else CORNICE, shut, wood=False)

    def windows(self, edges, zone=None):
        for e in edges:
            for w in e.windows:
                z = zone or self.zone_of(e, w["s"])
                b, s0, s1 = self.part(z, "joinery"), w["s"] - w["width"] / 2, w["s"] + w["width"] / 2
                lo, hi, f = w["sill"], w["head"], WIN_FRAME
                deep, bev = -.075, .002
                self_box = lambda *a, g: e.box(b, *a, grain=g, bevel=bev)
                self_box(s0, s0 + f, deep, 0, lo, hi, g="z")
                self_box(s1 - f, s1, deep, 0, lo, hi, g="z")
                self_box(s0 + f, s1 - f, deep, -.0006, hi - f, hi, g="s")
                self_box(s0 + f, s1 - f, deep, -.0006, lo, lo + f, g="s")
                nx, nz = w["panes"]
                pw, ph = (s1 - s0 - 2 * f) / nx, (hi - lo - 2 * f) / nz
                for i in range(1, nx):
                    self_box(s0 + f + i * pw - WIN_BAR / 2, s0 + f + i * pw + WIN_BAR / 2, -.040, -.003, lo + f, hi - f, g="z")
                for j in range(1, nz):
                    for i in range(nx):
                        a = s0 + f + i * pw + (WIN_BAR / 2 if i else 0)
                        c = s0 + f + (i + 1) * pw - (WIN_BAR / 2 if i < nx - 1 else 0)
                        self_box(a, c, -.038, -.004, lo + f + j * ph - WIN_BAR / 2, lo + f + j * ph + WIN_BAR / 2, g="s")
                q = [(s0 + f, lo + f), (s1 - f, lo + f), (s1 - f, hi - f), (s0 + f, hi - f)]
                self.part(z, "glass").quad(*[e.at(s, WIN_GLASS_D, h) for s, h in q], q)

    # ------------------------------------------------------------ ceiling
    def tiles(self):
        """Every coffer as (zone, floor rectangle, opening). Openings in one room are all the same size."""
        W, H = CEIL["band_at_wall"], CEIL["band_at_beam"]
        out = []

        def line(a, b, n, first, last):
            """n equal openings between a and b, given the flat band at each end."""
            size = (b - a - first - last - 2 * H * (n - 1)) / n
            starts = [a + first + i * (size + 2 * H) for i in range(n)]
            edges = [a] + [s - H for s in starts[1:]] + [b]
            return [(edges[i], edges[i + 1], starts[i], starts[i] + size) for i in range(n)]
        nx, ny = CEIL["divisions"]["lobby"]
        for a in line(*LOB["x"], nx, W, W):
            for c in line(*LOB["y"], ny, W, W):
                out.append(("lobby", a, c))
        x1, xw = LOB["x"][1], WING["x"][0]
        for a in line(x1, xw, CEIL["divisions"]["corridor"], H, H):
            out.append(("corridor", a, line(*COR["y"], 1, W, W)[0]))
        wx = line(*WING["x"], 1, W, W)[0]
        out.append(("wing", line(*WING["x"], 1, H, W)[0], line(*COR["y"], 1, W, H)[0]))
        for c in line(*WING["y"], CEIL["divisions"]["wing"], H, W):
            out.append(("wing", wx, c))
        out.append(("wing", line(*ALC["x"], 1, .26, .26)[0], line(*ALC["y"], 1, W, W)[0]))
        return out

    def spots(self):
        """Middle of every ceiling light: one on each beam, and one in front of every picture."""
        T = self.tiles()
        pts = []
        cor = [t for t in T if t[0] == "corridor"]
        pts += [(t[1][0], 0.0) for t in cor] + [(cor[-1][1][1], 0.0)]
        wing = [t for t in T if t[0] == "wing" and t[2][0] >= COR["y"][1] and t[1][0] == WING["x"][0]]
        mid = sum(WING["x"]) / 2
        pts += [(mid, t[2][0]) for t in wing]
        lob = [t for t in T if t[0] == "lobby"]
        xs, ys = sorted({t[1][1] for t in lob})[:-1], sorted({t[2][1] for t in lob})[:-1]
        pts += [(x, y) for x in xs for y in ys]
        return pts

    def picture_spots(self, edges):
        by, out = {e.name: e for e in edges}, []
        for p in PROPS["placements"]:
            if p["prop"] == "art_frames":
                e = by[wall_name(p["at"]["wall"], p["at"]["along"])]
                away = next(q["at"]["from_wall"] for q in PROPS["placements"] if q["id"] == "art_spots")
                out += [tuple(e.xy(e.along(p["at"]["along"]) + dx, away)) for dx in p.get("pieces", [0])]
        return out

    def ceiling(self, spots):
        """Flat bands with round holes for the lights, a moulding round each opening, and a tray above it."""
        grilles = []
        for i, (zone, X, Y) in enumerate(self.tiles()):
            b = self.part(zone, "ceiling")
            x0, x1, a0, a1 = X
            y0, y1, c0, c1 = Y
            o = -COFFER[0][0]
            holes = [(a0 - o, a1 + o, c0 - o, c1 + o)]
            here = [p for p in spots if x0 - 1e-6 <= p[0] < x1 - 1e-6 + (.01 if x1 >= WING["x"][1] else 0) and y0 <= p[1] < y1]
            # A light that sits on the line between two coffers: both halves of its cell are cut, the ring is added once
            cells = [(p[0] - SPOT_CELL, p[0] + SPOT_CELL, p[1] - SPOT_CELL, p[1] + SPOT_CELL) for p in spots]
            if zone == "corridor" and i % 2 == 0:
                g = ((a0 + a1) / 2 - .45, (a0 + a1) / 2 + .45, COR["y"][1] - .185, COR["y"][1] - .125)
                grilles.append((zone, g))
                cells.append(g)
            for r in rects(x0, x1, y0, y1, holes + cells):
                p, q, u, v = r
                b.quad((p, u, CEILING), (p, v, CEILING), (q, v, CEILING), (q, u, CEILING), [(p, u), (p, v), (q, v), (q, u)])
            for p in here:
                ch = Chart(2 * SPOT_CELL, 2 * SPOT_CELL)
                for poly in ring(*p, SPOT_CELL, SPOT_HOLE):
                    poly = poly[::-1]
                    b.quad(*[(*c, CEILING) for c in poly], poly, ch, [(c[0] - p[0] + SPOT_CELL, c[1] - p[1] + SPOT_CELL) for c in poly])
            path = [(a0, c1), (a1, c1), (a1, c0), (a0, c0)]
            sweep(b, path, COFFER, True, wood=False)
            k = -COFFER[-1][0]
            r = (a0 - k, a1 + k, c0 - k, c1 + k)
            z = CEILING + TRAY
            b.quad((r[0], r[2], z), (r[0], r[3], z), (r[1], r[3], z), (r[1], r[2], z), [(r[0], r[2]), (r[0], r[3]), (r[1], r[3]), (r[1], r[2])])
            sweep(self.part(zone, "light_cove"), path, [(LED_D + LED_W / 2, LED_Z), (LED_D - LED_W / 2, LED_Z)], True, wood=False)
        for zone, g in grilles:
            self.grille(zone, *g)

    def grille(self, zone, x0, x1, y0, y1):
        """A linear air grille let into the plaster: thin blades over a dark duct."""
        p, d, z = self.part(zone, "ceiling"), self.part(zone, "dark"), CEILING
        d.box((x0 - .002, y0 - .002, z + .030), (x1 + .002, y1 + .002, z + .031), faces="z")
        t = .004
        for lo, hi in (((x0, y0, z - .001), (x1, y0 + t, z + .031)), ((x0, y1 - t, z - .001), (x1, y1, z + .031)),
                       ((x0, y0 + t, z - .001), (x0 + t, y1 - t, z + .031)), ((x1 - t, y0 + t, z - .001), (x1, y1 - t, z + .031))):
            p.box(lo, hi, faces="xXyYz", density=.5)
        n = 5
        for i in range(n):
            y = y0 + t + (y1 - y0 - 2 * t) * (i + .5) / n
            p.box((x0 + t, y - .0016, z + .001), (x1 - t, y + .0016, z + .016), faces="yYz", density=.5)

    def flat_ceiling(self, zone, r):
        (x0, x1), (y0, y1) = r["interior"]["x"], r["interior"]["y"]
        self.part(zone, "ceiling").quad((x0, y0, CEILING), (x0, y1, CEILING), (x1, y1, CEILING), (x1, y0, CEILING),
                                        [(x0, y0), (x0, y1), (x1, y1), (x1, y0)])

    # ------------------------------------------------------------ floors
    def slabs(self, zone, x0, x1, y0, y1, along="x", length=SLAB_L, part="stone", top=STONE_Z, thick=.02):
        """Stone laid in one row, with real joints and a softened edge."""
        b, a = self.part(zone, part), (x0, x1) if along == "x" else (y0, y1)
        n = max(1, round((a[1] - a[0]) / length))
        g = SLAB_GAP / 2
        for i in range(n):
            p, q = a[0] + (a[1] - a[0]) * i / n + g, a[0] + (a[1] - a[0]) * (i + 1) / n - g
            lo, hi = ((p, y0 + g), (q, y1 - g)) if along == "x" else ((x0 + g, p), (x1 - g, q))
            b.box((*lo, top - thick), (*hi, top), grain=1 if along == "x" else 0, faces="xXyYZ", bevel=SLAB_BEVEL)

    def floors(self, edges):
        n, s, h = COR["y"][1], COR["y"][0], RUNNER_HALF
        x1, xw, xe = LOB["x"][1], WING["x"][0], WING["x"][1]
        mid, top = (xw + xe) / 2, WING["y"][1]
        end = top - RUNNER_FROM_WINDOW
        x0 = x1 + THRESHOLD
        self.slabs("corridor", x0, x1 + RUNNER_FROM_LOBBY, -h, h, along="y", length=.9)
        self.slabs("corridor", x0, xw, h, n)
        self.slabs("corridor", x0, xw, s, -h)
        self.slabs("wing", xw, mid - h, h, n, length=.3)
        self.slabs("wing", xw, xe, s, -h)
        self.slabs("wing", mid + h, xe, -h, top, along="y")
        self.slabs("wing", xw, mid - h, n, ALC["y"][0], along="y")
        self.slabs("wing", xw, mid - h, ALC["y"][0], ALC["y"][1], along="y")
        self.slabs("wing", xw, mid - h, ALC["y"][1], top, along="y")
        self.slabs("wing", mid - h, mid + h, end, top, length=.9)
        self.slabs("wing", ALC["x"][0], xw, *ALC["y"], along="y")
        for e in edges:
            for c, _, is_open in e.doors:
                p, q = e.xy(c - HALF_DOOR, 0), e.xy(c + HALF_DOOR, -DEPTH - (.20 if is_open else .06))
                lo, hi = np.minimum(p, q), np.maximum(p, q)
                self.slabs(self.zone_of(e, c), lo[0], hi[0], lo[1], hi[1], along="x" if abs(e.t[0]) > .5 else "y", length=.65)
        # Lobby: one sheet, its slabs drawn by the material with joints on multiples of 1.2 and 0.6 m
        ox, oy = LOB["x"][0] - .10, -.30
        b = self.part("lobby", "slabs")
        q = [(LOB["x"][0], LOB["y"][0]), (x1, LOB["y"][0]), (x1, LOB["y"][1]), (LOB["x"][0], LOB["y"][1])]
        b.quad(*[(*p, 0) for p in q], [(p[0] - ox, p[1] - oy) for p in q])
        self.part("corridor", "metal_plates").box((x1, s, -.02), (x0, n, 0), grain=1, faces="xXZ", bevel=.0008)
        for zone, r in (("corridor", (x1, xw, s - DEPTH - .06, n + DEPTH + .2)), ("wing", (ALC["x"][0], xe + DEPTH + .2, s, top))):
            p = [(r[0], r[2]), (r[1], r[2]), (r[1], r[3]), (r[0], r[3])]
            self.part(zone, "grout").quad(*[(*c, STONE_Z - .0018) for c in p], p)

    def boards(self, zone, r, width=.18, length=2.2):
        """Oiled walnut boards in the bedrooms, ends staggered."""
        (x0, x1), (y0, y1) = r["interior"]["x"], r["interior"]["y"]
        b, n = self.part(zone, "boards"), round((y1 - y0) / width)
        w, g = (y1 - y0) / n, .0004
        for j in range(n):
            x = x0 - b.rng.uniform(.2, length - .2)
            while x < x1 - 1e-6:
                p, q = max(x, x0), min(x + length, x1)
                if q - p > .02:
                    b.box((p + g, y0 + j * w + g, -.02), (q - g, y0 + (j + 1) * w - g, 0), grain=0, faces="xXyYZ", bevel=.0011)
                x += length

    # ------------------------------------------------------------ small fittings
    def sockets(self, edges):
        """Double socket plates low on the panelling, where a cleaner would want them."""
        by = {e.name: e for e in edges}
        for wall, along in (("north", 13.35), ("north", 20.1), ("south", 12.75), ("east", 4.45), ("wing_west", 3.9), ("wing_west", 7.4)):
            e = by[wall]
            c, z, zone = e.along(along), .285, self.zone_of(e, e.along(along))
            m, k = self.part(zone, "metal_plates"), self.part(zone, "dark")
            e.box(m, c - .073, c + .073, -.008, .0035, z - .043, z + .043, grain="z", bevel=.0012, faces="xXyYzZ")
            for u in (-.034, .034):
                pts = [(c + u + .0195 * math.cos(a), z + .0195 * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 25)[:-1]]
                centre = e.at(c + u, .0037, z)
                rim = [e.at(s, .0037, h) for s, h in pts + pts[:1]]
                for i in range(0, 24, 2):
                    k.quad(centre, *rim[i:i + 3], [(0, 0)] * 4, Chart(.001, .001), [(0, 0)] * 4)

    # ------------------------------------------------------------ all of it
    def build(self, texels=4096):
        E = main_edges()
        self.edges, self.bedroom_edges = E, []
        self.dado(E)
        self.plaster(E)
        self.recesses(E)
        self.skirting(E)
        self.cornice(E)
        self.windows(E)
        self.ceiling(self.spots() + self.picture_spots(E))
        self.floors(E)
        self.sockets(E)
        for r in CFG["rooms"]:
            if r["open"]:
                zone, R = f"room_{r['number']}", room_edges(r)
                self.bedroom_edges += R
                self.plaster(R, zone, back=0.0, z0=.10)
                self.skirting(R, zone)
                self.cornice(R, zone)
                self.windows(R, zone)
                self.flat_ceiling(zone, r)
                self.boards(zone, r)
        zones = {}
        for (zone, part), b in self.b.items():
            lit = part not in ("light_cove", "glass", "dark")
            zones.setdefault(zone, Atlas(zone, texels))
            ob = b.make(self.coll, zones[zone] if lit else None, sharp=44 if part == "flutes" else 30)
            ob["zone"], ob["part"], ob["finish"] = zone, part, PARTS[part]
        self.atlases = zones


def wall_name(wall, along):
    """Names in props.yaml to walls of the outline: `north` is the lobby's or the corridor's, by position."""
    if wall in ("north", "south") and along < LOB["x"][1]:
        return "lobby_" + wall
    return wall


def build(coll=None):
    if coll is None:
        coll = bpy.data.collections.new("shell")
        bpy.context.scene.collection.children.link(coll)
    s = Shell(coll)
    s.build()
    return s
