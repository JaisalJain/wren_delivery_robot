# Armchairs

Siblings of the lobby sofa, 0.75 x 0.75 m, in metres. The origin is the middle of the footprint, on the floor; the front faces -Y.

| Collection in `armchairs.blend` | For | Height | Triangles |
| --- | --- | --- | --- |
| `west`, `east` | Lobby, in moss mohair, each sat in differently | 0.75 | 11,954 and 11,962 |
| `room` | Rooms 101 and 107, in linen, a folded wool throw over one arm | 0.80 | 12,320 |

- At the LiDAR's height (0.60 m) only the back stands, 39 mm short of the front of its box in the layout. The arms end at 0.55 m.
- The throw reaches 16 mm beyond the footprint; turned by 30 degrees the chair still stands inside `chair_101` and `chair_107`.

```bash
tools/render blender/props/armchairs/build.py
tools/render blender/props/sofa/check_boxes.py      # everything inside its boxes?
```
