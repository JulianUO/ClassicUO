#!/usr/bin/env python3
"""Free numbers for a new mount, and the mount beside the game's one it copies.

    python3 pipeline/montura_ver.py libre --uo "<UO folder>"
    python3 pipeline/montura_ver.py muestra creatures/<name> --uo "<UO folder>" [--ref image.png]
    python3 pipeline/montura_ver.py prueba  creatures/<name> --uo "<UO folder>"

"libre" prints a body and an item id nothing uses. The other two run pipeline/run.py
first. "muestra" writes build/muestra.png (standing, the five
stored facings, with the original's outline over the new one) and prints the numbers
to correct by. "prueba", once the sample is approved, writes build/acciones.gif and
build/con-jinete.gif and checks every action against the original's.

The game's art is read into build/ (git-ignored), never into the repository.
Needs numpy and Pillow.
"""

import argparse
import json
import math
import re
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

PIPELINE = Path(__file__).resolve().parent
TOOL = PIPELINE.parent
BG = (111, 110, 92)
CELL, ANCHOR = (100, 120), (50, 98)
ACTIONS = ["Walk", "Run", "Stand", "Eat", "Unknown", "Attack1", "Attack2", "Attack3", "Die1", "Fidget1", "Fidget2",
           "LieDown", "Die2"]
WALK, RUN, STAND = 0, 1, 2
RIDER = (400, 529, 477, 527, 545, 928)  # a man and some of the game's armour
RIDING = {WALK: 23, RUN: 24, STAND: 25}  # OnmountRideSlow, OnmountRideFast, OnmountStand


def commented_json(path):
    return json.loads(re.sub(r"(?m)^\s*//.*$", "", path.read_text(encoding="utf-8")))


def frames(vd, action, facing):
    """[(RGBA image, left, top)] of one action and facing; left and top are from the anchor."""
    data = vd if isinstance(vd, bytes) else Path(vd).read_bytes()
    at, length, _ = struct.unpack_from("<iii", data, 4 + (action * 5 + facing) * 12)
    if at <= 0 or length <= 0:
        return []
    block = data[at:at + length]
    palette = struct.unpack_from("<256H", block, 0)
    out = []
    for start in struct.unpack_from(f"<{struct.unpack_from('<i', block, 512)[0]}i", block, 516):
        p = 512 + start
        cx, cy, width, height = struct.unpack_from("<4h", block, p)
        p += 8
        image = np.zeros((height, width, 4), np.uint8)
        while True:
            header = struct.unpack_from("<I", block, p)[0]
            p += 4
            if header == 0x7FFF7FFF:
                break
            run, y, x = header & 0xFFF, (header >> 12) & 0x3FF, (header >> 22) & 0x3FF
            x += cx - (1024 if x & 512 else 0)
            y += cy + height - (1024 if y & 512 else 0)
            for i in range(run):
                c = palette[block[p + i]]
                image[y, x + i] = (((c >> 10) & 31) * 255 // 31, ((c >> 5) & 31) * 255 // 31, (c & 31) * 255 // 31, 255)
            p += run
        out.append((image, -cx, -(height + cy)))
    return out


def paste(canvas, frame, x, y):
    image, left, top = frame
    if image.size:
        piece = Image.fromarray(image, "RGBA")
        canvas.paste(piece, (x + left, y + top), piece)


def mask(frame, size=(260, 220), anchor=(130, 160)):
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    paste(canvas, frame, *anchor)
    return np.array(canvas)[..., 3] > 0


def overlap(a, b):
    return (a & b).sum() / max(1, (a | b).sum())


def inner(m):
    i = np.zeros_like(m)
    i[1:-1, 1:-1] = m[1:-1, 1:-1] & m[:-2, 1:-1] & m[2:, 1:-1] & m[1:-1, :-2] & m[1:-1, 2:]
    return i


def levels(vd):
    """Brightness of the darkest 5%, the middle and the lightest 5% inside the standing silhouettes."""
    values = []
    for d in range(5):
        image = frames(vd, STAND, d)[0][0]
        m = image[..., 3] > 0
        values += list((image[..., :3] @ [0.299, 0.587, 0.114])[inner(m)])
    values.sort()
    return [int(round(values[int(q * (len(values) - 1))])) for q in (0.05, 0.5, 0.95)]


def better_shift(original, new):
    """[x, y, z] to add to the family's "shift" so that the silhouettes meet, from the best
    whole-pixel move in each facing."""
    rows, moves, gain = [], [], 0.0
    for d in range(5):
        o, n = mask(frames(original, STAND, d)[0]), mask(frames(new, STAND, d)[0])
        best = max(((overlap(o, np.roll(n, (v, u), (0, 1))), -abs(u) - abs(v), u, v)
                    for u in range(-4, 5) for v in range(-4, 5)))
        yaw = -math.pi / 4 * d
        c, s, ce, se = math.cos(yaw), math.sin(yaw), math.cos(math.radians(27)), math.sin(math.radians(27))
        rows += [[c, 0, s], [-s * se, -ce, c * se]]
        moves += [best[2], best[3]]
        gain += (best[0] - overlap(o, n)) / 5
    found = np.linalg.lstsq(np.array(rows), np.array(moves, float), rcond=None)[0]
    # a gain this small is ears and gaps between bones, not a model out of place
    return [int(round(v)) for v in found] if gain >= 0.02 else [0, 0, 0]


def sample(original, new, reference, out):
    rows = [("original del juego", original, False), ("nuevo", new, False), ("nuevo + contorno original (rojo)", new, True)]
    width, height = CELL[0] * 5, CELL[1]
    scale = 4
    parts = []
    for title, vd, outline in rows:
        row = Image.new("RGB", (width, height), BG)
        for d in range(5):
            paste(row, frames(vd, STAND, d)[0], d * CELL[0] + ANCHOR[0], ANCHOR[1])
        if outline:
            pixels = np.array(row)
            for d in range(5):
                m = mask(frames(original, STAND, d)[0], CELL, ANCHOR)
                edge = m & ~inner(m)
                pixels[:, d * CELL[0]:(d + 1) * CELL[0]][edge] = (220, 70, 60)
            row = Image.fromarray(pixels)
        parts.append((title, row.resize((width * scale, height * scale), Image.NEAREST)))
    if reference:
        image = Image.open(reference).convert("RGB")
        k = min(width * scale / image.width, height * scale / image.height)
        image = image.resize((max(1, int(image.width * k)), max(1, int(image.height * k))), Image.LANCZOS)
        parts.insert(0, ("referencia", image))
    sheet = Image.new("RGB", (width * scale, sum(p.height + 20 for _, p in parts)), BG)
    y = 0
    for title, part in parts:
        ImageDraw.Draw(sheet).text((8, y + 4), title, fill=(255, 255, 255))
        sheet.paste(part, (0, y + 20))
        y += part.height + 20
    sheet.save(out)


def report(original, new, shift):
    for d in range(5):
        o, n = mask(frames(original, STAND, d)[0]), mask(frames(new, STAND, d)[0])
        print(f"  orientación {d}: coincide {overlap(o, n):.2f}  falta {(o & ~n).sum()} px  sobra {(n & ~o).sum()} px")
    print(f"  brillo (5% oscuro, medio, 5% claro): original {levels(original)}  nuevo {levels(new)}")
    colours = {tuple(c) for d in range(5) for f in frames(new, STAND, d) for c in f[0][f[0][..., 3] > 0][:, :3]}
    print(f"  negro o blanco puro: {'SÍ, corregir' if {(0, 0, 0), (255, 255, 255)} & colours else 'no'}")
    if any(shift):
        print(f"  corrido respecto del original: sumar {shift} al \"shift\" de la familia")


def actions_gif(original, new, out):
    """Every action, the original above the new one, in the facing that shows the side."""
    columns, count = 7, len(ACTIONS)
    pages = []
    for t in range(12):
        page = Image.new("RGB", (columns * CELL[0], 4 * CELL[1]), BG)
        for a in range(count):
            for row, vd in enumerate((original, new)):
                shown = frames(vd, a, 1)
                if shown:
                    paste(page, shown[t % len(shown)], (a % columns) * CELL[0] + ANCHOR[0], (a // columns * 2 + row) * CELL[1] + ANCHOR[1])
        page = page.resize((page.width * 2, page.height * 2), Image.NEAREST)
        draw = ImageDraw.Draw(page)
        for a, name in enumerate(ACTIONS):
            draw.text(((a % columns) * CELL[0] * 2 + 6, (a // columns * 4) * CELL[1] + 6), name, fill=(255, 255, 255))
        pages.append(page)
    pages[0].save(out, save_all=True, append_images=pages[1:], duration=160, loop=0)


def rider_gif(original, new, gear, out):
    """Walking, running and standing with a rider, in the five stored facings."""
    pages, times = [], []
    for action, duration, loops in ((WALK, 160, 3), (RUN, 100, 4), (STAND, 600, 1)):
        for _ in range(loops):
            for n in range(len(frames(new, action, 0))):
                page = Image.new("RGB", (5 * CELL[0], 2 * (CELL[1] + 10)), BG)
                for row, vd in enumerate((original, new)):
                    for d in range(5):
                        x, y = d * CELL[0] + ANCHOR[0], row * (CELL[1] + 10) + ANCHOR[1] + 10
                        paste(page, frames(vd, action, d)[n], x, y)
                        for piece in gear:
                            worn = frames(piece, RIDING[action], d)
                            if worn:
                                paste(page, worn[n % len(worn)], x, y)
                page = page.resize((page.width * 2, page.height * 2), Image.NEAREST)
                ImageDraw.Draw(page).text((6, 4), "arriba el original, abajo el nuevo", fill=(255, 255, 255))
                pages.append(page)
                times.append(duration)
    pages[0].save(out, save_all=True, append_images=pages[1:], duration=times, loop=0, disposal=1, optimize=False)


def free_numbers(uo):
    """A body (200-399) and an item id that neither the game's files nor uoa-custom use."""
    uo = Path(uo)
    file = lambda name: next((f for f in uo.iterdir() if f.name.lower() == name.lower()), None)
    taken = {"body": set(), "item": set()}
    for name in ("Body.def", "Bodyconv.def", "mobtypes.txt"):
        if file(name):
            taken["body"] |= {int(n) for n in re.findall(r"(?m)^\s*(\d+)", file(name).read_text(errors="ignore"))}
    for manifest in (file("uoa-custom").rglob("*.json") if file("uoa-custom") else ()):
        given = json.loads(re.sub(r",(\s*[}\]])", r"\1", re.sub(r"(?m)^\s*//.*$", "", manifest.read_text(encoding="utf-8-sig"))))
        for entry in given.get("animations", []):
            taken["body"].add(int(str(entry["body"]), 0))
        for entry in given.get("items", []):
            taken["item"].add(int(str(entry["id"]), 0))
    index = file("anim.idx").read_bytes()

    def empty_body(body):
        first = 22000 + (body - 200) * 65
        entries = (struct.unpack_from("<iii", index, (first + i) * 12) for i in range(65))
        return all(at < 0 or length <= 0 for at, length, _ in entries)

    tiles = file("tiledata.mul").read_bytes()

    def empty_item(item):  # client 7.0.9 or later: animation at byte 14 of the record, name at 21
        at = 512 * (4 + 32 * 30) + (item // 32) * (4 + 32 * 41) + 4 + (item % 32) * 41
        return tiles[at + 14:at + 16] == b"\0\0" and not tiles[at + 21:at + 41].strip(b"\0")

    # from the numbers this project's mounts started at
    body = next(b for b in range(370, 400) if b not in taken["body"] and empty_body(b))
    item = next(i for i in range(0x3402, 0x3600) if i not in taken["item"] and empty_item(i))
    return body, item


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("libre", "muestra", "prueba"))
    ap.add_argument("creature", type=Path, nargs="?")
    ap.add_argument("--uo", required=True, help="the game folder (only read)")
    ap.add_argument("--ref", help="the person's reference image, to put on top of the sample")
    args = ap.parse_args()

    if args.step == "libre":
        body, item = free_numbers(args.uo)
        print(f"body {body}  item 0x{item:04x}")
        return
    if not args.creature:
        ap.error("falta la carpeta de la criatura")
    folder = args.creature.resolve()
    build = folder / "build"
    subprocess.run([sys.executable, str(PIPELINE / "run.py"), str(folder)], check=True, stdout=subprocess.DEVNULL)
    name = re.sub(r"[^a-z0-9_-]+", "-", folder.name.lower()).strip("-")
    new = build / f"{name}.vd"
    family = commented_json(PIPELINE / "families" / f"{commented_json(folder / 'creature.json')['family']}.json")

    def extracted(body):
        out = build / f"original{body}.vd"
        if not out.exists():
            subprocess.run(["dotnet", str(TOOL / "bin/Release/net10.0/uoanim.dll"), "extract", "--uo", args.uo,
                            "--body", str(body), "-o", str(out)], check=True, stdout=subprocess.DEVNULL)
        return out

    original = extracted(family["original"])
    if args.step == "muestra":
        sample(original, new, args.ref, build / "muestra.png")
        report(original, new, better_shift(original, new))
        print(build / "muestra.png")
        return
    for a, action in enumerate(ACTIONS):
        shared = [overlap(mask(o), mask(n)) for d in range(5) for o, n in zip(frames(original, a, d), frames(new, a, d))]
        counts = (len(frames(original, a, 0)), len(frames(new, a, 0)))
        print(f"  {action:8s} cuadros {counts[1]}/{counts[0]}  coincide {np.mean(shared):.2f} (peor {min(shared):.2f})")
    actions_gif(original, new, build / "acciones.gif")
    gear = []
    for body in RIDER:
        try:
            gear.append(extracted(body))
        except subprocess.CalledProcessError:
            pass
    rider_gif(original, new, gear, build / "con-jinete.gif")
    print(build / "acciones.gif", build / "con-jinete.gif", sep="\n")


if __name__ == "__main__":
    main()
