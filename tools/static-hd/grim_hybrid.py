#!/usr/bin/env python3
"""Style D "grim": gritty hand-painted look (Diablo 3 mood) from two existing outputs.

  structure + colour  <- a classic-pipeline sprite (default: relief), so UO's colours and
                         the seamless tiling are kept
  fine grit           <- the high frequencies of a neural upscale (Real-ESRGAN x4plus),
                         which only adds texture, never shapes or colour
  grade               <- desaturate, S-curve, dirty shadows, edge wear

  python grim_hybrid.py --base out/bank/relief --detail out/bank/ai_plus --out out/bank/grim
"""

from __future__ import annotations

import argparse
import glob
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hd_engine as E  # noqa: E402


def wood(img: np.ndarray, ref: np.ndarray, n: int) -> np.ndarray:
    """Door posts and beams: brown ramp, long vertical grain, pores and dark edges."""
    r, g, b = ref[..., 0], ref[..., 1], ref[..., 2]
    chroma = ref.max(-1) - ref.min(-1)
    m = E.smoothstep(58.0, 80.0, chroma) * (r > g).astype(np.float32) * (g > b - 4).astype(np.float32)
    m = E.gblur(m, 0.08 * n)
    if m.max() < 0.05:
        return img
    h, w = m.shape
    rng_seed = 7
    long_ = E.value_noise((h, w), max(2, int(0.5 * n)), rng_seed)           # period ~ wood strip width
    streak = np.asarray(Image.fromarray(np.random.default_rng(rng_seed).standard_normal((h // (6 * n) + 3, w // max(1, n // 2) + 3)).astype(np.float32), mode="F")
                        .resize((w + 3 * max(1, n // 2), h + 18 * n), Image.BICUBIC), np.float32)[:h, :w]
    pores = E.value_noise((h, w), max(2, n // 3), 11)
    lum = E.luma(img)
    t = np.clip(lum / 190.0, 0, 1)
    ramp_dark, ramp_mid, ramp_lit = np.array([46, 27, 15]), np.array([118, 74, 42]), np.array([196, 138, 86])
    col = np.where(t[..., None] < 0.5, ramp_dark + (ramp_mid - ramp_dark) * (t[..., None] * 2),
                   ramp_mid + (ramp_lit - ramp_mid) * ((t[..., None] - 0.5) * 2))
    col = col * (1.0 + 0.20 * streak[..., None] + 0.08 * long_[..., None])
    col = col * (1.0 - 0.35 * np.clip(pores - 0.9, 0, 1)[..., None])           # pores / knots
    edge = np.clip(E.gblur(m, 0.5 * n) - m, 0, 1)[..., None]                    # darker where the beam meets the stone
    col = col * (1.0 - 0.8 * edge)
    return img * (1 - m[..., None]) + col * m[..., None]


def grim(base: np.ndarray, detail: np.ndarray, n: int, gain=1.0, sat=0.78, contrast=1.18, wear=0.5) -> np.ndarray:
    a = base[..., 3:4].astype(np.float32) / 255.0
    c = base[..., :3].astype(np.float32)
    d = detail[..., :3].astype(np.float32)
    # 1. grit: high-pass of the AI result, tamed where it is large (no new shapes)
    hf = d - E.gblur(d, 0.22 * n)
    hf = np.tanh(hf / 28.0) * 28.0
    lum = E.luma(c)[..., None]
    hf = hf * (0.55 + 0.9 * np.clip(lum / 160.0, 0, 1))      # grit shows in the lit stone, less in the joints
    img = c + hf * gain
    img = wood(img, c, n)
    # 2. grade
    g = E.luma(img)[..., None]
    img = g + (img - g) * sat
    img = 128 + (img - 128) * contrast
    shade = 1.0 - np.clip((150 - g) / 150.0, 0, 1) * 0.28     # dirty, heavier shadows
    img = img * shade
    # cool-brown shadows, warm-grey lights
    t = np.clip(g / 200.0, 0, 1)
    img[..., 0] += (1 - t[..., 0]) * -6 + t[..., 0] * 5
    img[..., 2] += (1 - t[..., 0]) * 7 + t[..., 0] * -5
    # 3. edge wear: light chips where the stone turns toward the light, grime where it recesses
    gl = E.gblur(g[..., 0], 0.6 * n)
    cav = np.clip((gl - g[..., 0]) / 40.0, 0, 1)[..., None]
    img = img * (1 - cav * 0.25 * wear)
    return np.dstack([np.clip(img, 0, 255), a[..., 0] * 255]).astype(np.uint8)


def seamless(tex: np.ndarray) -> np.ndarray:
    """Make a texture tile without a visible seam: cross-fade it with a half-shifted copy."""
    h, w = tex.shape[:2]
    wy = 1 - np.abs(np.linspace(-1, 1, h))[:, None, None]
    wx = 1 - np.abs(np.linspace(-1, 1, w))[None, :, None]
    wgt = np.clip(wy * wx * 1.0, 0, 1) ** 0.7
    shifted = np.roll(tex, (h // 2, w // 2), (0, 1))
    return tex * wgt + shifted * (1 - wgt)


def ai_pass_tiled(net, tex: np.ndarray) -> np.ndarray:
    """4x with a neural net on a 3x3 mosaic (so the edges see their wrap-around neighbours), centre cropped."""
    from ai_upscale import up4
    h, w = tex.shape[:2]
    mos = np.tile(tex, (3, 3, 1))
    up = up4(net, mos)
    return up[h * 4:h * 8, w * 4:w * 8]


def floor_ai(net, src: np.ndarray, n: int, grout: float) -> np.ndarray:
    """Clean paver for a floor/roof diamond: one seamless, matte AI-detailed stone texture over the
    whole tile, a soft bevel (light on the upper-left edges, dark on the lower-right) and thin grout.
    No specular glints: highlights are clamped and the contrast stays at the original's."""
    opaque = src[..., 3] > 0
    filled = E.bleed_colors(src[..., :3].astype(np.float32), opaque)
    sq = E.square_from_diamond(filled)
    inner = sq[3:-3, 3:-3]
    inner = E.bilateral(inner.astype(np.float32), 2, 1.4, 22.0, 2)        # the source dither becomes hatching in the net otherwise
    tex = seamless(inner).clip(0, 255).astype(np.uint8)
    t1 = ai_pass_tiled(net, tex)                                    # 38 -> 152, one pass: no hallucinated streaks
    side = inner.shape[0] * n
    fine = np.asarray(Image.fromarray(t1).resize((side, side), Image.BICUBIC)).astype(np.float32)
    fine = E.gblur(fine, 0.12 * n)                                   # matte, no glittery micro-contrast
    mu, sd = inner.reshape(-1, 3).mean(0), inner.reshape(-1, 3).std(0)
    mf, sf = fine.reshape(-1, 3).mean(0), fine.reshape(-1, 3).std(0)
    fine = (fine - mf) * np.clip(sd / np.maximum(sf, 1e-3) * 0.95, 0.3, 1.5) + mu
    hi = (mu + 1.5 * sd).mean()                                      # clamp bright flecks
    lum = E.luma(fine)[..., None]
    fine = np.where(lum > hi, fine * (hi + (lum - hi) * 0.25) / np.maximum(lum, 1), fine)
    size = 44 * n
    full = np.tile(fine, (2, 2, 1))[:size, :size]
    d = (E.border_dist(size) + 0.5) / n                              # source px to the tile border
    prof = np.clip(E.rim_profile(sq), 0.2, 1.1) ** 1.6
    prof = 1.0 - (1.0 - prof) * grout
    f = np.interp(d * 1.7, np.concatenate([[0.0], np.arange(len(prof)) + 0.5, [len(prof) + 1.0]]), np.concatenate([[prof[0]], prof, [1.0]]))  # narrower, crisper grout
    # bevel: the band just inside the grout is lit on the upper-left sides, shaded on the lower-right
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    band = np.exp(-((d - 1.5) / 0.8) ** 2)
    top_left = np.minimum(yy, xx) < np.minimum(size - 1 - yy, size - 1 - xx)
    full = full * f[..., None] * (1.0 + band[..., None] * np.where(top_left, 0.07, -0.10)[..., None])
    xs = (np.arange(size) + 0.5) / n
    X, Y = np.meshgrid(xs, xs)
    u = np.clip((Y + (X - 22)) / 44.0, 0, 1) * size - 0.5
    v = np.clip((Y - (X - 22)) / 44.0, 0, 1) * size - 0.5
    img = E._bilinear(full.astype(np.float32), u, v)
    alpha = E.diamond_alpha(n)
    return np.dstack([np.clip(img, 0, 255), alpha * 255]).astype(np.uint8)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--detail", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--scale", type=int, default=8)
    ap.add_argument("--gain", type=float, default=1.0)
    ap.add_argument("--sat", type=float, default=0.78)
    ap.add_argument("--contrast", type=float, default=1.18)
    ap.add_argument("--src", default="", help="source sprites (out/bank/src): enables the AI floor fill")
    ap.add_argument("--weights", default="", help="RealESRGAN_x4plus.pth for the floor fill")
    ap.add_argument("--grout", type=float, default=0.55, help="0 = texture edge to edge, 1 = full original grout")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    net = None
    if a.src and a.weights:
        import torch
        from ai_upscale import load_model
        torch.set_num_threads(os.cpu_count() or 4)
        net = load_model(a.weights, 23)
    for f in sorted(glob.glob(os.path.join(a.base, "*.png"))):
        name = os.path.basename(f)
        if "_" in name:      # maps (_n / _h) are copied, not graded
            continue
        df = os.path.join(a.detail, name)
        if not os.path.exists(df):
            continue
        base = np.array(Image.open(f).convert("RGBA"))
        detail = np.array(Image.open(df).convert("RGBA"))
        gain = a.gain
        sp = os.path.join(a.src, name) if a.src else ""
        if net is not None and os.path.exists(sp):
            src = np.array(Image.open(sp).convert("RGBA"))
            if E.classify(src[..., 3] > 0)[0] == "floor":
                base = detail = floor_ai(net, src, a.scale, a.grout)
                gain = 0.0                       # the AI already supplied the grit
        out = grim(base, detail, a.scale, gain, a.sat, a.contrast)
        Image.fromarray(out).save(os.path.join(a.out, name))


if __name__ == "__main__":
    main()
