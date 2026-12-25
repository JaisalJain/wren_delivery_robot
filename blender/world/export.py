"""Turns the baked hotel into what Gazebo reads: one GLB per finish and zone, light maps, reflections and world.json.

    tools/render --blend LIVE.blend blender/world/export.py [ZONE...] [--bake DIR] [--out DIR] [--keep-light]

world.json lists every mesh with the pictures its material needs, all paths from the top of the repository. Whoever
writes the Gazebo world only copies them into <visual><material><pbr>.

Gazebo shows colour x (light map + ambient) / pi and has no camera curve of its own. So the camera's exposure, white
balance and contrast curve are worked into the light map here:
light map = pi x what the camera would show / the surface's own colour - ambient.
Reflections get the same treatment: what the camera would show of the reflection in that metal / the metal's colour.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Euler, Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assemble  # noqa: E402
import finishes  # noqa: E402
import hdr_dds  # noqa: E402
from design import ROOT, SIDES  # noqa: E402

BRASS = (.381, .254, .093)      # mean colour of the aged brass, for its reflections
# A cube picture taken from one point misses the lamps close by, and Gazebo adds its shine after the camera curve. Measured against Cycles:
GAIN = {"metal": (1.6, 1.6, 1.6), "gloss": (.5, .5, .5), "lobby_metal": (1.36, 1.20, .96), "sconce_metal": (3.9, 3.15, 2.15)}
SHINY = ("walnut_veneer", "walnut_solid", "travertine", "marble", "glass", "lacquer", "leather", "door_enamel")       # other finishes are matt, and flutes would glitter: no reflections
BACKGROUND = [.02, .03, .06]    # where nothing is drawn
TAG_GLOW = [.55, .51, .44]      # the printed tags have no light map: this stands for the little light above each panel
AMBIENT = [.045, .034, .020]    # the world's own even light, already taken off the light maps; as warm as they are, or shadows turn yellow
NEAREST = {"lifts": "lobby"}     # zones without a probe of their own; the others take the corridor's
SHADE = {"glow_shade": (.80, .82, .80)}     # sconce shades bring a picture of their own glow, made without the hotel's camera; the other lamps' fits as it is
BRASS_ROUGH = .7                # one even roughness and no normal picture: on parts one or two pixels wide, fine relief breaks into bright dots
HINGES = .25                    # they stand in the dark gap beside a door leaf, which the reflections do not know
RETOUCH = {                     # corrections to the light of single finishes, measured against Cycles: colour, and a power that lifts the shadows
    ("corridor", "fabric_runner"): ((1.55, 1.05, 1.02), .62), ("wing", "fabric_runner"): ((1.55, 1.05, 1.02), .62),       # wool's own sheen
    ("lobby", "marble_green_bookmatch"): ((1.15, .67, .58), 1), ("corridor", "marble_green_bookmatch"): ((1.6, .88, .9), 1), ("wing", "marble_green_bookmatch"): ((1.6, .88, .9), 1),
    **{(z, "art_"): ((.80, .77, .75), 1) for z in ("corridor", "wing", "lobby")},      # paper behind glass
    ("lobby", "fabric_mohair_moss"): ((1.5, 1.5, 1.5), 1), ("lobby", "fabric_mohair_rust"): ((1.2, 1.2, 1.2), 1),       # the pile's sheen
    ("lifts", "brass_lift"): ((.77, .70, .56), 1)}     # brass baked as paint, against brass that mirrors the room
HAZE = .012                     # what a rough surface throws back uncoloured, on top of its own colour
EVEN = ("art_", "marble_green")      # fine drawing on them, which a coarse light map would answer with ghosts of its own
REEDED = {"brass_lift": 14, "walnut_flute": 5}      # upright reeds, narrow against the pixels of their light map: evened out along them, over so many pixels


def pixels(im):
    """Values in linear light. Leave a loaded picture's colour space as Blender finds it: `Image.save` writes even
    OpenEXR in sRGB and says so in the file."""
    a = np.empty(len(im.pixels), "f4")
    im.pixels.foreach_get(a)
    return a.reshape(im.size[1], im.size[0], -1)


def to_linear(v):
    return np.where(v <= .04045, v / 12.92, ((v + .055) / 1.055) ** 2.4)


def through_camera(rgb, work):
    """Real light values to what the screen shows (linear), by the scene's own colour settings."""
    h, w = rgb.shape[:2]
    im = bpy.data.images.new("curve", w, h, alpha=False, float_buffer=True)
    im.colorspace_settings.name = "Linear Rec.709"
    im.pixels.foreach_set(np.dstack([rgb, np.ones((h, w), "f4")]).astype("f4").ravel())
    scene = bpy.context.scene
    s = scene.render.image_settings
    s.file_format, s.color_mode, s.color_depth = "PNG", "RGB", "16"
    f = work / "curve.png"
    im.save_render(str(f), scene=scene)
    bpy.data.images.remove(im)
    back = bpy.data.images.load(str(f))
    back.colorspace_settings.name = "Non-Color"
    out = pixels(back)[..., :3]
    bpy.data.images.remove(back)
    return to_linear(out)


def clean(rgb, work):
    """Takes the grain out of baked light with the renderer's own denoiser."""
    h, w = rgb.shape[:2]
    im = bpy.data.images.new("grain", w, h, alpha=False, float_buffer=True)
    im.colorspace_settings.name = "Linear Rec.709"
    im.pixels.foreach_set(np.dstack([rgb, np.ones((h, w), "f4")]).astype("f4").ravel())
    f = work / "grain.exr"
    im.filepath_raw, im.file_format = str(f), "OPEN_EXR"
    im.save()
    bpy.data.images.remove(im)
    sc = bpy.data.scenes.new("clean")
    t = bpy.data.node_groups.new("clean", "CompositorNodeTree")
    t.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    sc.compositing_node_group = t
    src, dn, out = t.nodes.new("CompositorNodeImage"), t.nodes.new("CompositorNodeDenoise"), t.nodes.new("NodeGroupOutput")
    src.image = bpy.data.images.load(str(f))
    t.links.new(src.outputs[0], dn.inputs[0])
    t.links.new(dn.outputs[0], out.inputs[0])
    r = sc.render
    r.resolution_x, r.resolution_y, r.resolution_percentage, r.use_compositing = w, h, 100, True
    r.image_settings.file_format, r.image_settings.color_depth = "OPEN_EXR", "32"
    r.filepath = str(work / "clean.exr")
    bpy.ops.render.render(write_still=True, scene=sc.name)
    back = bpy.data.images.load(r.filepath)
    out = pixels(back)[..., :3].copy()
    bpy.data.images.remove(back)
    bpy.data.scenes.remove(sc)
    return out


def covered(o, size, only=None):
    """The pixels of the light map that belong to one object, with the margin round them. only: which of its triangles."""
    me = o.data
    me.calc_loop_triangles()
    uv, tri = np.empty(len(me.loops) * 2, "f4"), np.empty(len(me.loop_triangles) * 3, "i4")
    me.uv_layers["Lightmap"].data.foreach_get("uv", uv)
    me.loop_triangles.foreach_get("loops", tri)
    m = np.zeros((size, size), bool)
    uv = uv.reshape(-1, 2)[tri].reshape(-1, 3, 2)
    for a, b, c in (uv if only is None else uv[only(o, uv)]) * size - .5:
        lo, hi = np.maximum(np.floor(np.minimum(np.minimum(a, b), c)), 0).astype(int), np.ceil(np.maximum(np.maximum(a, b), c)).astype(int) + 1
        y, x = np.mgrid[lo[1]:min(hi[1], size), lo[0]:min(hi[0], size)]
        side = [(q[0] - p[0]) * (y - p[1]) - (q[1] - p[1]) * (x - p[0]) for p, q in ((a, b), (b, c), (c, a))]
        m[y, x] |= np.all([s >= -1 for s in side], 0) | np.all([s <= 1 for s in side], 0)
    for _ in range(3):
        for to, by in ((np.s_[1:], np.s_[:-1]), (np.s_[:-1], np.s_[1:]), (np.s_[:, 1:], np.s_[:, :-1]), (np.s_[:, :-1], np.s_[:, 1:])):
            m[to] |= m[by].copy()
    return m


def upright(axis):
    """Picks the triangles on which the height of the hotel runs along one axis of the light map: 0 across it, 1 up it."""
    def pick(o, uv):
        z = np.array([[(o.matrix_world @ o.data.vertices[i].co).z for i in t.vertices] for t in o.data.loop_triangles])
        a, b, dz, dy = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0], z[:, 1] - z[:, 0], z[:, 2] - z[:, 0]
        g = np.abs(np.stack([dz * b[:, 1] - dy * a[:, 1], dy * a[:, 0] - dz * b[:, 0]]))         # slope of the height along u and along v
        return (g[axis] > g[1 - axis]) & (g.max(0) > 0)
    return pick


def combed(E, o, used, reach):
    """Evens the light out along upright reeds and not across them: grain on them looks like rust. reach: pixels."""
    for axis in (0, 1):
        m = covered(o, E.shape[0], upright(axis)) & used
        if not m.any():
            continue
        total, weight = np.zeros_like(E), np.zeros(m.shape, "f4")
        for k in range(-2 * reach, 2 * reach + 1):
            g, there = math.exp(-.5 * (k / reach) ** 2), np.roll(m, k, 1 - axis)
            total += g * np.roll(E, k, 1 - axis) * there[..., None]
            weight += g * there
        E[m] = total[m] / weight[m][:, None]
    return E


def light_map(zone, bake, out, ambient):
    light, colour, seen = (bpy.data.images.load(str(bake / f"{zone}_{w}.exr")) for w in ("light", "colour", "seen"))
    E = pixels(light)[..., :3].copy()
    more = sorted(bake.glob(f"{zone}_light[1-9].exr"))
    for f in more:
        im = bpy.data.images.load(str(f))
        E += pixels(im)[..., :3]
        bpy.data.images.remove(im)
    E, A, used = clean(E / (1 + len(more)), bake), np.clip(pixels(colour)[..., :3], .012, 1), pixels(colour)[..., 3] > .5
    for o in (o for o in bpy.data.objects if o.get("zone") == zone and o.get("finish", "").startswith(tuple(REEDED))):
        E = combed(E, o, used, next(v for k, v in REEDED.items() if o["finish"].startswith(k)))
    S = np.clip(pixels(seen)[..., :3], .004, 1)
    for o in (o for o in bpy.data.objects if o.get("zone") == zone and o.get("kind") == "lit" and o.get("finish", "").startswith(EVEN)):
        m = covered(o, E.shape[0])
        S[m], A[m] = S[m & used].mean(0), A[m & used].mean(0)
    lm = np.pi * through_camera(E * (S + HAZE), bake) / A - np.array(ambient, 'f4')
    for (z, finish), (gain, power) in RETOUCH.items():
        for o in (o for o in bpy.data.objects if z == zone == o.get("zone") and o.get("kind") in ("lit", "brass") and o["finish"].startswith(finish)):
            m = covered(o, lm.shape[0])
            v = np.maximum(lm[m] + np.array(ambient, "f4"), 0)
            bright = v @ np.array((.2126, .7152, .0722), "f4")
            lift = np.maximum(bright / np.percentile(bright, 95), .01).clip(None, 1) ** (power - 1)
            tint = np.where(A[m][:, 1:2] > A[m][:, :1], np.array(gain, "f4"), .75) if "runner" in finish else np.array(gain, "f4")      # not its ochre border
            lm[m] = v * lift[:, None] * tint - np.array(ambient, "f4")
            print(f"  {o.name}: {m.mean():.1%} of the light map retouched, darkest tenth lifted {np.percentile(lift, 90):.2f} times")
    print(f"light map {zone}: {used.mean():.0%} used, middle {np.median(lm[used]):.2f}, brightest 99.9% {np.percentile(lm[used], 99.9):.2f}, "
          f"darker than the ambient light {(lm < 0).all(-1)[used].mean():.2%}")
    f = out / f"{zone}_light.dds"
    hdr_dds.write(f, np.clip(lm, 0, 30)[::-1])
    for im in (light, colour, seen):
        bpy.data.images.remove(im)
    return f


def mixed(seen, n=16, sharp=6):
    """What rough brass mirrors: every direction takes in a wide cone of the room. It has to be mixed before the camera's curve; the other
    way round the bright ceiling turns the brass pale grey. seen: six pictures by side, as they were rendered, first row at the bottom."""
    v = (np.arange(n) + .5) / n * 2 - 1
    x, y = np.meshgrid(v, v)
    flat = np.stack([x, y, -np.ones_like(x)], -1).reshape(-1, 3)
    turned = {s: flat @ np.array(Euler([math.radians(a) for a in SIDES[s]]).to_matrix()).T for s in seen}
    towards = np.concatenate([turned[s] for s in seen])
    far = np.linalg.norm(towards, axis=1)
    towards = towards / far[:, None]
    light = np.concatenate([im.reshape(n, im.shape[0] // n, n, im.shape[1] // n, 3).mean((1, 3)).reshape(-1, 3) for im in seen.values()])
    weight = np.maximum(towards @ towards.T, 0) ** sharp / far[None] ** 3
    out = (weight @ light / weight.sum(1)[:, None]).reshape(len(seen), n, n, 3)
    return {s: out[i].repeat(8, 0).repeat(8, 1).astype("f4") for i, s in enumerate(seen)}


def reflections(name, bake, out):
    """Two cube pictures from the six sides of a probe: one for brass, one for polished stone and varnish."""
    made, seen = {}, {}
    for s in SIDES:
        im = bpy.data.images.load(str(bake / f"probe_{name}" / f"{s}.exr"))
        seen[s] = pixels(im)[..., :3]
        bpy.data.images.remove(im)
    for what, tint in (("metal", BRASS), ("gloss", (1, 1, 1))):
        tint = np.array(tint, "f4")
        gain = np.array(GAIN.get(f"{name}_{what}", GAIN[what]), "f4")
        sides = {s: gain * through_camera(v * tint, bake)[::-1] / tint for s, v in (mixed(seen) if what == "metal" else seen).items()}
        f = out / f"{name}_{what}.dds"
        hdr_dds.write_cube(f, sides, 128)
        made[what] = rel(f)
    return made


def rel(p, library=None):
    f = Path(bpy.path.abspath(str(p), library=library)).resolve()
    if not f.exists():
        raise SystemExit(f"picture not found: {f}")
    return str(f.relative_to(ROOT))


def skyline(tree, out):
    """The view outside, as the camera shows it."""
    im = next(n for n in tree.nodes if n.type == "TEX_IMAGE").image
    tint = next(n for n in tree.nodes if n.type == "VECT_MATH").inputs[1].default_value
    k = next(n for n in tree.nodes if n.type == "EMISSION").inputs["Strength"].default_value
    shown = through_camera(to_linear(pixels(im)[..., :3]) * np.array(tint, "f4") * k, Path(bpy.app.tempdir))
    v = np.where(shown <= .0031308, shown * 12.92, 1.055 * np.maximum(shown, 1e-9) ** (1 / 2.4) - .055)
    h, w = v.shape[:2]
    res = bpy.data.images.new("outside", w, h, alpha=False)
    res.colorspace_settings.name = "Non-Color"
    res.pixels.foreach_set(np.dstack([v, np.ones((h, w))]).astype("f4").ravel())
    f = out / "outside_glow.png"
    res.filepath_raw, res.file_format = str(f), "PNG"
    res.save()
    bpy.data.images.remove(res)
    return f


def axle(link):
    """Where a drive wheel sits in Wren's own frame, from the robot's own file."""
    spec = json.loads((ROOT / "assets/robot/wren.json").read_text())
    at = next(v["at"] for v in spec["visuals"] if v["name"] == "wheel")
    return max(at, key=lambda p: p[1] * (1 if link.startswith("left") else -1))


def surface(mat, out_dir):
    """The pictures and plain values behind a material's main shader."""
    out, t = {}, mat.node_tree
    def picture(sock, *what):
        n = finishes.picture_node(sock, what)
        return rel(n.image.filepath, n.image.library) if n else None
    p = next((n for n in t.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if p is None:
        e = next((n for n in t.nodes if n.type == "EMISSION"), None)
        if e is None:
            return {"colour": [.05, .05, .05], "roughness": .3, "metal": 0.0}
        k = e.inputs["Strength"].default_value
        im = picture(e.inputs["Color"])
        if im:
            return {"colour": [0, 0, 0], "roughness": 1.0, "metal": 0.0, "glow": [1, 1, 1], "glow_map": rel(skyline(t, out_dir))}
        c = through_camera(np.array([[[v * k for v in e.inputs["Color"].default_value[:3]]] * 4] * 4, "f4"), Path(bpy.app.tempdir))[0, 0]
        return {"colour": [0, 0, 0], "roughness": 1.0, "metal": 0.0, "glow": [round(float(v), 4) for v in c]}

    base = p.inputs["Base Color"]
    out["colour_map"], out["normal_map"], out["roughness_map"] = picture(base, "albedo"), picture(p.inputs["Normal"], "normal"), picture(p.inputs["Roughness"], "roughness")
    if not out["colour_map"]:
        out["colour"] = [round(float(v), 4) for v in base.default_value[:3]]
    out["roughness"] = 1.0 if out["roughness_map"] else round(p.inputs["Roughness"].default_value, 3)
    out["metal"] = round(p.inputs["Metallic"].default_value, 3)
    if p.inputs["Emission Strength"].default_value > 0:
        out["glow_map"], k = picture(p.inputs["Emission Color"]), p.inputs["Emission Strength"].default_value
        if out["glow_map"]:
            image = next((n.image for n in p.id_data.nodes if n.type == "TEX_IMAGE" and n.image and "glow" in n.image.name.lower()), None)
            seen_by_camera = image and "/lamps/" in image.filepath.replace("\\", "/")      # that picture was made with the hotel's camera
            out["glow"] = [1.0, 1.0, 1.0] if seen_by_camera else list(next((v for k, v in SHADE.items() if mat.name.startswith(k)), (1, 1, 1)))
        else:
            c = through_camera(np.array([[[v * k for v in p.inputs["Emission Color"].default_value[:3]]] * 4] * 4, "f4"), Path(bpy.app.tempdir))[0, 0]
            out["glow"] = [round(float(v), 4) for v in c]
    return {k: v for k, v in out.items() if v is not None}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("zones", nargs="*")
    ap.add_argument("--bake", default=str(ROOT / "generated/world/bake"))
    ap.add_argument("--out", default=str(ROOT / "assets/world"))
    ap.add_argument("--keep-light", action="store_true", help="use the light maps that are there")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    bake, out = Path(a.bake).resolve(), Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    obs = [o for o in bpy.data.objects if o.get("zone") and o.get("kind") and (not a.zones or o["zone"] in a.zones or o["zone"] == "outside")]
    maps, visuals = {}, []
    for z in sorted({o["zone"] for o in obs}):
        if (bake / f"{z}_light.exr").exists():
            have = out / f"{z}_light.dds"
            maps[z] = rel(have if a.keep_light and have.exists() else light_map(z, bake, out, AMBIENT))
    cubes = {f.name[6:]: reflections(f.name[6:], bake, out) for f in sorted(bake.glob("probe_*")) if (f / "down.exr").exists()}
    for o in sorted(obs, key=lambda o: o.name):
        o.hide_render = False
        bpy.ops.object.select_all(action="DESELECT")
        o.select_set(True)
        if o["zone"] == "wren":                 # around its own origin again
            o.data.transform(assemble.at_room(104).inverted())
            if "link" in o:                     # a wheel, around its own axle
                o.data.transform(Matrix.Translation(axle(o["link"])).inverted())
        f = out / f"{o.name.replace('.', '_')}.glb"
        bpy.ops.export_scene.gltf(filepath=str(f), export_format="GLB", use_selection=True, export_yup=False, export_lights=False,
                                  export_materials="NONE", export_normals=True, export_tangents=False, export_apply=False)
        v = dict(name=f.stem, mesh=rel(f), zone=o["zone"], kind=o["kind"], triangles=sum(len(p.vertices) - 2 for p in o.data.polygons),
                 **surface(o.data.materials[0], out))
        if o["kind"] == "brass":                # half baked light, half reflections
            v["metal"] = 0.0 if o["zone"] == "lifts" else .5       # on wide flat doors one coarse, pale reflection looks like card: their light is all baked
        if o["kind"] in ("metal", "brass"):
            v["roughness"] = BRASS_ROUGH
            v.pop("normal_map", None), v.pop("roughness_map", None)
        if "_hinges" in o.name:
            v["colour"] = [HINGES] * 3
        if o["kind"] in ("lit", "brass") and o["zone"] in maps:
            v["light_map"] = maps[o["zone"]]
        near = (cubes.get("sconce") if "by_lamp" in o.name else cubes.get(NEAREST.get(o["zone"], o["zone"]))) or cubes.get("corridor")
        if near and o["zone"] != "lifts" and (o["kind"] in ("metal", "brass") or o["finish"].startswith(SHINY)):
            v["reflection"] = near["metal" if o["kind"] in ("metal", "brass") else "gloss"]
        if o["finish"] == "window_glass":       # clear to cameras; the LiDAR still sees it (tested)
            v.update(colour=[.02, .025, .025], roughness=.05, metal=0.0, transparency=.88, reflection=(cubes.get(o["zone"]) or cubes["corridor"])["gloss"])
        for key in ("link", "transparency"):
            if key in o:
                v[key] = o[key]
        visuals.append(v)
    (out / "world.json").write_text(json.dumps({"ambient": AMBIENT, "background": BACKGROUND, "tag_glow": TAG_GLOW, "visuals": visuals}, indent=1))
    size = sum(f.stat().st_size for f in out.glob("*.glb")) / 1e6
    print(f"exported {len(visuals)} meshes, {sum(v['triangles'] for v in visuals)} triangles, {size:.1f} MB of GLB, light maps for {', '.join(maps) or 'nothing'}")


main()
