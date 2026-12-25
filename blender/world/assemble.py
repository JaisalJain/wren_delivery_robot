"""Puts the props and the lamps into the shell. A prop that has no file yet is held by a plain stand-in."""
import math

import bpy
from mathutils import Matrix, Vector

import lights
import placements
import standins
import finishes
from finishes import warm
from design import CEILING, CFG, LED_W, PLAN, ROOT

ASSETS = ROOT / "assets/props"


class Library:
    """Finds the collection for a prop and variant, linked from its own file."""

    def __init__(self, live=False):
        self.live = live                # the real-time version of each prop instead of the one for path tracing
        self.seen, self.names, self.missing = {}, {}, set()

    KEPT_IN = {"smoke_detector": "recessed_spot", "sprinkler": "recessed_spot", "exit_sign": "recessed_spot"}

    def file(self, prop):
        home = self.KEPT_IN.get(prop, prop)
        f = ASSETS / home / f"{home}.blend"
        return f if f.exists() else None

    def get(self, prop, variant):
        key = (prop, variant)
        if key in self.seen:
            return self.seen[key]
        f, coll = self.file(prop), None
        if f:
            if prop not in self.names:
                with bpy.data.libraries.load(str(f), link=True, relative=True) as (src, _):
                    self.names[prop] = list(src.collections)
            names = [n for n in (variant, f"{prop}_{variant}", prop) if n]
            want = next((n for n in ([] if self.live else [f"{n}_fine" for n in names]) + names if n in self.names[prop]), None)
            if want:
                with bpy.data.libraries.load(str(f), link=True, relative=True) as (_, dst):
                    dst.collections = [want]
                coll = dst.collections[0]
        if coll is None and prop in standins.MAKERS:
            self.missing.add(prop)
            coll = standins.MAKERS[prop](variant)
        self.seen[key] = coll
        return coll


def build(sh):
    scene = bpy.context.scene
    props, lamps = bpy.data.collections.new("props"), bpy.data.collections.new("lights")
    scene.collection.children.link(props)
    scene.collection.children.link(lamps)
    lib, absent = Library(), set()
    everything = list(placements.everything(sh))
    art = pictures(everything, lib)
    for p in everything:
        coll = lib.get(p["prop"], p["variant"])
        if coll is None:
            absent.add(p["prop"])
        else:
            ob = bpy.data.objects.new(p["id"], None)
            ob.instance_type, ob.instance_collection, ob.matrix_world = "COLLECTION", coll, p["matrix"]
            ob.empty_display_size = .1
            props.objects.link(ob)
        light(lamps, dict(p, collection=coll), art)
    daylight(lamps, sh)
    bedrooms(lamps)
    outside(scene.collection)
    wren(scene)
    tags(scene)
    setup(scene)
    print("props still held by stand-ins:", ", ".join(sorted(lib.missing)) or "none")
    print("props not placed yet:", ", ".join(sorted(absent)) or "none")


def outside(parent):
    """The city behind the windows: a curved picture far away, from the south by way of the west round to the north."""
    R, cx, cy, eye, across, up = 32.0, 15.0, 5.0, 1.5, 64, 14          # near enough for the simulated cameras' range
    left, right, low, high = math.radians(-60), math.radians(210), math.radians(-14), math.radians(46)     # turning clockwise from the south
    v, f, uv = [], [], []
    for j in range(up + 1):
        el = low + (high - low) * j / up
        for i in range(across + 1):
            az = left + (right - left) * i / across
            v.append((cx - R * math.sin(az), cy - R * math.cos(az), eye + R * math.tan(el)))
    for j in range(up):
        for i in range(across):
            a = j * (across + 1) + i
            f.append((a, a + 1, a + across + 2, a + across + 1))
            uv += [(i / across, j / up), ((i + 1) / across, j / up), ((i + 1) / across, (j + 1) / up), (i / across, (j + 1) / up)]
    me = bpy.data.meshes.new("skyline")
    me.from_pydata(v, [], f)
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", [c for q in uv for c in q])
    me.materials.append(finishes.get("skyline"))
    ob = bpy.data.objects.new("skyline", me)
    ob.visible_shadow = ob.visible_diffuse = False          # the lamps at the windows give its light
    parent.objects.link(ob)
    return ob


def daylight(coll, sh):
    """Dusk comes in through the windows only. A sky all round would also light the backs of walls and leak at joints."""
    for e in sh.edges + sh.bedroom_edges:
        for w in e.windows:
            x, y, z = e.at(w["s"], -.10, (w["sill"] + w["head"]) / 2)
            turn = Matrix(((e.t[0], 0, -e.r[0]), (e.t[1], 0, -e.r[1]), (0, 1, 0))).to_4x4()
            lights.window(coll, f"dusk_{e.name}_{w['s']:.1f}", Matrix.Translation((x, y, z)) @ turn, w["width"], w["head"] - w["sill"])


def bedrooms(coll):
    for r in CFG["rooms"]:
        if r["open"]:
            (x0, x1), (y0, y1) = r["interior"]["x"], r["interior"]["y"]
            lights.bedroom(coll, f"bedroom_{r['number']}", (x0 + x1) / 2, (y0 + y1) / 2, CEILING - .03)


def at_room(room):
    stop = PLAN["rooms"][room]["stop"]
    return Matrix.Translation((stop["x"], stop["y"], 0)) @ Matrix.Rotation(stop["yaw"], 4, "Z")


def wren(scene, room=104):
    """The robot, standing where it hands over at a room."""
    f = ROOT / "assets/robot/wren.blend"
    if not f.exists():
        return print("no robot yet")
    with bpy.data.libraries.load(str(f), link=True, relative=True) as (_, dst):
        dst.collections = ["wren"]
    ob = bpy.data.objects.new("Wren", None)
    ob.instance_type, ob.instance_collection = "COLLECTION", dst.collections[0]
    ob.matrix_world = at_room(room)
    scene.collection.objects.link(ob)


def tags(scene):
    """The printed tags on their panels, for pictures. Gazebo's world file brings its own."""
    size = PLAN["tag_size"] * 10 / 8            # the picture is ten cells wide, the black square eight
    for n, r in [*PLAN["rooms"].items(), ("dock", PLAN["dock"])]:
        t = r["tag"]
        m = bpy.data.materials.new(f"tag_{n}")
        if m.node_tree is None:
            m.use_nodes = True
        p = next(q for q in m.node_tree.nodes if q.type == "BSDF_PRINCIPLED")
        im = m.node_tree.nodes.new("ShaderNodeTexImage")
        im.image, im.interpolation = bpy.data.images.load(str(ROOT / f"assets/tags/tag36h11_{r['tag_id']}.png")), "Closest"
        m.node_tree.links.new(im.outputs[0], p.inputs["Base Color"])
        p.inputs["Roughness"].default_value, p.inputs["Specular IOR Level"].default_value = .9, .1
        me = bpy.data.meshes.new(f"tag_{n}")
        h = size / 2
        me.from_pydata([(0, -h, -h), (0, h, -h), (0, h, h), (0, -h, h)], [], [(0, 1, 2, 3)])
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", [1, 0, 1, 1, 0, 1, 0, 0])
        me.materials.append(m)
        ob = bpy.data.objects.new(f"tag_{n}", me)
        ob.matrix_world = Matrix.Translation((t["x"], t["y"], t["z"])) @ Matrix.Rotation(t["facing"], 4, "Z")
        scene.collection.objects.link(ob)


def pictures(everything, lib):
    """Where the pictures hang, for the spots that light them: middle, how many hang side by side, half a width, height of the top edge."""
    out = []
    for p in (p for p in everything if p["prop"] == "art_frames"):
        frames = [o for o in lib.get(p["prop"], p["variant"]).all_objects if o.name.startswith(("art_frame_", "metal_art_frame_"))]
        box, k, n = [o.matrix_basis @ Vector(c) for o in frames for c in o.bound_box], p["matrix"].to_scale()[0], len(p["pieces"])
        half = max(v.x for v in box) - abs(p["pieces"][0])
        out += [(p["matrix"] @ Vector((dx, 0, 0)), n, half * k, p["matrix"].translation.z + max(v.z for v in box) * k) for dx in p["pieces"]]
    return out


def light(coll, p, art):
    """The lamp that belongs to a placement."""
    M, L, n = p["matrix"], lights.LUMENS, p["id"]
    marks = [o.location for o in p["collection"].all_objects if o.name.split(".")[0] == "light_0"] if p.get("collection") else []

    def at(*v):
        return M @ (marks[0] if marks else Vector(v))
    if p["prop"] == "sconce":
        lights.bulb(coll, "light_" + n, at(0, -.068, .04), L["sconce"], .015)
    elif p["prop"] == "lamps":
        mark = next((o for o in p["collection"].all_objects if o.name.split(".")[0] == "light_0"), None) if p.get("collection") else None
        lights.bulb(coll, "light_" + n, at(0, 0, .36), mark.get("lumens", L["table_lamp"]) if mark else L["table_lamp"], .03)
    elif p["prop"] == "tag_panel":
        turn = M.to_3x3().to_4x4()
        aim = Matrix.Rotation(math.radians(-30), 4, "X")
        lights.strip(coll, "light_" + n, Matrix.Translation(at(0, -.067, .224)) @ turn @ aim, .144, .008, L["tag"], spread=110)
    elif p["prop"] == "recessed_spot":
        x, y, z = M.translation
        if n.startswith("door_spots"):
            return                              # its light comes with the door
        if n.startswith("spots"):
            lights.spot(coll, "light_" + n, (x, y, z + .02), (x, y, 0), L["beam"], 46, 1.0)
        else:
            # Leans towards the picture beside it. Light from the fitting itself, close to the wall, would graze it and draw a pointed
            # flame above the frame. So it starts further out, just under the ceiling, and the beam's upper edge ends just over the frame
            near, group, half, top = min(art, key=lambda q: (q[0].xy - Vector((x, y))).length)
            away, high, beam = lights.PICTURE["from_wall"], z - .01, lights.PICTURE["wide" if half > .42 else "narrow"]
            lean = math.atan(away / (high - top - lights.PICTURE["over"])) - math.radians(beam["angle"]) / 2
            out = near.xy + (Vector((x, y)) - near.xy).normalized() * away
            lights.spot(coll, "light_" + n, (*out, high), (near.x, near.y, high - away / math.tan(lean)), L["picture_spot"] * beam["share"] * (1 if group == 1 else .7), beam["angle"], 1.0)
    elif p["prop"] == "door":
        mid = -CFG["doors"]["recess_depth"] / 2
        lights.spot(coll, "light_" + n, M @ Vector((0, mid, 2.43)), M @ Vector((0, mid + .05, 0)), L["door"], 70, .9)
    elif p["prop"] == "niche_sculpture":
        lights.strip(coll, "light_" + n, Matrix.Translation(at(0, .03, 1.08)) @ M.to_3x3().to_4x4() @ Matrix.Rotation(math.radians(25), 4, "X"), .5, .01, L["niche"])


def setup(scene):
    """Camera, colour handling, the hidden light strips and the air outside."""
    for m in bpy.data.materials:
        if m.name == "light_cove":
            next(n for n in m.node_tree.nodes if n.type == "EMISSION").inputs["Strength"].default_value = lights.cove_strength(LED_W)
    scene.render.engine = "CYCLES"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = 2.8
    scene.view_settings.use_white_balance = True
    scene.view_settings.white_balance_temperature = lights.CAMERA_WHITE
    scene.view_settings.white_balance_tint = lights.CAMERA_TINT
    w = bpy.data.worlds.new("dusk")
    if w.node_tree is None:
        w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value, bg.inputs["Strength"].default_value = (*warm(9500), 1), 0.0
    scene.world = w
