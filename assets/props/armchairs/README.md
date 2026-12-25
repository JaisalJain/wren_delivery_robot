# Armchairs

Siblings of the lobby sofa, 0.75 x 0.75 m, in metres. The origin is the middle of the footprint, on the floor; the front faces -Y.

| Collection in `armchairs.blend` | For | Height | Triangles |
| --- | --- | --- | --- |
| `west`, `east` | Lobby, in moss mohair, each sat in differently | 0.75 | 12,576 each |
| `room` | Rooms 101 and 107, in linen, a folded wool throw over one arm | 0.80 | 12,320 |

- `west` and `east` have a tight back that fills its box in the layout: at the LiDAR's height (0.60 m) it stands at most 30 mm behind the box,
  over the full width. The arms end at 0.55 m. `room` has a loose back cushion.
- The throw reaches 16 mm beyond the footprint; turned by 30 degrees the chair still stands inside `chair_101` and `chair_107`.

```bash
tools/render blender/props/armchairs/build.py
tools/render blender/props/sofa/check_boxes.py      # everything inside its boxes?
```
