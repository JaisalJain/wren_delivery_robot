"""Models the lobby sofa and saves assets/props/sofa/sofa.blend.

    tools/render blender/props/sofa/build.py

Footprint, seat height and back come from lobby_sofa and lobby_sofa_back in config/hotel_layout.yaml.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import soft  # noqa: E402

OUT = soft.kit.ROOT / "assets/props/sofa/sofa.blend"
W, D, _ = soft.size("lobby_sofa")
H = soft.size("lobby_sofa_back")[2]

if __name__ == "__main__":
    soft.kit.start(OUT)
    c = soft.kit.collection("sofa", f"Sofa, {W} x {D} x {H} m, seat {soft.SEAT_TOP}. Origin: middle of its back, on the floor. Front faces -Y.")
    soft.seating(c, "sofa", W, D, H, "fabric_mohair_rust", 11, cushions=2,
                 dents=[(.40, .36, .032), (-.60, .32, .014)],
                 scatter=[("fabric_mohair_moss", (.40, .40), .115, (-.700, -.182, .594), 13, 5, 4),
                          ("fabric_linen_curtain", (.40, .40), .110, (.690, -.184, .592), 13, -6, -5)])
    soft.kit.finish(OUT, [c])
