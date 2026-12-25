"""Renders the film of one real delivery, path traced, picture by picture. Pictures that exist are not made again.

    tools/render blender/film/film.py --recording FILE [--shots all|1,3] [--frames A-B] [--step N] [--samples 64]
                                      [--size 1920x1080] [--out FOLDER] [--minutes M] [--seed N] [--hotel FILE.blend]

--frames counts through the chosen shots, from 1. --minutes stops cleanly after that time; start it again to go on
(blender/film/render.sh does so until the film is complete). The shots are described in shots.py.
"""
import argparse
import math
import os
import sys
import time
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "world")]
import items  # noqa: E402
import lights  # noqa: E402
import shots as script  # noqa: E402
from finishes import warm  # noqa: E402
from recording import ROOT, Recording  # noqa: E402
from render_views import quality, use_graphics_card  # noqa: E402

BLOCK = 1000                    # shot 3 plays on frames 3001, 3002, ... of the timeline, so nothing blends across a cut
GLOW = .45                      # how strongly the light band shines at full brightness, in this film's exposure
GLOW_COLOURED = .16             # green and amber, which would turn pale if they shone as much

GREEN_RED, GREEN_BLUE = .35, .3 # the green gets this share of itself as red, and keeps this share of its blue


def arguments():
    p = argparse.ArgumentParser()
    p.add_argument("--recording", required=True)
    p.add_argument("--shots", default="all")
    p.add_argument("--frames", help="A-B, or one number; for each chosen shot use `middle`")
    p.add_argument("--step", type=int, default=1)
    p.add_argument("--samples", type=int, default=64)
    p.add_argument("--size", default="1920x1080")
    p.add_argument("--out", default=str(ROOT / "generated/film/frames"))
    p.add_argument("--minutes", type=float, default=1e9)
    p.add_argument("--hotel", default=str(ROOT / "blender/world/the_solenne.blend"))
    p.add_argument("--no-blur", action="store_true")
    p.add_argument("--seed", type=int, default=0, help="another pattern of noise, to see how much of it is left")
    return p.parse_args(sys.argv[sys.argv.index("--") + 1:])


class Wren:
    """The robot, taken apart into objects of this file so that its wheels, light and load can move."""

    def __init__(self, scene):
        self.coll = bpy.data.collections.new("wren_in_the_film")
        scene.collection.children.link(self.coll)
        stands = scene.objects["Wren"]                     # where the hotel's file parks it
        self.rig = bpy.data.objects.new("wren_rig", None)
        self.coll.objects.link(self.rig)
        self.part = {}
        for src in stands.instance_collection.all_objects:
            if src.type != "MESH":
                continue
            ob = bpy.data.objects.new("film_" + src.name, src.data)
            ob.parent, ob.matrix_basis = self.rig, src.matrix_basis.copy()
            self.coll.objects.link(ob)
            self.part[src.name] = ob
        bpy.data.objects.remove(stands)
        self.band = self._own_light(self.part["light_band"])
        self.loads = {}

    @staticmethod
    def _own_light(ob):
        m = bpy.data.materials.new("film_light_band")
        if m.node_tree is None:
            m.use_nodes = True
        t = m.node_tree
        p = next(n for n in t.nodes if n.type == "BSDF_PRINCIPLED")
        p.inputs["Base Color"].default_value, p.inputs["Roughness"].default_value = (.05, .045, .04, 1), .5
        ob.material_slots[0].link = "OBJECT"
        ob.material_slots[0].material = m
        return p.inputs["Emission Color"], p.inputs["Emission Strength"]

    def bay(self, load):
        key = tuple(sorted(load.items()))
        if key and key not in self.loads:
            self.loads[key] = items.fill(load, self.rig, self.coll)
        return key

    def key(self, r, t, frame):
        self.rig.location = (r.at(r.x, t), r.at(r.y, t), 0)
        self.rig.rotation_euler = (0, 0, r.at(r.yaw, t))
        for p in ("location", "rotation_euler"):
            self.rig.keyframe_insert(p, frame=frame)
        for side, turned in (("left", r.left), ("right", r.right)):
            for name in ("wheel_", "metal_wheel_"):
                self._turn(self.part[name + side], (0, r.at(turned, t), 0), frame)
        for name, turned in zip(("caster_front", "caster_back"), r.casters):
            self._turn(self.part[name], (0, 0, r.at(turned, t)), frame)
        colour, share = r.band(t)
        if colour[1] > colour[0]:
            colour = (GREEN_RED * colour[1], colour[1], GREEN_BLUE * colour[2])    # this film's tone curve turns a strong green towards turquoise
        colour = [c * w for c, w in zip(colour, warm())]   # the camera is balanced for this light, so white must have its colour
        self.band[0].default_value, self.band[1].default_value = (*colour, 1), (GLOW if r.band(t)[0][0] == 1 and r.band(t)[0][2] else GLOW_COLOURED) * share
        for socket in self.band:
            socket.keyframe_insert("default_value", frame=frame)
        now = self.bay(r.load(t))
        for key, things in self.loads.items():
            for ob in things:
                ob.hide_render = key != now
                ob.keyframe_insert("hide_render", frame=frame)

    @staticmethod
    def _turn(ob, angles, frame):
        ob.rotation_mode = "XYZ"
        ob.rotation_euler = angles
        ob.keyframe_insert("rotation_euler", frame=frame)


def camera(scene, rig, shot, n):
    d = bpy.data.cameras.new(shot.name)
    ob = bpy.data.objects.new("camera_" + shot.name, d)
    scene.collection.objects.link(ob)
    focus = bpy.data.objects.new("focus_" + shot.name, None)
    scene.collection.objects.link(focus)
    focus.parent, focus.location = rig, shot.focus
    d.lens, d.sensor_width, d.sensor_fit, d.clip_start, d.clip_end = shot.lens, 36, "HORIZONTAL", .02, 2000
    d.dof.use_dof, d.dof.focus_object, d.dof.aperture_fstop, d.dof.aperture_blades = True, focus, shot.fstop, 9
    ob.rotation_mode, last = "QUATERNION", None
    for k in range(0, shot.frames + 2):
        eye, look = shot.view(k)
        q = (Vector(look) - Vector(eye)).to_track_quat("-Z", "Y")
        if last and q.dot(last) < 0:
            q.negate()
        ob.location, ob.rotation_quaternion, last = eye, q, q
        ob.keyframe_insert("location", frame=n * BLOCK + k)
        ob.keyframe_insert("rotation_quaternion", frame=n * BLOCK + k)
    return ob


def lamp(scene, shot, n):
    """What a photographer would add for a close picture. It is out while the other shots play."""
    at, target, lumens = shot.lamp
    turn = (Vector(target) - Vector(at)).to_track_quat("-Z", "Y").to_matrix().to_4x4()
    ob = lights.strip(scene.collection, "lamp_" + shot.name, Matrix.Translation(at) @ turn, .5, .35, lumens)
    ob.visible_camera = False
    on = ob.data.energy
    for frame, power in ((0, 0), (n * BLOCK - 1, 0), (n * BLOCK, on), (n * BLOCK + shot.frames + 1, on), (n * BLOCK + shot.frames + 2, 0)):
        ob.data.energy = power
        ob.data.keyframe_insert("energy", frame=frame)


def main():
    a = arguments()
    began = time.time()
    r = Recording(a.recording)
    bpy.ops.wm.open_mainfile(filepath=str(Path(a.hotel).resolve()))
    bpy.context.preferences.edit.keyframe_new_interpolation_type = "LINEAR"
    scene = bpy.context.scene
    scene.render.fps = script.FPS
    wren, every = Wren(scene), script.shots(r)
    chosen = range(1, len(every) + 1) if a.shots == "all" else [int(s) for s in a.shots.split(",")]
    for n in chosen:                                       # everything that is carried at some time exists before the first key
        for k in range(1, every[n - 1].frames + 1):
            wren.bay(r.load(every[n - 1].time(k)))
    cameras = {}
    for n in chosen:
        shot = every[n - 1]
        for k in range(0, shot.frames + 2):
            wren.key(r, shot.time(k), n * BLOCK + k)
        cameras[n] = camera(scene, wren.rig, shot, n)
        if shot.lamp:
            lamp(scene, shot, n)
    wanted = [(n, k) for n in chosen for k in range(1, every[n - 1].frames + 1)]
    if a.frames == "middle":
        wanted = [(n, every[n - 1].frames // 2) for n in chosen]
    elif a.frames:
        first, _, last = a.frames.partition("-")
        wanted = wanted[int(first) - 1:int(last or first)]
    wanted = wanted[::a.step]

    print("rendering on", use_graphics_card(scene))
    quality(scene, a.samples)
    c = scene.cycles
    c.denoising_input_passes, c.denoising_prefilter, c.denoising_use_gpu = "RGB_ALBEDO_NORMAL", "ACCURATE", True
    c.use_animated_seed = False
    scene.render.use_motion_blur = not a.no_blur
    scene.render.motion_blur_shutter = .5
    scene.render.resolution_x, scene.render.resolution_y = map(int, a.size.split("x"))
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    print(f"ready after {time.time() - began:.0f} s, {len(wanted)} pictures wanted")
    slowest = 0
    for n, k in wanted:
        target = out / f"{n}_{k:04d}.png"
        if target.exists():
            continue
        t = time.time()
        if slowest and t - began + slowest > a.minutes * 60:
            print("time is up; start again to go on")
            break
        scene.camera, c.seed = cameras[n], a.seed * 100000 + n * BLOCK + k
        scene.frame_set(n * BLOCK + k)
        part = out / f"part_{os.getpid()}.png"
        scene.render.filepath = str(part)
        bpy.ops.render.render(write_still=True)
        part.rename(target)
        slowest = max(slowest, time.time() - t)
        print(f"{target.name}: {time.time() - t:.1f} s", flush=True)


if __name__ == "__main__":
    main()
