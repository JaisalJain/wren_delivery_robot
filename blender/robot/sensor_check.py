#!/usr/bin/env python3
"""Checks in Gazebo that neither camera nor the LiDAR sees any part of Wren.

    tools/simrun wren_sensors -- python3 blender/robot/sensor_check.py OUTPUT_FOLDER

It records the same place twice, in front of a room's tag in the plain world: once with Wren's meshes around the sensors
and once with the sensors alone. If Wren is out of view, every pixel and every ray is the same. A fourth camera looks at
the spot from outside: its two pictures must differ, which proves that Wren was really there.
"""
import json
import math
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from layout import derive, load  # noqa: E402

from gz.msgs10.image_pb2 import Image as GzImage  # noqa: E402
from gz.msgs10.laserscan_pb2 import LaserScan  # noqa: E402
from gz.transport13 import Node  # noqa: E402

out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)
strict = "--strict" in sys.argv          # shortest near distances, to show how much room there is
D = derive(load())
R, ASSETS = D["robot"], ROOT / "assets/robot"
SPEC = json.loads((ASSETS / "wren.json").read_text())
room = D["rooms"][103]["stop"]
near = dict(camera=0.03, depth=0.10, lidar=0.15) if not strict else dict(camera=0.005, depth=0.02, lidar=0.03)


def visuals():
    v = []
    for part in SPEC["visuals"]:
        for i, p in enumerate(part["at"]):
            mat = ""
            if part["file"].startswith("wren_metal"):
                mat = ("<material><ambient>0.6 0.47 0.27 1</ambient><diffuse>0.6 0.47 0.27 1</diffuse><pbr><metal><metalness>0.6</metalness>"
                       "<roughness>0.4</roughness></metal></pbr></material>")
            if part["file"] == "wren_light_band.glb":
                mat = "<material><ambient>1 0.8 0.55 1</ambient><diffuse>1 0.8 0.55 1</diffuse><emissive>1 0.8 0.55 1</emissive></material>"
            v.append(f'<visual name="{part["name"]}_{i}"><pose>{p[0]} {p[1]} {p[2]} 0 0 0</pose><geometry><mesh><uri>file://{ASSETS / part["file"]}</uri></mesh>'
                     f'</geometry>{mat}</visual>')
    return "".join(v)


def world(with_wren):
    text = (ROOT / "generated/plain_world.sdf").read_text()
    cam, dep = SPEC["camera"], SPEC["depth_camera"]
    w, h = R["camera_resolution"]
    pose = f'{room["x"]} {room["y"]} 0 0 0 {room["yaw"]}'
    model = f'''<model name="sensors"><static>true</static><pose>{pose}</pose><link name="l">
<sensor name="cam" type="camera"><pose>{cam["x"]} 0 {cam["z"]} 0 0 0</pose><update_rate>5</update_rate><topic>check/camera</topic>
<camera><horizontal_fov>{math.radians(R["camera_hfov"])}</horizontal_fov><image><width>{w}</width><height>{h}</height><format>R8G8B8</format></image>
<clip><near>{near["camera"]}</near><far>30</far></clip></camera></sensor>
<sensor name="depth" type="depth_camera"><pose>{dep["x"]} 0 {dep["z"]} 0 {math.radians(dep["tilt_deg"])} 0</pose><update_rate>5</update_rate><topic>check/depth</topic>
<camera><horizontal_fov>{math.radians(dep["hfov_deg"])}</horizontal_fov><image><width>640</width><height>{round(640 * math.tan(math.radians(dep["vfov_deg"] / 2)) / math.tan(math.radians(dep["hfov_deg"] / 2)))}</height><format>R_FLOAT32</format></image>
<clip><near>{near["depth"]}</near><far>5</far></clip></camera></sensor>
<sensor name="lidar" type="gpu_lidar"><pose>0 0 {R["lidar_height"]} 0 0 0</pose><update_rate>5</update_rate><topic>check/scan</topic>
<lidar><scan><horizontal><samples>720</samples><resolution>1</resolution><min_angle>-3.14159265</min_angle><max_angle>3.13286</max_angle></horizontal></scan>
<range><min>{near["lidar"]}</min><max>{R["lidar_range"]}</max></range></lidar></sensor>
{visuals() if with_wren else ""}</link></model>
<model name="onlooker"><static>true</static><pose>{room["x"] + 1.25} {room["y"] - 0.75} 0.95 0 0.42 {math.radians(149)}</pose><link name="l">
<sensor name="outside" type="camera"><update_rate>5</update_rate><topic>check/outside</topic><camera><horizontal_fov>0.62</horizontal_fov>
<image><width>1400</width><height>1200</height><format>R8G8B8</format></image><clip><near>0.05</near><far>30</far></clip></camera></sensor></link></model>'''
    path = ROOT / "generated/robot" / f"check_{'with' if with_wren else 'without'}.sdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.replace("</world></sdf>", model + "\n</world></sdf>"))
    return path


def record(path):
    got, done = {}, threading.Event()

    def keep(name):
        def cb(m):
            got.setdefault(name, []).append(m)
            if len(got) == 4 and all(len(v) >= 4 for v in got.values()):
                done.set()
        return cb
    node = Node()
    node.subscribe(GzImage, "/check/camera", keep("camera"))
    node.subscribe(GzImage, "/check/outside", keep("outside"))
    node.subscribe(GzImage, "/check/depth", keep("depth"))
    node.subscribe(LaserScan, "/check/scan", keep("scan"))
    p = subprocess.Popen(["gz", "sim", "-s", "-r", "--headless-rendering", "-v", "2", str(path)], env=os.environ, start_new_session=True)
    ok = done.wait(150)
    os.killpg(p.pid, 2); time.sleep(3)
    try:
        os.killpg(p.pid, 9)
    except ProcessLookupError:
        pass
    if not ok:
        sys.exit(f"no complete set of pictures: {({k: len(v) for k, v in got.items()})}")
    d, s = got["depth"][-1], got["scan"][-1]
    rgb = lambda m: np.frombuffer(m.data, "u1").reshape(m.height, m.width, 3)
    return (rgb(got["camera"][-1]), np.frombuffer(d.data, "f4").reshape(d.height, d.width),
            np.array(s.ranges), rgb(got["outside"][-1]))


a, b = record(world(True)), record(world(False))
tag = "_strict" if strict else ""
Image.fromarray(a[0]).save(out / f"camera_with_wren{tag}.png")
Image.fromarray(b[0]).save(out / f"camera_sensors_alone{tag}.png")
Image.fromarray(a[3]).save(out / f"from_outside{tag}.png")
seen = int((np.abs(a[3].astype(int) - b[3].astype(int)).max(2) > 8).sum())
fin = lambda x: np.where(np.isfinite(x), x, 9.0)
dep = np.clip(fin(a[1]) / 2.0, 0, 1)
Image.fromarray((255 * (1 - dep)).astype("u1")).save(out / f"depth_with_wren{tag}.png")
diff_c = np.abs(a[0].astype(int) - b[0].astype(int)).max(2)
diff_d = np.abs(fin(a[1]) - fin(b[1]))
diff_s = np.abs(fin(a[2]) - fin(b[2]))
r = dict(near_distances_m=near, place="stopping point at room 103, plain world",
         control=dict(pixels_showing_wren_from_outside=seen),
         camera=dict(pixels=int(diff_c.size), pixels_changed_by_wren=int((diff_c > 8).sum()), largest_change=int(diff_c.max())),
         depth=dict(pixels=int(diff_d.size), pixels_changed_by_wren=int((diff_d > 0.01).sum()), nearest_m=round(float(fin(a[1]).min()), 3)),
         lidar=dict(rays=int(len(diff_s)), rays_changed_by_wren=int((diff_s > 0.02).sum()), nearest_m=round(float(fin(a[2]).min()), 3),
                    largest_change_m=round(float(diff_s.max()), 4)))
print(json.dumps(r, indent=1))
(out / f"sensors{tag}.json").write_text(json.dumps(r, indent=1))
np.savez_compressed(out / f"scan{tag}.npz", with_wren=a[2], sensors_alone=b[2])
bad = r["camera"]["pixels_changed_by_wren"] + r["depth"]["pixels_changed_by_wren"] + r["lidar"]["rays_changed_by_wren"]
if seen < 100000:
    sys.exit("Wren did not show up from outside, so this run proves nothing")
sys.exit(1 if bad else 0)
