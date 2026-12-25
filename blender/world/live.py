"""The real-time hotel: every surface that shares a finish becomes one mesh per zone, with room for baked light.

Names decide how a prop's parts are treated, whatever the prop:
  metal_*   no baked light; it lives from reflections. Rails, door fittings and tag frames are an exception: they are small and
            stand in even light, so half of their brass is baked (kind `brass`)
  glow_*    lit shades and bulbs: exported with their own glow, but the path-traced version takes their place while baking
  others    receive baked light
"""
import math

import bmesh
import bpy
import numpy as np
from mathutils import Vector

import assemble
import finishes
import placements
from design import ROOT
from meshkit import Atlas, Chart
from shell import WING, Shell

FABRICS = ROOT / "assets/props/materials_fabric/materials_fabric.blend"
LAMP_PROPS = ("sconce", "lamp_", "counter_lamp")        # not the floor lamp: its pole stands far below the shade
WREN_SHADOW = dict(half_length=.2668, half_width=.2068, corner=.05, grow=[-.045 + .017 * i for i in range(7)], transparency=.80)
FINEST = {"wren": 1200, "lifts": 900}         # texels a metre at most; 400 elsewhere. The doors' narrow reeds need several each
MAP_SIZE = {"wren": 2048, "lifts": 4096, "room_101": 2048, "room_107": 2048}   # pixels; 4096 for the parts of the building
BAKED_BRASS = ("door", "tag_panel", "lift_doors")      # props whose metal gets baked light
PROP_DENSITY = 0.7          # light map fineness of furniture, compared with the walls


def _coll(name):
    c = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(c)
    return c


def kind(name):
    n = name.lower()
    return "metal" if n.startswith("metal") else "glow" if n.startswith("glow") else "lit"


def half_baked(mat, seen):
    """The same brass under a name of its own: export.py gives it baked light and only half its reflections."""
    key = "lit " + mat.name
    if key not in seen:
        seen[key] = mat.copy()
        seen[key].name = mat.name.split(".")[0].removesuffix("_baked").removesuffix("_gz") + "_lit"
    return seen[key]


def split(me):
    """One mesh per material."""
    if len(me.materials) < 2:
        return [me]
    out = []
    for i in sorted({p.material_index for p in me.polygons}):
        m, b = me.copy(), bmesh.new()
        b.from_mesh(m)
        bmesh.ops.delete(b, geom=[f for f in b.faces if f.material_index != i], context="FACES")
        for f in b.faces:
            f.material_index = 0
        b.to_mesh(m)
        b.free()
        m.materials.clear()
        m.materials.append(me.materials[i])
        out.append(m)
    return out


def unwrap(ob):
    """Room for baked light on any mesh: returns the loops' places in one chart, true to scale."""
    me = ob.data
    if not me.uv_layers:
        me.uv_layers.new(name="UVMap")
    me.uv_layers[0].name = "UVMap"
    me.uv_layers.active = me.uv_layers.get("Lightmap") or me.uv_layers.new(name="Lightmap")
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=.006, area_weight=0.0, scale_to_bounds=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    uv = np.empty(len(me.loops) * 2, "f4")
    me.uv_layers["Lightmap"].data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    uv -= uv.min(0)
    flat = 0.0
    for p in me.polygons:
        x, y = uv[p.loop_start:p.loop_start + p.loop_total].T
        flat += abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2
    uv *= math.sqrt(sum(p.area for p in me.polygons) / max(flat, 1e-9))     # a metre in the picture is a metre on the object
    c = Chart(float(uv[:, 0].max()), float(uv[:, 1].max()), PROP_DENSITY)
    me.uv_layers.active = me.uv_layers["UVMap"]
    return [(c, float(a), float(b)) for a, b in uv]


def recentre(lm):
    """The same layout for another copy of the mesh: a chart of its own, because it stands in other light."""
    new = {}
    for c, _, _ in lm:
        new.setdefault(id(c), Chart(c.w, c.h, c.density))
    return [(new[id(c)], a, b) for c, a, b in lm]


def runner(pieces):
    """The carpet is cut where the wing begins and every 2.4 m, so each length gets its own even piece of light map."""
    with bpy.data.libraries.load(str(FABRICS), link=True, relative=True) as (_, dst):
        dst.objects = ["runner"]
    src, xw = dst.objects[0], WING["x"][0]
    me = src.data.copy()
    me.transform(src.matrix_world)
    b = bmesh.new()
    b.from_mesh(me)
    xs = [*np.arange(9.4, xw - 1, 2.4), xw]
    ys = [*np.arange(1.2, WING["y"][1], 2.4)]
    for co, no in [((x, 0, 0), (1, 0, 0)) for x in xs] + [((0, y, 0), (0, 1, 0)) for y in ys]:
        bmesh.ops.bisect_plane(b, geom=b.verts[:] + b.edges[:] + b.faces[:], plane_co=co, plane_no=no)
    b.to_mesh(me)
    b.free()
    for part in split(me):
        for zone, side in (("corridor", -1), ("wing", 1)):
            m, q = part.copy(), bmesh.new()
            q.from_mesh(m)
            bmesh.ops.delete(q, geom=[f for f in q.faces if (f.calc_center_median().x - xw) * side < 0], context="FACES")
            q.to_mesh(m)
            q.free()
            if not m.polygons:
                continue
            cells, place = {}, {}
            for p in m.polygons:
                cells.setdefault((int(np.searchsorted(xs, p.center.x)), int(np.searchsorted(ys, p.center.y))), []).append(p)
            for polys in cells.values():
                v = np.array([m.vertices[i].co[:2] for p in polys for i in p.vertices])
                lo, c = v.min(0), Chart(*(v.max(0) - v.min(0)))
                for p in polys:
                    for li in p.loop_indices:
                        co = m.vertices[m.loops[li].vertex_index].co
                        place[li] = (c, float(co.x - lo[0]), float(co.y - lo[1]))
            pieces.append((zone, "lit", bpy.data.objects.new("runner", m), [place[i] for i in range(len(m.loops))]))


def robot(pieces, work):
    """Wren in the corridor's light. Gazebo has no light for it but the weak live one, so it carries its own light map,
    baked where it hands over at room 104."""
    f = ROOT / "assets/robot/wren.blend"
    if not f.exists():
        return
    with bpy.data.libraries.load(str(f), link=True, relative=True) as (_, dst):
        dst.collections = ["wren"]
    stand = assemble.at_room(104)
    for src in [o for o in dst.collections[0].all_objects if o and o.type == "MESH"]:
        k = "glow" if "light_band" in src.name else kind(src.name)
        for part in split(src.data):
            m = part.copy()
            m.transform(src.matrix_basis)
            lm = None
            if k == "lit":
                t = bpy.data.objects.new("unwrap", m)
                work.objects.link(t)
                bpy.context.view_layer.update()
                lm = unwrap(t)
                bpy.data.objects.remove(t)
            m.transform(stand)
            ob = bpy.data.objects.new(f"wren_{src.name}", m)
            side = next((q for q in ("left", "right") if src.name.endswith("wheel_" + q)), None)
            if side:                                    # the drive wheels turn, so they stay on their own
                ob["link"] = f"{side}_wheel"
            finishes.hm.to_baked([ob])
            pieces.append(("wren", k, ob, lm))
    # The shadow under it: thin sheets, each a little wider and all lightly dark. Gazebo cannot fade a picture's edge.
    x, y, r = WREN_SHADOW["half_length"], WREN_SHADOW["half_width"], WREN_SHADOW["corner"]
    for i, grow in enumerate(WREN_SHADOW["grow"]):
        hx, hy, q = x + grow, y + grow, max(r + grow, .02)
        ring = [(sx * (hx - q) + q * math.cos(math.radians(t0 + a)), sy * (hy - q) + q * math.sin(math.radians(t0 + a)))
                for sx, sy, t0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)) for a in range(0, 91, 15)]
        me = bpy.data.meshes.new("shadow")
        me.from_pydata([(a, b, .0012 + .0004 * (len(WREN_SHADOW["grow"]) - 1 - i)) for a, b in ring], [], [list(range(len(ring)))])
        me.uv_layers.new(name="UVMap")
        me.transform(stand)
        me.materials.append(finishes.get("void"))
        ob = bpy.data.objects.new("shadow", me)
        ob["sheet"], ob["transparency"] = i, WREN_SHADOW["transparency"]
        pieces.append(("wren", "shadow", ob, None))


def local(mat, seen):
    """A copy of a library material that this file owns, so a picture can be hung into it for baking."""
    if mat is None:
        return finishes.get("grout")
    if mat.library is None:
        return mat
    if mat.name_full not in seen:
        seen[mat.name_full] = finishes.walked(mat) if mat.name.startswith("fabric_runner") else mat.copy()
        seen[mat.name_full].name = mat.name.split(".")[0]
    return seen[mat.name_full]


def build(sh, shell_coll):
    scene = bpy.context.scene
    out, only_bake, lamps = _coll("live"), _coll("baking_only"), _coll("lights")
    work, pieces = _coll("work"), []                    # (zone, kind, object, places in the light map)
    for zone, atlas in sh.atlases.items():
        pieces += [(zone, "brass" if ob["part"].startswith("metal") else "lit", ob, lm) for ob, lm in atlas.items]
    for ob in list(shell_coll.objects):
        if ob["part"] in ("glass", "dark"):
            pieces.append((ob["zone"], "plain", ob, None))
        elif ob["part"] == "light_cove":
            strip = ob.copy()
            strip.data = ob.data.copy()
            only_bake.objects.link(strip)
            pieces.append((ob["zone"], "glow", ob, None))
    finishes.hm.to_baked([p[2] for p in pieces if p[1] in ("lit", "brass")])
    runner(pieces)

    lib, fine = assemble.Library(live=True), assemble.Library()
    dg, cache = bpy.context.evaluated_depsgraph_get(), {}
    everything = list(placements.everything(sh))
    art = assemble.pictures(everything, fine)
    for p in everything:
        coll = lib.get(p["prop"], p["variant"])
        assemble.light(lamps, dict(p, collection=coll), art)
        if coll is None:
            continue
        zone = Shell.zone(*(p["matrix"] @ Vector((0, -.1, 0)))[:2])      # a step in front of it: many origins lie exactly on a wall
        for src in [o for o in coll.all_objects if o]:      # a list, because new objects are made on the way
            if src.type != "MESH":
                continue
            k, key = kind(src.name), (coll.name_full, src.name_full)
            k = "brass" if k == "metal" and p["prop"] in BAKED_BRASS else k
            if key not in cache:
                me = bpy.data.meshes.new_from_object(src.evaluated_get(dg)) if src.modifiers else src.data.copy()
                cache[key] = []
                for part in split(me):
                    part.transform(src.matrix_basis)
                    lm = None
                    if k in ("lit", "brass"):
                        t = bpy.data.objects.new("unwrap", part)
                        work.objects.link(t)
                        bpy.context.view_layer.update()
                        lm = unwrap(t)
                        bpy.data.objects.remove(t)
                    cache[key].append((part, lm))
            for part, lm in cache[key]:
                ob = bpy.data.objects.new(f"{p['id']}_{src.name}", part.copy())
                ob.data.transform(p["matrix"])
                if any(m and m.name.split(".")[0] in finishes.SURFACES for m in ob.data.materials):
                    finishes.hm.to_baked([ob])          # a stand-in still carries the path-traced finishes
                apart = "lifts" if k == "brass" and p["prop"] == "lift_doors" else zone        # they fill much of a light map
                pieces.append((apart, k, ob, recentre(lm) if lm else None))
        pretty = fine.get(p["prop"], p["variant"])
        for src in [o for o in pretty.all_objects if o] if pretty else ():
            if src.type == "MESH" and kind(src.name) == "glow":
                ob = bpy.data.objects.new(f"{p['id']}_{src.name}", src.data)
                ob.matrix_world = p["matrix"] @ src.matrix_basis
                only_bake.objects.link(ob)

    assemble.daylight(lamps, sh)
    assemble.bedrooms(lamps)
    view = assemble.outside(work)
    work.objects.unlink(view)
    pieces.append(("outside", "glow", view, None))
    robot(pieces, work)

    # Lay out each zone's light map, then join everything that shares a finish
    atlases, groups, seen = {}, {}, {}
    for zone, k, ob, lm in pieces:
        near_lamp = k == "metal" and ob.name.startswith(LAMP_PROPS)     # brass beside a bulb mirrors the bulb
        mat = local(ob.data.materials[0] if ob.data.materials else None, seen)
        mat = half_baked(mat, seen) if k == "brass" else mat
        ob.data.materials.clear()
        ob.data.materials.append(mat)
        extra = "_by_lamp" if near_lamp else "_hinges" if "metal_hinges" in ob.name else "_" + ob["link"] if "link" in ob else f"_shadow_{ob['sheet']}" if "sheet" in ob else ""
        if lm:
            atlases.setdefault(zone, Atlas(zone, MAP_SIZE.get(zone, 4096))).items.append((ob, lm))
        groups.setdefault((zone, k, mat.name.split(".")[0], extra), []).append(ob)
    for zone, a in atlases.items():
        print(f"light map {zone}: {a.pack(FINEST.get(zone, 400)):.0f} texels per metre for {len({id(c) for _, l in a.items for c, _, _ in l})} pieces")
    total = 0
    for (zone, k, mat, extra), obs in groups.items():
        for o in obs:
            for c in list(o.users_collection):
                c.objects.unlink(o)
            out.objects.link(o)
            for name in [u.name for u in o.data.uv_layers if u.name not in ("UVMap", "Lightmap")]:
                o.data.uv_layers.remove(o.data.uv_layers[name])
        bpy.ops.object.select_all(action="DESELECT")
        for o in obs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = obs[0]
        if len(obs) > 1:
            bpy.ops.object.join()
        o = bpy.context.view_layer.objects.active
        o.name = f"{zone}__{mat.removesuffix('_baked').removesuffix('_gz')}{extra}"
        o.data.name = o.name
        o["zone"], o["kind"], o["finish"], o["map"] = zone, k, mat, MAP_SIZE.get(zone, 4096)
        o.hide_render = k in ("glow", "shadow") and zone != "outside"
        n = sum(len(p.vertices) - 2 for p in o.data.polygons)
        total += n
        print(f"  {o.name:44s} {k:6s} {n:7d} triangles from {len(obs)} pieces")
    for c in (shell_coll, work):
        bpy.data.collections.remove(c)
    print(f"live version: {len(groups)} meshes, {total} triangles; stand-ins for {', '.join(sorted(lib.missing)) or 'nothing'}")
    assemble.setup(scene)
