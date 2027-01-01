# SPDX-License-Identifier: BSD-2-Clause
"""Builds a new weapon's folder for <game folder>/uoa-custom, which the client reads at start without
patching any .mul (docs/custom-content.md). Also writes the server's script in sphere/.

    python3 build.py weapons/lanza-gemela.json --uo <game folder> --base base.json --out <folder>
"""
import argparse
import glob
import json
import os

import numpy as np

import encode
from uofiles import DIRECTIONS, PEOPLE_ACTIONS, UoFiles
from weapon import Maker

def number(value):
    return int(value, 0) if isinstance(value, str) else value


def taken(uo, own):
    """Animation bodies and items that other uoa-custom manifests already use."""
    bodies, items = set(), set()
    root = os.path.join(uo.folder, "uoa-custom")
    for path in glob.glob(os.path.join(root, "*.json")) + glob.glob(os.path.join(root, "*", "*.json")):
        if os.path.basename(os.path.dirname(path)) == own:
            continue
        try:
            with open(path, encoding="utf-8-sig") as f:
                manifest = json.load(f)
        except ValueError:
            print(f"warning: cannot read {path}; its ids are not checked")
            continue
        bodies.update(number(a["body"]) for a in manifest.get("animations", []))
        items.update(number(i["id"]) for i in manifest.get("items", []))
    return bodies, items


def check_free(uo, slots, own):
    anim = slots["anim"]
    bodies, items = taken(uo, own)
    if anim in bodies or items.intersection(slots["items"]):
        raise SystemExit("another uoa-custom folder already uses that animation body or item")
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
    check_free(uo, slots, slug)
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

    write(f"{slug}.vd", encode.vd(blocks))
    gumps = []
    for gump_id in (50000 + slots["anim"], 60000 + slots["anim"]):       # male and female paperdoll
        gumps.append({"id": gump_id, "file": f"{gump_id}.gump"})
        write(gumps[-1]["file"], encode.gump(maker.gump()))
    items = []
    for item, source in zip(slots["items"], design["donor"]["ground"]):
        write(f"{item}.art", encode.art(maker.ground(source)))
        items.append({"id": f"0x{item:04X}", "copy": f"0x{source:04X}", "name": design["tile_name"],
                      "anim": slots["anim"], "art": f"{item}.art"})
    manifest = {"animations": [{"body": slots["anim"], "vd": f"{slug}.vd"}], "items": items, "gumps": gumps}
    write("manifest.json", (json.dumps(manifest, indent=2) + "\n").encode())

    write("sphere/" + design["sphere"]["file"], sphere_script(design, slots["items"]).encode("ascii"))

    print(f"{slug}: anim {slots['anim']}, items {[hex(i) for i in slots['items']]}, "
          f"{sum(1 for b in blocks if b)} animation blocks, copy {args.out} (without sphere/) into uoa-custom")


if __name__ == "__main__":
    main()
