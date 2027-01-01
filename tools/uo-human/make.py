# SPDX-License-Identifier: BSD-2-Clause
"""One command from a weapon design to the files that go in the game, plus one sheet to look at.

    python3 make.py weapons/<slug>.json --uo <game folder> --out <folder>

With --sample, only the standing pose, to have the design approved first. Otherwise writes
<out>/<slug>/: uoa-custom/<slug>/ (copy into the game folder), sphere/ (copy into items/custom) and
sheet.png (paperdoll, worn poses and ground item). The body's measurements are cached in <out>/base.json.
"""
import argparse
import json
import os

import numpy as np
from PIL import Image

import base as human
import design as designs
import preview
import shading
from build import build
from uofiles import UoFiles
from weapon import Maker


def sheet(uo, maker, path, animated=True):
    """Paperdoll, standing in the five facings, the two ground items and (if animated) three attacks."""
    body = uo.gump(12)
    doll = preview.blank((body.shape[1] - 90, body.shape[0]), preview.PAPER)
    preview.blit(doll, body, -10, 0)
    preview.blit(doll, maker.gump(), -10, 0)

    poses = [("Stand", 0, d) for d in range(5)]
    attacks = [("AttackTwohandedJab", 3, 2), ("AttackTwohandedWide", 3, 1), ("AttackTwohandedDown", 2, 3)]
    if not animated:
        attacks = []
    rows = [np.concatenate([preview.character(uo, maker, *p) for p in poses], 1),
            np.concatenate([preview.character(uo, maker, *p) for p in attacks]
                           + [preview.blank(((5 - len(attacks)) * preview.CELL[0], preview.CELL[1]))], 1)]
    for k, source in enumerate(maker.design["donor"]["ground"]):
        art = maker.ground(source)
        ys, xs = np.nonzero(art[..., 3])
        part = art[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        preview.blit(rows[1], part, (len(attacks) + k) * preview.CELL[0] + 20, 50)

    left = preview.enlarge(doll, 2)
    right = preview.enlarge(np.concatenate(rows, 0), 2)
    out = Image.new("RGB", (left.width + right.width, max(left.height, right.height)), preview.BG)
    out.paste(left, (0, 0))
    out.paste(right, (left.width, 0))
    out.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("design")
    parser.add_argument("--uo", required=True, help="game folder (read only)")
    parser.add_argument("--out", required=True)
    parser.add_argument("--sample", action="store_true",
                        help="only sheet.png with the gump, the standing pose and the ground item; builds nothing")
    args = parser.parse_args()
    uo = UoFiles(args.uo)
    os.makedirs(args.out, exist_ok=True)
    cache = os.path.join(args.out, "base.json")
    if not os.path.exists(cache):
        with open(cache, "w") as f:
            json.dump(human.build(uo), f, separators=(",", ":"), sort_keys=True)
    with open(cache) as f:
        base = json.load(f)
    slug = os.path.splitext(os.path.basename(args.design))[0]
    out = os.path.join(args.out, slug)
    if args.sample:
        os.makedirs(out, exist_ok=True)
        sheet(uo, Maker(uo, base, designs.load(args.design)), os.path.join(out, "sheet.png"), animated=False)
        print(os.path.join(out, "sheet.png"))
        return
    maker = build(uo, base, args.design, out)
    sheet(uo, maker, os.path.join(out, "sheet.png"))
    shading.report(uo, base, maker)


if __name__ == "__main__":
    main()
