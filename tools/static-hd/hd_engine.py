"""Core of the static HD pipeline: low-res UO sprite in, high-res restyled sprite out.

Pure numpy + Pillow. Everything here works on float32 arrays and is deterministic
(the only randomness is seeded value noise), so a sprite always comes out the same.

Stages, shared by every style:
  1. bleed      colour of transparent pixels is filled from the nearest opaque ones,
                so alpha edges never pull in the magenta/black behind the sprite.
  2. split      the sprite is split into a clean *base* (edge-preserving bilateral
                filter: bricks, mortar, glass panes) and a *detail* residual (grain).
  3. upscale    base goes up Nx with bicubic, then is pre-blurred (this erases the
                1 px stair-steps of the 45 deg lines) and re-sharpened with an
                Osher-Rudin shock filter. That gives hard, smooth, vector-like edges
                at any zoom while keeping UO's colours.
  4. restyle    the style decides what is added back: kept detail, synthetic grain,
                posterize + ink, bevel relighting from a height map, ...
  5. alpha      the silhouette is smoothed and anti-aliased at the high resolution.

Rectification (what makes the lines straight): the 45 deg mortar courses of a wall
and the grout of a floor tile are 1 px staircases in the iso art. Before step 2 each
sprite is un-projected into its own plane -- floors become a square, wall faces are
un-sheared column by column (a lossless integer shift) -- so courses are horizontal
and joints vertical. Steps 2-4 run in that plane and the result is projected back at
the high resolution, where the 45 deg lines are exact. Sprites that are neither a
diamond nor a sheared wall (tables, signs, trees...) are processed in screen space.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from PIL import Image

LIGHT = np.array([-0.55, -0.65, 0.52], np.float32)  # from the upper left, like UO's sun
LIGHT /= np.linalg.norm(LIGHT)


# ----------------------------------------------------------------- numpy helpers
def resize_ch(img: np.ndarray, scale: int, resample=Image.BICUBIC) -> np.ndarray:
    h, w = img.shape[:2]
    chans = [
        np.asarray(Image.fromarray(np.ascontiguousarray(img[..., c], dtype=np.float32), mode="F")
                   .resize((w * scale, h * scale), resample), dtype=np.float32)
        for c in range(img.shape[2])
    ]
    return np.stack(chans, -1)


def gblur(a: np.ndarray, sigma: float) -> np.ndarray:
    if sigma <= 0:
        return a
    r = max(1, int(round(sigma * 3)))
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-x * x / (2 * sigma * sigma))
    k /= k.sum()
    out = a
    for ax in (0, 1):
        pad = [(0, 0)] * a.ndim
        pad[ax] = (r, r)
        p = np.pad(out, pad, mode="edge")
        n = out.shape[ax]
        acc = np.zeros_like(out)
        for i, kv in enumerate(k):
            sl = [slice(None)] * a.ndim
            sl[ax] = slice(i, i + n)
            acc += kv * p[tuple(sl)]
        out = acc
    return out


def luma(rgb: np.ndarray) -> np.ndarray:
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def bilateral(img, radius=2, sigma_s=1.3, sigma_r=28.0, iters=2):
    out = img
    h, w = out.shape[:2]
    for _ in range(iters):
        p = np.pad(out, ((radius, radius), (radius, radius), (0, 0)), mode="edge")
        acc = np.zeros_like(out)
        wsum = np.zeros(out.shape[:2] + (1,), np.float32)
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                nb = p[radius + dy:radius + dy + h, radius + dx:radius + dx + w]
                d2 = ((nb - out) ** 2).sum(-1, keepdims=True)
                wt = np.exp(-(dx * dx + dy * dy) / (2 * sigma_s ** 2) - d2 / (6 * sigma_r ** 2))
                acc += wt * nb
                wsum += wt
        out = acc / wsum
    return out


def _minmod(a, b):
    return np.where(a * b > 0, np.where(np.abs(a) < np.abs(b), a, b), 0.0)


def shock(img, iters, sigma, dt=0.25):
    """Osher-Rudin shock filter: turns soft ramps into hard edges, keeps the colours."""
    out = img.copy()
    for _ in range(iters):
        ls = gblur(luma(out), sigma)
        p = np.pad(ls, 1, mode="edge")
        sign = np.sign(p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:] - 4 * ls)
        for c in range(out.shape[2]):
            q = np.pad(out[..., c], 1, mode="edge")
            c0 = q[1:-1, 1:-1]
            gx = _minmod(q[1:-1, 2:] - c0, c0 - q[1:-1, :-2])
            gy = _minmod(q[2:, 1:-1] - c0, c0 - q[:-2, 1:-1])
            out[..., c] -= dt * sign * np.sqrt(gx * gx + gy * gy)
    return out


def value_noise(shape, period, seed):
    rng = np.random.default_rng(seed)
    h, w = shape
    gh, gw = h // period + 3, w // period + 3
    g = rng.standard_normal((gh, gw)).astype(np.float32)
    a = np.asarray(Image.fromarray(g, mode="F").resize((gw * period, gh * period), Image.BICUBIC), np.float32)
    return a[period:period + h, period:period + w]


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


# ------------------------------------------------------------------------ styles
@dataclass
class Style:
    key: str
    label: str
    blurb: str
    preblur: float          # base pre-blur sigma, in source pixels (bigger = rounder, flatter)
    shock_iters: int
    shock_sigma: float      # source px
    denoise: tuple = (2, 1.3, 28.0, 2)   # radius, sigma_s, sigma_r, iterations
    detail_keep: float = 0.5  # fraction of the real (upsampled) detail added back
    grain: float = 0.0        # synthetic grain amplitude, x local detail std
    grain_period: float = 0.4 # grain feature size, source px
    posterize: int = 0        # luminance bands (0 = off)
    ink: float = 0.0          # dark line strength where the base dips (joints, rims)
    saturation: float = 1.0
    warm_shadow: float = 0.0  # cool/warm split toning
    bevel: float = 0.0        # relight strength from the height map
    bevel_blur: float = 0.12  # height smoothing, source px
    ao: float = 0.0
    cel: float = 0.0          # >0: quantise the bevel light into shadow / flat / lit bands (cel shading)
    maps: bool = False        # also write height + normal maps
    sharpen: float = 0.0      # unsharp amount applied last (px radius = 0.09 n)
    alpha_smooth: float = 0.28


STYLES = {
    "crisp": Style(
        "crisp", "A · Nítido clásico",
        "El mismo UO de siempre, pero con bordes duros y suaves a cualquier zoom. Colores originales, sin inventar nada.",
        preblur=0.2, shock_iters=40, shock_sigma=0.14, detail_keep=0.40, grain=0.10, sharpen=0.6),
    "painted": Style(
        "painted", "B · Pintado con tinta",
        "Look ilustrado: ladrillos planos con luz en bandas (cel shading), tinta en juntas y bordes, sombras frías y luces cálidas.",
        preblur=0.30, shock_iters=40, shock_sigma=0.15, detail_keep=0.0, grain=0.0,
        bevel=1.0, bevel_blur=0.10, cel=0.22, ink=0.5, saturation=1.12, warm_shadow=0.12),
    "relief": Style(
        "relief", "C · Relieve HD-2D",
        "Piedra con volumen: bisel, oclusión en juntas y grano fino generado. Exporta height + normal para iluminar con shaders.",
        preblur=0.30, shock_iters=36, shock_sigma=0.15, detail_keep=0.6, grain=0.18, grain_period=0.22,
        bevel=1.6, bevel_blur=0.09, ao=0.7, saturation=1.04, maps=True),
}


# ----------------------------------------------------------------- plane (core)
def plane_hd(filled: np.ndarray, n: int, style: Style, seed: int, light_xy=(-0.55, -0.65)):
    """filled: float32 HxWx3 with no holes. Returns hi-res float rgb and extra maps."""
    r, ss, sr, it = style.denoise
    base = bilateral(filled, r, ss, sr, it)
    # Stained glass: a mosaic of saturated cells. Denoising merges it into white, so keep it raw.
    chroma0 = filled.max(-1) - filled.min(-1)
    busy = np.abs(filled - gblur(filled, 1.0)).sum(-1)
    gl = smoothstep(0.15, 0.6, gblur(smoothstep(40.0, 80.0, chroma0) * smoothstep(30.0, 60.0, gblur(busy, 1.0)), 1.2))
    base = base * (1 - gl[..., None]) + filled * gl[..., None]
    detail = (filled - base) * (1 - gl[..., None])
    img = shock(gblur(resize_ch(base, n), style.preblur * n), style.shock_iters, style.shock_sigma * n)
    hh, ww = img.shape[:2]
    chroma = img.max(-1) - img.min(-1)
    protect = gblur(smoothstep(22.0, 60.0, chroma), 0.12 * n)       # saturated = glass, keep as is
    keep = (1.0 - protect)[..., None]

    if style.detail_keep:
        img = img + resize_ch(detail, n) * style.detail_keep
    if style.grain:
        energy = resize_ch(np.sqrt(gblur((detail ** 2).mean(-1, keepdims=True), 1.5)), n)
        per = max(2, int(round(style.grain_period * n)))
        noise = 0.6 * value_noise((hh, ww), per, seed) + 0.4 * value_noise((hh, ww), per * 2, seed + 1)
        img = img + energy * noise[..., None] * style.grain * 2.4

    maps: dict[str, np.ndarray] = {}
    light = np.array([light_xy[0], light_xy[1], 0.52], np.float32)
    light /= np.linalg.norm(light)
    hmap = gblur(luma(img) / 255.0, style.bevel_blur * n) if (style.bevel or style.ao or style.maps) else None
    lit = img.copy()
    if style.bevel:
        gy, gx = np.gradient(hmap)
        k = style.bevel_blur * n * 5.0
        nrm = np.dstack([-gx * k, -gy * k, np.ones_like(hmap)])
        nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
        lam = (nrm * light).sum(-1)
        if style.cel:
            d = lam - float(light[2])
            band = smoothstep(-0.075, -0.035, d) + smoothstep(0.035, 0.075, d) - 1.0
            shade = 1.0 + style.cel * band
        else:
            shade = 1.0 + style.bevel * (lam - float(light[2])) * 2.0
        lit = lit * shade[..., None]
        maps["normal"] = ((nrm * 0.5 + 0.5) * 255).astype(np.uint8)
    if style.ao:
        cavity = gblur(hmap, 0.55 * n) - hmap
        lit = lit * (1.0 - np.clip(cavity * 7.0, 0, 0.55) * style.ao)[..., None]
    img = lit * keep + img * (1.0 - keep)
    if style.maps:
        maps["height"] = np.clip(hmap * 255, 0, 255).astype(np.uint8)

    if style.posterize:
        lum = luma(img)
        q = np.clip(lum, 1, 254) / 255.0 * style.posterize
        f = np.floor(q)
        img = img * (((f + smoothstep(0.35, 0.65, q - f)) / style.posterize * 255.0) / np.maximum(lum, 1.0))[..., None]
    if style.ink:
        l2 = luma(img)
        sharp = smoothstep(10.0, 38.0, gblur(l2, 0.5 * n) - l2)
        img = img * (1.0 - 0.62 * style.ink * sharp * (1.0 - protect))[..., None]
    if style.saturation != 1.0:
        g = luma(img)[..., None]
        img = g + (img - g) * style.saturation
    if style.warm_shadow:
        t = 1.0 - np.clip(luma(img) / 200.0, 0, 1)
        img[..., 2] += 255 * style.warm_shadow * 0.18 * t
        img[..., 0] += 255 * style.warm_shadow * (0.10 * (1 - t) - 0.10 * t)
    if style.sharpen:
        img = img + (img - gblur(img, 0.09 * n)) * style.sharpen
    return img, maps



CAP_ROWS = (4.5, 7.5)   # source px below a wall's top edge that still count as the cap


def border_dist(size: int) -> np.ndarray:
    i = np.arange(size)
    e = np.minimum(i, size - 1 - i)
    return np.minimum(e[:, None], e[None, :])


def rim_profile(sq: np.ndarray, rings: int = 6, ref=(6, 11)) -> np.ndarray:
    """Mean luminance of each ring of the border, relative to the interior (grout / bevel)."""
    lum = luma(sq)
    s = lum.shape[0]
    d = border_dist(s)
    interior = lum[(d >= ref[0]) & (d < ref[1])].mean()
    return np.array([lum[d == k].mean() / interior for k in range(rings)], np.float32)


def floor_plane(sq: np.ndarray, n: int, style: Style, seed: int, maps: dict) -> np.ndarray:
    """Process a top-down tile; the dark rim is re-drawn as straight bands, not re-synthesised."""
    b = 3
    inner = sq[b:-b, b:-b]
    hi_in, m = plane_hd(inner, n, style, seed, light_xy=(-0.85, -0.07))
    hi = np.pad(hi_in, ((b * n, b * n), (b * n, b * n), (0, 0)), mode="symmetric")
    size = hi.shape[0]
    prof = np.clip(rim_profile(sq), 0.2, 1.1) ** 1.6
    ring = border_dist(size)
    dist = (ring + 0.5) / n                                   # source px from the border
    pos = np.arange(len(prof)) + 0.5
    f = np.interp(dist, np.concatenate([[0.0], pos, [pos[-1] + 2.5]]), np.concatenate([[prof[0]], prof, [1.0]]))
    for k, mp in m.items():
        pad = ((b * n, b * n), (b * n, b * n)) + ((0, 0),) * (mp.ndim - 2)
        maps[k] = np.pad(mp, pad, mode="symmetric")
    return hi * f[..., None]


# ------------------------------------------------------------- sprite geometry
def bleed_colors(rgb: np.ndarray, opaque: np.ndarray) -> np.ndarray:
    out, m = rgb.copy(), opaque.copy()
    for _ in range(8):
        w = m.astype(np.float32)[..., None]
        den = gblur(w, 1.0)
        est = gblur(out * w, 1.0) / np.maximum(den, 1e-4)
        out = np.where(m[..., None], out, est)
        m = m | (den[..., 0] > 1e-3)
    return out


def diamond_mask(size: int = 44) -> np.ndarray:
    m = np.zeros((size, size), bool)
    half = size // 2
    for y in range(half):
        m[y, half - 1 - y:half + 1 + y] = True
    for y in range(half, size):
        k = y - half
        m[y, k:size - k] = True
    return m


def classify(opaque: np.ndarray):
    """-> ('floor', None) | ('wall', runs) | ('generic', None).

    A wall sprite's bottom edge is a polyline of exact 45 deg segments; each segment is
    one face (the long one is the wall face, the short one its end).
    """
    if opaque.shape == (44, 44) and (opaque == diamond_mask()).mean() > 0.985:
        return "floor", None
    cols = np.where(opaque.any(0))[0]
    if cols.size < 8 or cols[-1] - cols[0] + 1 != cols.size:
        return "generic", None
    bot = np.array([opaque.shape[0] - 1 - np.argmax(opaque[::-1, x]) for x in cols])
    d = np.diff(bot)
    if np.count_nonzero(np.abs(d) > 1) > 0 or np.count_nonzero(d == 0) > 2:
        return "generic", None
    sl = np.zeros(cols.size, int)
    for i in range(cols.size):
        a = d[i - 1] if i > 0 else 0
        b = d[i] if i < d.size else 0
        sl[i] = a if a != 0 else (b if b != 0 else (sl[i - 1] if i else 1))
    runs, start = [], 0
    for i in range(1, cols.size + 1):
        if i == cols.size or sl[i] != sl[start]:
            runs.append((int(cols[start]), int(cols[i - 1]) + 1, int(sl[start])))
            start = i
    return "wall", runs


def run_to_plane(img: np.ndarray, x0: int, x1: int, s: int) -> np.ndarray:
    """Un-shear columns [x0, x1) so the 45 deg edge becomes horizontal."""
    h = img.shape[0]
    w = x1 - x0
    sub = np.pad(img[:, x0:x1], ((w, w), (0, 0), (0, 0)), mode="edge")
    out_h = h + w - 1
    off = (w - 1) if s > 0 else 0
    rows = np.arange(out_h)[:, None] + (s * np.arange(w))[None, :] - off + w
    return sub[rows, np.broadcast_to(np.arange(w)[None, :], rows.shape)]


def plane_to_run(plane_hi: np.ndarray, h: int, w: int, s: int, n: int) -> np.ndarray:
    """Re-shear a hi-res plane back to a (h*n, w*n) screen strip, exact 45 deg at n x."""
    wh = w * n
    off = (w - 1) * n if s > 0 else 0
    # plane row for screen row y at hi column x:  y - s*(x - n/2) + off  (inverse of run_to_plane at n=1)
    rows = np.arange(h * n)[:, None] - (s * (np.arange(wh) - n // 2))[None, :] + off
    rows = np.clip(rows, 0, plane_hi.shape[0] - 1)
    return plane_hi[rows, np.broadcast_to(np.arange(wh)[None, :], rows.shape)]


def square_from_diamond(img: np.ndarray, size: int = 44) -> np.ndarray:
    """Bilinear top-down square (rows = v, cols = u) from a 44x44 diamond."""
    t = (np.arange(size) + 0.5) / size
    u, v = np.meshgrid(t, t)
    return _bilinear(img, 22 + 22 * (u - v) - 0.5, 22 * (u + v) - 0.5)


def _bilinear(img, px, py, swap=False):
    h, w = img.shape[:2]
    x0 = np.clip(np.floor(px).astype(int), 0, w - 1)
    y0 = np.clip(np.floor(py).astype(int), 0, h - 1)
    x1, y1 = np.clip(x0 + 1, 0, w - 1), np.clip(y0 + 1, 0, h - 1)
    fx = np.clip(px - x0, 0, 1)[..., None]
    fy = np.clip(py - y0, 0, 1)[..., None]
    top = img[y0, x0] * (1 - fx) + img[y0, x1] * fx
    bot = img[y1, x0] * (1 - fx) + img[y1, x1] * fx
    return (top * (1 - fy) + bot * fy).astype(np.float32)


def hd_alpha(opaque: np.ndarray, n: int, smooth: float) -> np.ndarray:
    a = resize_ch(opaque.astype(np.float32)[..., None], n)[..., 0]
    a = gblur(a, smooth * n)
    return np.clip((a - 0.5) * n * 0.45 + 0.5, 0, 1)


def diamond_alpha(n: int) -> np.ndarray:
    size = 44 * n
    xs = np.arange(size) + 0.5
    X, Y = np.meshgrid(xs, xs)
    d = 22 * n - (np.abs(X - 22 * n) + np.abs(Y - 22 * n))     # >0 inside, 45 deg edges
    return np.clip(d * 0.7071 + 0.5, 0, 1)


# --------------------------------------------------------------------- pipeline
def process(rgba: np.ndarray, n: int, style: Style, seed: int = 1) -> dict:
    """rgba uint8 HxWx4 -> dict(rgba=uint8 HNxWNx4, kind=str, height=?, normal=?) """
    rgb = rgba[..., :3].astype(np.float32)
    opaque = rgba[..., 3] > 0
    filled = bleed_colors(rgb, opaque)
    h, w = opaque.shape
    kind, runs = classify(opaque)
    maps: dict[str, np.ndarray] = {}

    if kind == "floor":
        sq = square_from_diamond(filled)
        size = 44 * n
        hi = floor_plane(sq, n, style, seed, maps)
        xs = (np.arange(size) + 0.5) / n
        X, Y = np.meshgrid(xs, xs)
        u = np.clip((Y + (X - 22)) / 44.0, 0, 1) * size - 0.5
        v = np.clip((Y - (X - 22)) / 44.0, 0, 1) * size - 0.5
        img = _bilinear(hi, u, v)
        for k in list(maps):
            mp = maps[k]
            maps[k] = np.clip(_bilinear(mp.reshape(mp.shape[0], mp.shape[1], -1).astype(np.float32), u, v), 0, 255).astype(np.uint8).reshape((size, size) + mp.shape[2:])
        alpha = diamond_alpha(n)
    elif kind == "wall":
        img = np.zeros((h * n, w * n, 3), np.float32)
        for x0, x1, s in runs:
            plane = run_to_plane(filled, x0, x1, s)
            wrap = 10 if x1 - x0 >= 16 else 0   # long faces repeat piece to piece: wrap, so seams match
            if wrap:
                plane = np.pad(plane, ((0, 0), (wrap, wrap), (0, 0)), mode="wrap")
            hi, m = plane_hd(plane, n, style, seed)
            if wrap:
                hi = hi[:, wrap * n:-wrap * n]
                m = {k: mp[:, wrap * n:-wrap * n] for k, mp in m.items()}
            strip = plane_to_run(hi, h, x1 - x0, s, n)
            img[:, x0 * n:x1 * n] = strip
            for k, mp in m.items():
                if k not in maps:
                    maps[k] = np.zeros((h * n, w * n) + mp.shape[2:], np.uint8)
                maps[k][:, x0 * n:x1 * n] = plane_to_run(mp, h, x1 - x0, s, n)
        alpha = hd_alpha(opaque, n, style.alpha_smooth)
        # The cap (top surface of the wall) is a different plane: keep it in screen space.
        scr, scr_maps = plane_hd(filled, n, style, seed)
        solid = alpha > 0.5
        top = np.where(solid.any(0), solid.argmax(0), 0)
        depth = np.arange(h * n)[:, None] - top[None, :]
        cap = (1.0 - smoothstep(CAP_ROWS[0] * n, CAP_ROWS[1] * n, depth))[..., None]
        img = scr * cap + img * (1.0 - cap)
        for k, mp in scr_maps.items():
            c = cap.reshape(cap.shape[:2] + (1,) * (mp.ndim - 2))
            maps[k] = (mp * c + maps[k] * (1.0 - c)).astype(np.uint8)
    else:
        img, m = plane_hd(filled, n, style, seed)
        maps = m
        alpha = hd_alpha(opaque, n, style.alpha_smooth)

    out = np.dstack([np.clip(img, 0, 255), alpha * 255]).astype(np.uint8)
    out[alpha < 1 / 255.0, :3] = 0
    res = {"rgba": out, "kind": kind}
    res.update(maps)
    return res
