#!/usr/bin/env python3
"""Joins the film's pictures into one video, with the hotel's name over the last seconds. The last picture stays, then turns black.

    python3 blender/film/assemble.py [--frames FOLDER] [--out media/film.mp4] [--step N] [--quality 17] [--no-title] [--as-rendered]
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from shots import DISSOLVE, FPS
from steady import steady

ROOT = Path(__file__).resolve().parents[2]
SERIF = "/usr/share/fonts/opentype/linux-libertine/LinLibertine_DR.otf"
TITLE_SECONDS, FADE = 2.3, 1.1   # the name comes this long before the last picture, and takes this long to appear
HOLD, TO_BLACK, BLACK = 1.2, .5, .1    # seconds
MIDDLE = .37, .29              # where the name stands, as shares of the width and height


def title(words, size, path):
    """The name in walnut, widely set, on the bare plaster between the lamp and the sconces."""
    w, h = size
    font = ImageFont.truetype(SERIF, round(h * .050))
    gap = h * .009
    wide = sum(font.getlength(c) + gap for c in words) - gap
    im = Image.new("RGBA", size, (62, 39, 26, 0))
    d, x = ImageDraw.Draw(im), w * MIDDLE[0] - wide / 2
    for c in words:
        d.text((x, h * MIDDLE[1]), c, font=font, fill=(62, 39, 26, 225), anchor="ls")
        x += font.getlength(c) + gap
    im.save(path)


def join(pictures, made, step):
    """The film's pictures in order, those of a dissolve mixed from both shots. `made` are the finished files of `pictures`."""
    shot = [int(p.name[0]) for p in pictures]
    film = []
    for n in sorted(set(shot)):
        now = [m for m, s in zip(made, shot) if s == n]
        over = min(round(DISSOLVE.get(n, 0) / step), len(now), len(film))
        for i in range(over):
            share = (i + 1) / (over + 1)
            share = share * share * (3 - 2 * share)
            old, new = (np.asarray(Image.open(p).convert("RGB"), np.float32) for p in (film[i - over], now[i]))
            mixed = now[i].with_name(f"mixed_{n}_{i:03d}.png")
            Image.fromarray((old * (1 - share) + new * share + .5).astype(np.uint8)).save(mixed)
            film[i - over] = mixed
        film += now[over:]
    return film


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--frames", default=str(ROOT / "generated/film/frames"))
    a.add_argument("--out", default=str(ROOT / "media/film.mp4"))
    a.add_argument("--step", type=int, default=1, help="the pictures were rendered with this --step")
    a.add_argument("--quality", type=int, default=17, help="lower is better and larger")
    a.add_argument("--no-title", action="store_true")
    a.add_argument("--as-rendered", action="store_true", help="leave the noise as it is (see steady.py)")
    a = a.parse_args()
    pictures = sorted(Path(a.frames).glob("[0-9]_[0-9][0-9][0-9][0-9].png"))
    if not pictures:
        sys.exit(f"no pictures in {a.frames}")
    for before, after in zip(pictures, pictures[1:]):
        (s, k), (s2, k2) = (map(int, p.stem.split("_")) for p in (before, after))
        if s == s2 and k2 != k + a.step:
            print(f"warning: pictures missing between {before.name} and {after.name}")
    size, rate = Image.open(pictures[0]).size, FPS / a.step
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        name = next(line.split(":", 1)[1].strip() for line in (ROOT / "config/service.yaml").read_text().splitlines() if line.startswith("hotel_name"))
        title(name, size, f"{folder}/title.png")
        if a.as_rendered:
            made = [p.resolve() for p in pictures]
        else:
            steady(pictures, folder)
            made = [Path(f"{folder}/{i:06d}.png") for i in range(len(pictures))]
        Path(f"{folder}/film").mkdir()
        film = join(pictures, made, a.step)
        for i, p in enumerate(film):                        # one unbroken count, so that ffmpeg reads them in order
            Path(f"{folder}/film/{i:06d}.png").symlink_to(p)
        seconds = len(film) / rate                          # until the last picture; it stays for `rest` more
        rest = HOLD + TO_BLACK + BLACK
        end = (f"fade=out:st={seconds + HOLD:.3f}:d={TO_BLACK},scale=out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd+full_chroma_int+full_chroma_inp,format=yuv420p")
        command = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(rate), "-i", f"{folder}/film/%06d.png"]
        last = f"tpad=stop_mode=clone:stop_duration={rest}"
        if a.no_title:
            command += ["-vf", f"{last},{end}"]
        else:
            command += ["-loop", "1", "-framerate", str(rate), "-t", f"{seconds + rest:.3f}", "-i", f"{folder}/title.png", "-filter_complex",
                        f"[1]fade=in:st={max(0, seconds - TITLE_SECONDS):.3f}:d={FADE}:alpha=1[t];[0]{last}[f];[f][t]overlay=shortest=1:format=gbrp,{end}"]
        command += ["-r", str(FPS), "-c:v", "libx264", "-preset", "slow", "-crf", str(a.quality), "-movflags", "+faststart",
                    "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", a.out]
        subprocess.run(command, check=True)
    print(f"{a.out}: {len(pictures)} pictures, {seconds + rest:.1f} s, {Path(a.out).stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
