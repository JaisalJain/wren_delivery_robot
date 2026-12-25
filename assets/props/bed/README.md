# Bed and nightstand

Metres; the origin is the middle of the back, on the floor, the front faces -Y. Sizes come from `config/hotel_layout.yaml`; rooms 101 and 107 use
the same pieces, turned.

| Collection in `bed.blend` | Size | Triangles |
| --- | --- | --- |
| `bed` | 2.3 wide with its headboard, 2.15 deep, 1.15 high; bed 1.9 x 2.05 x 0.56 | 19,804 |
| `nightstand` | 0.50 x 0.45 x 0.65, green marble top, one drawer | 988 |

- The nightstand is its own collection, because it stands on different sides of the bed in the two rooms.
- The two front pillows make a closed row, 4 mm behind the front of their box at the LiDAR's height (0.60 m).
- Meant to be seen through an open door; the bedding has no fine creases.

```bash
tools/render blender/props/bed/build.py
tools/render blender/props/sofa/check_boxes.py      # everything inside its boxes?
```
