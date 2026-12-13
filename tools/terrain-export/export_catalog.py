"""Catalog of every land tile in a facet against the terrain class it was given.

Writes into --out: catalog.json, catalog_atlas.png (each tile's original art),
catalog_swatches.png (per terrain: UO's own texmap | the material used instead).

Usage:
  python3 export_catalog.py --uo "C:/Games/Ascension UO" --classes out/tile_classes.csv \
      --britain out/britain --out out/catalog
--britain is a folder written by export_terrain.py with --materials (for materials.jpg and manifest.json).
"""

from __future__ import annotations

import argparse
import csv
import json
import os

import numpy as np
from PIL import Image

from export_terrain import CLASS_ORDER, TYPE_COLORS
from uofiles import UOData

TILE = 44
COLS = 40
SW = 128


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--uo", required=True)
    ap.add_argument("--classes", required=True)
    ap.add_argument("--britain", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    uo = UOData(args.uo)
    land = uo.load_land_tiledata()
    manifest = json.load(open(os.path.join(args.britain, "manifest.json")))
    mats = manifest["blend"]["materials"]
    layers = mats["layers"]
    strip = Image.open(os.path.join(args.britain, "materials.jpg"))
    px = mats["layer_px"]

    rows = [r for r in csv.DictReader(open(args.classes)) if int(r["cells"]) > 0]
    order = {c: i for i, c in enumerate(CLASS_ORDER)}
    rows.sort(key=lambda r: (order.get(r["class"], 99), -int(r["cells"])))

    n = len(rows)
    atlas = np.zeros((((n + COLS - 1) // COLS) * TILE, COLS * TILE, 4), np.uint8)
    tiles = []
    for i, r in enumerate(rows):
        t = int(r["tile_id"])
        cy, cx = divmod(i, COLS)
        art = uo.land_art(t)
        if art is not None:
            atlas[cy * TILE:(cy + 1) * TILE, cx * TILE:(cx + 1) * TILE] = art
        corners = "|".join(r[k] or r["class"] for k in ("corner_N", "corner_E", "corner_S", "corner_W"))
        tiles.append([t, land[t].name, r["class"], r["kind"], corners, r["other_corners"],
                      r["neighbour_classes"], r["confidence"], int(r["cells"])])
    Image.fromarray(atlas).save(os.path.join(args.out, "catalog_atlas.png"), optimize=True)

    classes = []
    sheet = Image.new("RGB", (SW * 2 + 8, SW * len(CLASS_ORDER)), (18, 16, 13))
    for ci, c in enumerate(CLASS_ORDER):
        mine = [r for r in rows if r["class"] == c]
        info = {"name": c, "color": TYPE_COLORS[c], "tiles": len(mine), "cells": sum(int(r["cells"]) for r in mine),
                "uo_tile": None, "material": c, "asset": None, "page": None,
                "wall": mats["params"].get(c, {}).get("wall")}
        for r in sorted((r for r in mine if r["kind"].startswith("pure")), key=lambda r: -int(r["cells"])):
            t = int(r["tile_id"])
            tm = uo.texmap(land[t].tex_id) if land[t].tex_id else None
            if tm is not None:
                small = np.array(Image.fromarray(tm).convert("RGB").resize((SW // 2, SW // 2), Image.LANCZOS))
                sheet.paste(Image.fromarray(np.tile(small, (2, 2, 1))), (0, ci * SW))
                info["uo_tile"] = f"0x{t:04X}"
                break
        li = layers.index(c)
        sheet.paste(strip.crop((0, li * px, px, (li + 1) * px)).resize((SW, SW), Image.LANCZOS), (SW + 8, ci * SW))
        src = (mats.get("sources") or {}).get(c)
        if src:
            info["asset"], info["page"] = src["asset"], src["page"]
        classes.append(info)
    sheet.save(os.path.join(args.out, "catalog_swatches.png"), optimize=True)
    walls = [{"name": w, "asset": (mats.get("sources") or {}).get(w, {}).get("asset"),
              "page": (mats.get("sources") or {}).get(w, {}).get("page")} for w in layers if w.startswith("wall_")]
    json.dump({"atlas": {"tile_px": TILE, "cols": COLS}, "swatch_px": SW, "classes": classes, "walls": walls,
               "tiles": tiles}, open(os.path.join(args.out, "catalog.json"), "w"), separators=(",", ":"))
    print(f"{n} tiles, {len(classes)} terrains")


if __name__ == "__main__":
    main()
