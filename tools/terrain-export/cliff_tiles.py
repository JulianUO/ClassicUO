"""Marks the striped brown sand-bluff tiles as terrain class "cliff" and rewrites their corners as
half and half: every transition tile splits along a diagonal (two corners against two), judged from
the tile's own art. Rewrites tile_classes.csv in place (a .orig copy is kept).

  python3 cliff_tiles.py --uo "C:/Games/Ascension UO" --classes out/tile_classes.csv
"""
import argparse, csv, os, shutil
import numpy as np
from uofiles import UOData

CLIFF_IDS = list(range(0x1A, 0x33)) + list(range(0x44, 0x4C)) + [0x3C8]
P = 44
PAVED_FIX = {0x3F8, 0x79D, 0x79E, 0x79F, 0x7A0, 0x7A4, 0x7A7, 0x7A8, 0x7A9, 0x7AF}


def labels(a):
    """Per pixel: 0 cliff (sandy brown), 1 grass, 2 rock, 3 dirt."""
    r, g, b = (a[..., i].astype(float) for i in range(3))
    lab = np.zeros(r.shape, np.uint8)
    lab[(g > r * 1.0) & (g > b * 1.25)] = 1
    lab[(np.abs(r - g) < 14) & (np.abs(g - b) < 22) & (r < 150) & (lab == 0)] = 2
    lab[(r < 95) & (g < 80) & (lab == 0)] = 3
    return lab


def halves(shape):
    yy, xx = np.mgrid[0:shape[0], 0:shape[1]]
    dx, dy = xx - (shape[1] - 1) / 2, yy - (shape[0] - 1) / 2
    # corner sets on one side of a line through the centre, parallel to a tile edge
    return {("N", "E"): dx - dy > 0, ("E", "S"): dx + dy > 0, ("S", "W"): dx - dy < 0, ("W", "N"): dx + dy < 0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uo", required=True)
    ap.add_argument("--classes", required=True)
    args = ap.parse_args()
    uo = UOData(args.uo)
    rows = list(csv.DictReader(open(args.classes)))
    fields = list(rows[0].keys())
    if not os.path.exists(args.classes + ".orig"):
        shutil.copy(args.classes, args.classes + ".orig")
    names = ["cliff", "grass", "rock", "dirt"]
    for r in rows:
        t = int(r["tile_id"])
        if t not in CLIFF_IDS:
            continue
        a = uo.land_art(t)
        if a is None:
            continue
        lab = labels(a)
        m = a[..., 3] > 0
        other = (lab != 0) & m
        hs = halves(m.shape)
        if other.sum() / max(m.sum(), 1) < 0.08:
            r.update(**{"class": "cliff", "kind": "pure", "corner_N": "cliff", "corner_E": "cliff",
                        "corner_S": "cliff", "corner_W": "cliff", "other_corners": ""})
            continue
        best = None
        for corners, h in hs.items():
            sc = other[h & m].sum() / max((h & m).sum(), 1) - other[~h & m].sum() / max((~h & m).sum(), 1)
            if best is None or sc > best[0]:
                best = (sc, corners, h)
        _, corners, h = best
        k = np.bincount(lab[other & h], minlength=4)
        k[0] = 0
        oc = names[int(k.argmax())]
        cc = {c: "cliff" for c in "NESW"}
        for c in corners:
            cc[c] = oc
        r.update(**{"class": "cliff", "kind": "transition", "corner_N": cc["N"], "corner_E": cc["E"],
                    "corner_S": cc["S"], "corner_W": cc["W"], "other_corners": "".join(corners),
                    "confidence": "high"})
        print(f"{t:#05x} {oc:5s} on {''.join(corners)}  score {best[0]:.2f}")
    # The dark corner of these dirt-to-paving tiles was read as obsidian; their neighbours on the map are
    # dirt and paving only, so it is paving.
    for r in rows:
        if int(r["tile_id"]) in PAVED_FIX:
            for k in ("corner_N", "corner_E", "corner_S", "corner_W"):
                if r[k] == "obsidian":
                    r[k] = "paved"
    with open(args.classes, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


main()
