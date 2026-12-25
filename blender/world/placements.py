"""Works out where every entry of props.yaml stands: name, prop, variant and a position with a turn."""
import math

from mathutils import Matrix

from design import CEILING, CFG, DOOR_FORWARD, PLAN, PLASTER_D, PROPS, RECESS_HEAD
from shell import DEPTH, wall_name

SOLIDS = {b["name"]: b for b in PLAN["solids"]}
ROOMS = {r["number"]: r for r in CFG["rooms"]}


def _matrix(x, y, z, yaw):
    return Matrix.Translation((x, y, z)) @ Matrix.Rotation(math.radians(yaw), 4, "Z")


def _faces(e):
    """Turn that makes a prop on this wall look into the room."""
    return math.degrees(math.atan2(e.r[1], e.r[0])) + 90


def _on_wall(e, s, z, on=None, d=0.0):
    return _matrix(*e.xy(s, PLASTER_D if on == "plaster" else d), z, _faces(e))


def everything(sh):
    """Yields dicts: id, prop, variant, matrix, and `room` where there is one."""
    edges = {e.name: e for e in sh.edges}
    done = {}

    def out(p, matrix, name=None, variant=None, **extra):
        q = dict(id=name or p["id"], prop=p["prop"], variant=variant or p.get("variant"), pieces=p.get("pieces", [0]),
                 matrix=matrix @ Matrix.Scale(p.get("scale", 1), 4), **extra)
        done[q["id"]] = q
        return q
    for p in PROPS["placements"]:
        at, turn = p["at"], Matrix.Rotation(math.radians(p.get("turn", 0)), 4, "Z")
        if at.get("door") == "each_room" or at.get("tag") == "each_room":
            for n, r in ROOMS.items():
                e = edges[r["wall"]]
                if "door" in at:
                    m = _on_wall(e, e.along(r["center"]), 0, d=-DEPTH + (0 if r["open"] else DOOR_FORWARD))
                else:
                    m = _on_wall(e, e.along(r["center"] + CFG["tags"]["offset_from_door"]), at.get("z", CFG["tags"]["height"]), at.get("on"))
                yield out(p, m, p["id"].replace("*", str(n)), str(n) if "door" in at else None, room=n)
        elif "door" in at:
            r = next(d for d in CFG["service_doors"] if d["name"] == at["door"])
            e = edges[r["wall"]]
            yield out(p, _on_wall(e, e.along(r["center"]), 0, d=-DEPTH + DOOR_FORWARD))
        elif "window" in at:
            e, w = next((e, w) for e in sh.bedroom_edges for w in e.windows if w["key"] == at["window"])
            yield out(p, _matrix(*e.xy(w["s"]), 0, p["yaw"]))
        elif "wall" in at:
            e = edges[wall_name(at["wall"], at["along"])]
            m = _on_wall(e, e.along(at["along"]), at.get("z", 0), at.get("on"))
            yield out(p, m)
        elif "solid" in at:
            b, yaw = SOLIDS[at["solid"]], p.get("yaw", 0)
            f = math.sin(math.radians(yaw)), -math.cos(math.radians(yaw))
            c = (b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2
            if not at.get("centred"):
                c = [c[0] - f[0] * (b["x1"] - b["x0"]) / 2, c[1] - f[1] * (b["y1"] - b["y0"]) / 2]
                c = [c[k] + f[k] * at.get("off_wall", 0) for k in (0, 1)]
            yield out(p, _matrix(c[0] + at.get("dx", 0), c[1] + at.get("dy", 0), b["z1"] if at.get("top") else 0, yaw), top=b["z1"])
        elif "on" in at:
            base = done[at["on"]]
            yield out(p, base["matrix"] @ Matrix.Translation((at.get("dx", 0), at.get("dy", 0), base["top"])) @ turn)
        elif "ceiling" in at:
            k = at["ceiling"]
            if isinstance(k, list):
                yield out(p, _matrix(*k, CEILING, p.get("yaw", 0)))
                continue
            heads = lambda: [e.xy(c, -DEPTH / 2) for e in sh.edges for c, *_ in e.doors]
            pts = {"every_beam": sh.spots, "every_picture": lambda: sh.picture_spots(sh.edges), "every_door": heads}.get(k)
            if pts:
                pts = pts()
            elif k == "every_third_coffer":
                T = [t for t in sh.tiles() if t[0] != "lobby"]
                pts = [((t[1][2] + t[1][3]) / 2, (t[2][2] + t[2][3]) / 2) for t in T[1::3]]
            else:
                pts = [(x, y + at["across"]) if abs(y) < 1e-6 else (x + at["across"], y) for x, y in sh.spots()[1::2]]
            z = CEILING + (PROPS["ceiling"]["rise"] if k == "every_third_coffer" else 0)
            z = RECESS_HEAD if k == "every_door" else z
            for i, (x, y) in enumerate(pts):
                yield out(p, _matrix(x, y, z, 0), f"{p['id']}_{i}")
