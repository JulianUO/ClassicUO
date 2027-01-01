# SPDX-License-Identifier: BSD-2-Clause
"""Loads a weapon design, filling what it does not say, and gives it free numbers.

A design only needs a name and a head (or "mirror"). The rest defaults to the long spear as donor. The
animation body and the two items are chosen once, among the ones nothing uses, and written into the file.
"""
import glob
import hashlib
import json
import os
import re
from collections import Counter

SPEAR = {"anim": 641, "item": 3938, "ground": [3938, 3939], "head_pixels": 12, "gump_head_pixels": 40,
         "head_length": 15}
SPEAR_SPHERE = ["TYPE=t_weapon_fence", "LAYER=2", "DAM=15,16", "SPEED=22", "WEIGHT=16.0", "VALUE=180",
                "REQSTR=50", "TWOHANDS=Y", "SKILL=Fencing", "CANUSE=CAN_U_HUMAN",
                "CATEGORY=Provisions - Weapons", "SUBSECTION=Fencing"]


def number(value):
    return int(value, 0) if isinstance(value, str) else value


def load(path):
    with open(path, encoding="utf-8") as f:
        design = json.load(f)
    slug = os.path.splitext(os.path.basename(path))[0]
    design["donor"] = {**SPEAR, **design.get("donor", {})}
    design.setdefault("gump_width", 2.1)
    design.setdefault("tile_name", design["name"].lower()[:19])
    sphere = design.setdefault("sphere", {})
    ident = re.sub(r"[^a-z0-9]+", "_", slug.lower())
    sphere.setdefault("file", "i" + "".join(p.title() for p in ident.split("_")) + ".scp")
    sphere.setdefault("defname", "i_" + ident)
    sphere.setdefault("name", design["name"])
    sphere.setdefault("properties", SPEAR_SPHERE + ["DESCRIPTION=" + design["name"]])
    sphere.setdefault("on_create", ["HITPOINTS={50 56}"])
    return design


def manifests(uo, own):
    """Every uoa-custom manifest in the game folder but the design's own."""
    root = os.path.join(uo.folder, "uoa-custom")
    for path in glob.glob(os.path.join(root, "*.json")) + glob.glob(os.path.join(root, "*", "*.json")):
        if os.path.basename(os.path.dirname(path)) == own:
            continue
        try:
            with open(path, encoding="utf-8-sig") as f:
                yield json.load(f)
        except ValueError:
            print(f"warning: cannot read {path}; its numbers are not checked")


def taken(uo, own, designs_folder):
    """Animation bodies and items claimed by other uoa-custom folders or by other designs here."""
    bodies, items = set(), set()
    for manifest in manifests(uo, own):
        bodies.update(number(a["body"]) for a in manifest.get("animations", []))
        items.update(number(i["id"]) for i in manifest.get("items", []))
    for path in glob.glob(os.path.join(designs_folder, "*.json")):
        if os.path.splitext(os.path.basename(path))[0] == own:
            continue
        with open(path, encoding="utf-8") as f:
            slots = json.load(f).get("slots")
        if slots:
            bodies.add(slots["anim"])
            items.update(slots["items"])
    return bodies, items


def defined(uo, name):
    """Every number written at the start of a line of one of the client's .def or .txt tables."""
    found = set()
    try:
        path = uo.path(name)
    except FileNotFoundError:
        return found
    with open(path, encoding="latin1") as f:
        for line in f:
            words = line.split("#")[0].split()
            if words and words[0].isdigit():
                found.add(int(words[0]))
                if name.lower() in ("body.def", "equipconv.def"):
                    found.update(int(w) for w in words[:4] if w.isdigit())
    return found


LIST = "/mnt/project-files/uo-numeros/numeros.md"  # the project's list of numbers handed out


def listed():
    """(animation bodies, item ids) written down in that list."""
    if not os.path.exists(LIST):
        print(f"warning: no {LIST}: numbers already handed out are not known")
        return set(), set()
    with open(LIST, encoding="utf-8") as f:
        text = f.read()
    bodies = {int(n) for n in re.findall(r"(?m)^\|\s*body (\d+)", text)}
    items = {int(n, 16) for row in re.findall(r"(?m)^\|\s*ítem ([^|]*)\|", text) for n in re.findall(r"0x[0-9a-fA-F]+", row)}
    return bodies, items


def free_anim(uo, used):
    blocked = set(used) | listed()[0]
    for table in ("Bodyconv.def", "Body.def", "Equipconv.def", "mobtypes.txt"):
        blocked |= defined(uo, table)
    blocked |= {uo.item(i)["anim"] for i in range(65536)}
    gumps = defined(uo, "gump.def")
    for body in range(2048, 5536):
        first = uo.first_entry(body)
        entries = uo._aidx[first:first + 175]
        if body in blocked or ((entries[:, 0] >= 0) & (entries[:, 1] > 0)).any():
            continue
        if any(g < len(uo._gidx) and uo._gidx[g][0] >= 0 and uo._gidx[g][1] > 0 or g in gumps for g in (50000 + body, 60000 + body)):
            continue
        return body
    raise SystemExit("no free animation body between 2048 and 5535")


def free_items(uo, used):
    """Two consecutive items holding the client's 'unused' picture and no tiledata."""
    def picture(item):
        offset, length, _ = uo._tidx[item + 0x4000]
        return hashlib.md5(bytes(uo._art[offset:offset + length])).digest() if offset >= 0 and length > 0 else None

    pictures = {i: picture(i) for i in range(0x100, 0x4000)}
    unused = Counter(p for p in pictures.values() if p).most_common(1)[0][0]
    artdef = defined(uo, "art.def")
    used = set(used) | listed()[1]

    def free(item):
        info = uo.item(item)
        return (pictures.get(item) == unused and item not in used and item not in artdef
                and not (info["name"] or info["flags"] or info["anim"]))

    for item in range(0x3400, 0x3FFF, 2):
        if free(item) and free(item + 1):
            return [item, item + 1]
    raise SystemExit("no free pair of items")


def assign(uo, path, design):
    """Gives the design its numbers (kept in the file, so a rebuild keeps them) and checks them."""
    slug, folder = os.path.splitext(os.path.basename(path))[0], os.path.dirname(os.path.abspath(path))
    bodies, items = taken(uo, slug, folder)
    if "slots" not in design:
        design["slots"] = {"anim": free_anim(uo, bodies), "items": free_items(uo, items)}
        with open(path, encoding="utf-8") as f:
            saved = json.load(f)
        saved["slots"] = design["slots"]
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps(saved, indent=2, ensure_ascii=False) + "\n")
    elif design["slots"]["anim"] in bodies or items.intersection(design["slots"]["items"]):
        raise SystemExit("another folder or design already uses that animation body or item")
    return design["slots"]
