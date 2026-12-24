#!/usr/bin/env python3
"""Reads config/hotel_layout.yaml, works out every derived position, and checks that the plan is sane.

    python3 tools/layout.py check             run all checks (exit code 1 if any fail)
    python3 tools/layout.py export [file]     write derived positions as JSON (default generated/layout.json)
    python3 tools/layout.py plan [file]       draw the floor plan (default generated/plan.svg)

Other code should import it instead of copying numbers:

    from layout import load, derive
    d = derive(load())
    d["rooms"][103]["stop"]      -> {"x":..., "y":..., "yaw":...}   radians, map frame, robot base centre
    d["rooms"][103]["tag"]       -> centre of the printed face, and the direction it points
    d["walls"], d["solids"]      -> collision boxes: x0, x1, y0, y1, z0, z1
    d["keepouts"]                -> areas Nav2 must never plan through
"""
import json
import math
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
LAYOUT = ROOT / "config" / "hotel_layout.yaml"

# Outward direction of each wall, and the heading of a robot that faces it.
OUT = {"north": (0, 1), "south": (0, -1), "east": (1, 0)}


def load(path=LAYOUT):
    with open(path) as f:
        return yaml.safe_load(f)


def _wall_line(cfg, wall):
    b = cfg["building"]
    return {"north": b["corridor"]["y"][1], "south": b["corridor"]["y"][0], "east": b["wing"]["x"][1]}[wall]


def _doors(cfg):
    for r in cfg["rooms"]:
        yield r["number"], r
    for s in cfg["service_doors"]:
        yield s["name"], s


def _recess_rect(cfg, door):
    """Floor area of a door recess."""
    w, depth, c = cfg["doors"]["recess_width"] / 2, cfg["doors"]["recess_depth"], door["center"]
    line = _wall_line(cfg, door["wall"])
    if door["wall"] == "east":
        return {"x0": line, "x1": line + depth, "y0": c - w, "y1": c + w}
    y = sorted((line, line + OUT[door["wall"]][1] * depth))
    return {"x0": c - w, "x1": c + w, "y0": y[0], "y1": y[1]}


def _outline(cfg):
    """Corner points of the walkable floor, clockwise from the lobby's north-west corner."""
    b = cfg["building"]
    lob, cor, wing, alc = b["lobby"], b["corridor"], b["wing"], b["alcove"]
    w, depth = cfg["doors"]["recess_width"] / 2, cfg["doors"]["recess_depth"]

    def recesses(wall):
        return sorted((d for _, d in _doors(cfg) if d["wall"] == wall), key=lambda d: d["center"])

    pts = [(lob["x"][0], lob["y"][1]), (lob["x"][1], lob["y"][1]), (lob["x"][1], cor["y"][1])]
    n = cor["y"][1]
    for d in recesses("north"):
        c = d["center"]
        pts += [(c - w, n), (c - w, n + depth), (c + w, n + depth), (c + w, n)]
    pts += [(wing["x"][0], n), (wing["x"][0], alc["y"][0]), (alc["x"][0], alc["y"][0]),
            (alc["x"][0], alc["y"][1]), (wing["x"][0], alc["y"][1]), (wing["x"][0], wing["y"][1]),
            (wing["x"][1], wing["y"][1])]
    e = wing["x"][1]
    for d in reversed(recesses("east")):
        c = d["center"]
        pts += [(e, c + w), (e + depth, c + w), (e + depth, c - w), (e, c - w)]
    s = cor["y"][0]
    pts += [(e, s)]
    for d in reversed(recesses("south")):
        c = d["center"]
        pts += [(c + w, s), (c + w, s - depth), (c - w, s - depth), (c - w, s)]
    pts += [(lob["x"][1], s), (lob["x"][1], lob["y"][0]), (lob["x"][0], lob["y"][0])]
    return pts


def _box(name, x0, x1, y0, y1, z0, z1):
    r = lambda v: round(float(v), 4)
    return {"name": name, "x0": r(min(x0, x1)), "x1": r(max(x0, x1)), "y0": r(min(y0, y1)), "y1": r(max(y0, y1)),
            "z0": r(z0), "z1": r(z1)}


def _walls(cfg):
    b = cfg["building"]
    t, h = b["wall_thickness"], b["ceiling_height"]
    leaf, leaf_h = cfg["doors"]["leaf_width"] / 2, cfg["doors"]["leaf_height"]
    openings = {}
    for r in cfg["rooms"]:
        if r["open"]:
            q = _recess_rect(cfg, r)
            openings[r["number"]] = (r, q)
    boxes, pts = [], _outline(cfg)
    for i, (ax, ay) in enumerate(pts):
        bx, by = pts[(i + 1) % len(pts)]
        dx, dy = bx - ax, by - ay
        if abs(dx) < 1e-9 and abs(dy) < 1e-9:
            continue
        horizontal = abs(dy) < 1e-9
        # The outline runs clockwise, so outside is on the left of each edge.
        nx, ny = (0, math.copysign(1, dx)) if horizontal else (-math.copysign(1, dy), 0)
        name = f"wall_{i:02d}"
        gap = None
        for _, (r, q) in openings.items():
            c = r["center"]
            back = q["y1"] if r["wall"] == "north" else q["y0"] if r["wall"] == "south" else q["x1"]
            if horizontal and r["wall"] != "east" and abs(ay - back) < 1e-9 and min(ax, bx) < c < max(ax, bx):
                gap = c
            if not horizontal and r["wall"] == "east" and abs(ax - back) < 1e-9 and min(ay, by) < c < max(ay, by):
                gap = c
        if horizontal:
            lo, hi = min(ax, bx), max(ax, bx)
            spans = [(lo, hi, 0, h)] if gap is None else [(lo, gap - leaf, 0, h), (gap + leaf, hi, 0, h), (gap - leaf, gap + leaf, leaf_h, h)]
            for k, (u, v, z0, z1) in enumerate(spans):
                boxes.append(_box(f"{name}_{k}", u, v, ay, ay + ny * t, z0, z1))
        else:
            lo, hi = min(ay, by), max(ay, by)
            spans = [(lo, hi, 0, h)] if gap is None else [(lo, gap - leaf, 0, h), (gap + leaf, hi, 0, h), (gap - leaf, gap + leaf, leaf_h, h)]
            for k, (u, v, z0, z1) in enumerate(spans):
                boxes.append(_box(f"{name}_{k}", ax, ax + nx * t, u, v, z0, z1))
    # Walls around the two rooms whose doors stand open, so the LiDAR never looks into empty space.
    for num, (r, q) in openings.items():
        (x0, x1), (y0, y1), c = r["interior"]["x"], r["interior"]["y"], r["center"]
        sides = {"north": (x0 - t, x1 + t, y1, y1 + t), "south": (x0 - t, x1 + t, y0 - t, y0),
                 "west": (x0 - t, x0, y0, y1), "east": (x1, x1 + t, y0, y1)}
        door_side = {"north": "south", "south": "north", "east": "west"}[r["wall"]]
        for side, (a, b_, c_, d_) in sides.items():
            if side != door_side:
                boxes.append(_box(f"room_{num}_{side}", a, b_, c_, d_, 0, h))
        a, b_, c_, d_ = sides[door_side]
        if r["wall"] == "east":
            boxes += [_box(f"room_{num}_front_0", a, b_, y0, c - leaf, 0, h), _box(f"room_{num}_front_1", a, b_, c + leaf, y1, 0, h),
                      _box(f"room_{num}_front_2", a, b_, c - leaf, c + leaf, leaf_h, h)]
        else:
            boxes += [_box(f"room_{num}_front_0", x0, c - leaf, c_, d_, 0, h), _box(f"room_{num}_front_1", c + leaf, x1, c_, d_, 0, h),
                      _box(f"room_{num}_front_2", c - leaf, c + leaf, c_, d_, leaf_h, h)]
    return boxes


def derive(cfg):
    tags, rob, dock = cfg["tags"], cfg["robot"], cfg["dock"]
    standoff = rob["camera_to_tag"] + rob["camera_forward"]
    rooms = {}
    for r in cfg["rooms"]:
        line, (ox, oy) = _wall_line(cfg, r["wall"]), OUT[r["wall"]]
        along = r["center"] + tags["offset_from_door"]
        tx, ty = (line, along) if r["wall"] == "east" else (along, line)
        rooms[r["number"]] = {
            "tag_id": r["tag_id"],
            "wall": r["wall"],
            "open": r["open"],
            "door": dict(zip(("x", "y"), (line, r["center"]) if r["wall"] == "east" else (r["center"], line))),
            # facing: direction the printed side points, back into the corridor
            "tag": {"x": round(tx - ox * tags["panel_depth"], 4), "y": round(ty - oy * tags["panel_depth"], 4),
                    "z": tags["height"], "facing": math.atan2(-oy, -ox)},
            "stop": {"x": round(tx - ox * standoff, 4), "y": round(ty - oy * standoff, 4), "yaw": math.atan2(oy, ox)},
        }
    dp = dock["docked_pose"]
    yaw = math.radians(dp["yaw"])
    panel = dock["back_panel"]
    solids = [_box(f["name"], *f["x"], *f["y"], 0, f["height"]) for f in cfg["furniture"]]
    solids.append(_box("dock_back_panel", *panel["x"], *panel["y"], 0, panel["height"]))
    # Below the LiDAR's scan plane the map shows nothing, so the planner needs to be told.
    keepouts = [dict(s, reason="too low for the LiDAR to see") for s in solids if s["z1"] < rob["lidar_height"] + 0.02]
    for name, d in _doors(cfg):
        q = _recess_rect(cfg, d)
        keepouts.append(dict(_box(f"doorway_{name}", q["x0"], q["x1"], q["y0"], q["y1"], 0, 0), reason="never block a doorway or enter a room"))
    return {
        "outline": [[round(x, 4), round(y, 4)] for x, y in _outline(cfg)],
        "walls": _walls(cfg),
        "solids": solids,
        "keepouts": keepouts,
        "rooms": rooms,
        "dock": {
            "tag_id": dock["tag_id"],
            "tag": {"x": round(panel["x"][1] + tags["panel_depth"], 4), "y": dp["y"], "z": tags["height"], "facing": 0.0},
            "docked": {"x": dp["x"], "y": dp["y"], "yaw": yaw},
            "staging": {"x": round(dp["x"] - math.cos(yaw) * dock["staging_distance"], 4),
                        "y": round(dp["y"] - math.sin(yaw) * dock["staging_distance"], 4), "yaw": yaw},
        },
        "robot": dict(rob, turning_radius=round(math.hypot(rob["length"], rob["width"]) / 2, 4)),
        "tag_size": tags["size"],
        "ceiling_height": cfg["building"]["ceiling_height"],
    }


# ---------------------------------------------------------------- checks

def _gap(px, py, b):
    """Distance from a point to a box, seen from above."""
    return math.hypot(max(b["x0"] - px, 0, px - b["x1"]), max(b["y0"] - py, 0, py - b["y1"]))


def _overlap(a, b, m=0.0):
    return a["x0"] < b["x1"] + m and b["x0"] < a["x1"] + m and a["y0"] < b["y1"] + m and b["y0"] < a["y1"] + m


def check(cfg, d):
    out = []

    def test(name, ok, detail=""):
        out.append((bool(ok), name, detail))

    rob, tags = cfg["robot"], cfg["tags"]
    ids = [r["tag_id"] for r in cfg["rooms"]] + [cfg["dock"]["tag_id"]]
    test("tag ids are unique", len(ids) == len(set(ids)), str(ids))
    test("tag height equals camera height", abs(tags["height"] - rob["camera_height"]) < 1e-6)
    solids = [b for b in d["walls"] + d["solids"] if b["z0"] < rob["total_height"]]
    half_len, half_wid, turn = rob["length"] / 2, rob["width"] / 2, d["robot"]["turning_radius"]
    recesses = {n: _recess_rect(cfg, q) for n, q in _doors(cfg)}

    for n, r in recesses.items():
        for f in d["solids"]:
            test(f"door {n} is clear of {f['name']}", not _overlap(r, f, 0.05))
        for m, r2 in recesses.items():
            if str(m) > str(n):
                test(f"doors {n} and {m} do not overlap", not _overlap(r, r2, 0.1))

    doors, b = cfg["doors"], cfg["building"]
    test("door leaf fits its recess", doors["leaf_width"] <= doors["recess_width"] - 0.1)
    test("ceiling is higher than the doors", b["ceiling_height"] > doors["leaf_height"] + 0.2)
    for i in ids:
        test(f"tag {i} has a picture", (ROOT / "assets" / "tags" / f"{tags['family']}_{i}.png").exists())
    for r in cfg["rooms"]:
        if r["open"]:
            q, inn, leaf = recesses[r["number"]], r["interior"], doors["leaf_width"] / 2
            along = inn["y"] if r["wall"] == "east" else inn["x"]
            inner = {"north": inn["y"][0] - q["y1"], "south": q["y0"] - inn["y"][1], "east": inn["x"][0] - q["x1"]}[r["wall"]]
            test(f"room {r['number']}: interior lines up with its door",
                 along[0] <= r["center"] - leaf and along[1] >= r["center"] + leaf and abs(inner - b["wall_thickness"]) < 0.06)

    for num, room in d["rooms"].items():
        s, t = room["stop"], room["tag"]
        near = min(_gap(s["x"], s["y"], b) for b in solids)
        test(f"room {num}: robot can turn on the spot", near > turn + 0.10, f"nearest solid {near:.2f} m, turning radius {turn:.2f} m")
        # Free width behind the waiting robot, sampled across its own width.
        bx, by = -math.cos(s["yaw"]), -math.sin(s["yaw"])
        free = 99.0
        for k in range(-10, 11):
            off = half_wid * k / 10
            px, py = s["x"] + bx * half_len - by * off, s["y"] + by * half_len + bx * off
            step = 0.0
            while step < 5 and not any(b["x0"] < px + bx * step < b["x1"] and b["y0"] < py + by * step < b["y1"] for b in solids):
                step += 0.01
            free = min(free, step)
        test(f"room {num}: people can pass behind the robot", free >= 0.90, f"{free:.2f} m free")
        half = tags["panel_width"] / 2
        along = t["y"] if room["wall"] == "east" else t["x"]
        own = cfg["doors"]["recess_width"] / 2
        door_c = room["door"]["y"] if room["wall"] == "east" else room["door"]["x"]
        test(f"room {num}: robot does not block the door", along - half_wid - (door_c + own) >= 0.10, f"{along - half_wid - (door_c + own):.2f} m beside the opening")
        for n, q in _doors(cfg):
            if q["wall"] == room["wall"]:
                test(f"room {num}: tag panel is clear of door {n}", abs(along - q["center"]) >= own + half + 0.03)
        ox, oy = OUT[room["wall"]]
        for f in d["solids"]:
            probe = _box("p", t["x"] - (half if oy else 0.3 * ox), t["x"] + (half if oy else 0),
                         t["y"] - (half if ox else 0.3 * oy), t["y"] + (half if ox else 0), 0, 0)
            test(f"room {num}: tag panel is clear of {f['name']}", not _overlap(probe, f, 0.02))

    f_px = rob["camera_resolution"][0] / 2 / math.tan(math.radians(rob["camera_hfov"]) / 2)
    px = f_px * tags["size"] / rob["camera_to_tag"]
    test("door tag is large enough in the picture", px > 60, f"{px:.0f} pixels wide")
    dk = d["dock"]
    dist = abs(dk["docked"]["x"] - rob["camera_forward"] - dk["tag"]["x"])
    vfov = 2 * math.atan(rob["camera_resolution"][1] / 2 / f_px)
    test("dock tag stays in view until the robot has docked", tags["panel_height"] < 2 * dist * math.tan(vfov / 2) and dist > 0.3, f"{dist:.2f} m from lens to tag when docked")
    for key in ("docked", "staging"):
        p = dk[key]
        body = _box("b", p["x"] - half_len, p["x"] + half_len, p["y"] - half_wid, p["y"] + half_wid, 0, 0)
        test(f"dock: {key} position is free", not any(_overlap(body, b, 0.02) for b in solids))
    near = min(_gap(dk["staging"]["x"], dk["staging"]["y"], b) for b in solids)
    test("dock: robot can turn at the staging position", near > turn + 0.10, f"nearest solid {near:.2f} m")

    # Narrowest place along the driving line.
    line = [(1.7 + 0.1 * i, 0.0) for i in range(int((21.8 - 1.7) / 0.1) + 1)] + [(21.8, 0.1 * i) for i in range(103)]
    worst = min((min(_gap(x, y, b) for b in solids), x, y) for x, y in line)
    test("the whole route is wide enough", worst[0] > turn + 0.35, f"tightest point {worst[0]:.2f} m each side, near ({worst[1]:.1f}, {worst[2]:.1f})")
    area = 0.5 * sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(d["outline"], d["outline"][1:] + d["outline"][:1]))
    test("outline is a proper closed shape", area < 0, f"{abs(area):.1f} square metres of floor")
    return out


# ---------------------------------------------------------------- drawing

def plan(cfg, d):
    s, pad = 36, 30
    xs = [b[k] for b in d["walls"] for k in ("x0", "x1")]
    ys = [b[k] for b in d["walls"] for k in ("y0", "y1")]
    X, Y = (lambda x: round((x - min(xs)) * s + pad, 1)), (lambda y: round((max(ys) - y) * s + pad, 1))
    W, H = X(max(xs)) + pad, Y(min(ys)) + pad
    e = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {H:.0f}" font-family="sans-serif" font-size="13">',
         f'<rect width="{W:.0f}" height="{H:.0f}" fill="#faf9f6"/>',
         '<polygon fill="#fff" points="' + " ".join(f"{X(x)},{Y(y)}" for x, y in d["outline"]) + '"/>']
    rect = lambda b, fill, extra="": e.append(f'<rect x="{X(b["x0"])}" y="{Y(b["y1"])}" width="{(b["x1"]-b["x0"])*s:.1f}" height="{(b["y1"]-b["y0"])*s:.1f}" fill="{fill}" {extra}/>')
    for b in d["keepouts"]:
        rect(b, "#f3d9d2")
    for b in d["walls"]:
        if b["z0"] < 1:
            rect(b, "#6b675f")
    for b in d["solids"]:
        rect(b, "#b59a6d")
    L, w = cfg["robot"]["length"] / 2, cfg["robot"]["width"] / 2

    def robot(p, colour):
        c, q = math.cos(p["yaw"]), math.sin(p["yaw"])
        pts = [(p["x"] + a * c - b * q, p["y"] + a * q + b * c) for a, b in ((L, 0), (L * .5, w), (-L, w), (-L, -w), (L * .5, -w))]
        e.append(f'<polygon points="{" ".join(f"{X(x)},{Y(y)}" for x, y in pts)}" fill="{colour}" opacity=".75"/>')

    for num, r in d["rooms"].items():
        robot(r["stop"], "#3a6ea5")
        t = r["tag"]
        e.append(f'<circle cx="{X(t["x"])}" cy="{Y(t["y"])}" r="4" fill="#0f7b5f"/>')
        o = {"north": (0, 1), "south": (0, -1), "east": (1.2, 0)}[r["wall"]]
        e.append(f'<text x="{X(r["door"]["x"] + o[0])}" y="{Y(r["door"]["y"] + o[1]) + 4}" text-anchor="middle">{num}</text>')
    robot(d["dock"]["docked"], "#7a4fa3")
    e.append("</svg>")
    return "\n".join(e)


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "check"
    cfg = load()
    d = derive(cfg)
    if cmd == "check":
        res = check(cfg, d)
        bad = [r for r in res if not r[0]]
        for ok, name, detail in res:
            if detail or not ok:
                print(("ok    " if ok else "FAIL  ") + name + (f"  ({detail})" if detail else ""))
        print(f"\n{len(res) - len(bad)} of {len(res)} checks passed")
        return 1 if bad else 0
    if cmd in ("export", "plan"):
        path = Path(argv[2]) if len(argv) > 2 else ROOT / "generated" / {"export": "layout.json", "plan": "plan.svg"}[cmd]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(d, indent=1) if cmd == "export" else plan(cfg, d))
        print("wrote", path)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
