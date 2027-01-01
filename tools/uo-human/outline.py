# SPDX-License-Identifier: BSD-2-Clause
"""Writes a weapon design from a reference picture: the head's outline and the metal's colour.

The picture shows one weapon, or only its head, on a plain or transparent background, with the tip up or to
the left (--flip otherwise). Only heads that are the same on both sides of the axis can be described.

    python3 outline.py reference.png --name "Lanza X" --out weapons/lanza-x.json [--ends tip] [--head-only]
"""
import argparse
import json

import numpy as np
from PIL import Image

SPEAR_LENGTH = 84.5        # the donor's length in animation pixels


def foreground(path):
    img = np.array(Image.open(path).convert("RGBA")).astype(float)
    if (img[..., 3] < 128).mean() > 0.02:
        mask = img[..., 3] >= 128
    else:
        border = np.concatenate([img[0], img[-1], img[:, 0], img[:, -1]])[:, :3]
        mask = np.linalg.norm(img[..., :3] - np.median(border, 0), axis=-1) > 40
    ys, xs = np.nonzero(mask)
    if len(xs) < 50:
        raise SystemExit("no weapon found: the background must be plain or transparent")
    return np.stack([xs, ys], 1).astype(float), img[ys, xs, :3]


def simplify(points, tolerance):
    """Douglas-Peucker."""
    if len(points) < 3:
        return points
    a, b = points[0], points[-1]
    chord = b - a
    offset = points - a
    distance = np.abs(chord[0] * offset[:, 1] - chord[1] * offset[:, 0]) / max(np.linalg.norm(chord), 1e-9)
    worst = int(distance.argmax())
    if distance[worst] <= tolerance:
        return np.array([a, b])
    return np.concatenate([simplify(points[:worst + 1], tolerance)[:-1], simplify(points[worst:], tolerance)])


def outline(points, head_only, flip, length=None):
    """[[distance from the tip, half width]] in animation pixels, and which of the points are the head."""
    centre = points.mean(0)
    axis = np.linalg.svd(points - centre, full_matrices=False)[2][0]
    if (axis[1] if abs(axis[1]) > abs(axis[0]) * 0.3 else axis[0]) < 0:
        axis = -axis                                   # towards the butt: down or right
    if flip:
        axis = -axis
    normal = np.array([-axis[1], axis[0]])
    along = (points - centre) @ axis
    along -= along.min()
    across = (points - centre) @ normal
    total = along.max() + 1

    bins = 200
    index = np.minimum((along / total * bins).astype(int), bins - 1)
    low, high = np.full(bins, np.nan), np.full(bins, np.nan)
    for i in range(bins):
        if (index == i).any():
            low[i], high[i] = across[index == i].min(), across[index == i].max() + 1
    width = np.nan_to_num((high - low) / 2)

    if head_only:
        end = bins
    else:
        shaft = np.median(width[bins * 2 // 5:bins * 3 // 5])
        wide = np.nonzero(width[:bins * 45 // 100] > shaft * 1.6)[0]
        if len(wide) == 0:
            raise SystemExit("the tip is not wider than the shaft; crop the head and use --head-only")
        end = min(wide[-1] + 4, bins)
    head_length = end / bins * total
    size = length or float(np.clip(head_length / total * SPEAR_LENGTH if not head_only else 18, 13, 30))
    profile = np.stack([(np.arange(end) + 0.5) / bins * total / head_length * size,
                        width[:end] / head_length * size], 1)
    profile = np.concatenate([[[0.0, 0.0]], profile, [[size, 1.0]]])
    profile = simplify(profile, 0.3)
    return np.round(profile, 1).tolist(), along < head_length


def metal(colors):
    """tint and desaturate that give the donor's head the reference's hue at the original's brightness."""
    luma = np.array((0.3, 0.6, 0.1))
    light = colors @ luma
    body = colors[(light > np.percentile(light, 20)) & (light < np.percentile(light, 90))]
    mean = body.mean(0) if len(body) else colors.mean(0)
    hue = np.clip(mean / max(float(mean @ luma), 1.0), 0.75, 1.3)
    # luma-neutral, so the shading stays as bright as the original's in every facing
    return [round(float(v), 2) for v in hue / (hue @ luma)], 1.0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("image")
    parser.add_argument("--name", required=True)
    parser.add_argument("--out", required=True, help="weapons/<slug>.json")
    parser.add_argument("--ends", nargs="+", choices=("tip", "butt"), default=["tip", "butt"])
    parser.add_argument("--head-only", action="store_true", help="the picture holds just the head")
    parser.add_argument("--flip", action="store_true", help="the tip is down or to the right")
    parser.add_argument("--length", type=float, help="head length in animation pixels (13..30)")
    args = parser.parse_args()
    points, colors = foreground(args.image)
    head, is_head = outline(points, args.head_only, args.flip, args.length)
    tint, desaturate = metal(colors[is_head])
    design = {"name": args.name, "ends": args.ends, "head": head, "tint": tint, "desaturate": desaturate}
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(json.dumps(design, ensure_ascii=False) + "\n")
    print(f"{args.out}: head {head[-1][0]} px long, {2 * max(v for _, v in head):.1f} px wide, tint {tint}")


if __name__ == "__main__":
    main()
