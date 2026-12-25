# Window seat and curtains

Metres; the origin is on the wall line at the floor, the front faces -Y. Sizes come from `config/hotel_layout.yaml`.

| Collection in `window_seat.blend` | What | Triangles |
| --- | --- | --- |
| `alcove` | Walnut bench 2.0 x 0.5 x 0.45 with panels, moss pad, four square cushions, two curtains | 16,300 |
| `wing_curtains` | Pair for the wing's end window | 6,292 |
| `room_curtains_101`, `room_curtains_107` | A pair for each open room, origin at the middle of the window | 7,500 each |

- Each curtain hangs on its own short brass pole, so nothing leaves its box in the layout.
- Curtains and end cushions fill their boxes: at the LiDAR's height (0.60 m) every fold lies within 30 mm of the box.
- The bench's ends rise to 0.555 m to hold the cushions; that is below the LiDAR's height (0.60 m).

```bash
tools/render blender/props/window_seat/build.py
tools/render blender/props/sofa/check_boxes.py      # everything inside its boxes?
```
