"""Pictures of Wren.

    tools/render blender/robot/portraits.py OUTPUT_FOLDER SAMPLES VIEW... [--hotel FILE.blend]

Views named hotel_* need --hotel, a file made by blender/world/build.py. The others bring their own set.
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import materials  # noqa: E402
import sets  # noqa: E402
from wren import build  # noqa: E402

# name: set, eye, target, focal length, width, height, aperture
VIEWS = {
    "studio_front": ("studio", (1.55, 1.15, 0.95), (0, 0, 0.29), 62, 1500, 1250, None),
    "studio_back": ("studio", (-1.35, 1.45, 0.85), (0, 0, 0.29), 62, 1500, 1250, None),
    "detail_glass": ("studio", (0.75, 0.22, 0.66), (0.17, 0.0, 0.45), 70, 1500, 1100, 5.6),
    "detail_turret": ("studio", (0.42, 0.42, 0.86), (0.0, 0.0, 0.57), 70, 1500, 1100, 5.6),
    "detail_bay": ("studio", (0.28, 0.95, 0.56), (0.0, 0.02, 0.345), 60, 1500, 1200, 8),
    "detail_base": ("studio", (0.62, 0.72, 0.36), (0.07, 0.15, 0.135), 70, 1500, 1000, 8),
    "detail_name": ("studio", (-0.30, 0.72, 0.48), (-0.13, 0.17, 0.19), 80, 1500, 1000, 8),
    "detail_shelf": ("studio", (-0.25, -0.95, 0.60), (0.0, 0.0, 0.345), 60, 1500, 1200, 8),
    "corridor_guest": ("corridor", (1.75, -1.0, 1.35), (0.02, 0.05, 0.31), 50, 1700, 1200, 8),
    "corridor_low": ("corridor", (1.9, -0.55, 0.42), (0.0, 0.05, 0.33), 60, 1700, 1200, 5.6),
    "corridor_back": ("corridor", (-1.9, -0.95, 1.2), (0.0, 0.05, 0.30), 55, 1700, 1200, 8),
}

# In the hotel, in layout coordinates: where Wren stands (x, y, heading), eye, target, focal length, width, height, aperture
HOTEL = {
    "hotel_at_104": ((17.0, -0.165, -90), (15.2, 0.75, 0.80), (17.0, -0.1, 0.38), 28, 1600, 900, None),
    "hotel_arriving": ((16.3, -0.10, 4), (18.25, 0.42, 1.02), (16.3, -0.08, 0.33), 45, 1700, 1200, 8),
    "hotel_low": ((16.3, -0.10, 4), (18.3, -0.62, 0.36), (16.3, -0.04, 0.36), 48, 1700, 1200, 5.6),
    "hotel_leaving": ((16.3, -0.10, 0), (14.3, 0.62, 1.10), (16.3, -0.12, 0.32), 45, 1700, 1200, 8),
    "hotel_guest": ((17.0, -0.165, -90), (17.75, -1.02, 1.25), (16.98, -0.12, 0.36), 32, 1500, 1300, 8),
}

if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:]
    hotel = args[args.index("--hotel") + 1] if "--hotel" in args else None
    if hotel:
        del args[args.index("--hotel"):args.index("--hotel") + 2]
    out, samples = Path(args[0]), int(args[1])
    out.mkdir(parents=True, exist_ok=True)
    names = args[2:] or list(VIEWS)
    for name in [n for n in names if n in HOTEL]:
        names.remove(name)
        (x, y, turn), eye, target, lens, w, h, stop = HOTEL[name]
        sets.hotel(hotel)
        materials.make()
        sets.place(build(), (x, y, 0), math.radians(turn))
        sets.camera(eye, target, lens, stop)
        sets.shoot(out / f"{name}.png", w, h, samples)
    current = None
    for name in sorted(names, key=lambda n: VIEWS[n][0]):
        where, eye, target, lens, w, h, stop = VIEWS[name]
        if where != current:
            sets.reset()
            materials.make((1.0, 0.60, 0.30), 1.25)
            sets.place(build())
            getattr(sets, where)()
            current = where
        sets.camera(eye, target, lens, stop)
        sets.shoot(out / f"{name}.png", w, h, samples)
