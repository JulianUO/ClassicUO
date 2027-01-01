# SPDX-License-Identifier: BSD-2-Clause
"""Builds the install folder of a new weapon. It is copied inside the game folder and run with Instalar.bat.

    python3 build.py weapons/lanza-gemela.json --uo <game folder> --base base.json --out <folder>
"""
import argparse
import base64
import json
import os
import struct

import numpy as np

import encode
from uofiles import DIRECTIONS, PEOPLE_ACTIONS, UoFiles
from weapon import Maker

TILE_RECORD = 41


def tile_offset(item):
    return 512 * (4 + 32 * 30) + (item // 32) * (4 + 32 * TILE_RECORD) + 4 + (item % 32) * TILE_RECORD


def tile_record(uo, source, anim, name):
    """The donor item's tiledata with its own animation and name."""
    off = tile_offset(source)
    record = bytearray(bytes(uo._tiledata[off:off + TILE_RECORD]))
    struct.pack_into("<H", record, 14, anim)
    record[21:41] = name.encode("latin1")[:19].ljust(20, b"\0")
    return bytes(record)


def check_free(uo, slots):
    anim = slots["anim"]
    first = uo.first_entry(anim)
    entries = uo._aidx[first:first + 175]
    if ((entries[:, 0] >= 0) & (entries[:, 1] > 0)).any():
        raise SystemExit(f"animation body {anim} is already in use")
    for item in slots["items"]:
        info = uo.item(item)
        if info["name"] or info["flags"] or info["anim"]:
            raise SystemExit(f"item {item:#x} is already in use")


def sphere_script(design, items):
    """The weapon's ITEMDEFs for Sphere. LAYER is set here so the server does not depend on its own tiledata."""
    spec = design["sphere"]
    first, *others = [f"0{item:x}" for item in items]
    lines = [f"// {spec['name']}: generado por tools/uo-human/build.py", "",
             f"[ITEMDEF {first}]", f"DEFNAME={spec['defname']}", f"NAME={spec['name']}", *spec["properties"]]
    if others:
        lines.append("DUPELIST=" + ",".join(others))
    lines += ["", "ON=@Create", *spec["on_create"], ""]
    for other in others:
        lines += [f"[ITEMDEF {other}]", f"DUPEITEM={first}", ""]
    return "\r\n".join(lines + ["[EOF]", ""])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("design")
    parser.add_argument("--uo", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    uo = UoFiles(args.uo)
    with open(args.base) as f:
        base = json.load(f)
    with open(args.design) as f:
        design = json.load(f)
    slots, slug = design["slots"], os.path.splitext(os.path.basename(args.design))[0]
    check_free(uo, slots)
    maker = Maker(uo, base, design)

    blocks = []
    for a, action in enumerate(PEOPLE_ACTIONS):
        for d in range(DIRECTIONS):
            frames = uo.block(maker.anim, a, d)
            new = [maker.frame(action, i, d, fr) for i, fr in enumerate(frames)]
            blocks.append(encode.anim_block(new) if new else None)

    def write(name, data, mode="wb"):
        path = os.path.join(args.out, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, mode) as out:
            out.write(data)

    files = []
    write("anim.vd", encode.vd(blocks))
    for gump_id in (50000 + slots["anim"], 60000 + slots["anim"]):       # male and female paperdoll
        files.append(f"Gumps/{gump_id}.gump")
        write(files[-1], encode.gump(maker.gump()))
    tiles = []
    for item, source in zip(slots["items"], design["donor"]["ground"]):
        files.append(f"Art/Statics/{item}.art")
        write(files[-1], encode.art(maker.ground(source)))
        tiles.append({"item": item, "offset": tile_offset(item),
                      "data": base64.b64encode(tile_record(uo, source, slots["anim"], design["tile_name"])).decode()})
    manifest = {"name": design["name"], "anim": slots["anim"], "files": files, "tiles": tiles}
    write("manifest.json", json.dumps(manifest, indent=2).encode())

    write("sphere/" + design["sphere"]["file"], sphere_script(design, slots["items"]).encode("ascii"))

    here = os.path.dirname(os.path.abspath(__file__))
    for name in ("instalar.ps1", "Instalar.bat", "desinstalar.ps1", "Desinstalar.bat"):
        with open(os.path.join(here, "install", name), newline="") as src:
            write(name, src.read().replace("\r\n", "\n").replace("\n", "\r\n").encode("ascii"))
    print(f"{slug}: anim {slots['anim']}, items {[hex(i) for i in slots['items']]}, "
          f"{sum(1 for b in blocks if b)} animation blocks, {len(files)} loose files -> {args.out}")


if __name__ == "__main__":
    main()
