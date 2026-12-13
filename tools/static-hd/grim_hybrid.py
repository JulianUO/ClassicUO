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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--detail", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--scale", type=int, default=8)
    ap.add_argument("--gain", type=float, default=1.0)
    ap.add_argument("--sat", type=float, default=0.78)
    ap.add_argument("--contrast", type=float, default=1.18)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for f in sorted(glob.glob(os.path.join(a.base, "*.png"))):
        name = os.path.basename(f)
        if "_" in name:      # maps (_n / _h) are copied, not graded
            continue
        df = os.path.join(a.detail, name)
        if not os.path.exists(df):
            continue
        out = grim(np.array(Image.open(f).convert("RGBA")), np.array(Image.open(df).convert("RGBA")), a.scale,
                   a.gain, a.sat, a.contrast)
        Image.fromarray(out).save(os.path.join(a.out, name))


if __name__ == "__main__":
    main()
