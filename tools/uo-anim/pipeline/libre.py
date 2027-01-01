#!/usr/bin/env python3
"""Body numbers for a new monster, and whether a number is already somebody's.

    python3 pipeline/libre.py --uo "<UO folder>"

Sphere animates a body with no line in mobtypes.txt as a monster (22 actions), whatever its
number, so a new one needs a number that nothing uses. From 370 on they are left to mounts and
from 400 on to people and equipment. Needs anim.idx, Body.def, Bodyconv.def, mobtypes.txt and
the uoa-custom folder. Standard library only.
"""

import json
import re
import struct
import sys
from pathlib import Path

MONSTERS = range(1, 370)


def entries_of(body):
    """Where anim.idx keeps a body: 22 actions below 200, 13 from there to 399."""
    return range(body * 110, body * 110 + 110) if body < 200 else range(22000 + (body - 200) * 65, 22000 + (body - 199) * 65)


def find(folder, name):
    return next((f for f in folder.iterdir() if f.name.lower() == name.lower()), None)


def commented_json(path):
    """JSON with // comments, on their own line or after a value, and trailing commas."""
    text = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*', lambda m: m[1] or "", path.read_text(encoding="utf-8-sig"))
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", text))


def users(uo, mine=None):
    """{body: who has it}. "mine" is the name of the creature asking, whose own
    delivery does not count."""
    uo = Path(uo)
    taken = {}
    index = find(uo, "anim.idx")
    if not index:
        raise SystemExit(f"No anim.idx in {uo}")
    index = index.read_bytes()
    for body in MONSTERS:
        entries = (struct.unpack_from("<iii", index, i * 12) for i in entries_of(body))
        if any(at >= 0 and length > 0 for at, length, _ in entries):
            taken[body] = "anim.mul"
    for name in ("mobtypes.txt", "Bodyconv.def", "Body.def"):
        file = find(uo, name)
        if not file:
            raise SystemExit(f"No {name} in {uo}")
        for number in re.findall(r"(?m)^\s*(\d+)", file.read_text(errors="ignore")):
            taken.setdefault(int(number), name)
    custom = find(uo, "uoa-custom")
    mobtypes = find(custom, "mobtypes.txt") if custom else None
    if mobtypes:
        for number in re.findall(r"(?m)^\s*(\d+)", mobtypes.read_text(errors="ignore")):
            if int(number) not in taken:
                taken[int(number)] = "uoa-custom/mobtypes.txt"
    for manifest in custom.rglob("*.json") if custom else ():
        if manifest.parent.name.lower() == (mine or "").lower():
            continue
        for entry in commented_json(manifest).get("animations", []):
            taken[int(str(entry["body"]), 0)] = f"uoa-custom/{manifest.parent.name}"
    # reserved by a creature of this repository that may not be installed yet
    for file in (Path(__file__).resolve().parent.parent / "creatures").glob("*/creature.json"):
        body = commented_json(file).get("body")
        if body is not None and file.parent.name.lower() != (mine or "").lower():
            taken.setdefault(body, f"creatures/{file.parent.name}")
    return taken


def main():
    if len(sys.argv) != 3 or sys.argv[1] != "--uo":
        raise SystemExit(__doc__)
    taken = users(sys.argv[2])
    free = [b for b in MONSTERS if b not in taken]
    print(f"libres: {len(free)}, los primeros:", ", ".join(map(str, free[:20])) or "ninguno")


if __name__ == "__main__":
    main()
