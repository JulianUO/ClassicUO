#!/usr/bin/env python3
"""Upscale and restyle UO static art to HD, in several styles, repeatably.

  python static_hd.py run --uo "C:/Games/Ascension UO" --region 1425,1680,18,14 \
        --scale 8 --styles crisp,painted,relief --out out/bank

`run` does everything: finds the statics in the region, extracts their art, runs every
style, writes the sprites + manifest, and renders the previews (whole region, an
entrance close-up, and a sprite-by-sprite comparison sheet). `--only 0x34,0x51a`
limits it to some graphics; `--no-preview` skips the renders; `preview` re-renders
from files already on disk.

Output layout (every HD sprite is exactly --scale x its source canvas, so the anchor,
offsets and draw order are the classic ones multiplied by the scale):

  out/<name>/manifest.json
  out/<name>/src/<id>.png               original art, untouched
  out/<name>/<style>/<id>.png           HD sprite (RGBA)
  out/<name>/<style>/<id>_n.png         normal map   (styles that export maps)
  out/<name>/<style>/<id>_h.png         height map
  out/<name>/preview_*.png, sheet_*.png
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hd_engine as E  # noqa: E402
from uofiles import S_BACKGROUND, S_NODIAGONAL, S_SURFACE, UOData, load_static_tiledata, load_statics, static_art  # noqa: E402

NEVER_DRAWN = {0x0001, 0x21BC, 0xA1FE, 0xA1FF, 0xA200, 0xA201} | set(range(0x2198, 0x21A5))
BG = (58, 36, 70, 255)


def drawable(g: int, tile) -> bool:
    """Same rules as ClassicUO's GameObject.CanBeDrawn for statics."""
    if g in NEVER_DRAWN:
        return False
    if g in (0x9E4C, 0x9E64, 0x9E65, 0x9E7D):
        return not (tile.flags & S_BACKGROUND) and not (tile.flags & S_SURFACE)
    if g == 0x63D3:
        return True
    if tile.name.lower().startswith("nodraw"):
        return False
    return not (tile.flags & S_NODIAGONAL)


def parse_ids(text: str) -> list[int]:
    return [int(t, 0) for t in text.split(",") if t.strip()]


# --------------------------------------------------------------------------- run
def cmd_run(a) -> None:
    uo = UOData(a.uo)
    tiles = load_static_tiledata(uo)
    rx, ry, rw, rh = (int(v) for v in a.region.split(","))
    st = load_statics(uo, a.facet, rx, ry, rw, rh)
    graphics = sorted({int(g) for g, t in ((g, tiles[int(g)]) for g in st["id"]) if drawable(int(g), t)})
    if a.only:
        graphics = [g for g in graphics if g in set(parse_ids(a.only))]
    styles = [E.STYLES[k] for k in a.styles.split(",")]
    out = a.out
    os.makedirs(os.path.join(out, "src"), exist_ok=True)
    manifest = {"scale": a.scale, "facet": a.facet, "region": [rx, ry, rw, rh],
                "styles": {s.key: {"label": s.label, "blurb": s.blurb, "maps": s.maps} for s in styles},
                "note": "HD sprite = source canvas x scale; anchor/offset/draw order are the classic ones x scale.",
                "graphics": {}}
    for s in styles:
        os.makedirs(os.path.join(out, s.key), exist_ok=True)

    t0 = time.time()
    for i, g in enumerate(graphics):
        art = static_art(uo, g)
        if art is None:
            continue
        Image.fromarray(art).save(os.path.join(out, "src", f"{g:04x}.png"))
        info = {"id": g, "hex": f"0x{g:04X}", "name": tiles[g].name, "flags": tiles[g].flags,
                "tile_height": tiles[g].height, "src_size": [art.shape[1], art.shape[0]],
                "hd_size": [art.shape[1] * a.scale, art.shape[0] * a.scale]}
        for s in styles:
            res = E.process(art, a.scale, s, seed=g)
            Image.fromarray(res["rgba"]).save(os.path.join(out, s.key, f"{g:04x}.png"))
            if "normal" in res:
                Image.fromarray(res["normal"]).save(os.path.join(out, s.key, f"{g:04x}_n.png"))
            if "height" in res:
                Image.fromarray(res["height"]).save(os.path.join(out, s.key, f"{g:04x}_h.png"))
            info["kind"] = res["kind"]
        manifest["graphics"][f"{g:04x}"] = info
        print(f"[{i + 1}/{len(graphics)}] 0x{g:04X} {tiles[g].name:<22} {info['kind']:<8} {time.time() - t0:5.0f}s", flush=True)
    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)
    if not a.no_preview:
        cmd_preview(a)


# ----------------------------------------------------------------------- preview
class SpriteSet:
    """Lazy loader: HD sprites from disk, or the original scaled (for comparison)."""

    def __init__(self, uo, out, style, n):
        self.uo, self.out, self.style, self.n, self.cache = uo, out, style, n, {}

    def static(self, g):
        if g not in self.cache:
            self.cache[g] = self._load(g, static_art(self.uo, g), f"{g:04x}")
        return self.cache[g]

    def land(self, g):
        key = ("L", g)
        if key not in self.cache:
            self.cache[key] = self._load(g, self.uo.land_art(g), f"land_{g:04x}", land=True)
        return self.cache[key]

    def _load(self, g, art, name, land=False):
        if art is None:
            return None
        if self.style == "orig":
            return Image.fromarray(art).resize((art.shape[1] * self.n, art.shape[0] * self.n), Image.NEAREST)
        path = os.path.join(self.out, self.style, name + ".png")
        if not os.path.exists(path):
            if land:    # land is not part of the static set; style it on demand for the preview
                os.makedirs(os.path.dirname(path), exist_ok=True)
                Image.fromarray(E.process(art, self.n, E.STYLES[self.style], seed=g)["rgba"]).save(path)
            else:
                return Image.fromarray(art).resize((art.shape[1] * self.n, art.shape[0] * self.n), Image.BICUBIC)
        return Image.open(path).convert("RGBA")


def compose(uo, tiles, ids, zs, region, sprites: SpriteSet, n, margin=1):
    """Render land + statics of a cell region the way the classic client lays them out."""
    x0, y0, w, h = region
    x0, y0, w, h = x0 - margin, y0 - margin, w + 2 * margin, h + 2 * margin
    st = load_statics(uo, 0, x0, y0, w, h)
    items = [(x + y, 0, int(zs[y, x]), 0, "L", int(ids[y, x]), x, y)
             for y in range(y0, y0 + h) for x in range(x0, x0 + w)]
    for s in st:
        g = int(s["id"])
        if drawable(g, tiles[g]):
            items.append((int(s["x"]) + int(s["y"]), 1, int(s["z"]), int(s["x"]), "S", g, int(s["x"]), int(s["y"])))
    items.sort(key=lambda t: t[:4])
    top_pad = 130 * n                       # room for tall walls on the first row
    canvas = Image.new("RGBA", ((w + h) * 22 * n + 44 * n, ((w + h) * 22 + 44) * n + top_pad), BG)
    for _, _, z, _, kind, g, x, y in items:
        im = sprites.land(g) if kind == "L" else sprites.static(g)
        if im is None:
            continue
        cx = (((x - x0) - (y - y0)) * 22 + h * 22) * n            # diamond centre
        ty = (((x - x0) + (y - y0)) * 22 - z * 4) * n + top_pad    # diamond top
        ox, oy = (cx - 22 * n, ty) if kind == "L" else (cx - im.width // 2, ty + 44 * n - im.height)
        if ox >= 0 and oy >= 0 and ox + im.width <= canvas.width and oy + im.height <= canvas.height:
            canvas.alpha_composite(im, (ox, oy))
    return canvas


def cmd_preview(a) -> None:
    uo = UOData(a.uo)
    tiles = load_static_tiledata(uo)
    ids, zs, _ = uo.load_map(a.facet, False)
    out, n = a.out, a.scale
    styles = a.styles.split(",") if isinstance(a.styles, str) else a.styles
    rx, ry, rw, rh = (int(v) for v in a.region.split(","))
    zoom = [int(v) for v in a.zoom.split(",")] if a.zoom else None
    for key in ["orig"] + styles:
        sp = SpriteSet(uo, out, key, n)
        full = compose(uo, tiles, ids, zs, (rx, ry, rw, rh), sp, n)
        f = a.preview_scale / n
        small = full.resize((int(full.width * f), int(full.height * f)), Image.LANCZOS).convert("RGB")
        small.save(os.path.join(out, f"preview_{key}.png"))
        if zoom:
            z = compose(uo, tiles, ids, zs, tuple(zoom), sp, n)
            z.convert("RGB").save(os.path.join(out, f"zoom_{key}.png"))
        print("preview", key, small.size, flush=True)
    make_sheet(a, tiles)


def make_sheet(a, tiles) -> None:
    out, n = a.out, a.scale
    man = json.load(open(os.path.join(out, "manifest.json"), encoding="utf-8"))
    styles = list(man["styles"])
    pick = parse_ids(a.sheet_ids) if a.sheet_ids else [int(k, 16) for k in man["graphics"]][:8]
    cols = ["src"] + styles
    labels = ["Original (x%d píxeles)" % n] + [man["styles"][s]["label"] for s in styles]
    cw = 60 * n + 16
    rows = []
    for g in pick:
        key = f"{g:04x}"
        if key not in man["graphics"]:
            continue
        ims = []
        for c in cols:
            if c == "src":
                src = Image.open(os.path.join(out, "src", key + ".png")).convert("RGBA")
                ims.append(src.resize((src.width * n, src.height * n), Image.NEAREST))
            else:
                ims.append(Image.open(os.path.join(out, c, key + ".png")).convert("RGBA"))
        rows.append((g, ims))
    # one sheet per row group so each file stays a viewable size
    per = 3
    for part, start in enumerate(range(0, len(rows), per)):
        chunk = rows[start:start + per]
        hmax = [max(i.height for i in ims) for _, ims in chunk]
        sheet = Image.new("RGBA", (cw * len(cols) + 8, sum(hmax) + 28 * len(chunk) + 36), BG)
        d = ImageDraw.Draw(sheet)
        for ci, lab in enumerate(labels):
            d.text((8 + ci * cw, 8), lab, fill=(255, 255, 255, 255))
        y = 28
        for (g, ims), hh in zip(chunk, hmax):
            d.text((8, y), f"0x{g:04X} {tiles[g].name}", fill=(255, 220, 140, 255))
            y += 16
            for ci, im in enumerate(ims):
                sheet.alpha_composite(im, (8 + ci * cw + (cw - 16 - im.width) // 2, y))
            y += hh + 12
        sheet.convert("RGB").save(os.path.join(out, f"sheet_{part + 1}.png"))
        print("sheet", part + 1, flush=True)


# --------------------------------------------------------------------------- main
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "preview"):
        p = sub.add_parser(name)
        p.add_argument("--uo", required=True, help="folder with art.mul, tiledata.mul, map/statics")
        p.add_argument("--facet", type=int, default=0)
        p.add_argument("--region", required=True, help="x,y,w,h in cells")
        p.add_argument("--scale", type=int, default=8)
        p.add_argument("--styles", default="crisp,painted,relief")
        p.add_argument("--out", required=True)
        p.add_argument("--zoom", default="", help="x,y,w,h cells for a full-resolution close-up render")
        p.add_argument("--preview-scale", type=int, default=3, help="scale of the whole-region preview")
        p.add_argument("--sheet-ids", default="", help="comma list of graphics for the comparison sheets")
        if name == "run":
            p.add_argument("--only", default="", help="comma list of graphic ids (0x34,0x51a...)")
            p.add_argument("--no-preview", action="store_true")
    a = ap.parse_args()
    {"run": cmd_run, "preview": cmd_preview}[a.cmd](a)


if __name__ == "__main__":
    main()
