"""Inventory every kind of shore in a region: which water meets which bank.

For each pair of neighbouring cells where one is water (wet land or a flat water static, same
rules as export_water.py) and the other is dry, it records the kind of water (sea, harbour or
lake static, clear river), the terrain class of the bank, the relief of the bank (flat, slope,
cliff) and what lies under a static water (the river bed). Writes shore_inventory.csv (one row
per combination, with a count and sample cells) and shore_cells.npz (per-cell codes for the
viewer review tools).

  python3 shore_report.py --uo "C:/Games/Ascension UO" --facet 0 --region 1220,1390,512,512 \
      --classes tile_classes.csv --out out/britain
"""

from __future__ import annotations

import argparse
import csv
import os

import numpy as np

from export_water import is_clear, is_water_static
from uofiles import MAP_SIZES, UOData, load_static_tiledata, load_statics

KIND = {0: "sea", 1: "harbour/lake static", 2: "clear river static"}
RELIEF = ["flat", "slope", "cliff"]


def relief(dz: int) -> int:
    dz = abs(dz)
    return 0 if dz <= 2 else (1 if dz <= 8 else 2)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--uo", required=True)
    ap.add_argument("--facet", type=int, default=0)
    ap.add_argument("--region", required=True)
    ap.add_argument("--classes", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rx, ry, rw, rh = (int(v) for v in a.region.split(","))
    uo = UOData(a.uo)
    ids, zs, _ = uo.load_map(a.facet, apply_diffs=False)
    land = uo.load_land_tiledata()
    st_tiles = load_static_tiledata(uo)
    rid = ids[ry:ry + rh, rx:rx + rw].astype(np.int64)
    z = zs[ry:ry + rh, rx:rx + rw].astype(np.int16)
    cls_of = {}
    with open(a.classes) as f:
        for r in csv.DictReader(f):
            cls_of[int(r["tile_id"])] = r["class"]
    names = sorted(set(cls_of.values()) | {"unknown"})
    lut = np.array([names.index(cls_of.get(t, "unknown")) for t in range(0x10000)], np.int16)
    cell_cls = lut[rid]

    wet_land = np.array([t.is_wet for t in land] + [False] * (0x10000 - len(land)))[rid]
    kind = np.zeros((rh, rw), np.int8)          # 0 sea, 1 trad static, 2 clear static
    water = wet_land.copy()
    st = load_statics(uo, a.facet, rx, ry, rw, rh)
    best = {}
    for g, x, y, zz in zip(st["id"], st["x"], st["y"], st["z"]):
        t = st_tiles[int(g)]
        if is_water_static(int(g), t):
            k = (int(x) - rx, int(y) - ry)
            if k not in best or zz >= best[k][0]:
                best[k] = (int(zz), 2 if is_clear(int(g), t) else 1)
    zwater = z.copy()
    for (cx, cy), (zz, k) in best.items():
        water[cy, cx] = True
        kind[cy, cx] = k
        zwater[cy, cx] = zz
    # What lies under a static water: the land class of that cell (river bed).
    rows = {}
    code = np.zeros((rh, rw), np.uint8)       # 0 none, else 1 + kind*9 + relief*3 + ... (see below)
    samples = {}
    for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0)):
        ys, xs = np.mgrid[0:rh, 0:rw]
        ny, nx = ys + dy, xs + dx
        ok = (ny >= 0) & (ny < rh) & (nx >= 0) & (nx < rw)
        ny, nx = np.clip(ny, 0, rh - 1), np.clip(nx, 0, rw - 1)
        m = ok & water & ~water[ny, nx]
        for y, x in zip(*np.nonzero(m)):
            by, bx = ny[y, x], nx[y, x]
            k = int(kind[y, x])
            under = names[cell_cls[y, x]] if k else "water"
            bank = names[cell_cls[by, bx]]
            rl = relief(int(z[by, bx]) - int(zwater[y, x]))
            key = (KIND[k], under, bank, RELIEF[rl])
            rows[key] = rows.get(key, 0) + 1
            samples.setdefault(key, []).append((int(x), int(y)))
    with open(os.path.join(a.out, "shore_inventory.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["water", "under_water", "bank_class", "relief", "edges", "sample_cells"])
        for key, n in sorted(rows.items(), key=lambda kv: -kv[1]):
            s = samples[key]
            pick = [s[i * (len(s) - 1) // 2] for i in range(3)] if len(s) > 2 else s
            w.writerow([*key, n, " ".join(f"{x},{y}" for x, y in pick)])
    np.savez_compressed(os.path.join(a.out, "shore_cells.npz"), water=water, kind=kind, cls=cell_cls, z=z, zwater=zwater, names=np.array(names))
    print(f"{len(rows)} shore combinations, {sum(rows.values())} shore edges")


if __name__ == "__main__":
    main()
