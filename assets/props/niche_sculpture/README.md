# Niche with sculpture

The end of the main corridor: a lit niche in the plaster, and in it two standing figures in cloaks, the taller bent over the smaller,
with light passing between them. An original in dark bronze on a block of green marble.

| Collection | For | Triangles |
| --- | --- | --- |
| `niche_sculpture` | Real time | 19,484, of which the bronze has 19,000 |
| `niche_sculpture_fine` | Path-traced pictures | 435,276 |

- Origin: middle of the sill's front edge, on the plaster. Front faces -Y, and the niche goes back towards +Y.
- Opening 0.70 x 1.10 m, 0.28 m deep, for a hole of exactly that size. The brass edge is 12 mm wide and stands 3 mm proud.
- Bronze 0.59 m high, 0.28 wide, 0.11 deep; with its block it reaches 0.71 m above the sill.
- Behind the top edge the niche goes 66 mm higher than the opening. The lamp hides there, out of sight from the corridor.
- `light_0` marks the lamp at (0, 0.043, 1.1525). Suggested light: a strip of 0.50 x 0.01 m, 110 lumens, 2700 K, turned 25 degrees
  about X so that it leans to the back.

Parts: `niche_lining` (`plaster_ivory`), `niche_sill` (`travertine_plain`), `niche_plinth` (`marble_green`), `metal_niche_trim`
(`brass_aged`, bevels `brass_edge`), `glow_niche_lamp`, `niche_figures`. The shared finishes have their pictures in
`../materials_hard/textures`.
The bronze is patina and wax, not bare metal, so it is not a `metal_*` part: it takes baked light like the walls. Its three pictures
are `textures/bronze_albedo.jpg`, `bronze_normal.jpg` and `bronze_roughness.jpg`, 1024 px.

```bash
tools/render blender/props/niche_sculpture/build.py
tools/render --blend assets/props/niche_sculpture/niche_sculpture.blend blender/props/niche_sculpture/render.py --out FOLDER
```
`figure.py` holds the shape of the figures. The scripts share `kit.py` and `studio.py` with the tag panel, in `blender/props/tag_panel`,
and `mitre.py` with the pictures, in `blender/props/art_frames`.
