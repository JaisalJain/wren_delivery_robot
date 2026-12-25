"""Makes the pictures of the lit shades and writes lamp_table.glb, lamp_bedside.glb, lamp_counter.glb and lamp_floor.glb.

    tools/render --blend assets/props/lamps/lamps.blend blender/props/lamps/export.py [--samples 256] [--px 2048] [--keep-glow]

The .blend is only read. In real time nothing shines through cloth, so the glow of a shade is a photograph of the fine version in
the corridor, taken with the hotel's camera. The four shades share one set of pictures, textures/shades_*.jpg, a quarter each.
"""
import argparse
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shapes as sh  # noqa: E402
import looks  # noqa: E402
import studio  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--samples", type=int, default=256)
ap.add_argument("--px", type=int, default=2048)
ap.add_argument("--keep-glow", action="store_true", help="use the glow picture that is there already")
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
CLOTH_KEEPS = .45               # the glow already holds the room's light on the cloth, so the cloth itself is darkened by this much
FABRIC, N, sc = looks.FABRICS.parent / "textures", a.px // 2, bpy.context.scene


def read(path):
    im = bpy.data.images.load(str(path))
    im.colorspace_settings.name = "Non-Color"
    w, h = im.size
    p = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(p)
    bpy.data.images.remove(im)
    return p.reshape(h, w, 4)[..., :3]


def image(p, name, linear=False):
    h, w = p.shape[:2]
    im = bpy.data.images.new(name, w, h, float_buffer=linear)
    if not linear:
        im.colorspace_settings.name = "Non-Color"
    im.pixels.foreach_set(np.dstack([p if linear else np.clip(p, 0, 1), np.ones((h, w))]).astype(np.float32).ravel())
    return im


def write(p, name):
    im = image(p, name)
    im.file_format, im.filepath_raw = "JPEG", str(looks.TEX / name)
    im.save(quality=92)
    bpy.data.images.remove(im)


def quarters(make):
    """One picture from four: the first two lamps below, the others above."""
    q = [make(name, L) for name, L in sh.LAMPS.items()]
    return np.vstack([np.hstack(q[:2]), np.hstack(q[2:])])


def cloth(name, L):
    """Where each pixel of this lamp's quarter lies on the cloth: U, V in pictures, height up the shade, and whether it is inside."""
    v, u = np.meshgrid((np.arange(N) + .5) / N, (np.arange(N) + .5) / N, indexing="ij")
    inside = v < sh.SPLIT
    k = np.clip(np.where(inside, 1 - (v - sh.EDGE) / (sh.SPLIT - 2 * sh.EDGE), (v - sh.SPLIT - sh.EDGE) / (1 - sh.SPLIT - 2 * sh.EDGE)), 0, 1)
    tall, cut = (L["shade"][1] - L["shade"][0]) * sh.MM, bpy.data.objects[f"glow_lamp_{name}_shade"]["cut"]
    x = cut[0] + (u - sh.EDGE) / (1 - 2 * sh.EDGE) * sh.around(L) / sh.CLOTH
    return x, cut[1] + k * tall / sh.CLOTH, np.minimum(k, 1 - k) * tall < sh.HEM, inside, tall


def cut_out(p, name, L):
    x, y, hem, inside, tall = cloth(name, L)
    h, w = p.shape[:2]
    m = max(int(sh.around(L) / sh.CLOTH * w / N), 1)                # average what falls on one pixel
    t = sum(p[((y * h).astype(int) + i) % h, ((x * w).astype(int) + j) % w] for i in range(m) for j in range(m)) / m ** 2
    return t, hem[..., None], inside[..., None]


def cloth_pictures():
    colour, bump, rough = (read(FABRIC / f"shade_{k}.jpg") for k in ("albedo", "normal", "roughness"))

    def albedo(name, L):
        c, hem, inside = cut_out(colour, name, L)
        return np.where(inside, np.array(looks.PAPER) ** (1 / 2.2), c * np.where(hem, .93, 1)) * CLOTH_KEEPS ** (1 / 2.2)

    def other(p, flat):
        def f(name, L):
            c, _, inside = cut_out(p, name, L)
            return np.where(inside, flat, c)
        return f
    write(quarters(albedo), "shades_albedo.jpg")
    write(quarters(other(bump, np.array([.5, .5, 1]))), "shades_normal.jpg")
    write(quarters(other(rough, .85)), "shades_roughness.jpg")


def round_mean(p):
    """The same light all round, because one lamp serves in several places. This also evens out the noise of the bake."""
    m = round(sh.EDGE * N) + 2
    return np.broadcast_to(p[:, m:-m].mean(1, keepdims=True), p.shape)


def glow_picture():
    """The light that leaves each fine shade, baked on the real-time one, with the threads of its cloth laid over it."""
    studio.quality(sc, a.samples)
    studio.camera_colours(sc)
    sc.cycles.use_adaptive_sampling = sc.cycles.use_denoising = False
    stage = studio.room(sc)
    for o in stage.objects:
        o.hide_render |= o.name.startswith("picture")               # the spot above the cabinet would light one side
    cabinet = studio.place(stage, studio.bring("assets/props/cabinet/cabinet.blend", "b_fine")["b_fine"], (0, 0, 0))
    im = bpy.data.images.new("baked", a.px, a.px, float_buffer=True)
    m, t, out = looks._new("target")
    clear, node = (t.nodes.new("ShaderNode" + q) for q in ("BsdfTransparent", "TexImage"))
    t.links.new(clear.outputs[0], out.inputs[0])
    node.image, t.nodes.active = im, node
    through, shift = read(FABRIC / "shade_through.jpg") ** 2.2, Vector()
    bpy.context.view_layer.update()
    lamps = [o for c in sc.collection.children if c is not stage for o in c.objects]
    for i, name in enumerate(sh.LAMPS):
        at = Vector((0, -.42, 0)) if name == "floor" else Vector((.36, -.19, .85))
        cabinet.hide_render = name == "floor"
        for o in stage.objects:                                     # the room comes to the lamp, because the lamp cannot move while baking
            o.matrix_world = Matrix.Translation(shift - at) @ o.matrix_world
        shift = at
        live, fine = bpy.data.objects[f"glow_lamp_{name}_shade"], bpy.data.objects[f"glow_lamp_{name}_shade_fine"]
        show = set(bpy.data.collections[name + "_fine"].objects) | set(bpy.data.collections[name + "_light"].objects) | {live}
        for o in lamps:
            o.hide_render = o not in show
        mine, live.data.materials[0] = live.data.materials[0], m
        for o in bpy.context.view_layer.objects:
            o.select_set(o in (live, fine))
        bpy.context.view_layer.objects.active = live
        b = sc.render.bake
        b.use_selected_to_active, b.cage_extrusion, b.max_ray_distance, b.margin, b.use_clear = True, .0018, .0050, 6, i == 0
        b.use_pass_direct = b.use_pass_indirect = True
        bpy.ops.object.bake(type="COMBINED")
        live.data.materials[0] = mine
    p = np.empty(a.px ** 2 * 4, np.float32)
    im.pixels.foreach_get(p)
    p, place = p.reshape(a.px, a.px, 4)[..., :3], iter((i // 2, i % 2) for i in range(4))

    def one(name, L):
        r, c = next(place)
        q = round_mean(p[r * N:(r + 1) * N, c * N:(c + 1) * N])
        thread, _, inside = cut_out(through, name, L)
        thread = thread / thread[~inside[..., 0]].mean(0)
        y = q @ np.array([.2126, .7152, .0722]) * 2 ** sc.view_settings.exposure
        up = lambda k: float(y[int((sh.SPLIT + (1 - sh.SPLIT) * k) * N)].mean())
        print(f"{name}: light leaving the shade, exposed: " + ", ".join(f"{int(k * 100)}% up {up(k):.2f}" for k in (.015, .1, .25, .45, .6, .8, .95, .985)))
        return np.where(inside, q, q * (.45 + .55 * thread))
    g = image(quarters(one), "glow", True)
    sc.render.image_settings.file_format, sc.render.image_settings.quality = "JPEG", 94
    g.save_render(str(looks.TEX / "shades_glow.jpg"), scene=sc)


def export():
    parts = {n: list(bpy.data.collections[n].objects) for n in sh.LAMPS}
    for im in bpy.data.images:
        if im.name.startswith("lamp_shades_"):
            im.reload()
    for obs in parts.values():
        sh.kit.hm.to_baked([o for o in obs if o.name.startswith("metal") or o.name.endswith("stone")])
        for o in obs:
            o.hide_render = False
    sh.kit.slim_pictures(1024)
    for name, obs in parts.items():
        mark = next(o for o in obs if o.name.startswith("light_0"))
        for o in bpy.data.objects:
            if o.name == "light_0" and not o.library:
                o.name = "light_other"
        mark.name = "light_0"
        sh.kit.write_glb(looks.ROOT / f"assets/props/lamps/lamp_{name}.glb", obs)


looks.TEX.mkdir(parents=True, exist_ok=True)
cloth_pictures()
if not a.keep_glow:
    glow_picture()
export()
