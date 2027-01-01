#!/usr/bin/env python3
"""Aura nueva: ver cómo queda (con el código del cliente) y dejarla lista para entregar.

  ver.py libre   --uo <UO>                      primer id de aura sin usar
  ver.py muestra <manifest.json> --uo <UO>      muestra.png (caballo con jinete, nivel 4)
        [--body 204] [--sin-jinete] [--niveles 4 | 1,2,3,4,5] [--out muestra.png]
  ver.py sphere  <manifest.json> [--out dir]    el .scp que le da nombre al id en el server

<UO> es una carpeta con anim.mul y anim.idx. Solo se lee. Bodies de anim.mul (no anim2..5 ni uoa-custom).
"""
import argparse
import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILT_IN = HERE.parents[1] / "Data" / "Client" / "auras.json"
BUILT_IN_IDS = range(1, 8)
BACKGROUND = (44, 62, 30, 255)


def only_aura(path):
    auras = json.loads(Path(path).read_text(encoding="utf-8-sig"))["auras"]
    if len(auras) != 1:
        sys.exit("el manifest de una pieza lleva una sola aura")
    return auras[0]


def free_id(uo):
    used = set(BUILT_IN_IDS)
    folder = Path(uo) / "uoa-custom"
    for path in list(folder.glob("*.json")) + list(folder.glob("*/*.json")):
        try:
            used.update(a["id"] for a in json.loads(path.read_text(encoding="utf-8-sig")).get("auras", []))
        except (ValueError, KeyError, AttributeError):
            print(f"no pude leer {path}: revisá a mano los ids que usa", file=sys.stderr)
    return next(i for i in range(8, 256) if i not in used)


def frames(uo, body, group, direction):
    """[(bytes RGBA, ancho, alto, centro x, centro y)] de una dirección de anim.mul."""
    if body < 200:
        index = body * 110
    elif body < 400:
        index = 22000 + (body - 200) * 65
    else:
        index = 35000 + (body - 400) * 175
    with open(Path(uo) / "anim.idx", "rb") as f:
        f.seek((index + group * 5 + direction) * 12)
        look, size, _ = struct.unpack("<iii", f.read(12))
    if look < 0 or size <= 0:
        sys.exit(f"anim.mul no tiene el body {body}")
    with open(Path(uo) / "anim.mul", "rb") as f:
        f.seek(look)
        data = f.read(size)
    palette = []
    for v in struct.unpack_from("<256H", data, 0):
        palette.append(bytes(((v >> s & 31) * 255 // 31) for s in (10, 5, 0)) + b"\xff")
    out = []
    for offset in struct.unpack_from("<%di" % struct.unpack_from("<i", data, 512)[0], data, 516):
        p = 512 + offset
        cx, cy, w, h = struct.unpack_from("<hhhh", data, p)
        p += 8
        pixels = bytearray(w * h * 4)
        while True:
            (head,) = struct.unpack_from("<I", data, p)
            p += 4
            if head == 0x7FFF7FFF:
                break
            head ^= (0x200 << 22) | (0x200 << 12)
            run = head & 0xFFF
            x = (head >> 22 & 0x3FF) - 0x200 + cx
            y = (head >> 12 & 0x3FF) - 0x200 + cy + h
            start = (y * w + x) * 4
            pixels[start:start + run * 4] = b"".join(palette[i] for i in data[p:p + run])
            p += run
        out.append((bytes(pixels), w, h, cx, cy))
    return out


def sample(args):
    from PIL import Image, ImageDraw

    aura = only_aura(args.manifest)
    levels = [int(x) for x in args.niveles.split(",")]
    body = args.body
    parts = [(body, 0 if body < 400 else 4, False)]
    if body < 200:
        parts = [(body, 1, False)]
    if not args.sin_jinete:
        parts = [(body, 0, False), (400, 23, True)]

    with tempfile.TemporaryDirectory() as job:
        job = Path(job)
        pieces = []
        for n, (part, group, rider) in enumerate(parts):
            found = frames(args.uo, part, group, 1)
            stored = []
            for back in range(5):
                pixels, w, h, cx, cy = found[-back % len(found)]
                (job / f"{n}-{back}.rgba").write_bytes(pixels)
                stored.append({"file": f"{n}-{back}.rgba", "w": w, "h": h})
            _, w, h, cx, cy = found[0]
            pieces.append({"x": -cx, "y": -(h + cy), "rider": rider, "frames": stored})

        (job / "job.json").write_text(json.dumps({
            "catalog": str(BUILT_IN), "aura": str(Path(args.manifest).resolve()), "name": aura["name"],
            "levels": levels, "pieces": pieces,
        }))
        run = subprocess.run(["dotnet", "run", "--project", str(HERE / "preview"), "-c", "Release", "--", str(job)])
        if run.returncode:
            sys.exit(run.returncode)

        cells = []
        for line in (job / "sizes.txt").read_text().split("\n"):
            if not line:
                continue
            level, left, top, width, height = map(int, line.split())
            cell = Image.new("RGBA", (width, height), BACKGROUND)
            for piece in pieces:
                f = piece["frames"][0]
                sprite = Image.frombytes("RGBA", (f["w"], f["h"]), (job / f["file"]).read_bytes())
                cell.alpha_composite(sprite, (piece["x"] - left, piece["y"] - top))
            # the painter's pixels are premultiplied
            over = Image.frombytes("RGBa", (width, height), (job / f"aura-{level}.rgba").read_bytes()).convert("RGBA")
            cell.alpha_composite(over)
            cells.append((level, -left, -top, cell))

    # all cells share the ground point
    ax = max(c[1] for c in cells)
    ay = max(c[2] for c in cells)
    w = ax + max(c[3].width - c[1] for c in cells)
    h = ay + max(c[3].height - c[2] for c in cells) + 12
    sheet = Image.new("RGBA", (w * len(cells), h), BACKGROUND)
    draw = ImageDraw.Draw(sheet)
    for i, (level, x, y, cell) in enumerate(cells):
        sheet.paste(cell, (i * w + ax - x, ay - y))
        draw.text((i * w + 4, h - 11), f"{aura['name']} {level}", fill=(230, 225, 210, 255))
    sheet.resize((sheet.width * 3, sheet.height * 3), Image.NEAREST).convert("RGB").save(args.out)
    print(args.out)


def sphere(args):
    aura = only_aura(args.manifest)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"aura_{aura['name']}.scp"
    path.write_text(
        f"// Aura {aura['name']} (uoa-custom). Uso: .aura {aura['name']} 4   o TAG.AURA=aura_{aura['name']}\r\n"
        f"[DEFNAME uoa_aura_{aura['name']}]\r\naura_{aura['name']} {aura['id']}\r\n\r\n[EOF]\r\n",
        encoding="ascii", newline="",
    )
    print(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("libre").add_argument("--uo", required=True)
    s = commands.add_parser("muestra")
    s.add_argument("manifest")
    s.add_argument("--uo", required=True)
    s.add_argument("--body", type=int, default=204)
    s.add_argument("--sin-jinete", action="store_true")
    s.add_argument("--niveles", default="4")
    s.add_argument("--out", default="muestra.png")
    p = commands.add_parser("sphere")
    p.add_argument("manifest")
    p.add_argument("--out", default="build/sphere")
    args = parser.parse_args()

    if args.command == "libre":
        print(free_id(args.uo))
    elif args.command == "muestra":
        sample(args)
    else:
        sphere(args)


if __name__ == "__main__":
    main()
