"""Builds the framed pictures and saves assets/props/art_frames/art_frames.blend and .glb.

    python3 blender/props/art_frames/make_textures.py       (once, for the pictures, the mounts and the gilding)
    tools/render blender/props/art_frames/build.py

One collection per variant for real time, and one ending in _fine for path tracing. The two share their meshes; the fine one adds the
glass, and its picture light really shines.
"""
import math
import sys
import zlib
from pathlib import Path

import bpy
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "tag_panel"), str(HERE)]
import kit  # noqa: E402
from mitre import frame  # noqa: E402
from pieces import BOARD, DEPTH, FOOT, FRAMES, GLASS, MOUNT, OUT, PICTURES, TEX  # noqa: E402

GILT_TILE = 1.2                 # metres of frame that one gilding picture covers
MOUNT_U, MOUNT_V = .52, .120 / .46
CORE = .97                      # row of the mount picture with the white core
REACH, DROP = .165, .046        # picture light: from the wall, and above the frame
TUBE_R, TUBE_OPEN = .0115, 62   # its tube, and half of the angle left open below
LUMENS = 85                    # of the longest lamp; the shorter ones in proportion
# Turned parts of the lamp: (radius, height, 1 for a narrow bevel)
ROSE = [(.0145, 0, 0), (.0145, .0026, 1), (.0138, .0034, 0), (.0104, .0038, 0), (.0096, .0062, 1), (.0088, .0070, 0), (.0056, .0078, 0), (.0042, .0104, 0)]
END = [(.0112, -.0060, 0), (.0121, -.0056, 1), (.0123, -.0050, 0), (.0123, -.0014, 1), (.0118, -.0004, 0), (.0092, .0002, 0), (.0040, .0004, 0), (.0034, .0014, 1), (.0022, .0022, 0)]


def mount(w, h, lip, iw, ih, line, seed):
    """The board with its window, cut at 45 degrees. w, h: frame outside; iw, ih: what shows of the picture."""
    s, rng = kit.Shape(), np.random.default_rng(seed + 1)
    hw, hh, cut = w / 2 - lip + .004, h / 2 - lip + .004, BOARD
    x0, x1, z0, z1 = -hw, hw, -hh, hh
    a0, a1, b0, b1 = -iw / 2, iw / 2, FOOT / 2 - ih / 2, FOOT / 2 + ih / 2
    outer = np.array([(x0, z0), (x1, z0), (x1, z1), (x0, z1)])
    window = np.array([(a0, b0), (a1, b0), (a1, b1), (a0, b1)])
    edge = window + np.array([(-cut, -cut), (cut, -cut), (cut, cut), (-cut, cut)])
    base = .48 if line else 0.0
    for k in range(4):
        i, j = k, (k + 1) % 4
        ax = k % 2                                      # this side runs along x or along z
        u0 = rng.uniform(0, 1)
        deep = abs(outer[i][1 - ax] - edge[i][1 - ax])
        U = lambda p: p[ax] * (1 if k < 2 else -1) / MOUNT_U + u0
        p3 = lambda p, d: (p[0], -d, p[1])
        s.grid([[p3(outer[i], MOUNT), p3(outer[j], MOUNT)], [p3(edge[i], MOUNT), p3(edge[j], MOUNT)]],
               [[(U(outer[i]), base + deep / MOUNT_V), (U(outer[j]), base + deep / MOUNT_V)], [(U(edge[i]), base + .002), (U(edge[j]), base + .002)]])
        s.grid([[p3(edge[i], MOUNT), p3(edge[j], MOUNT)], [p3(window[i], MOUNT - cut), p3(window[j], MOUNT - cut)]],
               [[(U(edge[i]), CORE), (U(edge[j]), CORE)], [(U(window[i]), CORE + .01), (U(window[j]), CORE + .01)]])
        assert deep / MOUNT_V < .46, "mount wider than its picture"
    return s, window


def sheet(window, d):
    s = kit.Shape()
    s.cap([(x, -d, z) for x, z in window], [(0, 0), (1, 0), (1, 1), (0, 1)])
    return s


def lamp(top, length):
    """A long brass tube, open below, on two bent arms from the wall."""
    s, lens = kit.Shape(), kit.Shape()
    zc, half, n = top + DROP, length / 2, 12
    zp = zc + .004                                      # height of the two roses on the wall
    a0 = math.radians(TUBE_OPEN)
    at = lambda r, t: (-REACH + r * np.sin(t), zc - r * np.cos(t))
    t = np.linspace(a0, 2 * math.pi - a0, n + 1)
    lean = math.radians(-24)                            # the opening looks back at the picture
    arc = lambda r, tt: np.stack(at(r, tt - lean), -1)
    o, i = arc(TUBE_R, t), arc(TUBE_R - .0011, t)
    row = lambda line: [[(x, *p) for p in line] for x in (half, -half)]
    s.grid(row(o[::-1]))
    s.grid(row(i))
    s.grid(row(np.stack([i[-1], o[-1]])), None, [1])
    s.grid(row(np.stack([o[0], i[0]])), None, [1])
    for side in ("x", "-x"):
        s.turned([(r, half + h, k) for r, h, k in END], 16, kit.axis(side, (0, -REACH, zc)), top=True)
        s.turned([(.0118, -half + .0058, 0), (.0116, -half + .0058, 0)], 16, kit.axis("-x" if side == "x" else "x", (0, -REACH, zc)), top=True)
    chord = arc(TUBE_R - .0022, np.array([a0 + .12, 2 * math.pi - a0 - .12]))
    m = half - .008
    lens.cap([(m, *chord[0]), (m, *chord[1]), (-m, *chord[1]), (-m, *chord[0])])
    face = lens.v[0]
    if np.cross(face[1] - face[0], face[3] - face[0])[2] > 0:       # looks down
        lens = kit.Shape()
        lens.cap(face[::-1])
    # Two arms, near the ends: the spot in the ceiling then throws their shadows beside the picture instead of across it
    q = np.linspace(0, 1, 11)[:, None]
    p0, p1, p2, p3 = (np.array(v) for v in ((-.0090, zp), (-.085, zp + .008), (-REACH, zp + .052), (-REACH, zc + TUBE_R + .003)))
    path = (1 - q) ** 3 * p0 + 3 * (1 - q) ** 2 * q * p1 + 3 * (1 - q) * q ** 2 * p2 + q ** 3 * p3
    for x in (-1, 1):
        x = x * (half - .026)
        s.turned(ROSE, 14, kit.axis("-y", (x, 0, zp)))
        s.pipe(np.concatenate([np.full((11, 1), x), path], 1), .0028, 8)
        s.turned([(.0060, TUBE_R - .0010, 0), (.0060, TUBE_R + .0022, 1), (.0054, TUBE_R + .0032, 0), (.0040, TUBE_R + .0046, 0), (.0040, TUBE_R + .0074, 1), (.0027, TUBE_R + .0082, 0)],
                 10, kit.axis("z", (x, -REACH, zc)))
    mid = chord.mean(0)
    return s, lens, (0, float(mid[0]), float(mid[1])), 2 * m * float(np.linalg.norm(chord[1] - chord[0]))


def glass():
    """Picture glass with an anti-reflection coating: clear, a faint mirror at a flat angle, no body of its own."""
    m = bpy.data.materials.new("picture_glass")
    t = m.node_tree
    for n in list(t.nodes):
        t.nodes.remove(n)
    N = lambda k: t.nodes.new("ShaderNode" + k)
    out, mix, clear, shine, fr, less = N("OutputMaterial"), N("MixShader"), N("BsdfTransparent"), N("BsdfAnisotropic"), N("Fresnel"), N("Math")
    clear.inputs[0].default_value = (.985, .988, .985, 1)
    shine.inputs["Roughness"].default_value = .02
    fr.inputs["IOR"].default_value = 1.5
    less.operation, less.inputs[1].default_value = "MULTIPLY", .45
    for a, b in ((fr.outputs[0], less.inputs[0]), (less.outputs[0], mix.inputs[0]), (clear.outputs[0], mix.inputs[1]), (shine.outputs[0], mix.inputs[2]), (mix.outputs[0], out.inputs[0])):
        t.links.new(a, b)
    return m


def gilding(name, metal):
    m = kit.pictured(name, TEX, "gilt")
    if metal:
        p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        m.node_tree.links.new(kit.picture(m.node_tree, TEX / "gilt_metallic.jpg", False), p.inputs["Metallic"])
    return m


def main():
    kit.new_file(OUT / "art_frames.blend")
    board = kit.pictured("art_mount", TEX, "mount")
    gold, gold_live, pane = gilding("gilt_worn", True), gilding("gilt_worn_gz", False), glass()
    lens_live = kit.glowing("glow_art_lens", 1.0, tuple(min(v, 2.5) for v in kit.warm(2700)))
    lens_fine = {}
    live, table = [], []
    for variant in dict.fromkeys(k.replace("_left", "").replace("_right", "") for k in PICTURES):
        c = kit.collection(variant, "Real-time version. Origin: middle of the back, on the plaster. Front faces -Y.")
        f = kit.collection(variant + "_fine", "For path-traced pictures: with glass, and the picture light shines by itself.")
        live.append(c)

        def both(name, shape, mats, **k):
            o = kit.add(c, f"{name}_{variant}{part}", shape, mats, **k)
            f.objects.link(o)
            return o
        for key in [k for k in PICTURES if k == variant or k.startswith(variant + "_") and variant == "pair"]:
            p, part = PICTURES[key], key[len(variant):]
            seed, x = zlib.crc32(key.encode()), p.get("x", 0)
            m, t, bsdf = kit.principled(f"art_{key}", (.8, .75, .66), .82, .2)
            image = kit.picture(t, TEX / f"art_{key}.jpg", True)
            t.links.new(image, bsdf.inputs["Base Color"])
            px, py = image.node.image.size
            iw, ih, pr = p["size"], p["size"] * py / px, FRAMES[p["frame"]]
            lip = pr[-1][0]
            w, h = iw + 2 * (p["border"] + lip), ih + 2 * (p["border"] + lip) + FOOT
            shape = frame(w, h, pr, seed, GILT_TILE if p["frame"] == "gilt" else None)
            if p["frame"] == "gilt":            # gold leaf has to be metal in Cycles and a painted colour in Gazebo's baked light
                kit.add(c, f"art_frame_{key}", shape, [gold_live], sharp=50)
                kit.add(f, f"art_frame_{key}_fine", shape, [gold], sharp=50)
            else:
                both("metal_art_frame" if p["frame"] == "brass" else "art_frame", shape, kit.brass(True) if p["frame"] == "brass" else [kit.hm.load("walnut_solid")["walnut_solid"]], sharp=50)
            s, window = mount(w, h, lip, iw, ih, p["line"], seed)
            both("art_mount", s, [board], sharp=20)
            both("art_print", sheet(window, MOUNT - BOARD), [m], weigh=False)
            hw, hh = w / 2 - lip + .002, h / 2 - lip + .002
            kit.add(f, f"art_glass_{key}", sheet([(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)], GLASS), [pane], weigh=False)
            if p.get("lamp"):
                s, lens, at, area = lamp(h / 2, p["lamp"])
                both("metal_art_lamp", s, kit.brass(True))
                lm = LUMENS * p["lamp"] / .66
                lens_fine[key] = kit.glowing(f"glow_art_lens_{key}_fine", lm * kit.lights.PER_LUMEN / (math.pi * area), kit.warm(2700))
                kit.add(c, f"glow_art_lens_{key}", lens, [lens_live], weigh=False)
                kit.add(f, f"glow_art_lens_{key}_fine", lens, [lens_fine[key]], weigh=False)
                kit.mark(c, f"light_0.{key}", at)
            if x:
                for o in {o for q in (c, f) for o in q.objects if o.name.replace("_fine", "").endswith(part)}:
                    o.data.transform(kit.lights.Matrix.Translation((x, 0, 0)))
            box = np.array([v.co for o in c.objects if o.type == "MESH" and "lamp" not in o.name and "lens" not in o.name for v in o.data.vertices])
            assert -box[:, 1].min() <= DEPTH + 1e-6 and box[:, 1].max() <= 0
            table.append(f"{key:12s} {w * 100:5.1f} x {h * 100:4.1f} cm, picture {iw * 100:.1f} x {ih * 100:.1f}, {p['frame']}")
        print("back faces seen in %s: %d of %d rays" % (variant, *kit.facing(c, reach=1.5, rays=3000, behind=lambda d: d[1] > -.05)))
    print("\n".join(table))
    kit.finish(OUT / "art_frames.blend", live + [bpy.data.collections[c.name + "_fine"] for c in live])
    x = 0.0                                     # one beside the other in the GLB
    for c in live:
        for o in c.objects:
            if o.type == "MESH":
                o.location.x += x
        x += 1.2
    kit.write_glb(live, OUT / "art_frames.glb")


main()
