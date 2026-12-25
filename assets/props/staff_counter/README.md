# Staff counter

A walnut counter on four posts with brass shoes, under one slab of green marble. 3.0 wide, 0.5 deep and 1.05 high, in metres, read from
`staff_counter` in `config/hotel_layout.yaml`. The origin is the middle of its back, on the floor; the front faces -Y.

| Collection in `staff_counter.blend` | For | Triangles |
| --- | --- | --- |
| `staff_counter` | Real time | 7,790 |
| `staff_counter_fine` | Path-traced pictures | 37,000 |

- **At the LiDAR's height** (0.60 m) the reeded front lies 10 to 28 mm behind the front of the box, the ends 10 to 24 mm.
- **The open place** for things that wait to be loaded: 1.07 wide, 0.43 deep, 0.31 high, floor at z = 0.668, so above the LiDAR.
- The brass foot rail lies inside the box, under the front.
- `glow_staff_screen`: the face of the tablet, 0.235 x 0.165 m, UV 0 to 1, dark until a picture is put on it. The tablet stands at x = -0.74.
- `glow_counter_niche`: a strip hidden behind the upper rail. In the `_fine` version it really gives the light, 150 lumens a metre, so no lamp has to be added.
- Everything uses the shared materials; their pictures are in `../materials_hard/textures`. The GLB carries smaller copies.

```bash
tools/render blender/props/staff_counter/build.py
tools/render --blend assets/props/staff_counter/staff_counter.blend blender/props/staff_counter/render.py --out FOLDER
```
