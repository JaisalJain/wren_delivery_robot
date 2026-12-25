# Portable lamps

One family of four: travertine, aged brass and a tapered linen shade with folded hems. Metres; the origin is the middle of the foot, on
what the lamp stands on; the front, with the turn key, faces -Y. The cable leaves at the back and ends under a small brass button.

| Collection in `lamps.blend` | For | Height | Shade, widest | Foot | Triangles | Light at z | Lumens |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `table` | Corridor cabinets | 0.477 | 0.301 | 0.150 | 6,700 | 0.355 | 300 |
| `bedside` | Nightstands | 0.348 | 0.219 | 0.108 | 6,700 | 0.263 | 200 |
| `counter` | Staff counter | 0.414 | 0.305 | 0.164 | 5,500 | 0.349 | 260 |
| `floor` | Lobby | 1.600 | 0.425 | 0.300 | 6,000 | 1.428 | 480 |

- `..._fine`: for path-traced pictures, about 200,000 triangles. The shade is linen on a paper lining and really lets the light through.
- `..._light`: the lamp to use with it, a 2700 K point light of 30 mm radius. The bulb mesh shows to the camera and in reflections only, so
  its light is counted once.
- `light_0` in every collection marks the middle of the bulb and carries its `lumens`.
- **Floor lamp:** foot 0.30 wide and 0.05 high with its brass plate; pole 26 mm thick up to 0.76 m, thinner above. The cable ends 0.33 behind it.
- **Objects:** `metal_lamp_*` (brass only), `lamp_*_stone`, `lamp_*_cable`, `glow_lamp_*_shade`, `glow_lamp_*_bulb`.

## Real time
- Shades and bulbs take no light map. The four shades share one set of pictures, a quarter each: `shades_albedo.jpg`, `shades_normal.jpg`,
  `shades_roughness.jpg` and `shades_glow.jpg` (as emission, strength 1). The glow already has the hotel camera's exposure and contrast in it.
- Bake light maps with the `_fine` shades. The real-time ones are opaque.
- Stone and brass use the shared `travertine_plain`, `brass_aged` and `brass_edge` pictures in `../materials_hard/textures`.

## Rebuild
```bash
tools/render blender/props/lamps/build.py
tools/render --blend assets/props/lamps/lamps.blend blender/props/lamps/export.py --samples 384     # glow picture and GLB files
tools/render --blend assets/props/lamps/lamps.blend blender/props/lamps/render.py --out FOLDER
```
Run `export.py` again when the shared linen, stone or brass changes. The scripts use the kit and the studio of `blender/props/cabinet`.
