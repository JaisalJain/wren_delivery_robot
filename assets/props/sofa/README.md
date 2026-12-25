# Sofa

The lobby sofa in rust mohair: a tight, tailored back in two halves, loose seat cushions with piped seams, low arms, turned walnut feet in
brass shoes, a moss bolster along each arm. 2.2 wide, 0.9 deep, 0.80 high, seat 0.42, in metres, read from `lobby_sofa` and `lobby_sofa_back` in `config/hotel_layout.yaml`.

| Collection in `sofa.blend` | Origin | Triangles |
| --- | --- | --- |
| `sofa` | Middle of its back, on the floor; front faces -Y | 22,564 |

- One version for real time and for pictures. It uses the plain fabrics; `fabric_..._gz` has the same UVs.
- The back is as wide and as deep as its box. At the LiDAR's height (0.60 m) no part of its front lies more than 30 mm behind the box, and
  nothing stands in front of it. The arms (0.55 m) and the bolsters (0.57 m) end below that height.
- `blender/props/sofa/soft.py` makes the upholstery here and for the armchairs, the window seat and the bed.
- `blender/props/sofa/render.py --view seats|lifts|rest` photographs all the furniture.

```bash
tools/render blender/props/sofa/build.py
tools/render blender/props/sofa/check_boxes.py      # everything inside its boxes?
```
