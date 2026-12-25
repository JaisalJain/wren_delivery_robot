# Low table and rug

| Collection in `lobby_table_rug.blend` | Size in metres | Triangles |
| --- | --- | --- |
| `table` | 1.0 x 0.5 x 0.40, read from `lobby_table` in `config/hotel_layout.yaml` | 1,544 |
| `rug` | 3.6 x 2.05 and 11 mm thick, with a fringe of 0.06 at each short end | 4,114 |

- Both have their origin at the middle of the table, on the floor. The rug lies further to the front: from y = -1.01 to 1.04, so that in the
  lobby it ends in front of the floor lamp (y = 2.30).
- Table: green marble on a line of brass, walnut frame, brass shoes and stretcher.
- The rug is `fabric_rug_lobby` with one repeat of 0.55 m left out of its field. `build.py` finds where the pattern joins best.

```bash
tools/render blender/props/lobby_table_rug/build.py
tools/render blender/props/sofa/check_boxes.py      # everything inside its boxes?
```
