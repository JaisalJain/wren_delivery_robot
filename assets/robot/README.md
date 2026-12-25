# Wren

Wren's exterior, built by `blender/robot/build_robot.py`. Change the script, not these files. All numbers here are also in `wren.json`.

Metres, unless a table says millimetres. Axes: x forward, y left, z up. Origin: on the floor, midway between the driven wheels.

| File | What it is |
| --- | --- |
| `wren.blend` | The whole robot in the collection `wren`, with every part under the empty `wren`. Move that empty to move Wren. Uses the hotel's shared materials by link |
| `wren_*.glb` | One part each, for Gazebo, with z up |
| `wren.json` | Positions, sizes, collision shapes, sensor windows and the space in the bay |

## Parts
| Part | File | Origin, from Wren's own origin | Size, mm | Triangles |
| --- | --- | --- | --- | --- |
| `body` | `wren_body.glb` | (0, 0, 0) | 534 x 414 x 536 | 42,833 |
| `metal_body` | `wren_metal_body.glb` | (0, 0, 0) | 518 x 412 x 548 | 15,721 |
| `glass` | `wren_glass.glb` | (0, 0, 0) | 73 x 280 x 125 | 900 |
| `wheel` | `wren_wheel.glb` | (0, 0.179, 0.075); (0, -0.179, 0.075) | 150 x 34 x 150 | 4,672 |
| `metal_wheel` | `wren_metal_wheel.glb` | (0, 0.179, 0.075); (0, -0.179, 0.075) | 110 x 30 x 110 | 2,128 |
| `caster` | `wren_caster.glb` | (0.205, 0, 0.03); (-0.205, 0, 0.03) | 60 x 37 x 66 | 1,176 |
| `turret` | `wren_turret.glb` | (0, 0, 0.6) | 112 x 112 x 44 | 2,544 |
| `metal_turret` | `wren_metal_turret.glb` | (0, 0, 0.6) | 140 x 140 x 76 | 7,584 |
| `light_band` | `wren_light_band.glb` | (0, 0, 0) | 420 x 319 x 14 | 1,624 |

87,158 triangles in all, counting the wheels and casters twice.

- **Wheels** turn about y through their origin. **Casters** swivel about z through theirs, which lies at axle height; the wheels trail 12 mm behind it.
- **Turret:** its origin is the middle of the LiDAR's scan plane.
- **Brass** is in the `metal_*` files. Gazebo shows metal black unless the visual has an SDF material with an environment map.
- **Light band:** one object with one plain material, no pictures. Never bake light into it: the baked light would replace the glow.
  Give its visual a plain SDF material with ambient, diffuse and emissive. To change the colour while Gazebo runs, send a
  `gz.msgs.MaterialColor` on `/world/<world>/material_color`, with the visual's name, type `VISUAL` and the same three colours.
- Leave the SDF material out for all other parts. It would replace their own.

## Collision shapes
| Part | Shape | Size | Centre |
| --- | --- | --- | --- |
| base | box | 0.5336 x 0.4136 x 0.1105 | (0, 0, 0.1003) |
| shoulder | box | 0.474 x 0.386 x 0.057 | (0, 0, 0.184) |
| cabinet | box | 0.4401 x 0.3424 x 0.3415 | (-0.0077, 0, 0.3833) |
| turret | cylinder | radius 0.07, length 0.076 | (0, 0, 0.592) |
| wheel | cylinder | radius 0.075, length 0.034 | (0, 0.179, 0.075); (0, -0.179, 0.075) |
| caster | sphere | radius 0.03 | (0.205, 0, 0.03); (-0.205, 0, 0.03) |

## Keep clear for the sensors
- **LiDAR** at z = 0.6: the turret is open all round from z = 0.588 to 0.612, except for a stem of radius 0.0235 on the axis.
  Keep the LiDAR's shortest distance above that radius.
- **Tag camera** at x = 0.185, z = 0.45, level. **Depth camera** at x = 0.145, z = 0.51, tilted 20 degrees down.
  Both sit behind the smoked glass. The glass has a face on the outside only, so in Gazebo the cameras look straight through it.
- `blender/robot/sensor_check.py` proves all of this. Run it again after any change to the shape.

## Charging
Two sprung brass shoes under the body, out of sight, at y = -0.06 and 0.06, from x = -0.025 to 0.025. Each is 14 mm wide and is drawn
raised, 6 mm above the floor. The brass strips in the floor under the dock belong at the same y, running along x.

## The bay
Between x = -0.1582 and 0.1392. Above z = 0.42 the front of the bay rakes back with the screen, by 0.65 m for each metre of height.

| Place | y | Stand things on z | Clear height, mm |
| --- | --- | --- | --- |
| Left, for upright bottles | 0 to 0.147 | 0.2258 | 286 |
| Right, under the shelf | -0.147 to 0 | 0.2258 | 131 |
| Right, on the shelf | -0.145 to -0.008 | 0.3714 | 141 |

## Credits
Lacquer, walnut, brass, glass, rubber, steel and leather come from `assets/props/materials_hard` and `assets/props/materials_fabric`, which list
their sources. The lettering is Linux Libertine Display (SIL Open Font License), turned into shapes.
