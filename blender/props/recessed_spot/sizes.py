"""Sizes of the small ceiling fittings. What the building relies on is read from blender/world/props.yaml."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.append("/usr/lib/python3/dist-packages")          # Blender's own Python has no yaml; last, so its numpy stays in use
import yaml  # noqa: E402

FIT = yaml.safe_load((ROOT / "blender/world/props.yaml").read_text())["joins"]["recessed_spot"]
RING_R, PROUD = FIT["outside_diameter"] / 2, FIT["proud"]
MOUTH_R = 0.0336            # opening of the ring: the beam of the hotel's lamp, 46 degrees wide, just clears it
LENS_R, LENS_UP = 0.0240, 0.0310    # lens, this far above the plaster; the lamp object sits below it at 0.020
DETECTOR_R, SPRINKLER_R = 0.0500, 0.0418

# Exit sign, hanging under the beam: outside of the housing, the lit face, and how far it hangs
SIGN_W, SIGN_H, SIGN_D, DROP = 0.300, 0.146, 0.024, 0.042
RIM = 0.0080
FACE_W, FACE_H = SIGN_W - 2 * RIM, SIGN_H - 2 * RIM
