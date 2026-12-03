#!/usr/bin/env python3
"""Builds the drifting clips on the page, and their HTML.

    ~/.venvs/whisper/bin/python tools/make_collage.py          build what the page uses
    ~/.venvs/whisper/bin/python tools/make_collage.py --all    also the clips that are not on the
                                                               page, into _review/ (never published),
                                                               with a page to watch them all:
                                                               http://localhost:4173/_review/

How to change the page
  TILES is the list of clips on the page: which clip, how big, and where it sits
  on the sheet that drifts up the page (once for wide screens, once for phones).
  Change it and run this again. Trim points, crops and descriptions are in LOOPS.

What it writes
  assets/tiles/<name>.webp   the looping clip (animated WebP)
  assets/tiles/<name>.jpg    one still from it, shown to people who have asked
                             their device for less motion
  index.html                 the block between the two "tiles" marker comments

Why animated WebP and not .gif or video
  It behaves exactly like a GIF on a page (an image that plays silently on a loop)
  in full colour at about an eighth of the size. Measured on the pier jump at
  480 px: 2.4 MB as a GIF, 0.3 MB as WebP. Auto-playing video is smaller still,
  but an iPhone in Low Power Mode will not auto-play it and puts a play button on
  it, and phones only play a limited number of videos at once.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
CLIPS = ROOT / "Clips to make gifs"
OUT, REVIEW = ROOT / "assets" / "tiles", ROOT / "_review"
CACHE = ROOT / "source" / ".collage-cache.json"   # source/ is never published
SACHS = CLIPS / "Tom Sachs is gonna be pissed _ General Purpose Shoes (Bricolage) @tomsachsmovies.mp4"

LOOP_FPS = 15          # every second frame of the 30 fps clips
LOOP_QUALITY = 52      # WebP quality, 0 to 100
REVIEW_PX = 384        # size of the clips that are only made for the review page


def clip(name):
    return CLIPS / name / f"{name}-1.mp4"


# name: file, cut = (start, end) in seconds, poster = the second used for the still.
# Optional: crop = "w:h:x:y" in source pixels, q = quality for that clip.
LOOPS = {
    "jump-together": dict(src=clip("Balkans Roadtrip-jump together"), cut=(0.0, 2.0), poster=0.67,
                          alt="Scott and Loren jumping off a stone pier into the sea"),
    "cliff": dict(src=clip("Balkans Roadtrip-insane cliff"), cut=(0.0, 1.9), poster=1.0,
                  alt="Scott in a bucket hat on a cliff above a turquoise bay"),
    "balkans-car": dict(src=clip("Balkans Roadtrip-Car 360"), cut=(0.2, 2.2), poster=1.0,   # up to the cut to the inside of the car
                        alt="A white car on a mountain road"),
    "cheers": dict(src=clip("Balkans Roadtrip-cheers"), cut=(1.3, 3.3), poster=2.3, crop="1280:720:330:215",
                   alt="Scott and Loren clinking glasses at a table beside the sea"),
    "sailboat": dict(src=clip("Balkans Roadtrip-boat"), cut=(0.0, 1.8), poster=0.5,
                     alt="A sailboat seen through a ferry window"),
    "oculus": dict(src=clip("Balkans Roadtrip-camera"), cut=(0.0, 1.7), poster=0.5,
                   alt="Filming up through a round opening in a stone dome"),
    "cruise": dict(src=clip("Cruise  - Me"), cut=(0.5, 2.5), poster=1.3,
                   alt="Scott talking to the camera beside a cruise ship"),
    "philly-drive": dict(src=clip("Philly - Skyline"), cut=(0.4333, 2.4333), poster=2.3,
                         alt="Driving toward the Philadelphia skyline at sunset"),
    "pizza-talk": dict(src=clip("Pizza-Get this done"), cut=(0.0, 2.0), poster=0.5,
                       alt="Scott talking to the camera in a kitchen"),
    "pizza-steel": dict(src=clip("Pizza-Steel"), cut=(0.0, 2.0), poster=1.3,
                        alt="Scott holding up a pizza steel"),
    "abama": dict(src=clip("Tenerife - Abama"), cut=(1.2, 3.2), poster=2.0,
                  alt="Scott walking through pink terracotta buildings and palms"),
    # Only the underwater half: the first two seconds are another jump into the sea.
    "snorkel": dict(src=clip("Tenerife - Boat 2"), cut=(1.9, 3.8), poster=3.3,
                    alt="Scott waving underwater in a snorkel mask"),
    "car-swoosh": dict(src=clip("Tenerife - Car Swoosh"), cut=(1.1, 3.4333), poster=1.25,
                       alt="Scott and Loren in a car, then a mountain road in Tenerife"),
    "stairs": dict(src=clip("Tenerife - Stairs"), cut=(0.5, 2.5), poster=1.6,
                   alt="Scott walking down wooden stairs on a cliff"),
    "volcano": dict(src=clip("Tenerife - Volcana"), cut=(2.9, 4.9), poster=4.0,
                    alt="Scott walking across a lava field"),
    "waterslide": dict(src=clip("Tenerife - Waterslide"), cut=(3.3, 5.6), poster=3.5,
                       alt="Scott laughing on a water slide"),
    "wave": dict(src=clip("Tenerife - WAVE"), cut=(0.0, 2.0), poster=0.5, q=46,
                 alt="Waves washing over a golden beach, seen from above past tall cactus"),
    # Two shots of the short back to back: the marker on the tape, then the peel.
    "tom-sachs": dict(src=SACHS, cut=(30.5, 32.6333), poster=31.0,
                      alt="A marker drawing on blue tape stuck to a white sneaker, then the tape peeled off"),
    # ---- not on the page (see TILES) ----
    "jump": dict(src=clip("Balkans Roadtrip-Jump"), cut=(0.1, 2.1), poster=0.47,       # one jump on the page is enough
                 alt="Scott jumping from a sea wall into clear green water"),
    "speedboat": dict(src=clip("Tenerife - Boat"), cut=(0.0, 2.0), poster=1.0,
                      alt="A speedboat passing tall sea cliffs"),
}

# The clips on the page, top of the sheet first: name, size, where its top left
# corner is on a wide screen (across, down), and where it is on a phone.
# Everything is in hundredths of the page width. Sizes are in SIZES below.
#
# Laid out like a loose scatter: the big clips keep to the sides and the small
# ones run down the middle, where the name is. The first six are what you see
# when the page opens, and they leave the middle strip clear for the name
# (on a phone that strip is about 78 to 104 down, depending on the phone).
TILES = [
    ("cliff",         "XL", (6, 5),     (5, 3)),
    ("oculus",        "S",  (44, 8.5),  (56, 155)),
    ("tom-sachs",     "L",  (79, 3),    (8, 149)),
    ("cheers",        "L",  (5.5, 30),  (39, 45)),
    ("jump-together", "XL", (58, 35),   (29, 106)),
    ("sailboat",      "S",  (35, 40),   (56, 272)),
    ("car-swoosh",    "L",  (16, 54),   (30, 226)),
    ("stairs",        "M",  (74, 58),   (6, 266)),
    ("pizza-talk",    "S",  (47, 60),   (54, 190)),
    ("waterslide",    "L",  (62, 74),   (39, 300)),
    ("volcano",       "M",  (6, 76),    (8, 340)),
    ("abama",         "M",  (33, 82),   (48, 372)),
    ("wave",          "M",  (8, 100),   (6, 406)),
    ("snorkel",       "M",  (70, 97),   (47, 440)),
    ("pizza-steel",   "S",  (42, 104),  (10, 474)),
    ("balkans-car",   "L",  (56, 118),  (36, 502)),
    ("philly-drive",  "L",  (22, 124),  (7, 542)),
    ("cruise",        "M",  (76, 138),  (46, 582)),
]
# How tall the sheet is before it starts again (wide screens, phones).
SHEET = dict(d=156, m=618)
# Width of a 16:9 clip on a wide screen and on a phone, and the pixels it is
# made at. A tall clip is turned on its side: the same numbers are its height.
SIZES = {
    "XL": dict(d=27.0, m=66, px=480),
    "L":  dict(d=22.0, m=56, px=416),
    "M":  dict(d=17.0, m=46, px=352),
    "S":  dict(d=12.5, m=36, px=288),
}
NAMES = [t[0] for t in TILES]


# ---- encoding --------------------------------------------------------------
def probe_size(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height", "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True)
    w, h = r.stdout.strip().split(",")[:2]
    return int(w), int(h)


def loop_size(spec, long_side):
    w, h = probe_size(spec["src"])
    if "crop" in spec:
        w, h = (int(v) for v in spec["crop"].split(":")[:2])
    if w >= h:
        return long_side, round(long_side * h / w / 2) * 2
    return round(long_side * w / h / 2) * 2, long_side


def grab(src, start, dur, w, h, crop=None, fps=None):
    vf = []
    if crop:
        vf.append(f"crop={crop}")
    if fps:
        vf.append(f"fps={fps}")
    vf.append(f"scale={w}:{h}:flags=lanczos")
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start:.4f}", "-i", str(src)]
    cmd += ["-t", f"{dur:.4f}"] if dur else ["-frames:v", "1"]
    cmd += ["-vf", ",".join(vf), "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    size = w * h * 3
    return [Image.frombytes("RGB", (w, h), raw[i * size:(i + 1) * size]) for i in range(len(raw) // size)]


def build_loop(name, spec, out_dir, long_side):
    w, h = loop_size(spec, long_side)
    start, end = spec["cut"]
    frames = grab(spec["src"], start, end - start, w, h, spec.get("crop"), LOOP_FPS)
    # 15 fps is 66.67 ms a frame: 67, 67, 66 keeps it exact.
    durations = [(67, 67, 66)[i % 3] for i in range(len(frames))]
    frames[0].save(out_dir / f"{name}.webp", save_all=True, append_images=frames[1:], duration=durations,
                   loop=0, quality=spec.get("q", LOOP_QUALITY), method=6)
    still = grab(spec["src"], spec["poster"], None, w, h, spec.get("crop"))[0]
    still.save(out_dir / f"{name}.jpg", quality=80, optimize=True, progressive=True)
    return dict(w=w, h=h, frames=len(frames), seconds=round(len(frames) / LOOP_FPS, 2))


def cached_build(cache, name, spec, out_dir, long_side):
    key = hashlib.sha1(json.dumps([{k: str(v) for k, v in spec.items() if k != "alt"}, LOOP_FPS, long_side,
                                   LOOP_QUALITY, Path(spec["src"]).stat().st_mtime_ns],
                                  sort_keys=True).encode()).hexdigest()
    slot = f"{out_dir.name}/{name}"
    hit = cache.get(slot)
    if hit and hit["key"] == key and (out_dir / f"{name}.webp").exists():
        return hit["meta"]
    meta = build_loop(name, spec, out_dir, long_side)
    cache[slot] = dict(key=key, meta=meta)
    CACHE.write_text(json.dumps(cache, indent=1))
    return meta


def kb(path):
    return path.stat().st_size / 1024


# ---- the page --------------------------------------------------------------
def esc(text):
    return text.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def num(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


def tile_html(name, size, desk, phone, meta, second_copy):
    tall = meta["h"] > meta["w"]
    k = meta["w"] / meta["h"] if tall else 1          # a tall clip is as high as a wide one is wide
    s = SIZES[size]
    style = (f'--x:{num(desk[0])};--y:{num(desk[1])};--w:{num(s["d"] * k)};'
             f'--mx:{num(phone[0])};--my:{num(phone[1])};--mw:{num(s["m"] * k)}')
    alt = "" if second_copy else esc(LOOPS[name]["alt"])
    return (f'        <picture><source media="(prefers-reduced-motion: reduce)" srcset="assets/tiles/{name}.jpg">'
            f'<img class="t" style="{style}" src="assets/tiles/{name}.webp" width="{meta["w"]}" height="{meta["h"]}" '
            f'alt="{alt}" decoding="async"></picture>')


def write_page(metas):
    page = ROOT / "index.html"
    html = page.read_text()
    i, j = html.index("<!-- tiles:start"), html.index("<!-- tiles:end -->")
    out = ["<!-- tiles:start (written by tools/make_collage.py: change the list there, not here) -->",
           '    <div class="track">']
    # The sheet goes in twice, one copy under the other, so the loop has no join.
    for second in (False, True):
        hidden = ' aria-hidden="true"' if second else ""
        out.append(f'      <div class="sheet" style="--h:{SHEET["d"]};--mh:{SHEET["m"]}"{hidden}>')
        out += [tile_html(n, size, d, m, metas[n], second) for n, size, d, m in TILES]
        out.append("      </div>")
    out.append("    </div>")
    page.write_text(html[:i] + "\n".join(out) + "\n    " + html[j:])


def review_page(items):
    css = ("body{margin:0;padding:24px;background:#e5c49f;color:#1d1a16;font:400 13px/1.35 'Helvetica Neue',Helvetica,sans-serif}"
           "h1{font-size:15px;letter-spacing:.1em;text-transform:uppercase;margin:0 0 16px}"
           ".g{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:20px;align-items:start}"
           "figure{margin:0}img{display:block;width:100%;height:auto}figcaption{padding-top:6px}"
           "b{font-weight:700}.on{color:#184f93}")
    out = ["<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>",
           f"<title>All clips</title><style>{css}</style><h1>Every clip, as it would loop on the page</h1><div class=g>"]
    for name, src, on, note in items:
        tag = "<b class=on>on the page</b>" if on else "<b>not on the page</b>"
        out.append(f"<figure><img src='{src}' alt=''><figcaption><b>{name}</b> · {tag}<br>{note}</figcaption></figure>")
    out.append("</div>")
    (REVIEW / "index.html").write_text("\n".join(out))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    CACHE.parent.mkdir(exist_ok=True)
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}

    unknown = [n for n in NAMES if n not in LOOPS]
    if unknown or len(set(NAMES)) != len(NAMES):
        sys.exit(f"TILES has unknown or repeated names: {unknown}")

    total, metas = 0.0, {}
    for name, size, _, _ in TILES:
        meta = metas[name] = cached_build(cache, name, LOOPS[name], OUT, SIZES[size]["px"])
        weight = kb(OUT / f"{name}.webp")
        total += weight
        print(f'{name:14s} {size:2s} {meta["w"]}x{meta["h"]}  {meta["seconds"]:.2f}s  {meta["frames"]:2d} frames  {weight:4.0f} KB')
    write_page(metas)
    print(f"page: {len(TILES)} clips, {total / 1024:.2f} MB")

    # Drop files in assets/tiles that the page no longer uses, so they are not published.
    keep = {f"{n}.webp" for n in NAMES} | {f"{n}.jpg" for n in NAMES}
    for f in sorted(OUT.iterdir()):
        if f.name not in keep and f.suffix in (".webp", ".jpg"):
            f.unlink()
            print("removed unused", f.name)

    if "--all" in sys.argv:
        bench = REVIEW / "bench"
        bench.mkdir(parents=True, exist_ok=True)
        items = []
        for name, spec in LOOPS.items():
            on = name in NAMES
            meta = metas.get(name) or cached_build(cache, name, spec, bench, REVIEW_PX)
            f = (OUT if on else bench) / f"{name}.webp"
            src = ("../assets/tiles/" if on else "bench/") + f"{name}.webp"
            source = "the Tom Sachs short" if spec["src"] == SACHS else Path(spec["src"]).parent.name
            items.append((name, src, on, f'{meta["seconds"]}s · {kb(f):.0f} KB · from {source}'))
        review_page(items)
        print(f"review page: {REVIEW / 'index.html'}")


if __name__ == "__main__":
    main()
