#!/usr/bin/env python3
"""Numbers for a new creature or mount, and whether one is already somebody's.

    python3 pipeline/libre.py --uo "<UO folder>" [--numbers numeros.md]

Creatures and mounts take a body from 1000 to 2047. The numbers already handed out are in the
project's list (numeros.md), which is read as well as the game's files: write down there
whatever is taken. Needs anim.idx, tiledata.mul, Body.def, Bodyconv.def, mobtypes.txt and the
uoa-custom folder; Corpse.def and Equipconv.def are read if they are there. Standard library only.
"""

import json
import re
import struct
import sys
from pathlib import Path

BODIES = range(1000, 2048)
LIST = Path("/mnt/project-files/uo-numeros/numeros.md")
PEOPLE = 35000  # anim.idx entry of body 400, the first with 35 actions


def find(folder, name):
    return next((f for f in folder.iterdir() if f.name.lower() == name.lower()), None)


def commented_json(path):
    """JSON with // comments, on their own line or after a value, and trailing commas."""
    text = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*', lambda m: m[1] or "", path.read_text(encoding="utf-8-sig"))
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", text))


def tile_animations(tiledata):
    """The animation number of every item (tiledata of a 7.0.9 or later client)."""
    land = 512 * (4 + 32 * 30)
    for group in range((len(tiledata) - land) // (4 + 32 * 41)):
        first = land + group * (4 + 32 * 41) + 4
        for item in range(32):
            yield struct.unpack_from("<H", tiledata, first + item * 41 + 14)[0]


def listed(numbers=None):
    """The bodies written down in the project's list."""
    numbers = Path(numbers) if numbers else LIST
    if not numbers.exists():
        print(f"warning: no {numbers}: numbers already handed out are not known", file=sys.stderr)
        return set()
    return {int(n) for n in re.findall(r"(?m)^\|\s*body (\d+)", numbers.read_text(encoding="utf-8"))}


def listed_items(numbers=None):
    """The item ids written down in the project's list."""
    numbers = Path(numbers) if numbers else LIST
    text = numbers.read_text(encoding="utf-8") if numbers.exists() else ""
    return {int(n, 16) for row in re.findall(r"(?m)^\|\s*ítem ([^|]*)\|", text) for n in re.findall(r"0x[0-9a-fA-F]+", row)}


def users(uo, mine=None, numbers=None):
    """{body: who has it}. "mine" is the name of the creature asking, whose own delivery and
    folder do not count."""
    uo = Path(uo)
    taken = {}

    def need(name, optional=False):
        file = find(uo, name)
        if not file and not optional:
            raise SystemExit(f"No {name} in {uo}")
        return file

    index = need("anim.idx").read_bytes()
    for body in BODIES:
        first = PEOPLE + (body - 400) * 175
        if any(at >= 0 and length > 0 for at, length, _ in struct.iter_unpack("<iii", index[first * 12:(first + 175) * 12])):
            taken[body] = "anim.mul"
    # the first number of each line; Equipconv.def also names an animation in its third column
    for name, columns, optional in (("mobtypes.txt", (0,), False), ("Body.def", (0,), False), ("Bodyconv.def", (0,), False),
                                    ("Corpse.def", (0,), True), ("Equipconv.def", (0, 2), True)):
        file = need(name, optional)
        if not file:
            print(f"warning: no {name} in {uo}", file=sys.stderr)
            continue
        for line in file.read_text(errors="ignore").splitlines():
            fields = line.split("#")[0].split()
            for column in columns:
                if column < len(fields) and fields[column].isdigit():
                    taken.setdefault(int(fields[column]), name)
    for number in tile_animations(need("tiledata.mul").read_bytes()):
        taken.setdefault(number, "tiledata.mul")
    own = (mine or "").lower()
    custom = find(uo, "uoa-custom")
    mobtypes = find(custom, "mobtypes.txt") if custom else None
    # what this creature's own delivery already put there is not somebody else's
    ours = set()
    for manifest in custom.rglob("*.json") if custom else ():
        animations = commented_json(manifest).get("animations", [])
        if manifest.parent.name.lower() == own:
            ours |= {int(str(entry["body"]), 0) for entry in animations}
            continue
        for entry in animations:
            taken[int(str(entry["body"]), 0)] = f"uoa-custom/{manifest.parent.name}"
    # reserved by a creature of this repository that may not be installed yet
    for file in (Path(__file__).resolve().parent.parent / "creatures").glob("*/creature.json"):
        body = commented_json(file).get("body")
        if body is not None and file.parent.name.lower() == own:
            ours.add(body)
        elif body is not None:
            taken.setdefault(body, f"creatures/{file.parent.name}")
    if mobtypes:
        for number in re.findall(r"(?m)^\s*(\d+)", mobtypes.read_text(errors="ignore")):
            if int(number) not in ours:
                taken.setdefault(int(number), "uoa-custom/mobtypes.txt")
    for number in listed(numbers) - ours:
        taken.setdefault(number, "numeros.md")
    return taken


def main():
    args = sys.argv[1:]
    if len(args) not in (2, 4) or args[0] != "--uo" or (len(args) == 4 and args[2] != "--numbers"):
        raise SystemExit(__doc__)
    taken = users(args[1], numbers=args[3] if len(args) == 4 else None)
    free = [b for b in BODIES if b not in taken]
    print(f"libres de {BODIES[0]} a {BODIES[-1]}: {len(free)}, los primeros:", ", ".join(map(str, free[:10])) or "ninguno")


if __name__ == "__main__":
    main()
