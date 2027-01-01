"""Builds a folder for <UO>/uoa-custom with the races, and the Sphere script that creates them.

    UO_DIR=<client folder> UO_BASE=<base.json> python3 pack.py --out <folder> [races/x.json ...]
"""
import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import body
import encode
import race
import ramps
import spec as races
import uo

DIRECTIONS, PEOPLE_BLOCKS = 5, 175
HUMAN = 400


def one_block(job):
    spec, a, d = job
    return encode.anim_block(body.block(spec, a, d))


def sphere_script(specs):
    lines = ["// Razas de UOAscension, generado por tools/uo-races. Copiar a SphereServer\\scripts\\custom\\ y .resync",
             "//", "// NPC nuevo: .add <defname>. Convertir un personaje orco: .xcolor <color>. Volver: .xcolor 083ea", ""]
    for s in specs:
        color = f"0{s['hue'] | 0x8000:x}"
        lines += [f"[CHARDEF {s['defname']}]", f"ID={s.get('sphere_id', 'c_man')}", f"NAME={s['name']}",
                  "CATEGORY=Civilized", "SUBSECTION=Razas", f"DESCRIPTION={s['name']}", "", "ON=@Create",
                  f"\tCOLOR={color}\t\t// {s['name']}", "\tNPC=brain_human"]
        for item in s.get("outfit", []):
            lines.append(f"\tITEMNEWBIE={item}")
            if item in s.get("outfit_colors", {}):
                lines.append(f"\t\tCOLOR={s['outfit_colors'][item]}")
        lines.append("")
    return "\r\n".join(lines + ["[EOF]", ""])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True)
    parser.add_argument("races", nargs="*")
    args = parser.parse_args()

    def write(name, data):
        path = os.path.join(args.out, name)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "wb") as out:
            out.write(data)

    specs = races.load(args.races)
    for s in specs:
        # a hue slot the client does not use holds 32 times the same colour
        if len(set(uo.hue_table(s["hue"]))) != 1:
            raise SystemExit(f"{s['name']}: hue {s['hue']} is already in use")
    manifest = {"animations": [], "gumps": [], "hues": [], "races": []}
    with ProcessPoolExecutor() as pool:
        for s in specs:
            jobs = [(s, a, d) for a in range(len(body.ACTIONS)) for d in range(DIRECTIONS)]
            blocks = list(pool.map(one_block, jobs, chunksize=4))
            assert len(blocks) == PEOPLE_BLOCKS
            slug = s.get("file") or s["defname"].removeprefix("c_uoa_")
            write(f"{slug}.vd", encode.vd(blocks))
            write(f"{s['gump']}.gump", encode.gump(np.array(races.paperdoll(s, race.GREY))))
            animation = {"body": s.get("replaces_body", s.get("body")), "vd": f"{slug}.vd"}
            if "body" in s:
                animation.update(type="human", flags="0x20000")
                for hue in [s["hue"], *s.get("old_hues", [])]:
                    manifest["races"].append({"serverBody": HUMAN, "hue": hue, "body": s["body"], "gump": s["gump"]})
            manifest["animations"].append(animation)
            manifest["gumps"].append({"id": s["gump"], "file": f"{s['gump']}.gump"})
            manifest["hues"].append({"id": s["hue"], "colors": ramps.color15(s["steps"])})
            print(slug, "done", flush=True)
    write("manifest.json", json.dumps(manifest, indent=2).encode())
    write("sphere/uoa_razas.scp", sphere_script(specs).encode("ascii", "replace"))


if __name__ == "__main__":
    main()
