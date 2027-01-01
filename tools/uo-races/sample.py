"""A quick look at races before animating them: standing, five facings, and the paperdoll.

    UO_DIR=... UO_BASE=... python3 sample.py --out muestra.png [--reference image.png] [--against BODY] races/x.json ...

--against puts one of the client's creatures in the first row, to compare with.
"""
import argparse

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import body
import spec as races
import uo

SCALE, W, H = 6, 44, 70
LABEL, STAND = 190, 4
BACK = (72, 76, 68)


def cell(canvas):
    ox, oy = body.ORIGIN.astype(int)
    return Image.fromarray(canvas[oy - H + 6:oy + 6, ox - W // 2:ox + W // 2]).resize((W * SCALE, H * SCALE), Image.NEAREST)


def original(number, group, d):
    canvas = np.zeros((*body.SIZE[::-1], 4), np.uint8)
    ox, oy = body.ORIGIN.astype(int)
    for (x, y), value in uo.anim(number, group, d)[0]["pix"].items():
        canvas[oy + y, ox + x] = (*uo.c16(value), 255)
    return canvas


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True)
    parser.add_argument("--reference")
    parser.add_argument("--against", type=int)
    parser.add_argument("races", nargs="*")
    args = parser.parse_args()
    specs = races.load(args.races)
    rows = []
    if args.against:
        group = 1 if args.against < 200 else (2 if args.against < 400 else STAND)
        rows.append((f"original {args.against}", [original(args.against, group, d) for d in range(5)]))
    for s in specs:
        cells = [body.compose(s, body.ACTIONS[STAND], 0, d, uo.anim(400, STAND, d)[0], s["table"]) for d in range(5)]
        for c in cells:           # the body is still grey: colour it as the client does with the hue
            grey = (c[..., 3] > 0) & (c[..., 0] == c[..., 1]) & (c[..., 1] == c[..., 2])
            c[grey, :3] = s["table"][c[grey, 0] >> 3]
        rows.append((s["name"], cells))
    gumps = [races.paperdoll(s, s["table"]).crop((40, 40, 145, 237)) for s in specs]
    width = LABEL + 5 * W * SCALE
    height = len(rows) * H * SCALE + (197 * 2 if gumps else 0)
    sheet = Image.new("RGB", (width, height), BACK)
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(16)
    for r, (label, cells) in enumerate(rows):
        draw.text((8, r * H * SCALE + H * SCALE // 2), label, (235, 235, 225), font=font)
        for d, c in enumerate(cells):
            picture = cell(c)
            sheet.paste(picture, (LABEL + d * W * SCALE, r * H * SCALE), picture)
    for i, gump in enumerate(gumps):
        picture = gump.resize((gump.width * 2, gump.height * 2), Image.NEAREST)
        sheet.paste(picture, (LABEL + i * picture.width, len(rows) * H * SCALE), picture)
    if args.reference:
        reference = Image.open(args.reference).convert("RGBA")
        reference.thumbnail((LABEL * 3, height))
        wide = Image.new("RGB", (width + reference.width, height), BACK)
        wide.paste(sheet, (reference.width, 0))
        wide.paste(reference, (0, 0), reference)
        sheet = wide
    sheet.save(args.out)


if __name__ == "__main__":
    main()
