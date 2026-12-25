"""Bake viewer/felucca_moods.json into textures and a map to review it.

    python3 bake_moods.py --out out/moods [--step 4] [--preview terrain.png]

Writes mood_a/b/c/d.png (one texel per --step cells), mood_ids.png (which region
wins) and, with --preview (an overview picture of the whole facet), mood_map.png:
the same picture graded as the game would, plus region outlines and names.

Channels, all 8 bit:
    mood_a  RGB tint / 2,            A exposure / 2
    mood_b  RGB shadow * 4 + 0.5,    A saturation / 2
    mood_c  RGB mist colour,         A mist amount
    mood_d  R contrast / 2, G lamp / 4, B vignette

The weights must match bakeMoods() in viewer/js/mood.js.
"""

import argparse
import json
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FACET = (7168, 4096)
FIELDS = ["tint", "exposure", "shadow", "saturation", "mist", "mistAmount", "contrast", "lamp", "vignette"]


def vector(m: dict) -> np.ndarray:
    return np.array([v for f in FIELDS for v in (m[f] if isinstance(m[f], list) else [m[f]])], np.float32)


def noise(x, y):
    def h(ix, iy):
        n = (ix * 374761393 + iy * 668265263) & 0xFFFFFFFF
        n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
        return (n ^ (n >> 16)).astype(np.float64) / 4294967296.0

    ix, iy = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = x - ix, y - iy
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a, b = h(ix, iy), h(ix + 1, iy)
    c, d = h(ix, iy + 1), h(ix + 1, iy + 1)
    return (a + (b - a) * fx) * (1 - fy) + (c + (d - c) * fx) * fy


def weight(r: dict, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """0..1 of a region at map cells (x, y): 0.5 on its edge, fading over `feather` cells."""
    f = r.get("feather", 48)
    if f:   # bend the outline so borders do not read as rectangles
        x = x + (noise(x / 37.0, y / 37.0) - 0.5) * f * 0.8
        y = y + (noise(x / 37.0 + 19.0, y / 37.0 + 7.0) - 0.5) * f * 0.8
    d = np.full(x.shape, 1e9)
    for rx, ry, rw, rh in r.get("rects", []):
        qx = np.abs(x - (rx + rw / 2)) - rw / 2
        qy = np.abs(y - (ry + rh / 2)) - rh / 2
        d = np.minimum(d, np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0))
    for cx, cy, rad in r.get("circles", []):
        d = np.minimum(d, np.hypot(x - cx, y - cy) - rad)
    if not f:
        return (d <= 0).astype(np.float32)
    t = np.clip(0.5 - d / f, 0, 1)
    return (t * t * (3 - 2 * t)).astype(np.float32)


def bake(data: dict, step: int):
    w, h = FACET[0] // step, FACET[1] // step
    y, x = np.mgrid[0:h, 0:w]
    x, y = x * step + step / 2, y * step + step / 2
    out = np.empty((h, w, len(vector(data["moods"][data["default"]]))), np.float32)
    out[:] = vector(data["moods"][data["default"]])
    ids = np.full((h, w), 255, np.uint8)
    for i, r in enumerate(data["regions"]):
        k = weight(r, x, y)[..., None]
        out += (vector(data["moods"][r["mood"]]) - out) * k
        ids[k[..., 0] > 0.5] = i
    return out, ids


def grade(rgb: np.ndarray, p: np.ndarray) -> np.ndarray:
    """The daylight grade of mood.js, without mist drift or lamps."""
    tint, exp, shadow, sat = p[..., 0:3], p[..., 3:4], p[..., 4:7], p[..., 7:8]
    mist, amt, con = p[..., 8:11], p[..., 11:12], p[..., 12:13]
    lum = np.array([0.299, 0.587, 0.114], np.float32)
    c = rgb * exp
    c = (c @ lum)[..., None] * (1 - sat) + c * sat
    c = (c - 0.4) * con + 0.4
    c = c * tint
    c = c + shadow * np.clip(1 - (c @ lum), 0, 1)[..., None] ** 2
    c = c + (mist - c) * amt * 0.6
    return np.clip(c, 0, 1)


def save(path: str, a: np.ndarray) -> None:
    Image.fromarray(np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8)).save(path)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--step", type=int, default=4)
    ap.add_argument("--preview", default="", help="overview picture of the whole facet, any size")
    args = ap.parse_args()
    data = json.load(open(os.path.join(HERE, "viewer", "felucca_moods.json"), encoding="utf-8"))
    os.makedirs(args.out, exist_ok=True)
    p, ids = bake(data, args.step)
    tint, exp, shadow, sat = p[..., 0:3], p[..., 3:4], p[..., 4:7], p[..., 7:8]
    mist, amt = p[..., 8:11], p[..., 11:12]
    con, lamp, vig = p[..., 12:13], p[..., 13:14], p[..., 14:15]
    save(os.path.join(args.out, "mood_a.png"), np.concatenate([tint / 2, exp / 2], -1))
    save(os.path.join(args.out, "mood_b.png"), np.concatenate([shadow * 4 + 0.5, sat / 2], -1))
    save(os.path.join(args.out, "mood_c.png"), np.concatenate([mist, amt], -1))
    save(os.path.join(args.out, "mood_d.png"), np.concatenate([con / 2, lamp / 4, vig], -1))
    Image.fromarray(ids).save(os.path.join(args.out, "mood_ids.png"))
    if not args.preview:
        return
    base = Image.open(args.preview).convert("RGB")
    W, H = base.size
    small = np.stack([np.array(Image.fromarray(p[..., i]).resize((W, H), Image.BILINEAR)) for i in range(p.shape[2])], -1)
    img = Image.fromarray((grade(np.asarray(base, np.float32) / 255, small) * 255).astype(np.uint8))
    d = ImageDraw.Draw(img)
    s = W / FACET[0]
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", max(10, W // 150))
    except OSError:
        font = ImageFont.load_default()
    for r in data["regions"]:
        if r["id"] in ("underground", "lost_lands"):
            continue
        boxes = [(rx, ry, rx + rw, ry + rh) for rx, ry, rw, rh in r.get("rects", [])]
        boxes += [(cx - rad, cy - rad, cx + rad, cy + rad) for cx, cy, rad in r.get("circles", [])]
        for i, b in enumerate(boxes):
            (d.ellipse if r.get("circles") else d.rectangle)([v * s for v in b], outline=(235, 210, 150), width=1)
        x0, y0 = boxes[0][0] * s, boxes[0][1] * s
        d.text((x0, y0 - font.size - 2 if hasattr(font, "size") else y0 - 12), r["name"], fill=(255, 244, 214), font=font, stroke_width=2, stroke_fill=(15, 12, 8))
    img.save(os.path.join(args.out, "mood_map.png"))


if __name__ == "__main__":
    main()
