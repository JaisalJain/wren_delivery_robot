# Corridor cabinet

A walnut sideboard on tapered feet with brass sabots, under one slab of green marble. 1.2 wide, 0.38 deep and 0.85 high, in metres,
read from `cabinet_north` in `config/hotel_layout.yaml`. The origin is the middle of its back, on the floor; the front faces -Y.

| Collection in `cabinet.blend` | What it is | Triangles |
| --- | --- | --- |
| `a` | Two drawers cut from one board, over four reeded doors | 8,500 |
| `b` | A reeded pair between two doors of book-matched veneer | 6,600 |
| `a_fine`, `b_fine` | The same for path-traced pictures | 78,000 and 48,000 |

- **At the LiDAR's height** (0.60 m) the doors lie 18 mm and the corner posts 10 mm behind the front of the box; the sides lie 8 to 21 mm
  inside it. Knobs end 1 mm inside the box.
- **At the wall:** the back feet stand 18 mm forward, clear of the skirting, and reach 4 mm lower, on to the stone beside the runner; above it a scribed strip closes the case to the panelling.
- **Objects:** `cabinet_*_frame` (solid walnut), `_reeds`, `_panels` (veneer), `_top` (marble) and `metal_cabinet_*` (brass only).
- **Materials** are the shared ones, linked. Their pictures are in `../materials_hard/textures`: `walnut_solid`, `walnut_flute`,
  `walnut_veneer`, `marble_green_bookmatch`, `brass_aged` and `brass_edge`. The GLB files carry smaller copies.

## Rebuild
```bash
tools/render blender/props/cabinet/build.py --glb
tools/render --blend assets/props/cabinet/cabinet.blend blender/props/cabinet/render.py --variant a --out FOLDER
```
