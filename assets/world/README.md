# The finished hotel for Gazebo

Made by `blender/world` from `config/hotel_layout.yaml`. Do not edit anything here; change the scripts and run

    tools/render blender/world/build.py --live --out generated/world/live.blend
    tools/render --blend generated/world/live.blend blender/world/bake.py ZONE --samples 320 [--part N]
    tools/render --blend generated/world/live.blend blender/world/bake.py --probe corridor:15.75,0,1.1 ... --samples 128
    tools/render --blend generated/world/live.blend blender/world/export.py ZONE... --out assets/world

ZONE is `corridor`, `wing`, `lobby`, `room_101`, `room_107`, `lifts` or `wren`. As of the last bake: 186 meshes, 660,877 triangles, 133 MB, largest file 22 MB.

| File | What it is |
| --- | --- |
| `world.json` | Every mesh with its material. Paths start at the top of the repository |
| `ZONE__FINISH.glb` | Geometry only, in layout coordinates, z up. Pictures and light stay outside, so they are shared |
| `ZONE_light.dds` | Baked light on the second UV map, floating point (BC6H), camera curve included |
| `NAME_metal.dds`, `NAME_gloss.dds` | Surroundings for reflections: one for brass, one for varnish and polished stone |
| `textures/skyline.jpg` | The evening behind the windows |

## From `world.json` to the world file
One `<visual>` for each entry of `visuals`, with `<cast_shadows>false</cast_shadows>`, no pose, and the material below. Leave a line out
when the entry lacks the key. Paths must be absolute when the world is written.

| Key | Goes to |
| --- | --- |
| `mesh` | `<geometry><mesh><uri>` |
| `colour` | `<ambient>` and `<diffuse>`; 1 1 1 when it is left out. Together with a `colour_map` it tints the picture (the hinges) |
| `colour_map`, `normal_map`, `roughness_map` | `<pbr><metal>`: `<albedo_map>`, `<normal_map>`, `<roughness_map>` |
| `roughness`, `metal` | `<roughness>`, `<metalness>` |
| `light_map` | `<light_map uv_set="1">` |
| `reflection` | `<environment_map>` |
| `glow`, `glow_map` | `<emissive>`, `<emissive_map>` |
| `transparency` | `<transparency>` of the visual. The sheets that make the soft shadow under Wren have it, and the window panes. The LiDAR sees see-through things as solid |
| `link` | `left_wheel` or `right_wheel`: a part that turns, around its own axle. Without it the mesh belongs to the body |

For the whole scene, at the top of the file, each as [r, g, b]: `ambient`, `background`, and `tag_glow`, the glow of the printed tags.
Nothing else is needed: no sky, no lamps. The scene's `<ambient>` must be the file's `ambient` (it has been taken off the light maps), shadows off. Any further light adds to
light that is already there; a light map cannot give way to it. Things added later (parcels, guests, items in the bay) get no baked light
and would stand in the dark: give them their own colour again as a soft `<emissive>`, about 0.3 of it.

- Entries with `zone` `wren` are the robot in its own origin, with a light map of its own. Gazebo has no other way to light it like the room.
  Exactly one of them ends in `light_band`; it is plain colour, so that it can be changed while the world runs.
- Door and dock tags are not included. They are drawn by the world file, with their faces as in `tools/layout.py`.
- Collision comes from the layout file, never from these meshes.
- Brass has no normal picture and one even roughness of 0.7, and its reflections are mixed over a wide cone before the camera's curve: thin rails are
  then clean golden lines. With fine relief they broke into bright dots.
- Door fittings and tag frames (`kind` `brass`) have a light map and `metal` 0.5: half baked light, half reflections. The lift doors have `metal` 0,
  no reflection and a fine light map of their own, `lifts_light.dds`. All other brass is `metal` 1 without a light map.
- Bedrooms 101 and 107 are lit by their bedside lamp and by one soft light under the ceiling, which stands for the lamps nobody sees from the door.
