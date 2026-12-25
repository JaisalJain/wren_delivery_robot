"""Models the hotel's four portable lamps and saves assets/props/lamps/lamps.blend.

    tools/render blender/props/lamps/build.py

Each lamp has a real-time collection (table, bedside, counter, floor), one for path-traced pictures (..._fine) whose shade lets the
lamp's light through, and its lamp (..._light). The real-time shades glow by a picture, which export.py makes afterwards.
"""
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shapes as sh  # noqa: E402
import looks  # noqa: E402

kit = sh.kit
OUT = kit.ROOT / "assets/props/lamps/lamps.blend"


def main():
    kit.start(OUT)
    done, load = [], lambda n: [kit.hm.load(n)[n]]
    flex = looks.plain("lamp_flex", (.045, .030, .018), .65)
    live_shade, live_bulb = looks.shade_live(), looks.plain("glow_bulb_live", (.5, .45, .38), .4, (1.0, .87, .64))
    for i, (name, L) in enumerate(sh.LAMPS.items()):
        cut = looks.quiet_cut((L["shade"][1] - L["shade"][0]) * sh.MM / sh.CLOTH)
        watts = L["lumens"] * looks.lights.PER_LUMEN
        for live in (True, False):
            end = "" if live else "_fine"
            c = kit.collection(name + end, f"{name.capitalize()} lamp, {L['shade'][1]} mm high. Origin: middle of its foot, on what it stands on. "
                               + ("Real-time version." if live else "For path-traced pictures."))
            done.append(c)
            metal, stone, cable, z = sh.lamp(name, live)
            metal.make(f"metal_lamp_{name}{end}", c, kit.brass(live), 40)
            stone.make(f"lamp_{name}_stone{end}", c, load("travertine_plain"), 50)
            cable.make(f"lamp_{name}_cable{end}", c, [flex], 60, weigh=False)
            shade, bulb = kit.Skin(name, live), kit.Skin(name, live)
            if live:
                sh.shade_live(shade, name, (i % 2, i // 2))
                o = shade.make(f"glow_lamp_{name}_shade", c, [live_shade], 60)
                o["cut"] = cut
            else:
                sh.shade_fine(shade, name, cut)
                shade.make(f"glow_lamp_{name}_shade_fine", c, [looks.linen(), looks.lining(L["through"])], 180, weigh=False)
            sh.bulb(bulb, name)
            bulb.make(f"glow_lamp_{name}_bulb{end}", c, [live_bulb if live else looks.bulb_fine(watts)], 180, weigh=False)
            if live:
                mark = bpy.data.objects.new("light_0", None)       # one name in every lamp: each collection has its own, numbered by Blender
                mark.empty_display_size, mark.location, mark["lumens"] = .02, (0, 0, z), L["lumens"]
            c.objects.link(mark)
        c = bpy.data.collections.new(name + "_light")
        bpy.context.scene.collection.children.link(c)
        d = bpy.data.lights.new("lamp_" + name, "POINT")
        d.energy, d.shadow_soft_size, d.color = watts, looks.LAMP_RADIUS, looks.warm(looks.KELVIN)
        o = bpy.data.objects.new("lamp_" + name, d)
        o.location = mark.location
        c.objects.link(o)
    kit.finish(OUT, done)


main()
