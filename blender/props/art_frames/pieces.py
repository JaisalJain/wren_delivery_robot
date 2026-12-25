"""The pictures: what they are, how large they hang and in which frame. Metres.

crop: the part of the museum's photograph that is used, as left, top, right, bottom shares. It only takes away the ragged edge of the
sheet, never a part of the drawing. size: width of what shows in the mount; the height follows from the picture.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "assets/props/art_frames"
TEX = OUT / "textures"
SCANS = ROOT / "assets/downloads/art_frames"

DEPTH = .025            # how far a frame stands off the wall, and never more
GAP = .003              # the frame hangs this far off the plaster, which gives the line of shadow round it
GLASS, MOUNT, BOARD = .0142, .0122, .0020       # front of the glass and of the mount, thickness of the mount
LONGEST = 1024          # pixels

# Sections of the frames: (from the outer edge inwards, out from the wall, 1 for a narrow bevel of brass)
FRAMES = {
    "walnut": [(.0120, GAP), (.0012, GAP), (.0000, .0042), (.0000, .0212), (.0005, .0232), (.0017, .0246), (.0034, DEPTH), (.0150, .0238),
               (.0163, .0231), (.0168, .0218), (.0170, .0196), (.0176, .0188), (.0196, .0185), (.0209, .0177), (.0214, .0164), (.0214, .0142)],
    "brass": [(.0060, GAP, 0), (.0008, GAP, 1), (.0000, .0038, 0), (.0000, .0240, 1), (.0010, DEPTH, 0), (.0062, DEPTH, 1), (.0072, .0240, 0),
              (.0072, .0180, 0), (.0078, .0174, 0), (.0078, .0142, 0)],
    "gilt": [(.0150, GAP), (.0010, GAP), (.0000, .0040), (.0000, .0095), (.0012, .0106), (.0030, .0110), (.0036, .0126), (.0046, .0166), (.0066, .0208),
             (.0092, .0238), (.0114, DEPTH), (.0136, .0247), (.0150, .0232), (.0160, .0206), (.0180, .0180), (.0212, .0163), (.0246, .0160),
             (.0252, .0172), (.0266, .0184), (.0284, .0186), (.0298, .0176), (.0303, .0160), (.0326, .0158), (.0336, .0150), (.0336, .0142)],
}

CMA, MET = "The Cleveland Museum of Art", "The Metropolitan Museum of Art"
# variant (or its left and right half): scan, crop, corners (pixels, clockwise from the top left, for a sheet that is not
# square), width shown, border of the mount, frame, ruled line on the mount, how much to warm the paper, record
PICTURES = {
    "wide": dict(scan="1997.69", crop=(.006, .008, .994, .992), size=.800, border=.085, frame="gilt", line=True, warm=.0, lamp=.66,
                 who="Unknown artist", what="Bridgenorth, Shropshire", when="c. 1790", how="Watercolour", at=CMA, page="https://clevelandart.org/art/1997.69"),
    "pair_left": dict(scan="2020.131", crop=(.036, .024, .972, .972), size=.200, border=.092, frame="brass", line=False, warm=.9, x=-.255,
                      who="Pieter Holsteyn II", what="Study of a Tulip (Anvaers)", when="c. 1645", how="Watercolour", at=CMA, page="https://clevelandart.org/art/2020.131"),
    "pair_right": dict(scan="2020.132", crop=(.028, .024, .968, .972), size=.200, border=.092, frame="brass", line=False, warm=.9, x=.255,
                       who="Pieter Holsteyn II", what="Study of a Tulip ('t roosje)", when="c. 1645", how="Watercolour", at=CMA, page="https://clevelandart.org/art/2020.132"),
    "landscape_1": dict(scan="met_343083", corners=((23, 5), (3696, 53), (3705, 2291), (33, 2311)), crop=(0, 0, 1, 1), size=.500, border=.098, frame="walnut", line=False, warm=.3, lamp=.40,
                        who="Pierre Mathieu", what="Design for a Section of a Domed Corinthian Temple", when="1769", how="Pen and ink with wash", at=MET,
                        page="https://www.metmuseum.org/art/collection/search/343083"),
    "landscape_2": dict(scan="2019.17", crop=(.012, .014, .982, .986), size=.440, border=.084, frame="gilt", line=True, warm=.5, lamp=.40,
                        who="Isaac de Moucheron", what="View near Orleans", when="c. 1695-97", how="Pen and ink with wash", at=CMA, page="https://clevelandart.org/art/2019.17"),
    "landscape_3": dict(scan="1961.37", crop=(.020, .036, .980, .964), size=.512, border=.088, frame="brass", line=False, warm=.4,
                        who="Herman Saftleven", what="Landscape with the Village of Schenkenschanz, Gelderland", when="1600s", how="Black chalk and brown wash",
                        at=CMA, page="https://clevelandart.org/art/1961.37"),
    "portrait_1": dict(scan="1959.15", crop=(.016, .012, .984, .988), size=.275, border=.084, frame="walnut", line=False, warm=1.0,
                       who="Pierre-Joseph Redouté", what="Pasture Rose (Rosa Carolina Corymbosa)", when="1817-24", how="Watercolour", at=CMA,
                       page="https://clevelandart.org/art/1959.15"),
    "portrait_2": dict(scan="met_383315", crop=(.014, .014, .984, .988), size=.355, border=.066, frame="brass", line=False, warm=.9,
                       who="Unknown German artist", what="Design for the façade of a building", when="18th century", how="Pen and ink with wash", at=MET,
                       page="https://www.metmuseum.org/art/collection/search/383315"),
    "portrait_3": dict(scan="1957.192", crop=(.056, .046, .958, .955), size=.315, border=.074, frame="walnut", line=False, warm=.9,
                       who="Georg Dionysius Ehret", what="Plantae Selectae: No. 37 - Yucca", when="published 1750-73", how="Engraving, coloured by hand", at=CMA,
                       page="https://clevelandart.org/art/1957.192"),
    "portrait_4": dict(scan="2020.164", crop=(.030, .020, .970, .980), size=.315, border=.074, frame="walnut", line=False, warm=1.0,
                       who="After Pierre-Joseph Redouté, engraved by De Gouy", what="Lillium Pomponium (Turban Lily), plate 7 from Les Liliacées", when="1802-16",
                       how="Stipple engraving, coloured by hand", at=CMA, page="https://clevelandart.org/art/2020.164"),
    "portrait_5": dict(scan="met_399777", crop=(.014, .010, .984, .984), size=.286, border=.080, frame="walnut", line=True, warm=.3,
                       who="Unknown artist", what="Cross Section of a Baroque Church or Chapel with a Bell-shaped Roof", when="ca. 1650-1725", how="Pen and ink with wash",
                       at=MET, page="https://www.metmuseum.org/art/collection/search/399777"),
    "portrait_6": dict(scan="2020.165", crop=(.024, .024, .970, .980), size=.347, border=.058, frame="gilt", line=False, warm=.0,
                       who="Richard Brookshaw", what="Pomona Britannica: No. 74 - Figs", when="1807, published 1812", how="Aquatint, coloured by hand", at=CMA,
                       page="https://clevelandart.org/art/2020.165"),
}
FOOT = .010             # a mount is this much deeper below the picture, or the picture seems to slip down
