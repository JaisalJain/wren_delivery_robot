# Doors

The eight guest room doors and the linen store door: a walnut frame and leaf with two sunk panels, a brass number plate, a viewer, a card
reader, a lever, hinges and a brass sill. Metres. The origin is the middle of the opening, on the back plane of the recess, at floor level;
the front faces -Y.

- `door.blend` has one collection per door, `door_101` to `door_108` and `door_linen`, each with 10,700 to 13,900 triangles.
- Rooms 101 and 107 stand open. The other doors are closed.
- `door.glb` is a complete closed door (103); `door_101.glb` and `door_107.glb` are the open ones.
- Sizes come from `config/hotel_layout.yaml` and `blender/world/props.yaml`. `check.py` measures the finished model against them.
- Objects named `metal_*` are bare brass and need an environment map.

## Rebuild
```bash
tools/render blender/props/door/build.py
tools/render --blend assets/props/door/door.blend blender/props/door/check.py
tools/render blender/props/door/export.py
```
