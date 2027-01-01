# SPDX-License-Identifier: BSD-2-Clause
"""Compares a new weapon's head shading with the original's, for each stored facing.

The originals are lit differently in every facing (side views are lighter than front and back). A new piece
must follow that, so the brightness of the new head is set against the donor's head, frame by frame.

    python3 shading.py weapons/lanza-gemela.json --uo <game folder> --base base.json --out shading.png
"""
import argparse
import json

import numpy as np
from PIL import Image

import camera
import design as designs
from uofiles import DIRECTIONS, PEOPLE_ACTIONS, UoFiles
from weapon import Maker, fit_line

LUMA = (0.3, 0.6, 0.1)


def head_luma(base_frame, direction, frame, end, head_length):
    """Brightness of the pixels within head_length of one end of the weapon's axis."""
    pose = base_frame["pole"]
    tip, butt = (camera.matrix(direction) @ np.array(p) for p in pose["xyz"])
    origin = np.array([frame.left, frame.top], float)
    line = fit_line(frame.img, tip - origin, butt - origin)
    scale = line.length / np.linalg.norm(np.subtract(*pose["xyz"]))
    ys, xs = np.nonzero(frame.img[..., 3])
    along, across = line.local(np.stack([xs + 0.5, ys + 0.5], 1))
    from_end = along if end == "tip" else line.length - along
    head = (from_end < head_length * scale) & (from_end > -3) & (np.abs(across) < 8)
    return frame.img[ys[head], xs[head], :3] @ np.array(LUMA)


def crop(frame, centre, size=28):
    cell = np.zeros((size, size, 3), np.uint8)
    cell[...] = (110, 120, 90)
    ys, xs = np.nonzero(frame.img[..., 3])
    x = np.round(xs + frame.left - centre[0] + size / 2).astype(int)
    y = np.round(ys + frame.top - centre[1] + size / 2).astype(int)
    inside = (x >= 0) & (x < size) & (y >= 0) & (y < size)
    cell[y[inside], x[inside]] = frame.img[ys[inside], xs[inside], :3]
    return cell


def report(uo, base, maker):
    """Prints, per facing, the brightness of the original tip and of each new head."""
    length = maker.design["donor"]["head_length"]
    ends = ("butt",) if maker.design.get("mirror") else tuple(maker.design.get("ends", ("tip", "butt")))
    values = [{key: [] for key in ("original",) + ends} for _ in range(DIRECTIONS)]
    for a, action in enumerate(PEOPLE_ACTIONS):
        for d in range(DIRECTIONS):
            for i, old in enumerate(uo.block(maker.anim, a, d)):
                pose = base["actions"][action][i]
                new = maker.frame(action, i, d, old)
                values[d]["original"].extend(head_luma(pose, d, old, "tip", length))
                for end in ends:
                    values[d][end].extend(head_luma(pose, d, new, end, length))
    print("brightness mean/p90 per facing")
    for d, by_key in enumerate(values):
        print(f"  {d}: " + "   ".join(f"{k} {np.mean(v):.0f}/{np.percentile(v, 90):.0f}" for k, v in by_key.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("design")
    parser.add_argument("--uo", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--out", help="image: original tip beside the new butt head, per facing")
    args = parser.parse_args()
    uo = UoFiles(args.uo)
    with open(args.base) as f:
        base = json.load(f)
    design = designs.load(args.design)
    maker = Maker(uo, base, design)
    report(uo, base, maker)

    if args.out:
        rows = []
        for action, i in (("Stand", 0), ("AttackTwohandedJab", 3), ("AttackTwohandedWide", 3)):
            cells = []
            for d in range(DIRECTIONS):
                old = uo.block(maker.anim, PEOPLE_ACTIONS.index(action), d)[i]
                xyz = np.array(base["actions"][action][i]["pole"]["xyz"])
                for end, frame in ((0, old), (1, maker.frame(action, i, d, old))):
                    point = camera.matrix(d) @ xyz[end]
                    inward = camera.matrix(d) @ xyz[1 - end] - point
                    reach = np.linalg.norm(inward)
                    centre = point + inward / reach * min(9, reach / 2)
                    cells.append(np.pad(crop(frame, centre), ((0, 0), (0, 6 if end else 1), (0, 0))))
            rows.append(np.pad(np.concatenate(cells, 1), ((0, 3), (0, 0), (0, 0))))
        sheet = np.concatenate(rows, 0)
        Image.fromarray(sheet).resize((sheet.shape[1] * 8, sheet.shape[0] * 8), Image.NEAREST).save(args.out)


if __name__ == "__main__":
    main()
