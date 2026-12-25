"""Models the small things on the hotel's ceiling and saves assets/props/recessed_spot/recessed_spot.blend and one GLB for each.

    python3 blender/props/recessed_spot/make_textures.py        (once, for the glowing parts)
    tools/render blender/props/recessed_spot/build.py

Collections: recessed_spot, exit_sign (each also as NAME_fine for path tracing), smoke_detector, sprinkler, recessed_spot_light.
All hang from z = 0, the plaster. The exit sign's front faces -Y.
"""
import math
import sys
from pathlib import Path

import bpy
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tag_panel"))
import kit  # noqa: E402
sys.path.insert(0, str(HERE))
from sizes import (DETECTOR_R, DROP, FACE_H, FACE_W, LENS_R, LENS_UP, MOUTH_R, PROUD, RIM, RING_R, ROOT, SIGN_D, SIGN_H, SIGN_W,  # noqa: E402
                   SPRINKLER_R)

OUT = ROOT / "assets/props/recessed_spot"
TEX = OUT / "textures"
DOWN = kit.axis("-z", (0, 0, 0))            # heights in the profiles below are distances down from the ceiling
LENS_GLOW, SIGN_GLOW = .9, .30

# Profiles: (radius, distance below the plaster, 1 for a narrow bevel)
RING = [(RING_R - .0006, 0, 0), (RING_R, .0004, 0), (RING_R, .0015, 1), (RING_R - .0006, .0023, 1), (RING_R - .0018, PROUD - .0002, 0), (RING_R - .0032, PROUD, 0),
        (MOUTH_R + .0020, PROUD - .0002, 1), (MOUTH_R + .0005, PROUD - .0009, 1), (MOUTH_R, PROUD - .0021, 0), (MOUTH_R, -.0035, 0)]
RING_LIVE = [0, 2, 4, 5, 6, 8, 9]
STEPS = [(MOUTH_R, -.0035), (.0318, -.0035), (.0318, -.0105), (.0294, -.0105), (.0294, -.0180), (.0268, -.0180), (.0268, -.0255), (LENS_R, -.0255), (LENS_R, -LENS_UP)]
R = DETECTOR_R
BASE = [(R, 0, 0), (R, .0085, 0), (R - .0008, .0100, 0), (R - .0030, .0108, 0), (.0375, .0110, 0)]
VENT = [(.0372, .0100, 0), (.0372, .0215, 0)]
CAP = [(.0375, .0205, 0), (.0424, .0205, 0), (.0436, .0212, 0), (.0438, .0226, 0), (.0428, .0262, 0), (.0392, .0315, 0), (.0325, .0355, 0), (.0215, .0380, 0),
       (.0110, .0386, 0), (.0104, .0379, 0), (.0096, .0379, 0), (.0090, .0386, 0)]
P = SPRINKLER_R
PLATE = [(.0340, .0036, 0), (P - .0008, .0036, 0), (P, .0042, 0), (P, .0049, 0), (P - .0012, .0060, 0), (P - .0055, .0066, 0), (.0200, .0070, 0)]
STEM = [(.0064, .0080, 0), (.0064, .0100, 1), (.0056, .0108, 0), (.0034, .0112, 0), (.0034, DROP - .0036, 0), (.0050, DROP - .0030, 1), (.0056, DROP - .0020, 0),
        (.0056, DROP + .0004, 0)]
CANOPY = [(.0004, 0, 0), (0, .0005, 0), (0, .0062, 1), (.0006, .0074, 0), (.0020, .0084, 0), (.0040, .0088, 0)]


def soft(profile, live, times=3):
    return profile if live else kit.smooth(profile, times)


def ring(live):
    s = kit.Shape()
    s.turned([RING[i] for i in RING_LIVE] if live else [RING[0], *kit.smooth(RING[1:9], 3), RING[9]], 36 if live else 128, DOWN)
    return s


def baffle(live):
    s = kit.Shape()
    s.turned(STEPS, 28 if live else 128, DOWN)
    return s


def lens(live):
    s = kit.Shape()
    a = np.arange(24 if live else 96) * 2 * math.pi / (24 if live else 96)
    x, y = np.cos(a), np.sin(a)
    s.cap(DOWN(LENS_R * x, LENS_R * y, np.full(len(a), -LENS_UP + .0002)), np.stack([x, y], -1) * .485 + .5)
    return s


def detector():
    """Two turned halves with a dark gap between them, where the air goes in past a row of fins."""
    body, dark, n = kit.Shape(), kit.Shape(), 40
    body.turned(BASE, n, DOWN)
    body.turned(CAP, n, DOWN, top=True)
    dark.turned(VENT, n, DOWN)
    for k in range(20):
        a, t = (k + .5) * math.pi / 10, .0009
        out, side = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)])
        at = lambda r, w, h: DOWN(*(out * r + side * w), h)
        p = [(.0370, -t), (.0418, -t), (.0418, t), (.0370, t)]
        for (r0, w0), (r1, w1) in zip(p, p[1:]):
            body.cap(np.array([at(r0, w0, .0109), at(r1, w1, .0109), at(r1, w1, .0206), at(r0, w0, .0206)]), [(r0, 0), (r1, 0), (r1, .01), (r0, .01)])
    # the small window of its warning lamp, on the slope of the cap
    c, th = np.array([.0300, .0]), np.arange(8) * math.pi / 4
    eye = lambda r, h: DOWN(c[0] + r * np.cos(th), c[1] + r * np.sin(th), np.full(8, h) - r * np.cos(th) * .30)
    dark.grid([eye(.0017, .0354), eye(.0016, .0364)], closed=True)
    dark.cap(eye(.0016, .0364))
    return body, dark


def sprinkler():
    plate, dark = kit.Shape(), kit.Shape()
    plate.turned(PLATE, 48, DOWN, top=True)
    dark.turned([(.0350, 0, 0), (.0350, .0038, 0)], 28, DOWN)
    return plate, dark


def tray(w, h, r, n):
    """Outline of a rectangle with round corners, as a function of how far it is moved inwards."""
    a = np.concatenate([np.linspace(k, k + 1, n) for k in range(4)]) * math.pi / 2
    sx, sy = np.repeat([1, -1, -1, 1], n), np.repeat([1, 1, -1, -1], n)
    return lambda d: np.stack([sx * (w / 2 - max(d, r)) + max(r - d, 0) * np.cos(a), sy * (h / 2 - max(d, r)) + max(r - d, 0) * np.sin(a)], -1)


def sign(live):
    """A slim brass case, open on both sides for the lit faces, on two stems under a small plate."""
    s, d = kit.Shape(), SIGN_D / 2
    mid = kit.axis("-y", (0, 0, -DROP - SIGN_H / 2))
    case = [(RIM, -d + .0022, 0), (RIM, -d + .0005, 1), (RIM - .0005, -d, 0), (.0010, -d, 1), (0, -d + .0010, 0), (0, d - .0010, 1), (.0010, d, 0), (RIM - .0005, d, 1),
            (RIM, d - .0005, 0), (RIM, d - .0022, 0)]
    edge = tray(SIGN_W, SIGN_H, .0030, 3 if live else 12)
    s.grid([mid(*edge(q[0]).T, np.full(len(edge(0)), q[1])) for q in case], None, [q[2] for q in case], closed=True)
    plate = kit.capsule(.0260, .1160, 7 if live else 32)
    s.rounded(lambda q: plate(q)[:, ::-1] * [-1, 1], soft(CANOPY, live), DOWN)
    for x in (-.0400, .0400):
        s.turned(soft(STEM, live, 2), 10 if live else 48, kit.axis("-z", (x, 0, 0)))
    face, w, h, z = kit.Shape(), FACE_W / 2, FACE_H / 2, -DROP - SIGN_H / 2
    for k, v in ((1, .5), (-1, 0)):                                     # front, then back: seen from behind, x runs the other way
        y = -k * (d - .0020)
        face.cap([(-k * w, y, z - h), (k * w, y, z - h), (k * w, y, z + h), (-k * w, y, z + h)], [(0, v), (1, v), (1, v + .5), (0, v + .5)])
    return s, face


def main():
    kit.new_file(OUT / "recessed_spot.blend")
    ivory = [kit.hm.load("lacquer_ivory")["lacquer_ivory"]]
    dark = [kit.principled("fitting_dark", (.012, .0105, .009), .6, .35)[0]]
    warm = kit.warm(2700)
    colls = []

    def coll(name, note):
        colls.append(kit.collection(name, note))
        return colls[-1]
    for is_live, end in ((True, ""), (False, "_fine")):
        lens_glow = kit.glowing("glow_spot_lens" + end, 1 if is_live else LENS_GLOW, image=TEX / "spot_lens_glow.png", tint=None if is_live else warm)
        sign_glow = kit.glowing("glow_exit" + end, 1 if is_live else SIGN_GLOW, image=TEX / "exit_glow.png", tint=None if is_live else warm)
        c = coll("recessed_spot" + end, "Recessed spot, 85 mm across. Origin on the plaster, points down. Needs a hole of 74 mm.")
        kit.add(c, "metal_spot_ring" + end, ring(is_live), kit.brass(is_live))
        kit.add(c, "spot_baffle" + end, baffle(is_live), dark, sharp=30)
        kit.add(c, "glow_spot_lens" + end, lens(is_live), [lens_glow], weigh=False)
        c = coll("exit_sign" + end, "Exit sign, lit on both sides. Origin on the ceiling, front faces -Y.")
        brass, face = sign(is_live)
        kit.add(c, "metal_exit_sign" + end, brass, kit.brass(is_live))
        kit.add(c, "glow_exit" + end, face, [sign_glow], weigh=False)
    c = coll("smoke_detector", "Smoke detector, 100 mm across. Origin on the ceiling.")
    for name, shape, mat in zip(("detector_body", "detector_vent"), detector(), (ivory, dark)):
        kit.add(c, name, shape, mat, sharp=42)
    c = coll("sprinkler", "Concealed sprinkler with its cover plate, 84 mm across. Origin on the ceiling.")
    for name, shape, mat in zip(("sprinkler_plate", "sprinkler_cup"), sprinkler(), (ivory, dark)):
        kit.add(c, name, shape, mat, sharp=42)
    light = kit.collection("recessed_spot_light", "The lamp of a spot over the corridor, as the hotel uses it.")
    kit.lights.spot(light, "lamp_recessed_spot", (0, 0, .020), (0, 0, -1), kit.lights.LUMENS["beam"], 46, 1.0)

    for c in colls:
        v = np.array([q.co for o in c.objects for q in o.data.vertices])
        spot = c.name.startswith("recessed")                    # it can only be looked into from below
        back = kit.facing(c, behind=lambda d: d[2] > -.02, through=(RING_R, -PROUD) if spot else None)
        print(f"{c.name}: from {v.min(0).round(4)} to {v.max(0).round(4)}, back faces seen: {back[0]} of {back[1]} rays")
    kit.finish(OUT / "recessed_spot.blend", colls)
    live = [c for c in colls if not c.name.endswith("_fine")]
    glbs(live)


def glbs(live):
    kit.hm.to_baked([o for c in live for o in c.objects])
    for c in live:
        for o in bpy.context.scene.objects:
            o.select_set(o.name in c.objects)
        f = OUT / f"{c.name}.glb"
        bpy.ops.export_scene.gltf(filepath=str(f), export_format="GLB", use_selection=True, export_yup=False, export_lights=False,
                                  export_image_format="AUTO", export_apply=True, export_tangents=False)
        print(f"wrote {f} {f.stat().st_size / 1e6:.2f} MB")


main()
