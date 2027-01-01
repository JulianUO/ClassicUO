"""Turn static-hd sprites into the client's CustomArt override folder.

static-hd writes <hex id>.png at --scale times the classic canvas. The client wants
CustomArt/art/static/0x<hex id>.png (a name without 0x is read as decimal), and the
world zooms to 2x at most, so anything above x2 only costs memory.

    python to_customart.py out/bank/grim out/client --from-scale 8 --to-scale 2

Then copy out/client/CustomArt into the UO folder. Needs numpy and Pillow.
"""
import argparse
import os
import re

import numpy as np
from PIL import Image


def downscale(img: Image.Image, factor: int) -> Image.Image:
    px = np.asarray(img.convert("RGBA"), dtype=np.float64)
    h, w = px.shape[0] // factor, px.shape[1] // factor
    alpha = px[..., 3:] / 255.0
    px = np.concatenate([px[..., :3] * alpha, alpha], axis=2)
    px = px.reshape(h, factor, w, factor, 4).mean(axis=(1, 3))
    alpha = px[..., 3:]
    rgb = px[..., :3] / np.maximum(alpha, 1e-6)
    # Hard edges, like the classic art: the client does not premultiply PNG alpha.
    solid = alpha >= 0.5
    out = np.concatenate([np.where(solid, rgb, 0), np.where(solid, 255, 0)], axis=2)
    return Image.fromarray(np.clip(np.rint(out), 0, 255).astype(np.uint8), "RGBA")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sprites", help="a style folder from static_hd.py, e.g. out/bank/grim")
    ap.add_argument("out", help="CustomArt/art/static is created under this folder")
    ap.add_argument("--from-scale", type=int, default=8)
    ap.add_argument("--to-scale", type=int, default=2)
    args = ap.parse_args()

    if args.from_scale % args.to_scale:
        ap.error("--from-scale must be a multiple of --to-scale")
    factor = args.from_scale // args.to_scale

    dest = os.path.join(args.out, "CustomArt", "art", "static")
    os.makedirs(dest, exist_ok=True)
    count = 0
    for name in sorted(os.listdir(args.sprites)):
        m = re.fullmatch(r"([0-9a-f]{4,})\.png", name)  # skips normal/height maps and land_*
        if not m:
            continue
        img = Image.open(os.path.join(args.sprites, name))
        if img.width % args.from_scale or img.height % args.from_scale:
            raise SystemExit(f"{name}: {img.width}x{img.height} is not a multiple of --from-scale")
        downscale(img, factor).save(os.path.join(dest, f"0x{m.group(1).upper()}.png"))
        count += 1
    print(f"{count} sprites -> {dest}")


if __name__ == "__main__":
    main()
