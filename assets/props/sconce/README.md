# Corridor sconce

A wall light for beside each door: a turned brass arm on a long back plate, and an oval linen shade over a small opal candle bulb.
0.13 wide, 0.36 high and 0.124 deep, in metres. The origin is the centre of the back plate, on the plaster; the front faces -Y.
It hangs with its origin 1.72 m above the floor.

| Collection in `sconce.blend` | For | Triangles |
| --- | --- | --- |
| `sconce_fine` | Cycles. The shade is linen on a paper lining, with folded hems and a lapped seam, and lets the light through | 157,000 |
| `sconce` | Real time. Same outline; the shade glows by a picture | 6,000 |
| `sconce_light` | The lamp to use with `sconce_fine` | |

Both versions hold the same parts: `metal_sconce` (brass only), `glow_sconce_shade`, `glow_sconce_bulb` and the empty `light_0`, which
marks the middle of the bulb. The parts of the fine version end in `_fine`. `sconce.glb` holds the real-time parts.

## Light
- **Lamp:** a point light at `light_0` (0, -0.070, 0.048), radius 15 mm, 2700 K. Its strength is the sconce's entry in
  `blender/world/lights.py`. The bulb mesh is visible to the camera and in reflections only, so the light is counted once.
- **What leaves where:** the lining lets about an eighth of the light through. Most of it goes up and down the wall, and the shade itself
  stays dim enough to show its weave and its gradient.
- **Use `sconce_fine` when baking light maps.** The shade of the real-time version is opaque.

## Real time
- `glow_sconce_shade` and `glow_sconce_bulb` take no light map. The shade needs `shade_albedo.jpg`, `shade_normal.jpg`,
  `shade_roughness.jpg` and `shade_glow.jpg` (as emission, strength 1), all on the one UV map.
- The glow picture already has the camera's exposure and contrast in it, and the cloth picture is darkened to make room for it.
- `metal_sconce` uses the shared `brass_aged` and `brass_edge` pictures and needs an environment map.

## Rebuild
```bash
tools/render blender/props/sconce/build.py
tools/render --blend assets/props/sconce/sconce.blend blender/props/sconce/export.py --samples 3000
tools/render --blend assets/props/sconce/sconce.blend blender/props/sconce/render.py --out FOLDER
```
Run `export.py` again when the shared linen or brass changes, because its pictures are cut from them.
