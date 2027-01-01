#!/usr/bin/env python3
"""Body numbers for a new monster, and whether a number is already somebody's.

    python3 pipeline/libre.py --uo "<UO folder>"

A new monster (22 actions) has to sit below 200: Sphere reads the game's own mobtypes.txt
and animates a body from 200 up with no line there as an animal. Needs anim.idx, Body.def,
Bodyconv.def, mobtypes.txt and the uoa-custom manifests. Standard library only.
"""

import json
import re
import struct
import sys
from pathlib import Path

MONSTERS = range(1, 200)


def find(folder, name):
    return next((f for f in folder.iterdir() if f.name.lower() == name.lower()), None)


def commented_json(path):
    """JSON with // comments, on their own line or after a value, and trailing commas."""
    text = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*', lambda m: m[1] or "", path.read_text(encoding="utf-8-sig"))
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", text))


def users(uo, mine=None):
    """{body: who has it} below 200. "mine" is the name of the creature asking, whose own
    delivery does not count."""
    uo = Path(uo)
    taken = {}
    index = find(uo, "anim.idx")
    if not index:
        raise SystemExit(f"No anim.idx in {uo}")
    index = index.read_bytes()
    for body in MONSTERS:
        entries = (struct.unpack_from("<iii", index, (body * 110 + i) * 12) for i in range(110))
        if any(at >= 0 and length > 0 for at, length, _ in entries):
            taken[body] = "anim.mul"
    for name in ("mobtypes.txt", "Bodyconv.def", "Body.def"):
        file = find(uo, name)
        if not file:
            raise SystemExit(f"No {name} in {uo}")
        for number in re.findall(r"(?m)^\s*(\d+)", file.read_text(errors="ignore")):
            taken.setdefault(int(number), name)
    custom = find(uo, "uoa-custom")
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
    spare = [b for b in MONSTERS if taken.get(b) == "Body.def"]
    print("libres:", ", ".join(map(str, free)) or "ninguno")
    if spare:
        print("solo los usa Body.def como reemplazo (sirven si ningún CHARDEF de Sphere los usa):", ", ".join(map(str, spare[:20])))


if __name__ == "__main__":
    main()
