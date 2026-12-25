"""What each hard material is: true size of its picture, palette colour, and how its UVs run.

make_textures.py, build_library.py and hotel_materials.py all read this list, so a size is written once.
`tile` is (across, along) in metres: how much real surface one picture covers. Across is U, along is V.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ASSETS = ROOT / "assets/props/materials_hard"
TEXTURES = ASSETS / "textures"
SOURCES = ROOT / "assets/downloads/materials_hard"

# Palette of the house
IVORY, TRAVERTINE, BOTTLE_GREEN, BRASS = "#E9E1D3", "#CFC2AC", "#1F3A30", "#A88452"
WALNUT = "#624A33"      # what the wood itself has to be for lamps at 2700 K to show it as the palette's #4A2F20, which is a
                        # colour seen in the room; painted with that, it went nearly black and as red as mahogany

SLAB = (1.2, 0.6)      # travertine slab, metres
JOINT = 0.002          # joint between slabs, metres
BRASS_METAL = "#A68A56"      # what the metal itself has to be for lamps at 2700 K to show it as BRASS; the ratio is from a photograph

SURFACES = {
    "walnut_veneer": dict(
        tile=(1.2, 2.4), px=(2048, 2048), colour=WALNUT, metal=0,
        use="Doors, cabinet fronts, flat panels, headboards.",
        uv="V along the grain. One picture is 1.2 m across (two book-matched pairs of 0.30 m leaves) by 2.4 m long."),
    "walnut_flute": dict(
        tile=(1.2, 2.4), px=(2048, 2048), colour=WALNUT, metal=0,
        use="Fluted wall panelling, reeded fronts, tambour. Quarter-cut, straight grain in 0.15 m staves.",
        uv="V up the flute. Unroll the curve, so U follows the surface and not its projection."),
    "walnut_solid": dict(
        tile=(0.6, 1.2), px=(1024, 1024), colour=WALNUT, metal=0,
        use="Lippings, frames, rails, legs, skirting: anything cut from solid wood.",
        uv="V along the length of each piece. Give every piece its own offset."),
    "walnut_end": dict(
        tile=(0.3, 0.3), px=(1024, 1024), colour=WALNUT, metal=0,
        use="Cut ends of solid walnut only.",
        uv="Flat on the cut end. Centre of the tree is towards -V."),
    "brass_aged": dict(
        tile=(0.6, 0.6), px=(1024, 1024), colour=BRASS_METAL, metal=1,
        use="All brass: levers, rails, frames, plates, lamp stems. Objects named metal_*.",
        uv="V along the length of the piece; the faint brushing follows V."),
    "brass_edge": dict(
        tile=(0.6, 0.6), px=(1024, 1024), colour="#BFA36B", metal=1,
        use="The narrow bevel faces of brass parts for Gazebo, where the live edge wear of brass_aged is not available.",
        uv="As brass_aged."),
    "plaster_ivory": dict(
        tile=(4.0, 4.0), px=(2048, 2048), colour=IVORY, metal=0,
        use="Upper walls, ceilings, coffers.",
        uv="V up the wall, U along it, continuous round corners."),
    "travertine_slabs": dict(
        tile=(2.4, 2.4), px=(2048, 2048), colour=TRAVERTINE, metal=0,
        use="Lobby floor. Eight different slabs, 1.2 x 0.6 m, with 2 mm filled joints.",
        uv="U along the long side of the slab. Joints fall on multiples of 1.2 m in U and 0.6 m in V."),
    "travertine_plain": dict(
        tile=(2.4, 1.2), px=(2048, 1024), colour=TRAVERTINE, metal=0,
        use="Corridor border strips, thresholds, plinths, window sills. No joints.",
        uv="U along the bedding, which is the length of the strip."),
    "marble_green": dict(
        tile=(1.8, 1.8), px=(2048, 2048), colour=BOTTLE_GREEN, metal=0,
        use="Cabinet and counter tops, plinths.",
        uv="Any direction, but keep edges continuous with the top (fold the UVs over the arris)."),
    "marble_green_bookmatch": dict(
        tile=(2.4, 1.2), px=(2048, 1024), colour=BOTTLE_GREEN, metal=0,
        use="Tops with a seam that shows. The seam is mirrored.",
        uv="Seam at U = 0. The stone runs 1.2 m each way before it repeats."),
    "lacquer_ivory": dict(
        tile=(0.6, 0.6), px=(1024, 1024), colour=IVORY, metal=0,
        use="Wren's body, and any lacquered panel.",
        uv="Any direction. Keep the scale true so the fine ripple in the clear coat stays small."),
    "glass_smoked": dict(
        tile=(0.6, 0.6), px=(512, 512), colour="#2A211B", metal=0,
        use="Band on Wren that hides the camera, cabinet doors, lamp details. Model real thickness, 3 to 6 mm.",
        uv="Any direction."),
    "steel_dark": dict(
        tile=(0.6, 0.6), px=(1024, 1024), colour="#3A3835", metal=1,
        use="Hidden brackets, chassis, hinges, grilles. Objects named metal_*.",
        uv="V along the brushing."),
    "rubber_black": dict(
        tile=(0.3, 0.3), px=(1024, 1024), colour="#1C1A19", metal=0,
        use="Tyres, feet, door seals, bumpers.",
        uv="Any direction."),
}


def linear(hexcode):
    """sRGB hex to linear RGB."""
    c = [int(hexcode.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)
