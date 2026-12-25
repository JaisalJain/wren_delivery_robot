# Hard materials of The Solenne

`materials_hard.blend` holds the wood, metal, plaster, stone and finishes that the whole hotel shares. Link it, never copy it, so that
every later improvement reaches your file. `blender/props/materials_hard/surfaces.py` is the one list of names, sizes and colours.

## Use it
```python
import sys; sys.path.insert(0, "<repository>/blender/props/materials_hard")
import hotel_materials as hm

hm.assign(door, "walnut_veneer")        # links the material and gives it to the object
hm.uv_metres(door, grain="Z")           # UVs in metres, grain up the door
hm.to_baked([door])                     # just before writing a GLB
```
- **UVs are in metres** on the real surface, in the map called `UVMap`. V runs along the grain, the brushing or the height.
- Apply the object's scale first. Unroll curved shapes, so that U follows the surface and not its projection.
- `hm.shuffle_uv(obj)` moves every loose piece of a mesh to its own part of the wood, so planks and flutes differ.
- `hm.slab_floor(...)` lays a floor of real travertine slabs with real joints.
- Each object also gets its own random shift from its name, so two doors never show the same leaf.

## Materials
Each name comes twice. `NAME` is for Cycles: pictures plus live pores, edge wear and slow drift. `NAME_baked` is three pictures only, for
a GLB, with UVs from 0 to 1 over one picture. `hm.to_baked()` changes both the material and the UVs.
Pictures are `textures/NAME_albedo.jpg`, `NAME_normal.jpg` (+Y up) and `NAME_roughness.jpg`.

| Name | One picture covers (U x V, metres) | For | How UVs run |
| --- | --- | --- | --- |
| `walnut_veneer` | 1.2 x 2.4 | Doors, cabinet fronts, flat panels, headboards. | V along the grain. One picture is 1.2 m across (two book-matched pairs of 0.30 m leaves) by 2.4 m long. |
| `walnut_flute` | 1.2 x 2.4 | Fluted wall panelling, reeded fronts, tambour. Quarter-cut, straight grain in 0.15 m staves. | V up the flute. Unroll the curve, so U follows the surface and not its projection. |
| `walnut_solid` | 0.6 x 1.2 | Lippings, frames, rails, legs, skirting: anything cut from solid wood. | V along the length of each piece. Give every piece its own offset. |
| `walnut_end` | 0.3 x 0.3 | Cut ends of solid walnut only. | Flat on the cut end. Centre of the tree is towards -V. |
| `brass_aged` | 0.6 x 0.6 | All brass: levers, rails, frames, plates, lamp stems. Objects named metal_*. | V along the length of the piece; the faint brushing follows V. |
| `brass_edge` | 0.6 x 0.6 | The narrow bevel faces of brass parts for Gazebo, where the live edge wear of brass_aged is not available. | As brass_aged. |
| `plaster_ivory` | 4 x 4 | Upper walls, ceilings, coffers. | V up the wall, U along it, continuous round corners. |
| `travertine_slabs` | 2.4 x 2.4 | Lobby floor. Eight different slabs, 1.2 x 0.6 m, with 2 mm filled joints. | U along the long side of the slab. Joints fall on multiples of 1.2 m in U and 0.6 m in V. |
| `travertine_plain` | 2.4 x 1.2 | Corridor border strips, thresholds, plinths, window sills. No joints. | U along the bedding, which is the length of the strip. |
| `marble_green` | 1.8 x 1.8 | Cabinet and counter tops, plinths. | Any direction, but keep edges continuous with the top (fold the UVs over the arris). |
| `marble_green_bookmatch` | 2.4 x 1.2 | Tops with a seam that shows. The seam is mirrored. | Seam at U = 0. The stone runs 1.2 m each way before it repeats. |
| `lacquer_ivory` | 0.6 x 0.6 | Wren's body, and any lacquered panel. | Any direction. Keep the scale true so the fine ripple in the clear coat stays small. |
| `glass_smoked` | 0.6 x 0.6 | Band on Wren that hides the camera, cabinet doors, lamp details. Model real thickness, 3 to 6 mm. | Any direction. |
| `steel_dark` | 0.6 x 0.6 | Hidden brackets, chassis, hinges, grilles. Objects named metal_*. | V along the brushing. |
| `rubber_black` | 0.3 x 0.3 | Tyres, feet, door seals, bumpers. | Any direction. |

Bare metal (`brass_aged`, `brass_edge`, `steel_dark`) goes on its own objects, named `metal_*`.

## Samples
One collection per material, front facing -Y, standing on z = 0 with its origin at the middle of the back or base.

| Collection | What it shows | Size (W x D x H, metres) |
| --- | --- | --- |
| `sample_walnut_veneer` | Framed door corner with a bead and a book-matched panel | 0.64 x 0.04 x 0.92 |
| `sample_walnut_flute` | Fluted wall panelling with skirting and brass rail | 0.64 x 0.03 x 1.06 |
| `sample_walnut_solid` | Moulding with a cut end | 0.52 x 0.06 x 0.08 |
| `sample_brass_aged` | Turned knob on a screwed backplate | 0.22 x 0.10 x 0.30 |
| `sample_plaster_ivory` | Wall turning up into a run cornice | 1.5 x 0.32 x 1.07 |
| `sample_travertine_slabs` | Four floor slabs | 2.4 x 1.2 x 0.02 |
| `sample_travertine_plain` | Threshold | 1.1 x 0.28 x 0.03 |
| `sample_marble_green` | Moulded cabinet top | 0.62 x 0.38 x 0.09 |
| `sample_marble_green_bookmatch` | Wide top with a mirrored seam | 1.2 x 0.38 x 0.09 |
| `sample_lacquer_ivory` | Rounded lacquered case with a shut line | 0.40 x 0.28 x 0.26 |
| `sample_glass_smoked` | Smoked pane in a brass channel | |
| `sample_steel_dark` | Bracket | |
| `sample_rubber_black` | Tyre on a steel hub | 0.15 x 0.03 x 0.15 |

## Rebuild
```bash
python3 blender/props/materials_hard/make_textures.py [NAME...]      # about 4 minutes for all of them
tools/render blender/props/materials_hard/build_library.py
tools/render --blend assets/props/materials_hard/materials_hard.blend blender/props/materials_hard/render_samples.py --out FOLDER
```
The scans go in `assets/downloads/materials_hard/`, each in a folder of its own name; see `CREDITS.md`.
