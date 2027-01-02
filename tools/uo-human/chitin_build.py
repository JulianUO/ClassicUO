# SPDX-License-Identifier: BSD-2-Clause
"""The chitin set for <game folder>/uoa-custom, every action and facing, plus the server script.

    python3 chitin_build.py --uo <game folder> --base base.json --out <folder>

chitin.py paints the pieces over the client's own armour (read here, never stored in the repository).
"""
import argparse
import json
import os
from multiprocessing import Pool

import numpy as np

import armor as A
import armor_build as B
import chitin as C
import encode
import prendas
from cloth import View, cropped
from uofiles import DIRECTIONS, PEOPLE_ACTIONS, Frame

FOLDER = "quitina"
HUE, PARTIAL_HUE = 2911, 0x40000
SIZE, ANCHOR = (160, 152), (80, 108)
PLATE = ["TYPE=t_armor", "ARMOR=30", "CANUSE=CAN_U_HUMAN"]
CLOTH = ["TYPE=t_clothing", "CANUSE=CAN_U_HUMAN", "TEVENTS=t_equipitem"]
# (piece, animation, item, item copied, layer, defname, name, properties, hit points)
PIECES = [
    ("yelmo", 2048, 0x3403, 0x2778, 6, "i_quitina_yelmo", "yelmo de quitina",
     PLATE + ["VALUE=225", "WEIGHT=17.0", "REQSTR=40"], "{50 60}"),
    ("peto", 2063, 0x3412, 0x2641, 13, "i_quitina_peto", "peto de quitina",
     PLATE + ["VALUE=375", "WEIGHT=25.0", "REQSTR=60"], "{50 60}"),
    ("brazales", 2049, 0x3404, 0x2780, 19, "i_quitina_hombreras", "hombreras quitina",
     PLATE + ["VALUE=270", "WEIGHT=15.0", "REQSTR=40"], "{50 60}"),
    ("guantes", 2064, 0x3413, 0x2643, 7, "i_quitina_guantes", "guantes de quitina",
     PLATE + ["VALUE=180", "WEIGHT=13.0", "REQSTR=30"], "{50 60}"),
    ("grebas", 2065, 0x3414, 0x2647, 4, "i_quitina_grebas", "grebas de quitina",
     PLATE + ["VALUE=300", "WEIGHT=20.0", "REQSTR=60"], "{50 60}"),
    ("capa", 2050, 0x3405, 0x1515, 20, "i_quitina_capa", "capa de elitros",
     CLOTH + ["VALUE=70", "WEIGHT=3.0", "REQSTR=10"], "{36 48}"),
]
G = {}                                           # shared with the worker processes


def seal(img):
    """Only the shell stays grey in the client's 15 bits; anything else that would round to a grey is warmed,
    or the dye would take it."""
    rgb = img[..., :3].astype(int)
    shell = (rgb[..., 0] == rgb[..., 1]) & (rgb[..., 1] == rgb[..., 2])
    five = (rgb * 31 + 127) // 255
    wrong = (img[..., 3] > 0) & ~shell & (five[..., 0] == five[..., 1]) & (five[..., 1] == five[..., 2])
    warm = np.where(five[..., 0] < 31, five[..., 0] + 1, 31)
    out = img.copy()
    out[..., 0][wrong] = np.rint(warm * 255 / 31).astype(np.uint8)[wrong]
    out[..., 2][wrong & (warm == 31)] = 247
    return out


def light_range(frames):
    values = np.concatenate([f.points()[1] for f in frames]).astype(float) @ A.LUMA
    return np.percentile(values, 2), np.percentile(values, 98)


def on_canvas(frame):
    canvas = np.zeros((SIZE[1], SIZE[0], 4), np.uint8)
    x, y = ANCHOR[0] + frame.left, ANCHOR[1] + frame.top
    h, w = frame.img.shape[:2]
    canvas[y:y + h, x:x + w] = frame.img
    return canvas


def sprite(piece, a, d, i):
    """One frame of a piece, on the canvas; None when the original has nothing there."""
    frames = A.uo.block(C.PIECES[piece], a, d)
    if not frames or i >= len(frames) or not frames[i].img.size:
        return None
    img = on_canvas(frames[i])
    if piece == "capa":
        name = PEOPLE_ACTIONS[a]
        marks = prendas.sprite_marks(G["base"], a, name, i, View(d, 1.0, ANCHOR))
        return seal(C.cape_frame(img, marks, d, name))
    out = C.armour(piece, img, *G["light"][piece])
    if piece == "brazales":
        C.sleeves_with_thorns(out, img, 5)
    return seal(out)


def job(task):
    piece, a = task
    result = {}
    for d in range(DIRECTIONS):
        result[d] = []
        for i in range(len(A.uo.block(400, a, d))):
            img = sprite(piece, a, d, i)
            filled = img is not None and img[..., 3].any()
            result[d].append(cropped(img, ANCHOR) if filled else Frame(B.EMPTY.copy(), 0, 0))
    return piece, a, result


def prepare(uo, base):
    A.uo = uo
    stand = {piece: [f for d in range(DIRECTIONS) for f in [A.standing(anim, d)] if f is not None and f.img.size]
             for piece, anim in C.PIECES.items() if piece != "capa"}
    G.update(base=base, light={piece: light_range(frames) for piece, frames in stand.items()})


# ---- paperdoll and ground pictures ------------------------------------------------
def gump_of(gump_id):
    img = A.uo.gump(gump_id)
    return None if img is None else np.array(img)


def paperdoll(piece, female):
    anim = C.PIECES[piece]
    if piece == "capa":
        original = gump_of((60000 if female else 50000) + anim)
        return seal(C.cape_gump(original, gump_of(13 if female else 12), female))
    # the client's women's pictures of the helm and the dragon set are different armour (no horns, plain
    # plate), so only the sleeves use theirs
    original = gump_of((60000 if female and piece == "brazales" else 50000) + anim)
    solid = original[..., 3] > 0
    hair = solid & (original[..., :3].max(-1) <= 10)       # the black that hides the character's hair
    work = original.copy()
    work[hair] = 0
    if female and piece == "brazales":                     # their reds are lit brighter than the men's
        work = as_lit(work, gump_of(50000 + anim))
    values = original[..., :3][solid & ~hair].astype(float) @ A.LUMA
    out = C.armour(piece, work, np.percentile(values, 2), np.percentile(values, 98), True)
    if piece == "brazales":
        C.sleeves_with_thorns(out, work, 8)
    out[hair] = (8, 0, 0, 255)
    return seal(out)


def as_lit(picture, like):
    """picture with its red channel scaled so its lacquer is as light as that of like."""
    def lacquer(img):
        r, g, b = (img[..., k].astype(float) for k in range(3))
        return r[(img[..., 3] > 0) & (r - np.maximum(g, b) > 22) & (r > 40)].mean()
    out = picture.copy()
    out[..., 0] = np.clip(picture[..., 0] * (lacquer(like) / lacquer(picture)), 0, 255)
    return out


def ground(piece, item):
    art = np.array(A.uo.art(item))
    solid = art[..., 3] > 0
    values = art[..., :3][solid].astype(float) @ A.LUMA
    lo, hi = np.percentile(values, 2), np.percentile(values, 98)
    if piece != "capa":
        return seal(C.armour(piece, art, lo, hi))
    v = C.light(art, solid, lo, hi)
    out = np.zeros_like(art)
    C.shell(out, solid, C.gloss(v * .72))
    p = np.pad(solid, 1)
    rim = solid & ~(p[1:-1, :-2] & p[1:-1, 2:] & p[2:, 1:-1] & p[:-2, 1:-1])
    C.fixed(out, rim, C.IVORY, .2 + v * .45)
    return seal(out)


# ---- the server's script ------------------------------------------------------------
def sphere_script():
    lines = ["// Set de quitina: generado por tools/uo-human/chitin_build.py",
             "// En el juego: .set_quitina   (el caparazon se tine con cualquier tina)", ""]
    for _, _, item, _, layer, defname, name, props, hits in PIECES:
        lines += [f"[ITEMDEF 0{item:x}]", f"DEFNAME={defname}", f"NAME={name}", f"LAYER={layer}", *props,
                  "CATEGORY=Provisions - Armor", "SUBSECTION=Sets UOA", f"DESCRIPTION={name}", "",
                  "ON=@Create", f"HITPOINTS={hits}", f"COLOR=0{HUE:x}", ""]
    lines.append("[FUNCTION set_quitina]")
    for row in PIECES:
        lines += [f"SERV.NEWITEM {row[5]}", "NEW.CONT=<SRC.FINDLAYER.21.UID>"]
    return "\r\n".join(lines + ["", "[EOF]", ""])


def build(uo, base, out, log=print):
    prepare(uo, base)
    folder = os.path.join(out, "uoa-custom", FOLDER)
    os.makedirs(folder, exist_ok=True)
    os.makedirs(os.path.join(out, "sphere"), exist_ok=True)

    def write(name, data):
        with open(os.path.join(folder, name), "wb") as f:
            f.write(data)

    tasks = [(row[0], a) for row in PIECES for a in range(len(PEOPLE_ACTIONS))]
    with Pool(os.cpu_count()) as pool:
        frames = {(piece, a): result for piece, a, result in pool.imap_unordered(job, tasks)}
    log("animations drawn")
    manifest = {"animations": [], "items": [], "gumps": [],
                "hues": [{"id": HUE, "colors": [int(c) for c in encode.color16(C.hue_table() * 255 / 31)]}]}
    for piece, anim, item, copy, layer, _, name, *_rest in PIECES:
        blocks = [B.block(frames[piece, a][d]) if frames[piece, a][d] else None
                  for a in range(len(PEOPLE_ACTIONS)) for d in range(DIRECTIONS)]
        write(f"{piece}.vd", encode.vd(blocks))
        manifest["animations"].append({"body": anim, "vd": f"{piece}.vd", "type": "equipment"})
        for gump_id, female in ((50000 + anim, False), (60000 + anim, True)):
            write(f"{gump_id}.gump", encode.gump(paperdoll(piece, female)))
            manifest["gumps"].append({"id": gump_id, "file": f"{gump_id}.gump"})
        write(f"{item}.art", encode.art(ground(piece, copy)))
        manifest["items"].append({"id": f"0x{item:04X}", "copy": f"0x{copy:04X}", "name": name[:19], "layer": layer,
                                  "anim": anim, "art": f"{item}.art",
                                  "flags": A.uo.item(copy)["flags"] | PARTIAL_HUE})
        log(f"{piece}: anim {anim}, item 0x{item:04X}")
    write("manifest.json", (json.dumps(manifest, indent=1) + "\n").encode())
    with open(os.path.join(out, "sphere", "iQuitina.scp"), "wb") as f:
        f.write(sphere_script().encode("ascii"))
    return frames


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--uo", required=True, help="game folder (read only)")
    parser.add_argument("--base", required=True, help="base.json from base.py")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    with open(args.base) as f:
        build(A.Files(args.uo), json.load(f), args.out)


if __name__ == "__main__":
    main()
