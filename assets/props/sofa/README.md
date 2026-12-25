# Sofa

The lobby sofa in rust mohair: loose seat and back cushions with piped seams, low arms, turned walnut feet in brass shoes, one moss and one
linen cushion. 2.2 wide, 0.9 deep, 0.80 high, seat 0.42, in metres, read from `lobby_sofa` and `lobby_sofa_back` in `config/hotel_layout.yaml`.

| Collection in `sofa.blend` | Origin | Triangles |
| --- | --- | --- |
| `sofa` | Middle of its back, on the floor; front faces -Y | 23,356 |

- One version for real time and for pictures. It uses the plain fabrics; `fabric_..._gz` has the same UVs.
- At the LiDAR's height (0.60 m) it fills its box to within 9 mm in front. The arms end at 0.55 m, below it.
- `blender/props/sofa/soft.py` makes the upholstery here and for the armchairs, the window seat and the bed.
- `blender/props/sofa/render.py --view seats|lifts|rest` photographs all the furniture.

```bash
tools/render blender/props/sofa/build.py
tools/render blender/props/sofa/check_boxes.py      # everything inside its boxes?
```
