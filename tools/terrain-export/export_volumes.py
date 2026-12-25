"""Measure a 3D volume (width, depth, height) for every static graphic.

The classic art is a fixed oblique projection, so a volume can be fitted back to it:
a cell is a 44 x 44 px diamond, +x goes 22 px right and down, +y 22 px left and down,
and every z lifts 4 px. The bottom centre of the art sits on the cell's south corner.
For each graphic this searches for the geometry whose projection best covers the art's
silhouette, using tiledata (flags, height, name) to choose the family of shapes, and the
map (how neighbouring roof and stair pieces step up) to settle their slope.

Coordinates of a part: x and y in cells inside the tile (0,0 = vertex (x, y), 1,1 = vertex
(x+1, y+1)), z in UO units above the static's own z. 1 cell = 1.5 m, 1 z = 0.15 m.

Usage:
  python3 export_volumes.py --uo "C:/Games/Ascension UO" --facet 0 \
      --region 1220,1390,512,512 --out out/britain
Writes volumes.json (the catalog the viewer and Unreal read) and volumes.csv.
"""

from __future__ import annotations

import argparse
import collections
import csv
import itertools
import json
import os
import re

import numpy as np
from PIL import Image, ImageDraw

from export_statics import drawable
from uofiles import S_BACKGROUND, S_FOLIAGE, S_ROOF, S_SURFACE, UOData, load_static_tiledata, load_statics, static_art

CELL_M, Z_M = 1.5, 0.15
S_WALL, S_WINDOW, S_BRIDGE, S_DOOR = 0x10, 0x1000, 0x400, 0x20000000
PAD = 24                      # margin around the art, so a volume that spills out of it is penalised
K = 4.0 / 22.0                # z units -> the (x + y) axis of the projection
SCREEN_CELLS = 22.0 * 2 ** 0.5   # px per cell along the screen's horizontal

PLANT = re.compile(r"grass|flower|weed|rushes|mushroom|bramble|vine|fern|reed|cattail|orfluer|snowdrop|popp|campion|foxglove|lil+y|plant|web|garbage|refuse|muck|blood|water|wave|spark|fire\b|smoke")
TRUNK = re.compile(r"\btree\b|oak tree|sapling|cactus|palm|yucca|cedar tree|willow tree|walnut tree|pine\b")
CANOPY = re.compile(r"leaves|needles|blossom|foliage")
ROOF = re.compile(r"roof|shingle|thatch")
TABLE = re.compile(r"table|counter|bench|stool")
IRREGULAR = re.compile(r"rock|log|bone|skeleton|statue|rope|hay|chain")


class Silhouette:
    """The opaque pixels of a graphic, with each pixel's ray expressed in tile coordinates."""

    def __init__(self, alpha: np.ndarray):
        self.h, self.w = alpha.shape
        self.mask = np.pad(alpha, PAD)
        step = 2 if self.mask.size > 60000 else 1
        self.step = step
        self.small = self.mask[::step, ::step]
        py, px = np.mgrid[0:self.mask.shape[0]:step, 0:self.mask.shape[1]:step]
        px = px - PAD + 0.5
        py = py - PAD + 0.5
        self.a = ((px - self.w / 2) / 22.0).astype(np.float32)         # x - y
        self.b = ((py - self.h) / 22.0 + 2.0).astype(np.float32)       # x + y - K z
        ys, xs = np.nonzero(alpha)
        self.n = len(ys)
        self.top, self.bottom = (ys.min(), ys.max() + 1) if self.n else (0, 0)
        self.left, self.right = (xs.min(), xs.max() + 1) if self.n else (0, 0)

    def box(self, p) -> np.ndarray:
        x0, x1, y0, y1, z0, z1 = p
        a, b = self.a, self.b
        lo = np.maximum(2 * x0 - a, 2 * y0 + a)
        hi = np.minimum(2 * x1 - a, 2 * y1 + a)
        return (lo <= hi) & (lo <= b + K * z1) & (hi >= b + K * z0)

    def score(self, m: np.ndarray) -> float:
        inter = np.count_nonzero(m & self.small)
        union = np.count_nonzero(m | self.small)
        miss = np.count_nonzero(self.small) - inter       # art the volume cannot show is the worse error
        return inter / (union + miss) if union else 0.0

    def iou(self, m: np.ndarray) -> float:
        union = np.count_nonzero(m | self.small)
        return np.count_nonzero(m & self.small) / union if union else 0.0

    def raster(self, polys) -> np.ndarray:
        """Mask of polygons given in tile space as lists of (x, y, z)."""
        im = Image.new("1", (self.mask.shape[1], self.mask.shape[0]), 0)
        d = ImageDraw.Draw(im)
        for poly in polys:
            pts = [(PAD + self.w / 2 + 22 * (x - y) - 0.5, PAD + self.h + 22 * (x + y - 2) - 4 * z - 0.5) for x, y, z in poly]
            d.polygon(pts, fill=1, outline=1)
        return np.array(im, dtype=bool)[::self.step, ::self.step]


def valid(p) -> bool:
    return p[1] - p[0] >= 0.08 and p[3] - p[2] >= 0.08 and p[5] >= p[4]


def descend(sil: Silhouette, boxes, free, lo=-0.15, hi=1.15):
    """Coordinate descent over the parameters of one or two boxes. free: parameter indices to move."""
    boxes = [list(b) for b in boxes]
    masks = [sil.box(b) for b in boxes]

    def total(ms):
        m = ms[0]
        for o in ms[1:]:
            m = m | o
        return sil.score(m)

    best = total(masks)
    for dxy, dz in ((0.25, 8), (0.125, 3), (0.045, 1)):
        for _ in range(6):
            moved = False
            for i, b in enumerate(boxes):
                for j in free:
                    for sign in (1, -1):
                        c = list(b)
                        c[j] += sign * (dz if j >= 4 else dxy)
                        if j < 4:
                            c[j] = min(hi, max(lo, c[j]))
                        if c[j] == b[j] or not valid(c) or c[4] < 0:
                            continue
                        m = sil.box(c)
                        s = total(masks[:i] + [m] + masks[i + 1:])
                        if s > best + 1e-4:
                            best, boxes[i], masks[i], b, moved = s, c, m, c, True
                            break
            if not moved:
                break
    return boxes, best


def seeds(z1: float):
    """Starting guesses: the whole cell, a slab on each edge, a post on each corner and in the middle."""
    out = [[0, 1, 0, 1, 0, z1]]
    t = 0.22
    out += [[0, 1, 1 - t, 1, 0, z1], [1 - t, 1, 0, 1, 0, z1], [0, 1, 0, t, 0, z1], [0, t, 0, 1, 0, z1]]
    out += [[1 - t, 1, 1 - t, 1, 0, z1], [0.3, 0.7, 0.3, 0.7, 0, z1]]
    return out


def height_guess(sil: Silhouette, td_height: int) -> float:
    if td_height:
        return float(td_height)
    return max(1.0, (sil.bottom - sil.top - 30) / 4.0)


def fit_boxes(sil: Silhouette, td_height: int, two: bool, floating: bool):
    z1 = height_guess(sil, td_height)
    free = [0, 1, 2, 3, 5]
    ranked = sorted(seeds(z1), key=lambda p: -sil.score(sil.box(p)))
    best_boxes, best = None, -1.0
    for p in ranked[:3]:
        boxes, s = descend(sil, [p], free)
        if s > best:
            best_boxes, best = boxes, s
    if two:
        # L shapes: a slab on each of two neighbouring edges (wall corners).
        t = 0.2
        south, east = [0, 1, 1 - t, 1, 0, z1], [1 - t, 1, 0, 1, 0, z1]
        north, west = [0, 1, 0, t, 0, z1], [0, t, 0, 1, 0, z1]
        pairs = [(south, east), (north, west), (north, east), (south, west)]
        pairs.sort(key=lambda pr: -sil.score(sil.box(pr[0]) | sil.box(pr[1])))
        for pr in pairs[:2]:
            boxes, s = descend(sil, pr, free)
            if s > best + 0.035:
                best_boxes, best = boxes, s
    if floating and best < 0.75:
        boxes, s = descend(sil, best_boxes, [0, 1, 2, 3, 4, 5])
        if s > best + 0.08:
            best_boxes, best = boxes, s
    return best_boxes, best


def snap_height(boxes, td_height: int):
    """Tiledata's height is the game's own measure: keep it when the art agrees."""
    top = max(b[5] for b in boxes)
    if td_height and abs(top - td_height) <= 3:
        for b in boxes:
            if abs(b[5] - top) < 1.5:
                b[5] = float(td_height)
    return boxes


def fit_floor(sil: Silhouette):
    """Flat art: un-project the opaque pixels onto the ground and take their extent."""
    m = sil.small & True
    if not m.any():
        return [0, 1, 0, 1, 0, 0]
    a, b = sil.a[m], sil.b[m]
    x, y = (b + a) / 2, (b - a) / 2
    q = lambda v, p: float(np.clip(np.percentile(v, p), -0.05, 1.05))
    p = [q(x, 0.5), q(x, 99.5), q(y, 0.5), q(y, 99.5), 0, 0]
    # A full ground diamond is the whole cell, not 0.02..0.98 of it.
    for i, edge in ((0, 0.0), (1, 1.0), (2, 0.0), (3, 1.0)):
        if abs(p[i] - edge) < 0.08:
            p[i] = edge
    return p


# ------------------------------------------------------------------- roofs
# A roof piece is a 3 x 3 grid of heights over its cell: index = row (y) * 3 + column (x).
def roof_templates():
    seen = set()

    def grid(n, e, s, w, centre=None, mids=None):
        top, right, bottom, left = mids or ((n + e) / 2, (e + s) / 2, (s + w) / 2, (w + n) / 2)
        c = centre if centre is not None else (n + e + s + w) / 4
        return (n, top, e, left, c, right, w, bottom, s)

    out = []
    for n, e, s, w in itertools.product((0, 3, 6), repeat=4):   # planes, hips and valleys
        out.append(grid(n, e, s, w))
    for base, ridge in ((0, 3), (3, 0)):                        # ridges and gutters
        out.append(grid(base, base, base, base, ridge, (base, ridge, base, ridge)))   # along x
        out.append(grid(base, base, base, base, ridge, (ridge, base, ridge, base)))   # along y
        out.append(grid(base, base, base, base, ridge))                               # pyramid
    return [g for g in out if not (g in seen or seen.add(g))]


ROOF_TEMPLATES = roof_templates()


def roof_triangles(h, foot, dz=0.0):
    x0, x1, y0, y1 = foot
    pt = lambda i, j: (x0 + (x1 - x0) * i / 2, y0 + (y1 - y0) * j / 2, h[j * 3 + i] + dz)
    tris = []
    for j in (0, 1):
        for i in (0, 1):
            a, b, c, d = pt(i, j), pt(i + 1, j), pt(i + 1, j + 1), pt(i, j + 1)
            tris += [(a, b, c), (a, c, d)]
    return tris


def fit_roof(sil: Silhouette, slope_x, slope_y):
    """Best heights for a roof piece. slope_x / slope_y: rise per cell measured on the map, or None."""
    def evaluate(h, foot, base, thick):
        polys = []
        for k in range(0, int(thick * 2) + 1):
            polys += roof_triangles(h, foot, base - k * 0.5)
        return sil.raster(polys)

    def penalty(h):
        pen = 0.0
        sx = (h[2] + h[5] + h[8] - h[0] - h[3] - h[6]) / 3
        sy = (h[6] + h[7] + h[8] - h[0] - h[1] - h[2]) / 3
        if slope_x is not None:
            pen += abs(sx - slope_x) / 3 * 0.06
        if slope_y is not None:
            pen += abs(sy - slope_y) / 3 * 0.06
        return pen

    foot0 = (0.0, 1.0, 0.0, 1.0)
    cand = []
    for h in ROOF_TEMPLATES:
        for base in (-3, 0, 3):
            m = evaluate(h, foot0, base, 1)
            cand.append((sil.score(m) - penalty(h), h, base))
    cand.sort(key=lambda t: -t[0])
    best = None
    for _, h, base in cand[:6]:
        for thick in (0, 1, 2):
            for grow in (0.0, 0.05, 0.1):
                foot = (-grow, 1 + grow, -grow, 1 + grow)
                for shift in (-1, 0, 1):
                    m = evaluate(h, foot, base + shift, thick)
                    s = sil.score(m) - penalty(h)
                    if best is None or s > best[0]:
                        best = (s, [v + base + shift for v in h], foot, thick, sil.iou(m))
    _, heights, foot, thick, iou = best
    return {"heights": heights, "foot": [round(v, 3) for v in foot], "thick": thick}, iou


# ------------------------------------------------------------------ stairs
def stair_steps(direction: str, top: float, n: int = 4):
    """Solid steps rising toward one edge of the cell."""
    out = []
    for i in range(n):
        a, b = i / n, (i + 1) / n
        z = top * (i + 1) / n
        if direction == "-y":
            out.append([0, 1, 1 - b, 1 - a, 0, z])
        elif direction == "+y":
            out.append([0, 1, a, b, 0, z])
        elif direction == "-x":
            out.append([1 - b, 1 - a, 0, 1, 0, z])
        else:
            out.append([a, b, 0, 1, 0, z])
    return out


def fit_stairs(sil: Silhouette, td_height: int, climb):
    """A plain block, or four steps climbing toward one side. climb: direction seen on the map."""
    block, block_score = fit_boxes(sil, td_height, False, False)
    best = (block_score, block, "block")
    for d in ("-y", "+y", "-x", "+x"):
        for top in (4, 5, 6):
            steps = stair_steps(d, top)
            m = np.zeros_like(sil.small)
            for p in steps:
                m |= sil.box(p)
            s = sil.score(m) + (0.03 if d == climb else 0.0)
            if s > best[0]:
                best = (s, steps, "steps " + d)
    return best[1], best[0], best[2]


# ------------------------------------------------------------ billboards etc
def billboard(sil: Silhouette):
    """Foliage and irregular things: a measured volume the viewer fills with camera-facing art."""
    width = max(0.15, (sil.right - sil.left) / SCREEN_CELLS)
    height = max(1.0, (sil.h - 22 - sil.top) / 4.0)
    r = width / 2
    return [0.5 - r, 0.5 + r, 0.5 - r, 0.5 + r, 0, height]


def fit_table(sil: Silhouette, boxes, score: float, td_height: int):
    """Tables and counters are a thin top at the tiledata height, on four legs or (middle pieces) none."""
    z1 = float(td_height or max(b[5] for b in boxes))
    if z1 < 3:
        return boxes, score, None
    best = (score, boxes, None)
    z0, leg = z1 - 1.5, 0.14

    def on_legs(top):
        x0, x1, y0, y1 = top[:4]
        parts = [top] + [[lx, lx + leg, ly, ly + leg, 0, z0] for lx in (x0, x1 - leg) for ly in (y0, y1 - leg)]
        m = sil.box(parts[0])
        for p in parts[1:]:
            m = m | sil.box(p)
        return parts, sil.score(m)

    tops = [boxes[0][:4] + [z0, z1]]                # the footprint the solid block found (legs reach it)
    for seed in seeds(z1)[:5]:
        (top,), s = descend(sil, [seed[:4] + [z0, z1]], [0, 1, 2, 3])
        tops.append(top)
        if s + 0.02 > best[0]:                      # a bare slab also wins a tie over a solid block
            best = (s, [top], "tabletop")
    for top in tops:
        parts, s = on_legs(top)
        if s > max(best[0], sil.score(sil.box(top)) + 0.05):
            best = (s, parts, "table")
    return best[1], best[0], best[2]


def family_of(tile, sil: Silhouette) -> str:
    name, f = tile.name.lower(), tile.flags
    if CANOPY.search(name) or f & S_FOLIAGE:
        return "canopy"
    if TRUNK.search(name):
        return "tree"
    if f & S_DOOR:
        return "door"
    if "stair" in name or "step" in name:
        return "stairs"
    if (f & S_ROOF or ROOF.search(name)) and not f & S_WALL:
        return "roof"
    if f & (S_WALL | S_WINDOW):
        return "wall"
    if f & S_BRIDGE:
        return "block"
    if PLANT.search(name):
        return "plant"
    if tile.height <= 1 and f & (S_SURFACE | S_BACKGROUND) and sil.h <= 50 and sil.w <= 48:
        return "floor"
    return "prop"


def measure(sil: Silhouette, tile, hint) -> dict:
    fam = family_of(tile, sil)
    extra = {}
    if fam == "floor":
        boxes, conf = [fit_floor(sil)], None
        x0, x1, y0, y1 = boxes[0][:4]
        conf = sil.iou(sil.raster([[(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y1, 0)]]))
    elif fam in ("canopy", "tree", "plant"):
        boxes, conf = [billboard(sil)], 0.5
        extra["billboard"] = True
    elif fam == "roof":
        roof, conf = fit_roof(sil, hint.get("sx"), hint.get("sy"))
        x0, x1, y0, y1 = roof["foot"]
        boxes = [[x0, x1, y0, y1, min(roof["heights"]) - roof["thick"], max(roof["heights"])]]
        extra["roof"] = roof
    elif fam == "stairs":
        boxes, conf, extra["shape"] = fit_stairs(sil, tile.height, hint.get("climb"))
    else:
        two = fam == "wall"
        floating = fam in ("prop", "door")
        boxes, conf = fit_boxes(sil, tile.height, two, floating)
        boxes = snap_height(boxes, tile.height)
        if fam == "prop" and TABLE.search(tile.name.lower()):
            boxes, conf, shape = fit_table(sil, boxes, conf, tile.height)
            if shape:
                extra["shape"] = shape
        loose = IRREGULAR.search(tile.name.lower())
        if fam == "prop" and not extra.get("shape") and conf < (0.75 if loose else 0.55):
            extra["billboard"] = True                 # keep the measured box, draw the art facing the camera
    r = lambda v: round(float(v), 3)
    parts = [[r(p[0]), r(p[2]), r(p[4]), r(p[1]), r(p[3]), r(p[5])] for p in boxes]      # x0 y0 z0 x1 y1 z1
    box = [min(p[i] for p in parts) for i in range(3)] + [max(p[i] for p in parts) for i in range(3, 6)]
    base = 0 if extra.get("shape") == "tabletop" else box[2]        # a table is as tall as its top
    size = [r((box[3] - box[0]) * CELL_M), r((box[4] - box[1]) * CELL_M), r((box[5] - base) * Z_M)]
    return {"name": tile.name, "family": fam, "confidence": r(conf), "box": box, "size_m": size, "parts": parts, **extra}


def map_hints(st, tiles) -> dict:
    """How roof and stair pieces step up toward their neighbours, per graphic."""
    roofs, stairs = collections.defaultdict(list), collections.defaultdict(list)
    is_roof = {g: bool(tiles[g].flags & S_ROOF or ROOF.search(tiles[g].name.lower())) for g in set(st["id"].tolist())}
    is_step = {g: bool(tiles[g].flags & S_BRIDGE) for g in is_roof}
    for g, x, y, z in zip(st["id"].tolist(), st["x"].tolist(), st["y"].tolist(), st["z"].tolist()):
        if is_roof[g]:
            roofs[(x, y)].append((z, g))
        elif is_step[g]:
            stairs[(x, y)].append((z, g))
    dirs = {"+x": (1, 0), "-x": (-1, 0), "+y": (0, 1), "-y": (0, -1)}
    dz = collections.defaultdict(lambda: collections.defaultdict(list))
    climbs = collections.defaultdict(collections.Counter)
    for cells, reach, is_stair in ((roofs, 6, False), (stairs, 7, True)):
        for (x, y), here in cells.items():
            for z, g in here:
                for d, (ox, oy) in dirs.items():
                    near = [nz - z for nz, _ in cells.get((x + ox, y + oy), ()) if abs(nz - z) <= reach]
                    if not near:
                        continue
                    v = min(near, key=abs)
                    if is_stair:
                        if 3 <= v <= 7:
                            climbs[g][d] += 1
                    else:
                        dz[g][d].append(v)
    hints = collections.defaultdict(dict)
    for g, by in dz.items():
        for axis, key in (("x", "sx"), ("y", "sy")):
            vals = [v for v in by.get("+" + axis, [])] + [-v for v in by.get("-" + axis, [])]
            if len(vals) >= 3:
                # Both sides lower (a ridge) averages to flat, as it should.
                hints[g][key] = float(np.clip(np.mean(vals), -3, 3))
    for g, c in climbs.items():
        hints[g]["climb"] = c.most_common(1)[0][0]
    return hints


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--uo", required=True)
    ap.add_argument("--facet", type=int, default=0)
    ap.add_argument("--region", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    rx, ry, rw, rh = (int(v) for v in args.region.split(","))
    os.makedirs(args.out, exist_ok=True)

    uo = UOData(args.uo)
    tiles = load_static_tiledata(uo)
    st = load_statics(uo, args.facet, rx, ry, rw, rh)
    st = st[np.array([drawable(int(g), tiles[int(g)]) for g in st["id"]], dtype=bool)]
    counts = collections.Counter(st["id"].tolist())
    hints = map_hints(st, tiles)

    graphics = {}
    for g in sorted(counts):
        art = static_art(uo, g)
        if art is None or not art[..., 3].any():
            continue
        entry = measure(Silhouette(art[..., 3] > 0), tiles[g], hints.get(g, {}))
        entry["count"] = counts[g]
        graphics[str(g)] = entry

    with open(os.path.join(args.out, "volumes.json"), "w") as f:
        json.dump({"format": "uo-volumes/1", "cell_m": CELL_M, "z_m": Z_M, "facet": args.facet,
                   "region": [rx, ry, rw, rh], "graphics": graphics}, f, separators=(",", ":"))
    with open(os.path.join(args.out, "volumes.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "hex", "name", "family", "width_m", "depth_m", "height_m", "confidence", "count"])
        for g, e in graphics.items():
            w.writerow([g, f"0x{int(g):04X}", e["name"], e["family"], *e["size_m"], e["confidence"], e["count"]])
    fams = collections.Counter(e["family"] for e in graphics.values())
    print(f"graphics {len(graphics)}  statics {len(st)}  " + "  ".join(f"{k} {v}" for k, v in fams.most_common()))
    for k in fams:
        c = [e["confidence"] for e in graphics.values() if e["family"] == k]
        print(f"  {k:7s} median confidence {np.median(c):.2f}  billboards {sum(bool(e.get('billboard')) for e in graphics.values() if e['family'] == k)}")


if __name__ == "__main__":
    main()
