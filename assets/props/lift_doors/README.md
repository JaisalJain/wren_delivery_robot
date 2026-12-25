# Lift doors

Two reeded brass leaves in a surround of green marble, with a call plate on the right jamb, the floor's numeral above and a grooved sill.
Opening 1.00 x 2.20 m, surround 0.12 m wide, in metres, read from `blender/world/props.yaml`.

| Collection in `lift_doors.blend` | Origin | Triangles |
| --- | --- | --- |
| `lift_doors` | Middle of the opening, on the wall line, at the floor; front faces -Y | 3,215 |

- It stands 23 mm in front of the wall line at the buttons, 15 mm elsewhere, and reaches 50 mm behind it.
- `brass_lift` is the house's brass colour without the patina picture, which is drawn for small parts and turns blotchy on a whole door. It has
  no picture: colour and roughness are plain values.
- `glow_lift_numeral` gives its own light.

```bash
tools/render blender/props/lift_doors/build.py
tools/render blender/props/sofa/check_boxes.py      # everything inside its boxes?
```
