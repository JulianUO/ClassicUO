# SPDX-License-Identifier: BSD-2-Clause
"""Builds a new weapon's folder for <game folder>/uoa-custom, which the client reads at start without
patching any .mul (docs/custom-content.md). Also writes the server's script in sphere/.

    python3 build.py weapons/lanza-gemela.json --uo <game folder> --base base.json --out <folder>
"""
import argparse
import json
import os

import numpy as np

import design as designs
import encode
from uofiles import DIRECTIONS, PEOPLE_ACTIONS, UoFiles
from weapon import Maker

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


def build(uo, base, path, out):
    """Writes <out>/uoa-custom/<slug>/ and <out>/sphere/, laid out as they go on the computer."""
    design = designs.load(path)
    slug = os.path.splitext(os.path.basename(path))[0]
    slots = designs.assign(uo, path, design)
    maker = Maker(uo, base, design)

    blocks = []
    for a, action in enumerate(PEOPLE_ACTIONS):
        for d in range(DIRECTIONS):
            frames = uo.block(maker.anim, a, d)
            new = [maker.frame(action, i, d, fr) for i, fr in enumerate(frames)]
            blocks.append(encode.anim_block(new) if new else None)

    def write(name, data):
        target = os.path.join(out, name)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as f:
            f.write(data)

    folder = f"uoa-custom/{slug}/"
    write(folder + f"{slug}.vd", encode.vd(blocks))
    gumps = []
    for gump_id in (50000 + slots["anim"], 60000 + slots["anim"]):       # male and female paperdoll
        gumps.append({"id": gump_id, "file": f"{gump_id}.gump"})
        write(folder + gumps[-1]["file"], encode.gump(maker.gump()))
    items = []
    for item, source in zip(slots["items"], design["donor"]["ground"]):
        write(folder + f"{item}.art", encode.art(maker.ground(source)))
        items.append({"id": f"0x{item:04X}", "copy": f"0x{source:04X}", "name": design["tile_name"],
                      "anim": slots["anim"], "art": f"{item}.art"})
    manifest = {"animations": [{"body": slots["anim"], "vd": f"{slug}.vd"}], "items": items, "gumps": gumps}
    write(folder + "manifest.json", (json.dumps(manifest, indent=2) + "\n").encode())
    write("sphere/" + design["sphere"]["file"], sphere_script(design, slots["items"]).encode("ascii"))
    print(f"{slug}: anim {slots['anim']}, items {[hex(i) for i in slots['items']]}, "
          f"{sum(1 for b in blocks if b)} animation blocks -> {out}")
    return maker


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("design")
    parser.add_argument("--uo", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    with open(args.base) as f:
        base = json.load(f)
    build(UoFiles(args.uo), base, args.design, args.out)


if __name__ == "__main__":
    main()
