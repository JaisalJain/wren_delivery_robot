"""Quick look at the design directions.  tools/render blender/robot/directions.py OUTPUT_FOLDER STYLE..."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import materials  # noqa: E402
import sets  # noqa: E402
from wren import build  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:]
out = Path(args[0])
out.mkdir(parents=True, exist_ok=True)
for style in args[1:]:
    sets.reset()
    materials.make()
    parts = build(style)
    print(style, {k: g.triangles() for k, g in parts.items()})
    sets.place(parts)
    sets.studio()
    sets.camera((1.55, 1.15, 0.95), (0.0, 0.0, 0.29), 62)
    sets.shoot(out / f"{style}_front.png", 1200, 1000, 96)
    sets.camera((-1.35, 1.45, 0.85), (0.0, 0.0, 0.29), 62)
    sets.shoot(out / f"{style}_back.png", 1200, 1000, 96)
