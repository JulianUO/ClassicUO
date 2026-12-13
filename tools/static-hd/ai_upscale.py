#!/usr/bin/env python3
"""Neural alternative to hd_engine: Real-ESRGAN upscaling of UO static sprites.

Same input/output layout as static_hd.py (writes <out>/<style>/<id>.png at --scale x the
source canvas), so export_statics.py --hd and the viewer work unchanged. Needs torch
and a Real-ESRGAN weights file (RealESRGAN_x4plus_anime_6B.pth or RealESRGAN_x4plus.pth).

  python ai_upscale.py --src out/bank/src --weights RealESRGAN_x4plus_anime_6B.pth \
      --blocks 6 --out out/bank/ai --scale 8
"""

from __future__ import annotations

import argparse
import glob
import os
import sys
import time

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hd_engine as E  # noqa: E402  (alpha + colour bleeding are shared with the classic pipeline)


class ResidualDenseBlock(nn.Module):
    def __init__(self, nf=64, gc=32):
        super().__init__()
        self.conv1 = nn.Conv2d(nf, gc, 3, 1, 1)
        self.conv2 = nn.Conv2d(nf + gc, gc, 3, 1, 1)
        self.conv3 = nn.Conv2d(nf + 2 * gc, gc, 3, 1, 1)
        self.conv4 = nn.Conv2d(nf + 3 * gc, gc, 3, 1, 1)
        self.conv5 = nn.Conv2d(nf + 4 * gc, nf, 3, 1, 1)
        self.act = nn.LeakyReLU(0.2, True)

    def forward(self, x):
        x1 = self.act(self.conv1(x))
        x2 = self.act(self.conv2(torch.cat((x, x1), 1)))
        x3 = self.act(self.conv3(torch.cat((x, x1, x2), 1)))
        x4 = self.act(self.conv4(torch.cat((x, x1, x2, x3), 1)))
        return self.conv5(torch.cat((x, x1, x2, x3, x4), 1)) * 0.2 + x


class RRDB(nn.Module):
    def __init__(self, nf, gc=32):
        super().__init__()
        self.rdb1, self.rdb2, self.rdb3 = (ResidualDenseBlock(nf, gc) for _ in range(3))

    def forward(self, x):
        return self.rdb3(self.rdb2(self.rdb1(x))) * 0.2 + x


class RRDBNet(nn.Module):
    """Real-ESRGAN x4 generator."""

    def __init__(self, nb=23, nf=64, gc=32):
        super().__init__()
        self.conv_first = nn.Conv2d(3, nf, 3, 1, 1)
        self.body = nn.Sequential(*[RRDB(nf, gc) for _ in range(nb)])
        self.conv_body = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_up1 = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_up2 = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_hr = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_last = nn.Conv2d(nf, 3, 3, 1, 1)
        self.act = nn.LeakyReLU(0.2, True)

    def forward(self, x):
        feat = self.conv_first(x)
        feat = feat + self.conv_body(self.body(feat))
        feat = self.act(self.conv_up1(F.interpolate(feat, scale_factor=2, mode="nearest")))
        feat = self.act(self.conv_up2(F.interpolate(feat, scale_factor=2, mode="nearest")))
        return self.conv_last(self.act(self.conv_hr(feat)))


def load_model(path: str, blocks: int) -> RRDBNet:
    net = RRDBNet(nb=blocks)
    sd = torch.load(path, map_location="cpu", weights_only=True)
    net.load_state_dict(sd.get("params_ema", sd.get("params", sd)), strict=True)
    return net.eval()


@torch.no_grad()
def up4(net: RRDBNet, rgb: np.ndarray, tile: int = 160) -> np.ndarray:
    """uint8 HxWx3 -> uint8 4H x 4W x 3, in tiles with overlap so big sprites fit in memory."""
    h, w = rgb.shape[:2]
    x = torch.from_numpy(rgb.astype(np.float32) / 255.0).permute(2, 0, 1)[None]
    out = torch.zeros(1, 3, h * 4, w * 4)
    pad = 10
    for y0 in range(0, h, tile):
        for x0 in range(0, w, tile):
            ya, xa = max(y0 - pad, 0), max(x0 - pad, 0)
            yb, xb = min(y0 + tile + pad, h), min(x0 + tile + pad, w)
            o = net(x[:, :, ya:yb, xa:xb])
            ys, xs = (y0 - ya) * 4, (x0 - xa) * 4
            hh, ww = min(tile, h - y0) * 4, min(tile, w - x0) * 4
            out[:, :, y0 * 4:y0 * 4 + hh, x0 * 4:x0 * 4 + ww] = o[:, :, ys:ys + hh, xs:xs + ww]
    return (out[0].permute(1, 2, 0).clamp(0, 1).numpy() * 255 + 0.5).astype(np.uint8)


def upscale_sprite(net, rgba: np.ndarray, scale: int) -> np.ndarray:
    opaque = rgba[..., 3] > 0
    filled = E.bleed_colors(rgba[..., :3].astype(np.float32), opaque).clip(0, 255).astype(np.uint8)
    cur, done = filled, 1
    while done < scale:                       # 4x per pass; 8x = two passes, then resample down from 16x
        cur = up4(net, cur)
        done *= 4
    if done != scale:
        cur = np.asarray(Image.fromarray(cur).resize((rgba.shape[1] * scale, rgba.shape[0] * scale), Image.LANCZOS))
    alpha = E.hd_alpha(opaque, scale, 0.28)
    out = np.dstack([cur, (alpha * 255).astype(np.uint8)])
    out[alpha < 1 / 255.0, :3] = 0
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="folder of source sprites (<id>.png) written by static_hd.py run")
    ap.add_argument("--weights", required=True)
    ap.add_argument("--blocks", type=int, default=6, help="6 for the anime_6B model, 23 for x4plus")
    ap.add_argument("--scale", type=int, default=8)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    torch.set_num_threads(os.cpu_count() or 4)
    net = load_model(a.weights, a.blocks)
    os.makedirs(a.out, exist_ok=True)
    only = {int(t, 0) for t in a.only.split(",") if t.strip()}
    files = sorted(glob.glob(os.path.join(a.src, "*.png")))
    t0 = time.time()
    for i, f in enumerate(files):
        gid = os.path.splitext(os.path.basename(f))[0]
        if only and int(gid, 16) not in only:
            continue
        res = upscale_sprite(net, np.array(Image.open(f).convert("RGBA")), a.scale)
        Image.fromarray(res).save(os.path.join(a.out, gid + ".png"))
        print(f"[{i + 1}/{len(files)}] {gid} {time.time() - t0:5.0f}s", flush=True)


if __name__ == "__main__":
    main()
