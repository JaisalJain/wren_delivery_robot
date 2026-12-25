# Framed pictures

Twelve pictures in eleven variants, one for every place in the hotel. Museum works under CC0; see `CREDITS.md` for each object page.

- Origin: middle of the back, on the plaster. Front faces -Y. Every frame ends 25 mm in front of the wall and hangs 3 mm off it.
- Each variant is a collection for real time and one ending in `_fine` for path tracing. They share their meshes. The fine one adds the
  glass and a picture light that really shines.

| Collection | Picture | Frame | Outside, W x H (cm) | Triangles | Place |
| --- | --- | --- | --- | --- | --- |
| `wide` | Bridgenorth, Shropshire | gilt, with lamp | 103.7 x 79.2 | 1,808 | Lobby, over the sofa |
| `pair` | Two tulips, Pieter Holsteyn II | brass | 40.0 x 51.0 each, 91 across | 180 | Lobby, behind the counter |
| `landscape_1` | Section of a domed temple, Pierre Mathieu | walnut, with lamp | 73.9 x 55.7 | 1,736 | Corridor, north |
| `landscape_2` | View near Orleans, Isaac de Moucheron | gilt, with lamp | 67.5 x 59.1 | 1,808 | Corridor, over the south cabinet |
| `landscape_3` | Village of Schenkenschanz, Herman Saftleven | brass | 70.4 x 41.1 | 90 | Wing, west |
| `portrait_1` | Pasture rose, Pierre-Joseph Redouté | walnut | 48.6 x 62.3 | 138 | Corridor, over the north cabinet |
| `portrait_2` | Façade of a church | brass | 50.3 x 65.3 | 90 | Corridor, north |
| `portrait_3` | Yucca, Georg Dionysius Ehret | walnut | 50.6 x 67.3 | 138 | Corridor, south |
| `portrait_4` | Turban lily, after Redouté | walnut | 50.6 x 66.9 | 138 | Corridor, south |
| `portrait_5` | Section of a domed chapel | walnut | 48.9 x 62.5 | 138 | Wing, west |
| `portrait_6` | Figs, Brookshaw | gilt | 53.0 x 65.2 | 210 | Wing, over the cabinet |

Parts: `art_frame_*` (walnut or gilt) or `metal_art_frame_*` (brass), `art_mount_*`, `art_print_*`, `metal_art_lamp_*`, `glow_art_lens_*`,
and `art_glass_*` in the fine version only: Gazebo would show the glass as a grey pane.
- Lamps: 0.66 m (`wide`) and 0.40 m, reaching 0.18 m from the wall. The fine lens gives 85 and 52 lumens by itself, so no lamp has to be added.
  `light_0.*` marks its middle.
- The gilding is metal in the fine version (`gilt_worn`) and a painted colour in the real-time one (`gilt_worn_gz`), which takes baked light.
- Pictures in `textures/`: `art_*.jpg` (1024 px on the long side), `mount_*` and `gilt_*`. Walnut and brass have theirs in `../materials_hard/textures`.
- In `art_frames.glb` the variants hang side by side, 1.2 m apart.

```bash
python3 blender/props/art_frames/make_textures.py
tools/render blender/props/art_frames/build.py
tools/render --blend assets/props/art_frames/art_frames.blend blender/props/art_frames/render.py --out FOLDER
```
What hangs where, how large and in which frame is one table in `pieces.py`. The scripts share `kit.py` and `studio.py` with the tag
panel, in `blender/props/tag_panel`.
