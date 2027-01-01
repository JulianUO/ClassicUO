"""Builds the install folder of the races. It is copied inside the game folder and run with Instalar.bat.

    UO_DIR=<client folder> UO_BASE=<base.json> python3 pack.py --out <folder>
"""
import argparse
import base64
import json
import os
import struct
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import body
import encode
import face
import race
import uo

# The elf replaces the client's own (body 605 is drawn from anim5 body 522). The orcs are humans (body 400)
# with an orc skin hue: the server handles them as humans and the client draws them as "body" (races.def).
# The orcs are humans (body 400) with an orc skin hue: the server handles them as humans and the client
# draws them as "body" (races.def).
RACES = {
    "elf": dict(build="slim", body=605, anim5=522, gump=0x000E),
    "mordor": dict(build="strong", hue=1803, body=1904, anim5=660, gump=0xC900),
    "uruk": dict(build="strong", hue=1144, body=1905, anim5=661, gump=0xC901),
}
PALE_HUE = 2990        # an unused placeholder slot of hues.mul
DIRECTIONS, PEOPLE_BLOCKS = 5, 175


def one_block(job):
    name, build, a, d = job
    return encode.anim_block(body.block(name, build, a, d))


def hue_entry():
    """The fair elf skin as a hues.mul record: 32 colours, table start and end, name."""
    colors = encode.color16(race.PALE)
    return struct.pack("<32H2H20s", *colors, colors[0], colors[-1], b"uoa elfo palido")


def gump_of(name):
    if name == "elf":
        return np.array(race.elf_gump(race.GREY, RACES[name]["build"]))
    return np.array(face.gump(name, race.GREY, "warp", RACES[name]["build"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    def write(name, data):
        path = os.path.join(args.out, name)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "wb") as out:
            out.write(data)

    if len(set(uo.hue_table(PALE_HUE))) != 1:
        raise SystemExit(f"hue {PALE_HUE} is already in use")
    manifest = {"name": "Razas (elfo fino, orco de Mordor, Uruk-hai)", "races": [], "gumps": [],
                "hue": {"offset": (PALE_HUE - 1) // 8 * (4 + 8 * 88) + 4 + (PALE_HUE - 1) % 8 * 88,
                        "data": base64.b64encode(hue_entry()).decode()}}
    with ProcessPoolExecutor() as pool:
        for name, spec in RACES.items():
            jobs = [(name, spec["build"], a, d) for a in range(len(body.ACTIONS)) for d in range(DIRECTIONS)]
            blocks = list(pool.map(one_block, jobs, chunksize=4))
            assert len(blocks) == PEOPLE_BLOCKS
            write(f"{name}.vd", encode.vd(blocks))
            gump = f"Gumps/{spec['gump']}.gump"
            write(gump, encode.gump(gump_of(name)))
            manifest["gumps"].append(gump)
            manifest["races"].append({"name": name, "body": spec["body"], "anim5": spec["anim5"],
                                      "gump": spec["gump"], "hue": spec.get("hue"), "vd": f"{name}.vd"})
            print(name, "done", flush=True)
    write("manifest.json", json.dumps(manifest, indent=2).encode())
    here = os.path.dirname(os.path.abspath(__file__))
    for name in ("instalar.ps1", "Instalar.bat", "desinstalar.ps1", "Desinstalar.bat", "uoa_razas.scp"):
        with open(os.path.join(here, "install", name), encoding="ascii", newline="") as src:
            text = src.read().replace("\r\n", "\n").replace("\n", "\r\n")
        write(("sphere/" if name.endswith(".scp") else "") + name, text.encode("ascii"))


if __name__ == "__main__":
    main()
