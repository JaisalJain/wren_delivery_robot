# Small things on the ceiling

All four are in `recessed_spot.blend`, one collection each. Origin on the plaster, hanging down from z = 0.

| Collection | Size | Triangles | Finer version |
| --- | --- | --- | --- |
| `recessed_spot` | Ring 85 mm across, 3 mm proud, 31 mm deep. Needs a hole of 74 mm | 902 | `recessed_spot_fine`, 8,030 |
| `smoke_detector` | 100 mm across, 39 mm high | 1,460 | not needed |
| `sprinkler` | Cover plate 84 mm across, 7 mm high with its shadow gap. No hole needed | 678 | not needed |
| `exit_sign` | Case 300 x 146 x 24 mm, hangs 188 mm down in all. Front faces -Y | 572 | `exit_sign_fine`, 5,098 |

- `recessed_spot_light` holds the lamp of a corridor spot: 640 lumens, 46 degrees wide, fully soft edge, 20 mm above the plaster. The beam
  clears the ring and the baffle; the lens sits above it at 31 mm.
- The exit sign is lit on both sides. The front's arrow points to its viewer's right and the back's to the left, so both send people
  the same way.
- `glow_spot_lens` and `glow_exit` show their glow by a picture (`textures/`). The `_fine` versions carry the brightness and the lamp
  colour for path tracing; the others are meant for the real-time hotel, which adds the picture as it is.
- `metal_spot_ring` and `metal_exit_sign` are the shared `brass_aged`; the two ivory bodies are the shared `lacquer_ivory`. Their pictures
  are in `../materials_hard/textures`.

```bash
python3 blender/props/recessed_spot/make_textures.py
tools/render blender/props/recessed_spot/build.py
tools/render --blend assets/props/recessed_spot/recessed_spot.blend blender/props/recessed_spot/render.py --out FOLDER
```
The scripts share `kit.py` and `studio.py` with the tag panel, in `blender/props/tag_panel`.
