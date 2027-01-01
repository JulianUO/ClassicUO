# SPDX-License-Identifier: BSD-2-Clause
"""Preview images of a new weapon on the human, on the paperdoll and on the ground.

    python3 preview.py --uo <game folder> --base base.json --out <folder> weapons/*.json
"""
import argparse
import json
import os

import numpy as np
from PIL import Image, ImageDraw

from uofiles import PEOPLE_ACTIONS, UoFiles
from weapon import Maker

BG = (78, 92, 62)
PAPER = (150, 128, 96)
CELL = (170, 150)            # width, height of one character cell, anchor at (85, 110)
ANCHOR = (85, 112)


def blank(size, color=BG):
    img = np.zeros((size[1], size[0], 4), np.uint8)
    img[...] = (*color, 255)
    return img


def blit(canvas, img, x, y):
    h, w = img.shape[:2]
    x0, y0 = max(x, 0), max(y, 0)
    x1, y1 = min(x + w, canvas.shape[1]), min(y + h, canvas.shape[0])
    if x1 <= x0 or y1 <= y0:
        return
    part = img[y0 - y:y1 - y, x0 - x:x1 - x]
    solid = part[..., 3] > 0
    canvas[y0:y1, x0:x1][solid] = part[solid]


def character(uo, maker, action, index, direction, body=400):
    cell = blank(CELL)
    a = PEOPLE_ACTIONS.index(action)
    for layer in (body, maker.anim):
        frames = uo.block(layer, a, direction)
        frame = frames[min(index, len(frames) - 1)]
        if layer == maker.anim and maker.design:
            frame = maker.frame(action, min(index, len(frames) - 1), direction, frame)
        if frame.img.size:
            blit(cell, frame.img, ANCHOR[0] + frame.left, ANCHOR[1] + frame.top)
    return cell


def enlarge(img, scale):
    return Image.fromarray(img).convert("RGB").resize((img.shape[1] * scale, img.shape[0] * scale), Image.NEAREST)


def label(img, text, xy=(8, 6)):
    ImageDraw.Draw(img).text(xy, text, fill=(255, 245, 210), font_size=18)


class Original:
    design = None

    def __init__(self, maker):
        self.anim = maker.anim


def poses_sheet(uo, makers, path):
    """One row per design (the original first): the same poses side by side."""
    poses = [("Stand", 0, 0), ("WalkArmed", 2, 1), ("AttackTwohandedJab", 3, 2), ("AttackTwohandedWide", 3, 1),
             ("AttackTwohandedDown", 2, 7 - 4), ("Stand", 0, 4)]
    rows = []
    for name, maker in [("Original", Original(makers[0]))] + [(m.design["name"], m) for m in makers]:
        row = np.concatenate([character(uo, maker, *p) for p in poses], 1)
        img = enlarge(row, 3)
        label(img, name)
        rows.append(img)
    sheet = Image.new("RGB", (rows[0].width, sum(r.height for r in rows)))
    for i, row in enumerate(rows):
        sheet.paste(row, (0, i * row.height))
    sheet.save(path)


def gif(uo, maker, action, path, directions=(0, 1, 2, 3)):
    count = len(uo.block(400, PEOPLE_ACTIONS.index(action), 0))
    frames = [enlarge(np.concatenate([character(uo, maker, action, f, d) for d in directions], 1), 3)
              for f in range(count)]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=120, loop=0)


def paperdoll(uo, makers, path):
    body = uo.gump(12)
    cells = []
    for name, gump in [("Original", uo.gump(50000 + makers[0].anim))] + [(m.design["name"], m.gump()) for m in makers]:
        cell = blank((body.shape[1] - 90, body.shape[0]), PAPER)
        blit(cell, body, -10, 0)
        blit(cell, gump, -10, 0)
        img = enlarge(cell, 3)
        label(img, name, (img.width // 3, 8))
        cells.append(img)
    sheet = Image.new("RGB", (sum(c.width for c in cells), cells[0].height))
    for i, c in enumerate(cells):
        sheet.paste(c, (i * c.width, 0))
    sheet.save(path)


def ground(uo, makers, path):
    items = makers[0].design["donor"]["ground"]
    rows = []
    for name, arts in [("Original", [uo.art(i) for i in items])] + \
                      [(m.design["name"], [m.ground(i) for i in items]) for m in makers]:
        row = blank((2 * 130, 80))
        for k, art in enumerate(arts):
            ys, xs = np.nonzero(art[..., 3])
            part = art[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
            blit(row, part, 130 * k + (130 - part.shape[1]) // 2, (80 - part.shape[0]) // 2 + 8)
        img = enlarge(row, 4)
        label(img, name)
        rows.append(img)
    sheet = Image.new("RGB", (rows[0].width * 2, rows[0].height * ((len(rows) + 1) // 2)), BG)
    for i, row in enumerate(rows):
        sheet.paste(row, ((i % 2) * row.width, (i // 2) * row.height))
    sheet.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--uo", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("designs", nargs="+")
    args = parser.parse_args()
    uo = UoFiles(args.uo)
    with open(args.base) as f:
        base = json.load(f)
    makers = []
    for path in args.designs:
        with open(path) as f:
            makers.append(Maker(uo, base, json.load(f)))
    os.makedirs(args.out, exist_ok=True)
    poses_sheet(uo, makers, os.path.join(args.out, "equipada.png"))
    paperdoll(uo, makers, os.path.join(args.out, "gump.png"))
    ground(uo, makers, os.path.join(args.out, "suelo.png"))
    for path, maker in zip(args.designs, makers):
        stem = os.path.splitext(os.path.basename(path))[0]
        for action, tag in (("AttackTwohandedJab", "estocada"), ("WalkArmed", "caminata")):
            gif(uo, maker, action, os.path.join(args.out, f"{stem}-{tag}.gif"))


if __name__ == "__main__":
    main()
