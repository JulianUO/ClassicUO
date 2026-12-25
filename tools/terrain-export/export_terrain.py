"""Export UO land (no statics) into engine-neutral files.

Usage:
  python3 export_terrain.py --uo "C:/Games/Ascension UO" --facet 0 \
      --region 1220,1390,512,512 --out out/britain [--diffs]

Writes into --out:
  preview_facet.png   whole facet in radar colours (2D sanity check)
  heightmap_r16.png   16-bit heights, one vertex per cell, (W+1)x(H+1)
  tile_ids_r16.png    16-bit land tile id per cell, WxH
  atlas.png           one square texture per land tile id used (top-down art)
  atlas_texmap.png    the same ids using tiledata texmaps (stretched-tile look)
  tiles.csv           per tile id: name, flags, texmap id, atlas slot, use count
  manifest.json       sizes, scale, origin, file list, source files
  viewer_data.bin     compact data the browser viewer reads (+ viewer_data.json, base64)
  viewer_tiles.json   atlas slot -> [tile id, name, flags]
  vertex_class.png    (with --classes) per vertex: R main class, G second class, B its weight
  weights/<class>.png (with --classes) 8-bit layer weight maps, Unreal landscape layers
  materials.jpg       (with --materials) one 512 px colour layer per terrain and cliff wall
  materials_normal.png  the same layers as normal (R, G) and height (B)
  viewer_catalog.json (with --classes) per slot: terrain class, kind, corner classes, confidence
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import struct

import numpy as np
from PIL import Image

from uofiles import MAP_SIZES, UOData, diamond_to_square

CELL_METERS = 1.5   # Julian's pick: 1 cell = 1.5 m
Z_METERS = 0.15     # 20 z (one wall height) = 3 m
TILE_PX = 44        # atlas slot size


def save_r16(path: str, arr: np.ndarray) -> None:
    Image.fromarray(arr.astype(np.uint16)).save(path)


# Fixed class order: index = value in vertex_class.png and layer in materials.
CLASS_ORDER = ["void", "water", "grass", "forest", "jungle", "dirt", "furrows", "sand", "seabed",
               "rock", "cave", "snow", "swamp", "paved", "wood_floor", "obsidian", "lava", "acid", "unknown", "cliff"]
SOLID = {"void": (12, 11, 10), "water": (28, 62, 92), "lava": (200, 80, 20), "acid": (90, 160, 40),
         "unknown": (128, 128, 128)}
MAT_TILES = 8           # UO texmaps (64 px) are tiled 8 x 8 into a colour layer for terrains with no photo
MAT_PX = 512            # colour layers, one per terrain (JPEG)
NOR_PX = 256            # normal + height layers (PNG): R, G = normal x, y; B = height
WALL_LAYERS = ["wall_earth", "wall_sand", "wall_rock", "wall_bluff"]
MAT_FALLBACK = {"rock_a": "rock", "rock_b": "rock", "rock_c": "rock", "cliff": "wall_sand", "wall_bluff": "wall_sand"}
ROCK_ALTS = ["rock_a", "rock_b", "rock_c"]   # alternative mountain stones, picked in the viewer
LAYER_ORDER = CLASS_ORDER + WALL_LAYERS + ROCK_ALTS
# Per material, what the viewer needs:
#   tiles_per_photo  cells one copy of the photo covers (stones, blades and pebbles come out
#                    the size UO draws them; not the photo's real-world size)
#   parallax         how far the surface relief shifts the picture (0 = flat)
#   wall             cliff material used where this terrain gets steep
#   fringe           1 = grass-like: hangs over the top of a cliff
MATERIAL_PARAMS = {
    "grass": (2, 0.012), "forest": (2, 0.014), "jungle": (2, 0.014), "dirt": (2, 0.012),
    "furrows": (2, 0.016), "sand": (4, 0.006), "seabed": (2, 0.004), "rock": (8, 0.02),
    "cave": (2, 0.02), "snow": (4, 0.008), "swamp": (2, 0.012), "paved": (3, 0.03),
    "wood_floor": (1, 0.01), "obsidian": (2, 0.015), "cliff": (8, 0.0),
    "wall_earth": (2, 0), "wall_sand": (2, 0), "wall_rock": (2, 0), "wall_bluff": (2, 0),
    "rock_a": (8, 0.02), "rock_b": (8, 0.02), "rock_c": (8, 0.02),
}
WALL_OF = {"grass": "wall_earth", "forest": "wall_earth", "jungle": "wall_earth", "dirt": "wall_earth",
           "furrows": "wall_earth", "swamp": "wall_earth", "sand": "wall_sand", "seabed": "wall_sand", "cliff": "wall_bluff"}
FRINGE = {"grass", "forest", "jungle"}
# After matching UO's palette, how much colour to keep (1 = as matched). UO's paving is dull grey.
SATURATION = {"rock_a": 0.9, "rock_b": 0.9, "rock_c": 0.9, "paved": 0.5, "grass": 0.92, "forest": 0.9, "wall_sand": 0.7, "wall_earth": 0.75, "rock": 0.9, "wall_rock": 0.6}
# Walls borrow the palette of the terrain they stand under, only partly, so the strata survive.
WALL_REF = {"wall_earth": "dirt", "wall_sand": "sand", "wall_rock": "rock", "wall_bluff": "cliff"}
WALL_MATCH = 0.85   # cliffs are made of the ground they stand under: same palette as its surface
# The wavy sand tiles UO uses on slopes read as a brown bluff, not as beach: the sand cliff wall takes
# its palette from their art instead of from the flat sand texmap.
BLUFF_TILES = [0x1A, 0x1B, 0x1C, 0x1E, 0x1F, 0x21, 0x22, 0x23, 0x24]
BLUFF_MATCH = 0.85
# Pull a material toward its own mean colour (1 = untouched). UO's paving is dull and even.
CONTRAST = {"paved": 0.55, "grass": 1.1, "forest": 1.05, "jungle": 1.2}
# Game look: bright, defined grass and an unsharp pass on every photo, like UO's slightly oversized,
# crisp pixel art. Features are also drawn bigger (BIG): fewer cells per photo.
TINT = {"grass": (1.07, 0.97, 0.88), "forest": (0.78, 1.0, 0.72)}   # toward olive / meadow green, away from neon
BRIGHT = {"grass": 1.12, "forest": 0.8, "jungle": 1.2, "dirt": 1.6, "sand": 1.05}
SHARPEN = (2.2, 170, 2)   # radius px, percent, threshold
BIG = 0.65
TYPE_COLORS = {"void": "#000000", "water": "#1f5fbf", "grass": "#3fa34d", "forest": "#1b6b3a",
               "jungle": "#8be04a", "dirt": "#8a5a2b", "furrows": "#c58a4f", "sand": "#ecd58a",
               "seabed": "#b59b6a", "rock": "#9a9aa2", "cave": "#4c4c5c", "snow": "#f2f6ff",
               "swamp": "#2e9a8a", "paved": "#d060c8", "wood_floor": "#e8922a", "obsidian": "#2a1a50",
               "lava": "#ee4a1c", "acid": "#b6ff00", "unknown": "#ff00ff", "cliff": "#b5651d"}
# Terrains with no good photo: use UO's own texmap for them.
UO_ONLY = {"lava", "acid", "water", "void", "unknown"}
# Blend priority, low to high: where two terrains meet, the higher one paints over
# the lower one with a ragged edge instead of the two being averaged.
PRIORITY = ["void", "unknown", "water", "seabed", "sand", "cliff", "dirt", "furrows", "grass", "jungle",
            "forest", "swamp", "snow", "rock", "cave", "obsidian", "lava", "acid", "paved", "wood_floor"]


_UO = None


def class_colour(tiles: list) -> np.ndarray | None:
    """Average colour of a class's pure tiles, weighted by how often they are used."""
    if not tiles or _UO is None:
        return None
    acc, n = np.zeros(3), 0
    for t, cells in sorted(tiles, key=lambda x: -x[1])[:8]:
        art = _UO.land_art(t)
        if art is None:
            continue
        sq = diamond_to_square(art, TILE_PX)
        acc += sq[..., :3].reshape(-1, 3).mean(0) * cells
        n += cells
    return acc / n if n else None


def _class_texmaps(tiles: list, land) -> list[np.ndarray]:
    out = []
    for t, _ in sorted(tiles, key=lambda x: -x[1])[:8]:
        tm = _UO.texmap(land[t].tex_id) if land[t].tex_id else None
        if tm is not None:
            out.append(np.array(Image.fromarray(tm).resize((64, 64), Image.BILINEAR))[..., :3])
    return out


def class_reference(tiles: list, land) -> np.ndarray | None:
    """Pixels of UO's own texmaps for a terrain class, used as the target palette."""
    if not tiles or _UO is None:
        return None
    tms = _class_texmaps(tiles, land)
    return np.concatenate([t.reshape(-1, 3) for t in tms]) if tms else None


def ref_tile(cls: str, tiles: list, land) -> np.ndarray:
    tm = _class_texmaps(tiles, land)[0]
    return np.tile(tm, (MAT_TILES, MAT_TILES, 1))


def match_histogram(im: np.ndarray, ref: np.ndarray) -> np.ndarray:
    out = np.empty(im.shape, np.float32)
    for ch in range(3):
        src = im[..., ch].ravel()
        order = np.argsort(src, kind="stable")
        q = np.linspace(0, 1, src.size)
        target = np.quantile(ref[:, ch].astype(np.float32), q)
        res = np.empty(src.size, np.float32)
        res[order] = target
        out[..., ch] = res.reshape(im.shape[:2])
    return out


def export_blend(args, rid: np.ndarray, land) -> dict:
    """Per-vertex terrain class (for the viewer) and per-class weight maps (for
    Unreal landscape layers). Vertex (x, y) is corner N of tile (x, y), E of
    tile (x-1, y), S of tile (x-1, y-1) and W of tile (x, y-1)."""
    ci = {c: i for i, c in enumerate(CLASS_ORDER)}
    corner = {}
    pure_of = collections.defaultdict(list)  # class -> pure tile ids, for colour matching
    with open(args.classes) as f:
        for r in csv.DictReader(f):
            t = int(r["tile_id"])
            if r["kind"] == "pure":
                pure_of[r["class"]].append((t, int(r["cells"])))
            cls = [r[k] or r["class"] for k in ("corner_N", "corner_E", "corner_S", "corner_W")]
            if land[t].is_wet:
                cls = ["water"] * 4
            corner[t] = [ci.get(c, ci["unknown"]) for c in cls]
    lut = np.full((0x10000, 4), ci["unknown"], dtype=np.uint8)
    for t, c in corner.items():
        lut[t] = c
    tc = lut[rid]  # [h, w, 4] corner classes per tile: N, E, S, W
    h, w = rid.shape
    votes = np.zeros((h + 1, w + 1, len(CLASS_ORDER)), dtype=np.uint8)
    ys, xs = np.mgrid[0:h, 0:w]
    for k, (dy, dx) in enumerate(((0, 0), (0, 1), (1, 1), (1, 0))):  # N, E, S, W -> vertex offsets
        np.add.at(votes, (ys + dy, xs + dx, tc[..., k]), 1)
    # Tiles the client never draws (void, NODRAW) only win a vertex no real terrain touches.
    vi = ci["void"]
    has_other = (votes.sum(-1) - votes[..., vi]) > 0
    votes[..., vi] = np.where(has_other, 0, votes[..., vi])
    n = votes.sum(-1, keepdims=True).clip(min=1)
    weights = votes.astype(np.float32) / n
    # Top two classes per vertex: R = main class, G = second class, B = second's weight.
    order = np.argsort(-weights, axis=-1, kind="stable")
    c1, c2 = order[..., 0], order[..., 1]
    w2 = np.take_along_axis(weights, c2[..., None], -1)[..., 0]
    c2 = np.where(w2 > 0, c2, c1)
    vclass = np.stack([c1, c2, (w2 * 255).round()], -1).astype(np.uint8)
    Image.fromarray(vclass, "RGB").save(os.path.join(args.out, "vertex_class.png"))

    wdir = os.path.join(args.out, "weights")
    os.makedirs(wdir, exist_ok=True)
    layers = []
    for i, c in enumerate(CLASS_ORDER):
        if weights[..., i].max() > 0:
            Image.fromarray((weights[..., i] * 255).round().astype(np.uint8)).save(os.path.join(wdir, f"{c}.png"))
            layers.append(c)

    info = {"vertex_class": "vertex_class.png", "vertex_class_encoding": "R=class, G=second class, B=second weight*255", "class_order": CLASS_ORDER, "weight_maps": {c: f"weights/{c}.png" for c in layers}}
    if args.materials:
        n = len(LAYER_ORDER)
        strip = np.zeros((MAT_PX * n, MAT_PX, 3), dtype=np.uint8)
        # Normal (R, G) and height (B) maps in the same layout, so the viewer can light
        # the ground's surface detail (stones, ruts, roots), shape the edges between
        # terrains with it and shift the picture by it. Flat where there is no photo.
        nstrip = np.zeros((NOR_PX * n, NOR_PX, 3), dtype=np.uint8) + np.array([128, 128, 128], np.uint8)
        for i, c in enumerate(LAYER_ORDER):
            ref_cls = WALL_REF.get(c, c)
            ref = class_reference(pure_of.get(ref_cls, []), land)
            if c == "rock" or c in ROCK_ALTS:
                # Mountains are grey stone: take the palette only from UO's grey stone tiles, not the mossy ones.
                gp = []
                for t, _ in pure_of.get("rock", []):
                    a = _UO.land_art(t) if _UO is not None else None
                    if a is None:
                        continue
                    px = a[a[..., 3] > 0][:, :3].astype(float)
                    if ((px.max(-1) - px.min(-1)) / np.maximum(px.max(-1), 1)).mean() < 0.2 and px.max(-1).mean() > 90:
                        gp.append(px)
                if gp:
                    ref = np.concatenate(gp)
            if c in ("wall_bluff", "cliff") and _UO is not None:
                px = []
                for t in BLUFF_TILES:
                    a = _UO.land_art(t)
                    if a is not None:
                        px.append(a[a[..., 3] > 0][:, :3])
                if px:
                    ref = np.concatenate(px)
            p = os.path.join(args.materials, f"{c}.jpg")
            if not os.path.exists(p) and c in MAT_FALLBACK:   # alt/derived materials fall back to their base photo
                p = os.path.join(args.materials, f"{MAT_FALLBACK[c]}.jpg")
            if c == "cliff" and _UO is not None:
                # The original striped bluff art itself, tile by tile (UO's own look), not a photo.
                from uofiles import diamond_to_square
                sq = []
                for t in (0x1A, 0x1B, 0x1C):
                    a = _UO.land_art(t)
                    if a is not None:
                        sq.append(np.array(Image.fromarray(np.asarray(diamond_to_square(a))[..., :3].astype(np.uint8)).resize((MAT_PX // 8, MAT_PX // 8), Image.LANCZOS)))
                if sq:
                    rng = np.random.RandomState(7)
                    im = np.zeros((MAT_PX, MAT_PX, 3), np.float32)
                    for ty in range(8):
                        for tx in range(8):
                            im[ty * 64:(ty + 1) * 64, tx * 64:(tx + 1) * 64] = sq[rng.randint(len(sq))]
                    strip[i * MAT_PX:(i + 1) * MAT_PX] = im.astype(np.uint8)
                    bi = LAYER_ORDER.index("wall_bluff")   # the bluff's wall is the same striped art, hanging down
                    strip[bi * MAT_PX:(bi + 1) * MAT_PX] = im.astype(np.uint8)
                    continue
            if c == "wall_bluff" and _UO is not None:
                continue
            if os.path.exists(p) and c not in UO_ONLY:
                im = np.array(Image.open(p).convert("RGB").resize((MAT_PX, MAT_PX), Image.LANCZOS)).astype(np.float32)
                if ref is not None and args.match_colours:
                    # Match each channel's whole distribution (brightness AND contrast) to
                    # UO's own texmaps for this terrain, so the photo takes Britannia's palette.
                    k = args.match_colours * (BLUFF_MATCH if c in ("wall_bluff", "cliff") else WALL_MATCH if c in WALL_REF else 1.0)
                    if ref.astype(np.float32).std(axis=0).max() < 8:
                        # UO's texture is one flat colour (sea bed): matching its histogram would
                        # flatten the photo too, so only take its average colour.
                        flat = im.reshape(-1, 3).mean(0) + (im - im.reshape(-1, 3).mean(0)) * 0.6
                        im = (1 - k) * im + k * (flat - flat.reshape(-1, 3).mean(0) + ref.mean(0))
                    else:
                        im = (1 - k) * im + k * match_histogram(im, ref)
                sat = SATURATION.get(c, 1.0)
                if sat != 1.0:
                    lum = im @ np.array([0.299, 0.587, 0.114], np.float32)
                    im = lum[..., None] + (im - lum[..., None]) * sat
                if c == "forest":
                    # Forest floor = the meadow left unmown: mostly grass, with some leaf litter.
                    gp = os.path.join(args.materials, "grass.jpg")
                    if os.path.exists(gp):
                        g = np.array(Image.open(gp).convert("RGB").resize((MAT_PX, MAT_PX), Image.LANCZOS)).astype(np.float32)
                        lg = g @ np.array([0.299, 0.587, 0.114], np.float32)
                        g = lg[..., None] + (g - lg[..., None]) * 1.0
                        g2 = np.array(Image.fromarray(np.roll(g, (211, 131), (0, 1)).astype(np.uint8)).crop((0, 0, MAT_PX // 2, MAT_PX // 2)).resize((MAT_PX, MAT_PX), Image.LANCZOS)).astype(np.float32)
                        # long, untrimmed grass: two scales of the same blades, a darker green, only a little leaf litter
                        im = 0.9 * np.roll(g, (97, 53), (0, 1)) + 0.1 * im
                if c in TINT:
                    im = im * np.array(TINT[c], np.float32)
                br = BRIGHT.get(c, 1.0)
                if br != 1.0:
                    im = im * br
                con = CONTRAST.get(c, 1.0)
                if con != 1.0:
                    mean = im.reshape(-1, 3).mean(0)
                    im = mean + (im - mean) * con
                pn = os.path.join(args.materials, f"{c}_nor.jpg")
                ph = os.path.join(args.materials, f"{c}_disp.jpg")
                if os.path.exists(pn) and os.path.exists(ph):
                    nm = np.array(Image.open(pn).convert("RGB").resize((NOR_PX, NOR_PX), Image.LANCZOS))
                    hm = np.array(Image.open(ph).convert("L").resize((NOR_PX, NOR_PX), Image.LANCZOS)).astype(np.float32)
                    lo, mid, hi = np.percentile(hm, [2, 50, 98])
                    hm = np.clip((hm - mid) / max(hi - lo, 1.0) * 0.8 * 255 + 128, 0, 255)
                    nstrip[i * NOR_PX:(i + 1) * NOR_PX, :, 0:2] = nm[..., 0:2]
                    nstrip[i * NOR_PX:(i + 1) * NOR_PX, :, 2] = hm.astype(np.uint8)
            elif ref is not None:
                im = ref_tile(c, pure_of.get(c, []), land)
            else:
                im = np.zeros((MAT_PX, MAT_PX, 3), np.uint8) + np.array(SOLID.get(c, SOLID["unknown"]), np.uint8)
            if False and c == "rock" and _UO is not None and pure_of.get("rock"):
                # Mountains are UO's own grey stone art, tile by tile, not a photo of a mossy cliff.
                from uofiles import diamond_to_square
                def _grey(t):
                    a = _UO.land_art(t)
                    if a is None:
                        return False
                    px = a[a[..., 3] > 0][:, :3].astype(float)
                    mx, mn = px.max(-1), px.min(-1)
                    return ((mx - mn) / np.maximum(mx, 1)).mean() < 0.22 and mx.mean() > 90
                best = [t for t, _ in sorted(pure_of["rock"], key=lambda e: -e[1]) if _grey(t)][:12]
                sq = []
                for t in best:
                    a = _UO.land_art(t)
                    if a is not None:
                        sq.append(np.array(Image.fromarray(np.asarray(diamond_to_square(a))[..., :3].astype(np.uint8)).resize((MAT_PX // 8, MAT_PX // 8), Image.LANCZOS)))
                if sq:
                    rng = np.random.RandomState(11)
                    mo = np.zeros((MAT_PX, MAT_PX, 3), np.float32)
                    for ty in range(8):
                        for tx in range(8):
                            tile = sq[rng.randint(len(sq))]
                            mo[ty * 64:(ty + 1) * 64, tx * 64:(tx + 1) * 64] = tile
                    from PIL import ImageFilter as _IF
                    im = np.array(Image.fromarray(mo.astype(np.uint8)).filter(_IF.GaussianBlur(1.2))).astype(np.float32)
            im8 = Image.fromarray(np.clip(np.asarray(im, np.float32), 0, 255).astype(np.uint8))
            if c not in UO_ONLY and c not in SOLID:
                from PIL import ImageFilter
                im8 = im8.filter(ImageFilter.UnsharpMask(*SHARPEN))
            strip[i * MAT_PX:(i + 1) * MAT_PX] = np.asarray(im8)
        Image.fromarray(strip).save(os.path.join(args.out, "materials.jpg"), quality=92, subsampling=0)
        Image.fromarray(nstrip).save(os.path.join(args.out, "materials_normal.png"), optimize=True)
        params = {}
        for c in LAYER_ORDER:
            tpp, par = MATERIAL_PARAMS.get(c, (2, 0.0))
            if c not in ("paved", "wood_floor", "cliff", "rock"):
                tpp = round(tpp * BIG, 2)
            params[c] = {"tiles_per_photo": tpp, "parallax": par}
            if c in CLASS_ORDER:
                params[c]["wall"] = WALL_OF.get(c, "wall_rock")
                params[c]["fringe"] = int(c in FRINGE)
        # One layer per material; a season later swaps entries here (and nothing else).
        seasons = {"summer": {c: c for c in LAYER_ORDER}}
        info["materials"] = {"file": "materials.jpg", "normals": "materials_normal.png",
                             "layer_px": MAT_PX, "normal_px": NOR_PX, "layers": LAYER_ORDER,
                             "params": params, "seasons": seasons, "priority": PRIORITY}
        src = os.path.join(args.materials, "sources.json")
        if os.path.exists(src):
            info["materials"]["sources"] = json.load(open(src))
        info["type_colors"] = TYPE_COLORS
    return info


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--uo", required=True)
    ap.add_argument("--facet", type=int, default=0)
    ap.add_argument("--region", default=None, help="x,y,w,h in cells; default whole facet")
    ap.add_argument("--out", required=True)
    ap.add_argument("--diffs", action="store_true", help="apply mapdifl/mapdif (off: map file as-is)")
    ap.add_argument("--classes", default=None, help="tile_classes.csv from classify_tiles.py: adds blend maps")
    ap.add_argument("--materials", default=None, help="folder of <class>.jpg textures for the modern look")
    ap.add_argument("--match-colours", type=float, default=1.0,
                    help="0..1, how far to pull each material's average colour to UO's colour for that terrain")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    uo = UOData(args.uo)
    global _UO
    _UO = uo
    ids, zs, diff_count = uo.load_map(args.facet, apply_diffs=args.diffs)
    land = uo.load_land_tiledata()
    fw, fh = MAP_SIZES[args.facet]

    # 1. Whole-facet radar preview (downscaled 4x) for a quick visual check.
    radar = uo.radar_colors()
    prev = radar[ids[::4, ::4]]
    Image.fromarray(prev).convert("RGB").save(os.path.join(args.out, "preview_facet.png"))

    # 2. Region.
    if args.region:
        rx, ry, rw, rh = (int(v) for v in args.region.split(","))
    else:
        rx, ry, rw, rh = 0, 0, fw, fh
    # Vertex grid is one larger: tile (x, y) takes its corners from cells
    # (x, y), (x+1, y), (x+1, y+1), (x, y+1), like the client's stretched land.
    vx1, vy1 = min(rx + rw + 1, fw), min(ry + rh + 1, fh)
    vz = np.zeros((rh + 1, rw + 1), dtype=np.int16)
    sub = zs[ry:vy1, rx:vx1].astype(np.int16)
    vz[: sub.shape[0], : sub.shape[1]] = sub
    if sub.shape[0] < rh + 1:
        vz[sub.shape[0]:, :] = vz[sub.shape[0] - 1, :]
    if sub.shape[1] < rw + 1:
        vz[:, sub.shape[1]:] = vz[:, sub.shape[1] - 1: sub.shape[1]]
    rid = ids[ry:ry + rh, rx:rx + rw]

    # Heightmap: z + 128 scaled to 16 bits (z * 256 + 32768), Unreal-friendly.
    save_r16(os.path.join(args.out, "heightmap_r16.png"), (vz.astype(np.int32) + 128) * 256)
    save_r16(os.path.join(args.out, "tile_ids_r16.png"), rid)

    # 3. Atlas of every land tile id used in the region.
    used, counts = np.unique(rid, return_counts=True)
    slot_of = {int(t): i for i, t in enumerate(used)}
    cols = 32
    rows = (len(used) + cols - 1) // cols
    atlas = np.zeros((rows * TILE_PX, cols * TILE_PX, 4), dtype=np.uint8)
    atlas_tex = np.zeros_like(atlas)
    for i, t in enumerate(used):
        t = int(t)
        cy, cx = divmod(i, cols)
        sl = (slice(cy * TILE_PX, (cy + 1) * TILE_PX), slice(cx * TILE_PX, (cx + 1) * TILE_PX))
        art = uo.land_art(t)
        sq = diamond_to_square(art, TILE_PX) if art is not None else np.full((TILE_PX, TILE_PX, 4), 255, np.uint8)
        atlas[sl] = sq
        tm = uo.texmap(land[t].tex_id) if land[t].tex_id else None
        if tm is not None:
            atlas_tex[sl] = np.array(Image.fromarray(tm).resize((TILE_PX, TILE_PX), Image.BILINEAR))
        else:
            atlas_tex[sl] = sq
    Image.fromarray(atlas).save(os.path.join(args.out, "atlas.png"))
    Image.fromarray(atlas_tex).save(os.path.join(args.out, "atlas_texmap.png"))

    with open(os.path.join(args.out, "tiles.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["tile_id", "hex", "name", "texmap_id", "wet", "impassable", "atlas_slot", "cells"])
        for t, c in zip(used, counts):
            t = int(t)
            lt = land[t]
            w.writerow([t, f"0x{t:04X}", lt.name, lt.tex_id, int(lt.is_wet), int(lt.is_impassable), slot_of[t], int(c)])

    # 4. Compact viewer data: header, heights int8, slot uint16, wet uint8.
    slots = np.vectorize(slot_of.get, otypes=[np.uint16])(rid)
    wet = np.array([land[int(t)].is_wet for t in used], dtype=np.uint8)[slots]
    with open(os.path.join(args.out, "viewer_data.bin"), "wb") as f:
        f.write(struct.pack("<4sIIIIff", b"UOT1", rw, rh, len(used), cols, CELL_METERS, Z_METERS))
        f.write(vz.astype(np.int8).tobytes())
        f.write(slots.astype("<u2").tobytes())
        f.write(wet.tobytes())

    # The web viewer is served from a host that only allows text/image types,
    # so ship the same bytes base64-encoded in JSON as well.
    import base64
    with open(os.path.join(args.out, "viewer_data.bin"), "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    with open(os.path.join(args.out, "viewer_data.json"), "w") as f:
        json.dump({"format": "UOT1", "base64": b64}, f)

    # Slot table for the viewer: tile id, name, flags (1 = wet, 2 = not drawn).
    def slot_flags(t: int) -> int:
        lt = land[t]
        f = 1 if lt.is_wet else 0
        if lt.name.upper() in ("NODRAW", "VOID!!!!!!", "ED") or t in (0x0000, 0x0002):
            f |= 2
        return f

    with open(os.path.join(args.out, "viewer_tiles.json"), "w") as f:
        json.dump([[int(t), land[int(t)].name, slot_flags(int(t))] for t in used], f)

    # 5. Terrain classes per vertex, from the decoded tile corners.
    blend = None
    if args.classes:
        blend = export_blend(args, rid, land)
        # Per slot (same order as viewer_tiles.json): terrain class, kind, corner classes, confidence.
        rows = {int(r["tile_id"]): r for r in csv.DictReader(open(args.classes))}
        cat = []
        for t in used:
            r = rows.get(int(t))
            if r is None:
                cat.append(["unknown", "", "", ""])
            else:
                corners = "|".join(r[k] or r["class"] for k in ("corner_N", "corner_E", "corner_S", "corner_W"))
                cat.append([r["class"], r["kind"], corners, r["confidence"]])
        with open(os.path.join(args.out, "viewer_catalog.json"), "w") as f:
            json.dump(cat, f)

    manifest = {
        "facet": args.facet,
        "facet_size": [fw, fh],
        "region": {"x": rx, "y": ry, "w": rw, "h": rh},
        "cell_meters": CELL_METERS,
        "z_meters": Z_METERS,
        "heightmap": {"file": "heightmap_r16.png", "size": [rw + 1, rh + 1],
                      "encoding": "value = (z + 128) * 256"},
        "tile_ids": {"file": "tile_ids_r16.png", "size": [rw, rh]},
        "atlas": {"file": "atlas.png", "texmap_file": "atlas_texmap.png", "slot_px": TILE_PX,
                  "columns": cols, "slots": len(used)},
        "diffs_applied": bool(args.diffs),
        "diff_blocks": diff_count,
        "z_range": [int(vz.min()), int(vz.max())],
        "source": os.path.abspath(args.uo),
    }
    if blend:
        manifest["blend"] = blend
    with open(os.path.join(args.out, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
