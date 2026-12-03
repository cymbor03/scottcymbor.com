#!/usr/bin/env python3
"""Rebuilds everything in assets/ from the originals in source/.

    ~/.venvs/whisper/bin/python tools/make_assets.py

source/tape-original.webp    blue tape lettering, transparent background
source/paper-original.webp   kraft paper photo: only its average colour is used, as the page colour

Outputs
  assets/tape-<w>.webp   the tape, trimmed to its edges, full size and half size
  assets/grain.png       one seamless noise tile; the page animates it in CSS
  assets/share.jpg       the 1200x630 card shown when the link is pasted somewhere

The grain is matched to the reference the look came from (a 498 px noise tile,
grey mean 127, std 80, neighbouring pixels correlated 0.25, shown at 7% opacity,
20 fps). The script prints the same statistics for the tile it writes.
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage as ndi

ROOT = Path(__file__).resolve().parent.parent
SRC, OUT = ROOT / "source", ROOT / "assets"

GRAIN_SIZE = 384      # px. Drawn 1 texel = 1 device pixel, so it never resamples
GRAIN_SIGMA = 0.51    # blur in texels: gives the 0.25 neighbour correlation
GRAIN_SPREAD = 96     # gaussian sigma before clipping to 0..255 (lands near std 80)
GRAIN_LEVELS = 16     # 16 greys = a 4-bit PNG, a third the bytes of 8-bit
GRAIN_OPACITY = 0.07  # keep in step with --grain-opacity in index.html

SHARE_SIZE = (1200, 630)  # the size link previews are built around (1.91:1)
SHARE_TAPE_WIDTH = 900    # px of that 1200
SHARE_TILT = 2            # degrees, the same lean as rotate(-2deg) in index.html
PAGE_TAPE_WIDTH = 680     # px the tape is on the page, to scale its shadow from


def load_tape():
    """The tape artwork, cropped to its own edges."""
    im = Image.open(SRC / "tape-original.webp").convert("RGBA")
    alpha = np.asarray(im)[..., 3]
    ys, xs = np.where(alpha > 8)
    pad = 4
    box = (max(int(xs.min()) - pad, 0), max(int(ys.min()) - pad, 0),
           min(int(xs.max()) + 1 + pad, im.width), min(int(ys.max()) + 1 + pad, im.height))
    return im.crop(box)


def build_tape(tape):
    for width in (tape.width, tape.width // 2):
        t = tape if width == tape.width else tape.resize(
            (width, round(tape.height * width / tape.width)), Image.LANCZOS)
        path = OUT / f"tape-{width}.webp"
        t.save(path, quality=90, alpha_quality=100, method=6)
        print(f"tape   {path.name:<16} {t.width}x{t.height}  {path.stat().st_size / 1024:.0f} KB")

    rgb = np.asarray(tape)[..., :3].astype(float)
    solid = np.asarray(tape)[..., 3] == 255
    sat = rgb.max(-1) - rgb.min(-1)
    blue = np.median(rgb[solid & (sat > 60)], axis=0)
    print("tape   blue  #%02x%02x%02x" % tuple(int(round(v)) for v in blue))


def build_grain():
    rng = np.random.default_rng(7)
    n = rng.standard_normal((GRAIN_SIZE, GRAIN_SIZE))
    n = ndi.gaussian_filter(n, GRAIN_SIGMA, mode="wrap")  # wrap keeps the tile seamless
    n = (n - n.mean()) / n.std()
    grey = np.clip(127.5 + n * GRAIN_SPREAD, 0, 255)
    q = np.round(grey / 255 * (GRAIN_LEVELS - 1)).astype(np.uint8)

    im = Image.frombytes("P", (GRAIN_SIZE, GRAIN_SIZE), q.tobytes())
    step = 255 / (GRAIN_LEVELS - 1)
    im.putpalette([int(round(i * step)) for i in range(GRAIN_LEVELS) for _ in range(3)])
    path = OUT / "grain.png"
    im.save(path, optimize=True, bits=4)

    shown = q * step
    m, s = shown.mean(), shown.std()
    lag = lambda d: float(((shown[:, :-d] - m) * (shown[:, d:] - m)).mean() / s**2)
    print(f"grain  {path.name:<16} {GRAIN_SIZE}x{GRAIN_SIZE}  {path.stat().st_size / 1024:.0f} KB"
          f"  mean {m:.0f}  std {s:.0f}  corr lag1 {lag(1):.2f} lag2 {lag(2):.2f}"
          f"  on-screen noise {s * GRAIN_OPACITY:.1f}/255 at {GRAIN_OPACITY:.0%}")
    return m


def paper_colour(grain_mean):
    """The flat page colour: the kraft photo's average, before the grain goes over it."""
    paper = np.asarray(Image.open(SRC / "paper-original.webp").convert("RGB")).reshape(-1, 3).mean(0)
    # The grain layer pulls the page 7% toward mid grey, so start slightly
    # brighter to land on the paper photo's own average colour.
    base = (paper - grain_mean * GRAIN_OPACITY) / (1 - GRAIN_OPACITY)
    rgb = lambda c: tuple(int(round(min(max(v, 0), 255))) for v in c)
    print("paper  mean #%02x%02x%02x   --paper in index.html should be #%02x%02x%02x" % (rgb(paper) + rgb(base)))
    return rgb(base)


def build_share(tape, base):
    """The link-preview card: the page as a still. Page colour, tape, grain on top."""
    w, h = SHARE_SIZE
    card = Image.new("RGBA", (w, h), base + (255,))

    t = tape.resize((SHARE_TAPE_WIDTH, round(tape.height * SHARE_TAPE_WIDTH / tape.width)), Image.LANCZOS)
    t = t.rotate(SHARE_TILT, resample=Image.BICUBIC, expand=True)
    x, y = (w - t.width) // 2, (h - t.height) // 2

    # The page's shadow, drop-shadow(0 1px 1px rgba(46, 28, 10, .3)), scaled to this tape size.
    k = SHARE_TAPE_WIDTH / PAGE_TAPE_WIDTH
    shadow = Image.new("RGBA", t.size, (46, 28, 10, 0))
    shadow.putalpha(t.getchannel("A").filter(ImageFilter.GaussianBlur(k)).point(lambda a: int(a * 0.3)))
    card.alpha_composite(shadow, (x, y + round(k)))
    card.alpha_composite(t, (x, y))

    grain = Image.open(OUT / "grain.png").convert("L")
    tiled = Image.new("L", (w, h))
    for gx in range(0, w, GRAIN_SIZE):
        for gy in range(0, h, GRAIN_SIZE):
            tiled.paste(grain, (gx, gy))
    out = Image.blend(card.convert("RGB"), Image.merge("RGB", (tiled, tiled, tiled)), GRAIN_OPACITY)

    path = OUT / "share.jpg"
    out.save(path, quality=88, subsampling=0, optimize=True, progressive=True)
    print(f"share  {path.name:<16} {w}x{h}  {path.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    tape = load_tape()
    build_tape(tape)
    base = paper_colour(build_grain())
    build_share(tape, base)
