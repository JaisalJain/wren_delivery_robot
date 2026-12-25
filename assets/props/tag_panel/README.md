# Tag panel

The marker beside each door: a print in an ivory mount with ruled lines and a band of watercolour, a brass frame, and a little
brass lamp above it on its own wall plate. The printed tag is not part of the model.

| Collection | For | Triangles |
| --- | --- | --- |
| `tag_panel` | Real time | 1,976 |
| `tag_panel_fine` | Path-traced pictures | 21,224 |
| `tag_panel_light` | The lamp, for use with either | |

- Origin: middle of the back, on the wall line. Front faces -Y. Frame 0.28 x 0.28 m.
- The sheet of paper lies at y = -0.0195, the mount 1.4 mm in front of it, the frame ends at y = -0.025.
- The tag goes in front of the sheet at y = -0.020. Inside 0.16 x 0.16 m there is only plain, matt paper.
- The lamp keeps to z 0.217 to 0.290 above the middle, 0.077 deep, 0.16 wide.
- `light_0` marks the mouth of the lamp at (0, -0.0670, 0.2209).
- Suggested light: a strip of 0.144 x 0.008 m, 55 lumens, spread 110 degrees, turned -30 degrees about X, so that it leans away from
  the wall. Measured on a white card in a plain room, the brightest part of the tag then gets 2.0 times the light of the darkest. With 150 degrees
  and -28 it is 2.8 times, and the mount above the tag burns out.

Parts: `tag_print`, `metal_tag_frame`, `metal_tag_lamp`, `glow_tag_lens`. Brass is the shared `brass_aged`, with `brass_edge` on
narrow bevels in the real-time version; its pictures are in `../materials_hard/textures`. The print has its own three in `textures/`.

```bash
python3 blender/props/tag_panel/make_textures.py
tools/render blender/props/tag_panel/build.py
tools/render --blend assets/props/tag_panel/tag_panel.blend blender/props/tag_panel/render.py --out FOLDER
```
