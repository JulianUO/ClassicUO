"""Water fields for the viewer's custom water style (port of the client's WaterMeshBuilder).

Writes, for a region:
  water_cells.png  W x H   R = 255 where the cell is water (wet land or a flat wet static),
                           G = water kind: 0 map water (sea), 128 traditional static water,
                               255 clear water (rivers, canals); B = 255 if real dry ground lies under it,
                           A = the water surface height of the cell, z + 128
  water_bed.png    (W+1) x (H+1)  R = how many z to lower the vertex so open sea has a real sea bed
                           (0 at the coast, 16 z = 2.4 m from 6 cells out). Static water already sits
                           about 10 z above its land, so rivers and lakes keep the map's own bed.
  water_field.png  (W+1) x (H+1), one texel per cell corner, sampled bilinearly:
                           R = shore distance (0 bank .. 255 = 8 or more cells from dry land),
                           G = clear-water blend, smoothed over 8 cells, B = shadow cast by statics

The maths are the same as ClassicUO.Client/Game/Map/WaterMeshBuilder.cs.

  python3 export_water.py --uo "C:/Games/Ascension UO" --facet 0 \
      --region 1220,1390,512,512 --out out/britain
"""

from __future__ import annotations

import argparse
import os

import numpy as np
from PIL import Image

from uofiles import MAP_SIZES, UOData, load_static_tiledata, load_statics

R = 8  # shore radius in cells (WaterMeshBuilder.R)
SHADOW_DY_PER_DX = 0.6
SHADOW_STRENGTH = 0.60
MAX_CARVE = 16  # z, the depth of open sea (2.4 m)

F_TRANSLUCENT, F_WALL, F_WET, F_BRIDGE = 0x8, 0x10, 0x80, 0x400
F_ANIM, F_FOLIAGE, F_DOOR, F_INTERNAL, F_ROOF = 0x1000000, 0x20000, 0x20000000, 0x10000, 0x10000000
TREE_ROCK = ("tree", "rock", "boulder", "stone", "cactus", "bush")


def is_flat_water(g: int, t) -> bool:
    if t.flags & (F_BRIDGE | F_WALL | F_DOOR) or t.height > 0:
        return False
    if 0x3190 <= g <= 0x31EF or 0x1796 <= g <= 0x17B2 or 0x346E <= g <= 0x3485 or 0x3FF8 <= g <= 0x3FFF:
        return True
    if t.name.lower() == "water":
        return True
    return bool(t.flags & F_WET)


def is_water_static(g: int, t) -> bool:
    if not t.flags & F_WET or t.flags & (F_BRIDGE | F_WALL | F_DOOR):
        return False
    if t.flags & F_ANIM:  # waves and ripples stay sprites
        return False
    return is_flat_water(g, t)


def is_clear(g: int, t) -> bool:
    return bool(t.flags & F_WET) and (0x3190 <= g <= 0x31EF or bool(t.flags & F_TRANSLUCENT))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--uo", required=True)
    ap.add_argument("--facet", type=int, default=0)
    ap.add_argument("--region", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rx, ry, rw, rh = (int(v) for v in a.region.split(","))
    uo = UOData(a.uo)
    fw, fh = MAP_SIZES[a.facet]

    ids, zmap, _ = uo.load_map(a.facet, apply_diffs=False)
    land = uo.load_land_tiledata()
    land_wet = np.array([t.is_wet for t in land] + [False] * (65536 - len(land)))
    tiles = load_static_tiledata(uo)

    # Working grid = region plus R cells on every side. Outside the facet counts as open sea.
    x0, y0, N, M = rx - R, ry - R, rw + 2 * R, rh + 2 * R
    water = np.ones((M, N), bool)
    floor = np.zeros((M, N), bool)
    kind = np.zeros((M, N), np.float32)
    sx0, sy0 = max(x0, 0), max(y0, 0)
    sx1, sy1 = min(x0 + N, fw), min(y0 + M, fh)
    lw = land_wet[ids[sy0:sy1, sx0:sx1]]
    water[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = lw
    floor[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = ~lw

    zland = np.zeros((M, N), np.int16)
    zland[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = zmap[sy0:sy1, sx0:sx1]
    shadow = np.zeros((M, N), np.float32)
    st = load_statics(uo, a.facet, sx0, sy0, sx1 - sx0, sy1 - sy0)
    top = {}
    for g, x, y, z in zip(st["id"], st["x"], st["y"], st["z"]):
        g = int(g); t = tiles[g]
        cx, cy = int(x) - x0, int(y) - y0
        if is_water_static(g, t):
            k = top.get((cx, cy))
            if k is None or z >= k[0]:
                top[(cx, cy)] = (int(z), 1.0 if is_clear(g, t) else 0.5)
            continue
        if t.flags & F_INTERNAL:
            continue
        low = t.name.lower()
        organic = bool(t.flags & F_FOLIAGE) or any(w in low for w in TREE_ROCK)
        arch = bool(t.flags & (F_WALL | F_BRIDGE | F_ROOF))
        if not organic and not arch and t.height < 4:
            continue
        length = 3.0 if organic else (min(max(max(t.height, 8) / 8, 1.5), 4.0) if arch else min(max(t.height / 10, 1.0), 3.0))
        for k in range(int(np.ceil(length)) + 1):
            dx, dy = cx + k, cy + int(round(k * SHADOW_DY_PER_DX))
            if 0 <= dx < N and 0 <= dy < M:
                shadow[dy, dx] = max(shadow[dy, dx], SHADOW_STRENGTH * (1 - k / (length + 1)))
    zwater_n = zland.copy()
    for (cx, cy), (zz, kk) in top.items():
        water[cy, cx] = True
        kind[cy, cx] = kk
        zwater_n[cy, cx] = zz

    # Per-corner fields on the region's (rw+1) x (rh+1) corners.
    def window(arr, ox, oy, pad=0.0):
        """arr shifted so out[j, i] = arr[j + R + oy, i + R + ox] for corner (i, j)."""
        out = np.full((rh + 1, rw + 1), pad, arr.dtype)
        ys, xs = R + oy, R + ox
        sy, sx = max(0, -ys), max(0, -xs)
        ey, ex = min(rh + 1, M - ys), min(rw + 1, N - xs)
        out[sy:ey, sx:ex] = arr[ys + sy:ys + ey, xs + sx:xs + ex]
        return out

    dist = np.full((rh + 1, rw + 1), float(R), np.float32)
    dry = ~water
    for dy in range(-R, R + 1):
        for dx in range(-R, R + 1):
            ex = dx if dx >= 0 else -dx - 1
            ey = dy if dy >= 0 else -dy - 1
            d = float(np.hypot(ex, ey))
            if d >= R:
                continue
            dist = np.where(window(dry, dx, dy, False), np.minimum(dist, d), dist)
    shore = dist / R

    wsum = np.zeros_like(shore); wtot = np.zeros_like(shore)
    wf = water.astype(np.float32)
    for oy in range(-8, 8):
        for ox in range(-8, 8):
            fx, fy = ox + 0.5, oy + 0.5
            dd = np.hypot(fx, fy)
            if dd > 8.0:
                continue
            w = 1 - dd / 8.0
            w = w * w * (3 - 2 * w)
            m = window(wf, ox, oy)
            wsum += window(kind, ox, oy) * w * m
            wtot += w * m
    clear = np.where(wtot > 0, wsum / np.maximum(wtot, 1e-6), 0.0)

    sh = sum(window(shadow, ox, oy) for ox in (-1, 0) for oy in (-1, 0)) * 0.25

    field = np.stack([shore, clear, sh, np.ones_like(shore)], -1)
    Image.fromarray((np.clip(field, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA").save(os.path.join(a.out, "water_field.png"))

    c = (slice(R, R + rh), slice(R, R + rw))
    # Sea bed: a vertex only touched by map water (no dry land, no static water) is lowered,
    # smoothly, with the distance to the coast.
    sea = water & (kind == 0)
    only_sea = np.ones((rh + 1, rw + 1), bool)
    any_sea = np.zeros((rh + 1, rw + 1), bool)
    for ox in (-1, 0):
        for oy in (-1, 0):
            m = window(sea, ox, oy, False)
            only_sea &= m
            any_sea |= m
    cells_d = shore * R
    t = np.clip((cells_d - 0.5) / 5.5, 0, 1)
    carve = np.where(only_sea, np.round(MAX_CARVE * t * t * (3 - 2 * t)), 0).astype(np.uint8)
    # Static water over land that reaches the level (the map has no pit there): the ground inside the
    # water gets a bed 8 z under the level, so the surface is not hidden. Banks stay as they are.
    stat = water & (kind != 0)
    only_stat = np.ones((rh + 1, rw + 1), bool)
    lvl = np.full((rh + 1, rw + 1), 127, np.int16)
    for ox in (-1, 0):
        for oy in (-1, 0):
            only_stat &= window(stat, ox, oy, False)
            lvl = np.minimum(lvl, window(zwater_n, ox, oy, 127).astype(np.int16))
    zv = window(zland, 0, 0, 0).astype(np.int16)
    need = np.clip(zv - (lvl - 8), 0, 60)
    carve = np.where(only_stat & (need > 0), np.maximum(carve, need), carve).astype(np.uint8)
    bed = np.zeros((rh + 1, rw + 1, 4), np.uint8)
    bed[..., 0] = carve
    bed[..., 3] = 255
    Image.fromarray(bed, "RGBA").save(os.path.join(a.out, "water_bed.png"))

    cells = np.zeros((rh, rw, 4), np.uint8)
    cells[..., 0] = water[c] * 255
    cells[..., 1] = (kind[c] * 255 + 0.5).astype(np.uint8)
    cells[..., 2] = (water[c] & floor[c]) * 255
    zlevel = np.where(water, np.where(kind == 0, zland, zwater_n), 0)
    cells[..., 3] = np.clip(zlevel[c] + 128, 1, 255)
    Image.fromarray(cells, "RGBA").save(os.path.join(a.out, "water_cells.png"))
    print(f"water cells {int(water[c].sum())}  static water {sum(1 for (x, y) in top if R <= x < R + rw and R <= y < R + rh)}  shadow corners {(sh > 0).sum()}")


if __name__ == "__main__":
    main()
