"""Models the armchairs and saves assets/props/armchairs/armchairs.blend.

    tools/render blender/props/armchairs/build.py

west and east: the two club chairs of the lobby, in moss mohair. room: the bedrooms' chair in linen, a wool throw over one arm.
Sizes come from armchair_west and its back in config/hotel_layout.yaml; the bedrooms' chair has the same footprint, stands turned by 30
degrees inside chair_101 and chair_107, and takes its height from there.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sofa"))
import soft  # noqa: E402

OUT = soft.kit.ROOT / "assets/props/armchairs/armchairs.blend"
W, D, _ = soft.size("armchair_west")
H = soft.size("armchair_west_back")[2]
ROOM_H = soft.size("chair_101")[2]

if __name__ == "__main__":
    soft.kit.start(OUT)
    note = "Armchair, {} x {} x {} m. Origin: middle of its footprint, on the floor. Front faces -Y."
    done = [soft.kit.collection(n, note.format(W, D, h)) for n, h in (("west", H), ("east", H), ("room", ROOM_H))]
    club = dict(arm=.150, tight=soft.size("armchair_west_back")[0], rake=.012, shift=D / 2, scale=1.3, arm_round=.055)
    soft.seating(done[0], "armchair_west", W, D, H, "fabric_mohair_moss", 31, dents=[(.02, .33, .028)], **club)
    soft.seating(done[1], "armchair_east", W, D, H, "fabric_mohair_moss", 47, dents=[(-.03, .35, .017)], **club)
    soft.seating(done[2], "armchair_room", W, D, ROOM_H, "fabric_linen_curtain", 63, dents=[(.01, .33, .020)], arm=.115, arm_top=.540, leg=.165, base=.270,
                 frame=.045, soft=.070, crown=.045, lean=9.0, shift=D / 2, scale=1.2, arm_round=.045, throw=(1, -.42, .27, (.24, .13)))
    soft.kit.finish(OUT, done)
