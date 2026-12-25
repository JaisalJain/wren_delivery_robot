# Dock

Where Wren rests: a walnut piece with an arched, reeded field and a marble cap against the wall, and two brass charging strips in the
floor before it. 0.7 wide, 0.1 deep and 0.75 high, in metres, read from `dock` in `config/hotel_layout.yaml`. The origin is the middle
of its back, on the floor; the front faces -Y.

| Collection in `dock.blend` | For | Triangles |
| --- | --- | --- |
| `dock` | Real time | 3,166 |
| `dock_fine` | Path-traced pictures | 15,000 |

- **At the LiDAR's height** (0.60 m) the front lies 5 to 22 mm behind the front of the box, the ends 8 mm.
- **The tag** is not part of the model. The print and the brass frame are those of `../tag_panel`, with their back on the front of the box (y = -0.100), so
  the tag goes at y = -0.120, z = 0.45. The middle 0.16 x 0.16 m is plain matt paper.
- **In front of the box:** the frame, 25 mm, between z 0.31 and 0.59; and the lamp, 77 mm, above z 0.668. Wren's nose stops 0.51 m in front of the frame.
- **Light:** `glow_dock_lens`. In the `_fine` version it really gives the light, 95 lumens, so no lamp has to be added. On a white card in place of the
  tag the brightest part gets 1.9 times the light of the darkest.
- **Floor:** `metal_dock_floor` and `dock_floor_line` lie 0.6 mm above the stone, so that the two do not flicker. The strips are 32 x 220 mm at x = -0.06 and 0.06, middle at y = -0.90;
  Wren's shoes are 14 mm wide and may be 9 mm off.
- Everything else uses the shared materials; their pictures are in `../materials_hard/textures`. The GLB carries smaller copies.

```bash
tools/render blender/props/dock/build.py
tools/render --blend assets/props/dock/dock.blend blender/props/staff_counter/render.py --prop dock --out FOLDER
```
