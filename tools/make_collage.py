#!/usr/bin/env python3
"""Builds the drifting clips on the page, and their HTML.

    ~/.venvs/whisper/bin/python tools/make_collage.py          build what the page uses
    ~/.venvs/whisper/bin/python tools/make_collage.py --all    also the clips that are not on the
                                                               page, into _review/ (never published),
                                                               with a page to watch them all:
                                                               http://localhost:4173/_review/

How to change the page
  TILES is the list of clips on the page: which clip, how big, and where it sits
  on the sheet that drifts up a wide screen. Phones get their arrangement worked
  out for them, in the same order: PHONE_ZOOM pulls the clips back or brings them
  closer. SPEED is how fast it all drifts. Change any of these and run this
  again. Trim points, crops and descriptions are in LOOPS.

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
import functools
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
CLIPS = ROOT / "Clips to make gifs"
MORE = ROOT / "even more vids for gifs"
OUT, REVIEW = ROOT / "assets" / "tiles", ROOT / "_review"
CACHE = ROOT / "source" / ".collage-cache.json"   # source/ is never published
SACHS = CLIPS / "Tom Sachs is gonna be pissed _ General Purpose Shoes (Bricolage) @tomsachsmovies.mp4"

LOOP_FPS = 15          # every second frame of the 30 fps clips
LOOP_QUALITY = 52      # WebP quality, 0 to 100
REVIEW_PX = 384        # size of the clips that are only made for the review page


def clip(name):
    return CLIPS / name / f"{name}-1.mp4"


# name: file, cut = (start, end) in seconds, poster = the second used for the still.
# Optional: crop = "w:h:x:y" in source pixels, q = quality for that clip (40 is
# not visibly different from 52 at the size the clips are shown, and a fifth smaller).
LOOPS = {
    "jump-together": dict(src=clip("Balkans Roadtrip-jump together"), cut=(0.0, 2.0), poster=0.67,
                          alt="Scott and Loren jumping off a stone pier into the sea"),
    "cliff": dict(src=clip("Balkans Roadtrip-insane cliff"), cut=(0.0, 1.9), poster=1.0,
                  alt="Scott in a bucket hat on a cliff above a turquoise bay"),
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
    # ---- added 3 December, from "even more vids for gifs" ----
    "matterhorn": dict(src=MORE / "3U3A9849 3.mov", cut=(0.3, 2.5), poster=1.0, q=40,
                       alt="Scott walking toward the camera with the Matterhorn behind him"),
    # Surfing only: it stops before the fall, which starts at about 3.2 s.
    # Cropped from a tall frame that was one third sky, so he reads at a small size.
    "flowrider": dict(src=MORE / "VID_20220725_174002_00_421.mov", cut=(0.7, 2.9), poster=2.4, crop="1080:1350:0:500", q=40,
                      alt="Scott surfing a wave machine at a water park"),
    # Cropped in to two thirds, so the figure on the pier is not lost.
    "pier-hut": dict(src=MORE / "dji_mimo_20240219_095702_20240219095638_1708550322709_video_glamour.mov",
                     cut=(0.3, 2.7), poster=1.0, crop="2560:1440:260:380", q=40,
                     alt="Scott walking along a pier to a thatched hut over clear shallow water"),
    # These two points are where the swing of the camera comes closest to meeting itself.
    "paddleboard": dict(src=MORE / "temp_video_1708122908499.mov", cut=(0.1333, 2.3333), poster=1.0, q=40,
                        alt="Scott on a paddleboard on turquoise water, the camera swinging overhead"),
    "rocks": dict(src=MORE / "temp_video_1719925913981.mov", cut=(10.2, 12.4), poster=10.65, q=40,   # iPhone HDR: see grab()
                  alt="Scott climbing barefoot along pale sea rocks under an overhang"),
    # ---- not on the page (see TILES) ----
    "balkans-car": dict(src=clip("Balkans Roadtrip-Car 360"), cut=(0.2, 2.2), poster=1.0,   # up to the cut to the inside of the car
                        alt="A white car on a mountain road"),                              # off: the page was heavy on car footage
    "jump": dict(src=clip("Balkans Roadtrip-Jump"), cut=(0.1, 2.1), poster=0.47,       # one jump on the page is enough
                 alt="Scott jumping from a sea wall into clear green water"),
    "speedboat": dict(src=clip("Tenerife - Boat"), cut=(0.0, 2.0), poster=1.0,
                      alt="A speedboat passing tall sea cliffs"),
}

# The clips on the page: name, size, and where its top left corner is on a wide
# screen (across, down) in hundredths of the page width. Sizes are in SIZES.
#
# On a wide screen it is a loose scatter: the big clips keep to the sides and
# the small ones run down the middle, where the name is. The first six are what
# is on screen when the page opens. The tool stops if two clips would touch.
# On a phone the clips go down the page in the order of this list, left then
# right, so the list is also arranged to keep similar clips apart (the two car
# ones, the two kitchen ones, the tall ones).
TILES = [
    ("cliff",         "XL", (6, 5)),
    ("oculus",        "S",  (44, 8.5)),
    ("cheers",        "L",  (5.5, 30)),
    ("flowrider",     "L",  (76, 103)),
    ("matterhorn",    "L",  (66, 78)),
    ("sailboat",      "S",  (35, 40)),
    ("waterslide",    "L",  (10, 104)),
    ("jump-together", "XL", (58, 35)),
    ("tom-sachs",     "L",  (79, 3)),
    ("pier-hut",      "M",  (50, 109)),
    ("car-swoosh",    "L",  (16, 54)),
    ("volcano",       "M",  (6, 80)),
    ("pizza-talk",    "S",  (47, 61)),
    ("paddleboard",   "L",  (37, 77)),
    ("wave",          "M",  (33, 134)),
    ("abama",         "M",  (6, 127)),
    ("stairs",        "M",  (74, 58)),
    ("snorkel",       "M",  (57, 126)),
    ("rocks",         "L",  (9, 151)),
    ("philly-drive",  "L",  (66, 166)),
    ("pizza-steel",   "S",  (77, 142)),
    ("cruise",        "M",  (42, 160)),
]
# How tall the wide-screen sheet is before it starts again.
SHEET_WIDE = 184
# Width of a 16:9 clip on a wide screen and on a phone (before PHONE_ZOOM), and
# the pixels it is made at. A clip of any other shape gets the same area, so a
# tall or square clip carries the same weight as a wide one of its size.
SIZES = {
    "XL": dict(d=27.0, m=66, px=480),
    "L":  dict(d=22.0, m=56, px=416),
    "M":  dict(d=17.0, m=46, px=352),
    "S":  dict(d=12.5, m=36, px=288),
}
NAMES = [t[0] for t in TILES]
WIDE_GAP = 2.5        # least paper between two clips on a wide screen


def same_area(width_of_wide_clip, w, h):
    """Width and height of a clip of shape w:h with the area of a 16:9 clip that wide."""
    width = width_of_wide_clip * math.sqrt((w / h) / (16 / 9))
    return width, width * h / w


def wide_layout(metas):
    """Checks the hand-placed wide arrangement: nothing touching, nothing off the side."""
    boxes, problems = [], []
    for name, size, (x, y) in TILES:
        w, h = same_area(SIZES[size]["d"], metas[name]["w"], metas[name]["h"])
        boxes.append((name, x, y, w, h))
        if x < 2 or x + w > 98:
            problems.append(f"{name} runs off the side ({x:.1f} to {x + w:.1f} of 100)")
        if y < 0 or y >= SHEET_WIDE:
            problems.append(f"{name} starts outside the sheet (down {y}, the sheet is {SHEET_WIDE})")
    for i, (a, ax, ay, aw, ah) in enumerate(boxes):
        for b, bx, by, bw, bh in boxes[i + 1:]:
            for shift in (-SHEET_WIDE, 0, SHEET_WIDE):          # the copy above, itself, the copy below
                if (ax < bx + bw + WIDE_GAP and bx < ax + aw + WIDE_GAP and
                        ay < by + shift + bh + WIDE_GAP and by + shift < ay + ah + WIDE_GAP):
                    problems.append(f"{a} and {b} touch" + (" where the sheet starts again" if shift else ""))
    if problems:
        sys.exit("The wide-screen arrangement in TILES needs fixing:\n  " + "\n  ".join(problems))
    return {name: dict(x=x, y=y, w=w, h=h) for name, x, y, w, h in boxes}


# ---- phones ----
PHONE_ZOOM = 0.60     # 1 = the biggest clips two thirds of the screen wide. Smaller pulls back.
PHONE_MARGIN = 4      # paper kept at each side
PHONE_GAP = 22        # paper between one clip and the next one below it on the same side
PHONE_WANDER = 16     # how far a clip may stray from its edge of the screen toward the middle
PHONE_BESIDE = 6      # least paper between two clips that sit side by side

# How fast the sheet drifts, in hundredths of the page width per second. The
# reference site goes round in 40 s, which on screen is about 64 px a second on
# a laptop and 71 on a phone. These are 40% slower than that: about 39 and 42.
SPEED = dict(d=2.69, m=10.66)


def phone_layout(metas):
    """Two loose columns. Clips alternate left and right down the page, each
    one dropped to the highest place where it clears its neighbours."""
    placed, bottom = [], [None, None]
    for i, (name, size, _) in enumerate(TILES):
        m = metas[name]
        w, h = same_area(SIZES[size]["m"] * PHONE_ZOOM, m["w"], m["h"])
        side = i % 2
        wobble = (i * 0.6180339887) % 1.0                      # the same every run
        slack = min(PHONE_WANDER, (100 - 2 * PHONE_MARGIN - w) * 0.35) * wobble
        x = PHONE_MARGIN + slack if side == 0 else 100 - PHONE_MARGIN - w - slack
        gap = PHONE_GAP * (0.8 + 0.4 * ((i * 0.3819660113) % 1.0))
        if bottom[side] is None:
            y = PHONE_MARGIN if side == 0 else PHONE_MARGIN + 0.5 * placed[0]["h"]
        else:
            y = bottom[side] + gap
        if placed:                                             # never level with the clip before it: keep the zigzag
            y = max(y, placed[-1]["y"] + 0.45 * placed[-1]["h"])
        for other in placed:                                   # anything it would touch, on either side
            if other["x"] < x + w + PHONE_BESIDE and x < other["x"] + other["w"] + PHONE_BESIDE:
                y = max(y, other["y"] + other["h"] + PHONE_GAP * 0.4)
        placed.append(dict(name=name, x=x, y=y, w=w, h=h, side=side))
        bottom[side] = y + h
    # The sheet ends where the next copy of it can start without touching this one.
    height = 0.0
    for first in placed:
        for last in placed:
            same_side = first["side"] == last["side"]
            touching = last["x"] < first["x"] + first["w"] + PHONE_BESIDE and first["x"] < last["x"] + last["w"] + PHONE_BESIDE
            if same_side or touching:
                room = PHONE_GAP * (0.8 if same_side else 0.4)
                height = max(height, last["y"] + last["h"] + room - first["y"])
    height = math.ceil(height)
    if height < 235:   # the tallest phones are about 2.3 times as tall as they are wide
        sys.exit(f"The phone sheet is only {height} tall: too short to fill a tall phone. Raise PHONE_GAP or PHONE_ZOOM.")
    return {p["name"]: p for p in placed}, height


# ---- encoding --------------------------------------------------------------
@functools.lru_cache(maxsize=None)
def probe(path):
    """Size as it is shown (turned upright), and how its colour has to be read."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,color_space,color_transfer:stream_side_data=rotation",
                        "-of", "json", str(path)], capture_output=True, text=True, check=True)
    s = json.loads(r.stdout)["streams"][0]
    w, h = int(s["width"]), int(s["height"])
    turn = next((abs(int(float(d["rotation"]))) for d in s.get("side_data_list", []) if "rotation" in d), 0)
    if turn in (90, 270):
        w, h = h, w
    return dict(w=w, h=h,
                hdr=s.get("color_transfer") in ("arib-std-b67", "smpte2084"),   # HLG or PQ: iPhone HDR video
                untagged=s.get("color_space", "unknown") == "unknown")


def loop_size(spec, px):
    """Pixels to make the clip at: px wide for 16:9, the same area for any other shape."""
    info = probe(spec["src"])
    w, h = info["w"], info["h"]
    if "crop" in spec:
        w, h = (int(v) for v in spec["crop"].split(":")[:2])
    width, height = same_area(px, w, h)
    return round(width / 2) * 2, round(height / 2) * 2


def grab(src, start, dur, w, h, crop=None, fps=None):
    info = probe(src)
    cmd, vf, colour = ["ffmpeg", "-v", "error"], [], ""
    if info["hdr"]:
        # HDR video read as ordinary video comes out grey and washed. macOS converts
        # it to standard colour the same way an iPhone shows it on a normal screen.
        cmd += ["-hwaccel", "videotoolbox", "-hwaccel_output_format", "videotoolbox_vld"]
        vf += ["scale_vt=color_matrix=bt709:color_primaries=bt709:color_transfer=bt709", "hwdownload", "format=p010le"]
        colour = ":in_color_matrix=bt709:in_range=tv"
    elif info["untagged"] and max(info["w"], info["h"]) >= 1280:
        colour = ":in_color_matrix=bt709"       # HD video with no colour label is BT.709, as players assume
    if crop:
        vf.append(f"crop={crop}")
    if fps:
        vf.append(f"fps={fps}")
    vf.append(f"scale={w}:{h}:flags=lanczos{colour}")
    cmd += ["-ss", f"{start:.4f}", "-i", str(src)]
    cmd += ["-t", f"{dur:.4f}"] if dur else ["-frames:v", "1"]
    cmd += ["-vf", ",".join(vf), "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    size = w * h * 3
    return [Image.frombytes("RGB", (w, h), raw[i * size:(i + 1) * size]) for i in range(len(raw) // size)]


def build_loop(name, spec, out_dir, px):
    w, h = loop_size(spec, px)
    start, end = spec["cut"]
    frames = grab(spec["src"], start, end - start, w, h, spec.get("crop"), LOOP_FPS)
    # 15 fps is 66.67 ms a frame: 67, 67, 66 keeps it exact.
    durations = [(67, 67, 66)[i % 3] for i in range(len(frames))]
    frames[0].save(out_dir / f"{name}.webp", save_all=True, append_images=frames[1:], duration=durations,
                   loop=0, quality=spec.get("q", LOOP_QUALITY), method=6)
    still = grab(spec["src"], spec["poster"], None, w, h, spec.get("crop"))[0]
    still.save(out_dir / f"{name}.jpg", quality=80, optimize=True, progressive=True)
    return dict(w=w, h=h, frames=len(frames), seconds=round(len(frames) / LOOP_FPS, 2))


def cached_build(cache, name, spec, out_dir, px):
    key = hashlib.sha1(json.dumps([{k: str(v) for k, v in spec.items() if k != "alt"}, LOOP_FPS, px,
                                   LOOP_QUALITY, Path(spec["src"]).stat().st_mtime_ns],
                                  sort_keys=True).encode()).hexdigest()
    slot = f"{out_dir.name}/{name}"
    hit = cache.get(slot)
    if hit and hit["key"] == key and (out_dir / f"{name}.webp").exists():
        return hit["meta"]
    meta = build_loop(name, spec, out_dir, px)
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


def tile_html(name, wide, phone, meta, second_copy):
    style = (f'--x:{num(wide["x"])};--y:{num(wide["y"])};--w:{num(wide["w"])};'
             f'--mx:{num(phone["x"])};--my:{num(phone["y"])};--mw:{num(phone["w"])}')
    alt = "" if second_copy else esc(LOOPS[name]["alt"])
    return (f'        <picture><source media="(prefers-reduced-motion: reduce)" srcset="assets/tiles/{name}.jpg">'
            f'<img class="t" style="{style}" src="assets/tiles/{name}.webp" width="{meta["w"]}" height="{meta["h"]}" '
            f'alt="{alt}" decoding="async"></picture>')


def write_page(metas):
    wide = wide_layout(metas)
    phone, phone_sheet = phone_layout(metas)
    loop_wide, loop_phone = SHEET_WIDE / SPEED["d"], phone_sheet / SPEED["m"]
    page = ROOT / "index.html"
    html = page.read_text()
    i, j = html.index("<!-- tiles:start"), html.index("<!-- tiles:end -->")
    out = ["<!-- tiles:start (written by tools/make_collage.py: change the list there, not here) -->",
           f'    <div class="track" style="--loop:{num(loop_wide)}s;--mloop:{num(loop_phone)}s">']
    # The sheet goes in twice, one copy under the other, so the loop has no join.
    for second in (False, True):
        hidden = ' aria-hidden="true"' if second else ""
        out.append(f'      <div class="sheet" style="--h:{SHEET_WIDE};--mh:{phone_sheet}"{hidden}>')
        out += [tile_html(n, wide[n], phone[n], metas[n], second) for n in NAMES]
        out.append("      </div>")
    out.append("    </div>")
    page.write_text(html[:i] + "\n".join(out) + "\n    " + html[j:])
    print(f"wide screens: sheet {SHEET_WIDE} tall, round in {loop_wide:.0f}s   "
          f"phones: sheet {phone_sheet} tall, round in {loop_phone:.0f}s, clips {PHONE_ZOOM:.0%} of launch size")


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
    for name, size, _ in TILES:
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
