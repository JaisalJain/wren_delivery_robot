"""Models the lobby's branches in a dark vessel on a stone plinth, and saves assets/props/branches/branches.blend.

    tools/render blender/props/branches/build.py

The plinth fills lobby_branches of config/hotel_layout.yaml exactly; vessel and branches stay above it, inside the same outline.
"""
import math
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sofa"))
import soft  # noqa: E402

kit = soft.kit
OUT = kit.ROOT / "assets/props/branches/branches.blend"
W, D, H = soft.size("lobby_branches")
PLINTH, NECK = .70, .325                    # height of the plinth, and of the vessel
LIMIT = min(W, D) / 2 - .012
VESSEL = [(0, 0), (.058, 0), (.064, .003), (.066, .010), (.084, .040), (.108, .085), (.122, .130), (.124, .165), (.115, .200), (.094, .232), (.070, .255), (.055, .272),
          (.050, .288), (.052, .304), (.060, .318), (.0635, .3235), (.0625, .3265), (.0575, .3250), (.047, .305), (.043, .285), (0, .280)]


def plain(name, colour, rough):
    m = bpy.data.materials.new(name)
    p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Base Color"].default_value, p.inputs["Roughness"].default_value = (*colour, 1), rough
    return m


def grow(bark, buds, rng, at, way, long, thick, depth, step=.052):
    """One branch: it wanders, kinks at its joints, turns up towards the light and stays over the plinth."""
    way, p = np.array(way, float), np.array(at, float)
    way /= np.linalg.norm(way)
    n = max(3, round(long / step))
    path, dirs = [p.copy()], [way.copy()]
    for i in range(n):
        way = way + rng.normal(0, .15 if i % 2 else .07, 3) + (0, 0, .07 if depth else .035)
        way[:2] -= np.sign(p[:2]) * np.clip(np.abs(p[:2]) - (LIMIT - .075), 0, None) * 11
        way /= np.linalg.norm(way)
        q = p + way * step
        if np.abs(q[:2]).max() > LIMIT - .008 or q[2] > H - .022:
            break
        p = q
        path.append(p.copy()), dirs.append(way.copy())
    if len(path) < 3:
        return
    m = len(path)
    r = thick * (1 - np.linspace(0, 1, m) ** 1.1 * .74) * (1 + .10 * rng.normal(size=m).clip(-1, 1.6))
    r[-1] *= .5
    bark.rod(path, r, 6 if depth == 0 else 4 if depth == 1 else 3)
    side = rng.choice((-1, 1))
    for i in range(2 if depth else 4, m - 1):
        d = dirs[i]
        a = np.cross(d, (0, 0, 1) if abs(d[2]) < .95 else (1, 0, 0))
        a /= np.linalg.norm(a)
        t = rng.uniform(0, 2 * math.pi) if depth else side * rng.uniform(.3, 1.2) + (i % 2) * math.pi
        out = a * math.cos(t) + np.cross(d, a) * math.sin(t)
        if depth < 2 and rng.random() < (.62 if depth == 0 else .34):
            grow(bark, buds, rng, path[i], d * .75 + out * rng.uniform(.6, .95), long * rng.uniform(.26, .46) * (1 - .45 * i / m), r[i] * .60, depth + 1)
        elif depth and rng.random() < .62:
            bud(buds, rng, path[i] + out * r[i] * .8, d * .7 + out, rng.uniform(.010, .016))
    if depth:
        bud(buds, rng, path[-1], dirs[-1], rng.uniform(.015, .024))


def bud(s, rng, at, way, long):
    way = np.array(way) / np.linalg.norm(way)
    path = [at + way * long * q for q in (-.05, .22, .55, 1.0)]
    if max(abs(path[-1][0]), abs(path[-1][1])) < LIMIT and path[-1][2] < H - .004:
        s.rod(path, np.array([.10, .30, .27, .02]) * long, 5)


if __name__ == "__main__":
    kit.start(OUT)
    c = kit.collection("branches", f"Branches in a dark vessel on a plinth, {W} x {D} x {H} m, plinth {PLINTH} m high. Origin: middle of the plinth, on the floor.")
    stone, clay, bark, buds = (kit.Skin(k, True) for k in ("plinth", "vessel", "bark", "buds"))
    stone.board((-W / 2, -D / 2, 0), (W / 2, D / 2, PLINTH), r=.003, steps=2, skip="z", off=(.4, .2))
    clay.turned([(r, PLINTH + z, 0) for r, z in VESSEL], 30, uv_along=True)
    v = np.array(clay.v)                                        # thrown by hand: not quite round, faint rings left by the fingers
    a, z = np.arctan2(v[:, 1], v[:, 0]), v[:, 2] - PLINTH
    k = 1 + (.012 * np.sin(2 * a + 1 + 6 * z) + .006 * np.sin(3 * a + 9 * z)) * np.clip(z / .1, 0, 1)
    clay.v = np.column_stack([v[:, 0] * k, v[:, 1] * k, v[:, 2]]).tolist()
    rng = np.random.default_rng(29)
    for t, lean, long, thick in ((.4, .20, .96, .0088), (1.9, .13, .84, .0072), (3.3, .25, .88, .0080), (4.4, .10, .70, .0062), (5.5, .22, .58, .0058), (2.6, .16, .93, .0070), (.9, .08, .99, .0066)):
        d = np.array([math.cos(t), math.sin(t), 0])
        grow(bark, buds, rng, d * .012 + (0, 0, PLINTH + .283), d * lean + (0, 0, 1), long, thick, 0)
    stone.make("branches_plinth", c, [kit.hm.load("travertine_plain")["travertine_plain"]], 40)
    clay.make("branches_vessel", c, [plain("vessel_dark_glaze", (.020, .016, .013), .34)], 60, weigh=False)
    bark.make("branches_wood", c, [plain("branch_bark", (.060, .036, .022), .78)], 80, weigh=False)
    buds.make("branches_buds", c, [plain("branch_buds", (.62, .47, .36), .60)], 80, weigh=False)
    kit.finish(OUT, [c])
