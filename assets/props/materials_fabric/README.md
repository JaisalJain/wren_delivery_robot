# Fabrics

`materials_fabric.blend` holds every fabric in the hotel as asset-marked materials, plus the corridor runner and the lobby rug.
Append or link by name. Everything is rebuilt by the scripts in `blender/props/materials_fabric/`.

## Which material
| Material | For | UV scale |
| --- | --- | --- |
| `fabric_mohair_rust`, `fabric_mohair_moss` | Sofa, armchairs, cushions, bench | 1 unit = 0.5 m |
| `fabric_linen_curtain` | Curtains, headboard, rug fringe | 1 unit = 0.5 m |
| `fabric_cotton_bedding` | Sheets, duvet, pillowcases | 1 unit = 0.5 m |
| `fabric_wool_throw` | Throw on bed or chair | 1 unit = 0.5 m |
| `leather_saddle` | Bay mat, straps, desk pad, luggage | 1 unit = 0.5 m |
| `fabric_lampshade_linen` | Shades with a real light inside (Cycles) | 1 unit = 0.5 m |
| `fabric_runner_strip`, `_corner`, `_end` | Corridor runner | 1 unit = 1.8 m |
| `fabric_rug_lobby` | Lobby rug | 0..1 over the rug |

- **Two of each.** The plain name is for Cycles. The same name with `_gz` uses only image textures and is the one to put on anything
  exported to Gazebo. Both use the same UVs, so changing the material is all it takes.
- **Setting the scale.** Unwrap, then `fabric_uv.fit_uvs(obj)` from `blender/props/materials_fabric/fabric_uv.py`. V should follow the length
  of the cloth: down a curtain, down a sofa back, front to back on a seat.

## Collections
| Collection | Size | Origin |
| --- | --- | --- |
| `runner` | 1.8 m wide, corridor and wing, 14 mm thick | Layout origin: place it at 0, 0, 0. Pile top is z = 0 |
| `rug_lobby` | 3.6 x 2.6 m, fringe 0.06 m more at each short end, 10 mm thick | Centre of the rug, on the floor |
| `runner_fine`, `rug_lobby_fine` | Same outlines, Cycles materials | Same |
| `swatches` | Half-metre squares, one per fabric | Not for the hotel |

## The runner's colour
The wool is dyed for the hotel's 2700 K lamps: bluer than the palette's bottle green, and a yellower ochre. Under those lamps both land on the
palette. In plain daylight the wool looks petrol blue-green; that is intended. The two colours are `FIELD` and `OCHRE` in `finish_pile.py`.

To make the runner again:

    tools/render blender/props/materials_fabric/bake_pile.py strip corner end       # the pile, from modelled strands
    python3 blender/props/materials_fabric/draw_lay.py                              # how it was last vacuumed and walked on (Cycles)
    python3 blender/props/materials_fabric/finish_pile.py runner                    # colour, clumps, trodden middle, whipped edge
    tools/render blender/props/materials_fabric/build_library.py

The light maps of the Gazebo hotel hold the carpet's colour, so bake them again after changing it.
