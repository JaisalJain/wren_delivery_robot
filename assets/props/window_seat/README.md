# Window seat and curtains

Metres; the origin is on the wall line at the floor, the front faces -Y. Sizes come from `config/hotel_layout.yaml`.

| Collection in `window_seat.blend` | What | Triangles |
| --- | --- | --- |
| `alcove` | Walnut bench 2.0 x 0.5 x 0.45 with panels, moss pad, four leaning cushions, two curtains | 14,926 |
| `wing_curtains` | Pair for the wing's end window | 6,508 |
| `room_curtains` | Pair for rooms 101 and 107, origin at the middle of the window | 5,356 |

- Each curtain hangs on its own short brass pole, so nothing leaves its box in the layout.
- `room_curtains` fits both rooms. The boxes of room 101 lie 0.10 m further in, so there the curtains stand 0.10 m clear of the window.
- The bench's ends rise to 0.555 m to hold the cushions; that is below the LiDAR's height (0.60 m).

```bash
tools/render blender/props/window_seat/build.py
tools/render blender/props/sofa/check_boxes.py      # everything inside its boxes?
```
