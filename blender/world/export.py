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
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assemble  # noqa: E402
import hdr_dds  # noqa: E402
from design import ROOT  # noqa: E402

BRASS = (.381, .254, .093)      # mean colour of the aged brass, for its reflections
GAIN = {"metal": 2.6, "gloss": .5}      # a cube picture taken from one point misses the lamps close by, and Gazebo adds its shine after the camera curve
SHINY = ("walnut_veneer", "walnut_solid", "travertine", "marble", "glass", "lacquer", "leather", "door_enamel")       # other finishes are matt, and flutes would glitter: no reflections
BACKGROUND = [.02, .03, .06]    # where nothing is drawn
TAG_GLOW = [.55, .51, .44]      # the printed tags have no light map: this stands for the little light above each panel
AMBIENT = [.045, .034, .020]    # the world's own even light, already taken off the light maps; as warm as they are, or shadows turn yellow
GAIN_BY_LAMP = 1.2              # the probe beside a lamp has seen it
SHADE = (.90, .97, .92)         # lamp shades bring a picture of their own glow, made without the hotel's camera
HAZE = .012                     # what a rough surface throws back uncoloured, on top of its own colour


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


def light_map(zone, bake, out, ambient):
    light, colour, seen = (bpy.data.images.load(str(bake / f"{zone}_{w}.exr")) for w in ("light", "colour", "seen"))
    E = pixels(light)[..., :3].copy()
    more = sorted(bake.glob(f"{zone}_light[1-9].exr"))
    for f in more:
        im = bpy.data.images.load(str(f))
        E += pixels(im)[..., :3]
        bpy.data.images.remove(im)
    E, A, used = clean(E / (1 + len(more)), bake), np.clip(pixels(colour)[..., :3], .012, 1), pixels(colour)[..., 3] > .5
    lm = np.pi * through_camera(E * (np.clip(pixels(seen)[..., :3], .004, 1) + HAZE), bake) / A - np.array(ambient, 'f4')
    print(f"light map {zone}: {used.mean():.0%} used, middle {np.median(lm[used]):.2f}, brightest 99.9% {np.percentile(lm[used], 99.9):.2f}, "
          f"darker than the ambient light {(lm < 0).all(-1)[used].mean():.2%}")
    f = out / f"{zone}_light.dds"
    hdr_dds.write(f, np.clip(lm, 0, 30)[::-1])
    for im in (light, colour, seen):
        bpy.data.images.remove(im)
    return f


def reflections(name, bake, out):
    """Two cube pictures from the six sides of a probe: one for brass, one for polished stone and varnish."""
    made = {}
    for what, tint in (("metal", BRASS), ("gloss", (1, 1, 1))):
        sides = {}
        for s in ("east", "west", "north", "south", "up", "down"):
            im = bpy.data.images.load(str(bake / f"probe_{name}" / f"{s}.exr"))
            sides[s] = (GAIN_BY_LAMP if name == "sconce" and what == "metal" else GAIN[what]) * through_camera(pixels(im)[..., :3] * np.array(tint, "f4"), bake)[::-1] / np.array(tint, "f4")
            bpy.data.images.remove(im)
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
    def picture(sock):
        todo = [l.from_node for l in sock.links]
        while todo:
            n = todo.pop()
            if n.type == "TEX_IMAGE" and n.image:
                return rel(n.image.filepath, n.image.library)
            todo += [l.from_node for s in n.inputs for l in s.links]
        return None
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
    out["colour_map"], out["normal_map"], out["roughness_map"] = picture(base), picture(p.inputs["Normal"]), picture(p.inputs["Roughness"])
    if not out["colour_map"]:
        out["colour"] = [round(float(v), 4) for v in base.default_value[:3]]
    out["roughness"] = 1.0 if out["roughness_map"] else round(p.inputs["Roughness"].default_value, 3)
    out["metal"] = round(p.inputs["Metallic"].default_value, 3)
    if p.inputs["Emission Strength"].default_value > 0:
        out["glow_map"], k = picture(p.inputs["Emission Color"]), p.inputs["Emission Strength"].default_value
        if out["glow_map"]:
            image = next((n.image for n in p.id_data.nodes if n.type == "TEX_IMAGE" and n.image and "glow" in n.image.name.lower()), None)
            seen_by_camera = image and "/lamps/" in image.filepath.replace("\\", "/")      # that picture was made with the hotel's camera
            out["glow"] = [1.0, 1.0, 1.0] if seen_by_camera else list(SHADE)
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
        if o["kind"] == "lit" and o["zone"] in maps:
            v["light_map"] = maps[o["zone"]]
        near = (cubes.get("sconce") if "by_lamp" in o.name else cubes.get(o["zone"])) or cubes.get("corridor")
        if near and (o["kind"] == "metal" or o["finish"].startswith(SHINY)):
            v["reflection"] = near["metal" if o["kind"] == "metal" else "gloss"]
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
