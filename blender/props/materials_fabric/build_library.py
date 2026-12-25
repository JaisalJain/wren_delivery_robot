"""Builds assets/props/materials_fabric/materials_fabric.blend: the fabric materials, the corridor runner and the lobby rug.

    tools/render blender/props/materials_fabric/build_library.py
"""
import math
import sys
from pathlib import Path

import bpy
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fabrics


ASSET = fabrics.ASSET
W = fabrics.RUNNER                      # runner width
RUG = (3.6, 2.6)


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.unit_settings.system = "METRIC"
    s.render.engine = "CYCLES"
    return s


def collection(name, text, offset=(0, 0, 0)):
    c = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(c)
    c.instance_offset = offset
    c["about"] = text
    c.asset_mark()
    c.asset_data.description = text
    return c


def mesh(name, coll, verts, faces, uvs, mats, face_mat, smooth=True):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    for m in mats:
        me.materials.append(m)
    me.polygons.foreach_set("material_index", face_mat)
    if smooth:
        me.polygons.foreach_set("use_smooth", [True] * len(faces))
    uv = me.uv_layers.new(name="UVMap")
    uv.data.foreach_set("uv", [c for f in uvs for p in f for c in p])
    me.validate()
    o = bpy.data.objects.new(name, me)
    coll.objects.link(o)
    return o


# ---------------------------------------------------------------- runner

def runner(coll, gz):
    """Flat top at z = 0, a soft shoulder, then the whipped edge: a cord of yarn 7 mm wide that ends on the floor beside it."""
    p = fabrics.runner_plan()
    h, cx, cy = p["h"], p["cx"], p["cy"]
    sfx = "_gz" if gz else ""
    mats = [bpy.data.materials[f"fabric_runner_{k}{sfx}"] for k in ("strip", "corner", "end")]
    # Section across the width: distance from the edge and height. The cord stands a little lower than the pile, with a groove between.
    prof = [(0.0, -0.014), (0.0, -0.0048), (0.0007, -0.0029), (0.0021, -0.0015), (0.0037, -0.0011), (0.0053, -0.0016), (0.0068, -0.0030),
            (0.0082, -0.0036), (0.0095, -0.0017), (0.0125, -0.0005), (0.018, 0.0)]
    e = len(prof)
    cuts = [d for d, _ in prof] + [0.09 * W, 0.3 * W, 0.5 * W]
    zs = [z for _, z in prof] + [0, 0, 0]
    a = cuts + [W - d for d in cuts[-2::-1]]
    za = zs + zs[-2::-1]
    da = [min(u, W - u) for u in a]
    V, F, U, M = [], [], [], []

    def patch(us, vs, zu, zv, place, mat, uvf, du=da, dv=None):
        """du, dv: how far each cut lies from the carpet's edge. The nearer edge decides the height, so the cord mitres at corners."""
        base = len(V)
        dv = dv or [W] * len(vs)
        for j, v in enumerate(vs):
            for i, u in enumerate(us):
                V.append((*place(u, v), min(zu[i], zv[j]) if du[i] == dv[j] else zu[i] if du[i] < dv[j] else zv[j]))
        n = len(us)
        for j in range(len(vs) - 1):
            for i in range(n - 1):
                q = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
                F.append([base + b_ * n + a_ for a_, b_ in q])
                U.append([uvf(us[a_], vs[b_], zu[a_], zv[b_]) for a_, b_ in q])
                M.append(mat)

    def across(u, z):                                       # vertical binding faces still get a sliver of texture
        return u + (0.004 if u < W / 2 else -0.004) * min(1, max(0, (-z - 0.0048) / 0.0092))

    flat = lambda n: [0.0] * n
    # straight lengths: u across, v along. UV right-handed on every piece.
    def straight(length, start_v, place):
        k = max(2, round(length / 0.9))
        vs = [length * i / k for i in range(k + 1)]
        patch(a, vs, za, flat(k + 1), place, 0, lambda u, v, zu, zv: (across(u, zu) / W, start_v + v / W))

    end_v = cuts[:e] + [0.4, 0.9, 1.35, W]
    end_z = zs[:e] + [0, 0, 0, 0]
    # corridor, heading east: u runs from north to south
    west = p["x0"]
    patch(a, end_v, za, end_z, lambda u, v: (west + v, cy + h - u), 2, lambda u, v, zu, zv: (across(u, zu) / W, across(v, zv) / W), dv=end_v)
    straight(cx - h - (west + W), 1.0, lambda u, v: (west + W + v, cy + h - u))
    # corner: in from the west, out to the north; the outer edges are south and east
    cu = [0.0, 0.6, 1.2] + [W - d for d in cuts[e - 1::-1]]
    cz = [0, 0, 0] + zs[e - 1::-1]
    cd = [W, W, W] + cuts[e - 1::-1]
    patch(cu, [W - c for c in cu[::-1]], cz, cz[::-1], lambda u, v: (cx - h + u, cy - h + v), 1,
          lambda u, v, zu, zv: (across(u, zu) / W, across(v, zv) / W), cd, cd[::-1])
    # wing, heading north
    north = p["y1"]
    straight(north - W - (cy + h), 0.0, lambda u, v: (cx - h + u, cy + h + v))
    patch(a, end_v, za, end_z, lambda u, v: (cx + h - u, north - v), 2, lambda u, v, zu, zv: (across(u, zu) / W, across(v, zv) / W), dv=end_v)
    o = mesh(f"runner{'' if gz else '_cycles'}", coll, V, F, U, mats, M)
    return o


# ---------------------------------------------------------------- rug

def rug(coll, gz):
    lx, ly = RUG
    rng = np.random.default_rng(4)
    nx, ny = 60, 44
    edge = [(0.0, 0.0), (0.0, 0.0045), (0.0015, 0.0075), (0.005, 0.0092), (0.012, 0.0100)]
    ax = [d for d, _ in edge] + list(np.linspace(0.06, lx - 0.06, nx)) + [lx - d for d, _ in edge[::-1]]
    ay = [d for d, _ in edge] + list(np.linspace(0.06, ly - 0.06, ny)) + [ly - d for d, _ in edge[::-1]]
    top = 0.0100
    zx = [z for _, z in edge] + [top] * nx + [z for _, z in edge[::-1]]
    zy = [z for _, z in edge] + [top] * ny + [z for _, z in edge[::-1]]
    ph = rng.uniform(0, 6.28, 8)

    def lie(x, y):                                          # a heavy rug still rises and falls a little
        return 0.0007 * (math.sin(x * 2.1 + ph[0]) * math.cos(y * 1.7 + ph[1]) + 0.7 * math.sin(x * 4.3 + y * 2.9 + ph[2])) + 0.0012

    V, F, U, M = [], [], [], []
    for j, y in enumerate(ay):
        for i, x in enumerate(ax):
            z = min(zx[i], zy[j])
            k = z / top
            wob = 0.0025 * math.sin(x * 3.1 + ph[3]) + 0.0015 * math.sin(x * 7.7 + ph[4])      # selvedge is never quite straight
            woy = 0.0030 * math.sin(y * 2.7 + ph[5]) + 0.0015 * math.sin(y * 8.3 + ph[6])
            e = abs(y / ly * 2 - 1) ** 6
            ex = abs(x / lx * 2 - 1) ** 6
            V.append((x - lx / 2 + woy * ex, y - ly / 2 + wob * e, z + k * lie(x, y)))
    n = len(ax)
    for j in range(len(ay) - 1):
        for i in range(n - 1):
            q = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
            F.append([b * n + a for a, b in q])
            U.append([(min(max(ax[a] / lx, 0.001), 0.999), min(max(ay[b] / ly, 0.001), 0.999)) for a, b in q])
            M.append(0)
    sfx = "_gz" if gz else ""
    r = mesh(f"rug_lobby{'' if gz else '_cycles'}", coll, V, F, U, [bpy.data.materials["fabric_rug_lobby" + sfx]], M)
    # Fringe: the warp ends, knotted in bunches, lying as they were last combed.
    V, F, U, M = [], [], [], []
    for side in (-1, 1):
        m = 188
        for t in range(m):
            y0 = -ly / 2 + 0.012 + (ly - 0.024) * (t + 0.5) / m + rng.normal(0, 0.0012)
            ln, sway, w = rng.uniform(0.048, 0.066), rng.normal(0, 0.007), rng.uniform(0.0036, 0.0050)
            x0 = side * (lx / 2 - 0.004)
            woy = 0.0030 * math.sin((y0 + ly / 2) * 2.7 + ph[5]) + 0.0015 * math.sin((y0 + ly / 2) * 8.3 + ph[6])
            x0 += woy
            st = [(0.0, 0.55, 0.0046), (0.10, 0.75, 0.0052), (0.17, 0.95, 0.0050), (0.24, 0.55, 0.0034), (0.6, 0.95, 0.0026), (1.0, 1.25, 0.0012)]
            base = len(V)
            for f, wf, hz in st:
                x, y = x0 + side * f * ln, y0 + sway * f ** 1.6
                hw = w * wf / 2
                for a_, z in ((-hw, 0.0004), (-hw * 0.55, hz * 0.8), (hw * 0.55, hz * 0.8), (hw, 0.0004)):
                    V.append((x, y + a_, z))
            for s_ in range(len(st) - 1):
                for c in range(3):
                    q = [base + s_ * 4 + c, base + (s_ + 1) * 4 + c, base + (s_ + 1) * 4 + c + 1, base + s_ * 4 + c + 1]
                    if side < 0:
                        q = q[::-1]
                    F.append(q)
                    U.append([(V[k][1] / 0.5, V[k][0] / 0.5) for k in q])
                    M.append(0)
    mat = bpy.data.materials["fabric_linen_curtain" + sfx]
    f = mesh(f"rug_lobby_fringe{'' if gz else '_cycles'}", coll, V, F, U, [mat], M)
    return r, f


# ---------------------------------------------------------------- swatches: carry the plain materials in one GLB

def swatches(coll):
    names = [m.name for m in bpy.data.materials if m.name.endswith("_gz") and "runner" not in m.name and "rug" not in m.name]
    for i, n in enumerate(sorted(names)):
        s, x = 0.25, 0.6 * i
        v = [(x - s, -s, 0), (x + s, -s, 0), (x + s, s, 0), (x - s, s, 0)]
        mesh("swatch_" + n[:-3], coll, v, [[0, 1, 2, 3]], [[(0, 0), (1, 0), (1, 1), (0, 1)]], [bpy.data.materials[n]], [0], False)


def tris(c):
    t = 0
    for o in c.objects:
        if o.type == "MESH":
            o.data.calc_loop_triangles()
            t += len(o.data.loop_triangles)
    return t


def export(colls, path):
    bpy.ops.object.select_all(action="DESELECT")
    for c in colls:
        for o in c.objects:
            o.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_yup=False, export_apply=True,
                              export_lights=False, export_cameras=False, export_image_format="AUTO", export_tangents=False)
    print("GLB", path.name, round(path.stat().st_size / 1e6, 2), "MB")


def main():
    reset()
    fabrics.build_all()
    run = collection("runner", "Corridor runner in hotel coordinates: link at the layout origin. Pile top at z = 0, underside at -0.014 m.")
    runner(run, True)
    rug_c = collection("rug_lobby", "Lobby rug 3.6 x 2.6 m plus fringe. Origin: centre, on the floor. Long side along X.")
    rug(rug_c, True)
    run_f = collection("runner_fine", "Corridor runner for Cycles, same outline as `runner`.")
    runner(run_f, False)
    rug_f = collection("rug_lobby_fine", "Lobby rug for Cycles, same outline as `rug_lobby`.")
    rug(rug_f, False)
    sw = collection("swatches", "Half-metre squares carrying each repeating fabric to GLB. Not for the hotel.")
    swatches(sw)
    for c in (run, rug_c, run_f, rug_f):
        print("TRIS", c.name, tris(c))
    ASSET.mkdir(parents=True, exist_ok=True)
    out = ASSET / "materials_fabric.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(out), compress=True)
    bpy.ops.file.make_paths_relative()
    bpy.ops.wm.save_as_mainfile(filepath=str(out), compress=True)
    export([sw], ASSET / "materials_fabric.glb")
    export([run], ASSET / "runner.glb")
    export([rug_c], ASSET / "rug_lobby.glb")
    print("IMAGES", sorted({i.filepath for i in bpy.data.images}))


main()
