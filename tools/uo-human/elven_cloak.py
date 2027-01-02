# SPDX-License-Identifier: BSD-2-Clause
"""The elven cloak of the films, for <game folder>/uoa-custom: every action and facing, plus the server script.

    python3 elven_cloak.py --uo <game folder> --base base.json --out <folder>

Two items. The cloak (layer 20) keeps the shape and motion of the original cape (anim 468). The client draws
a cloak behind the body when the character faces the viewer, so what has to lie over the shoulders there is a
second item on the neck layer: the shoulder wrap with the lowered hood and the leaf brooch, cut from the top
of the original robe (anim 469). In the other facings the cloak is drawn on top, so its frames carry the wrap
too. The original art is read at build time and never stored here.
"""
import argparse
import json
import os
from multiprocessing import Pool

import numpy as np

import armor as A
import armor_build as B
import encode
import nomad_build as NB
import prendas
from cloth import Mesh, View, cropped, hash_noise, paint
from uofiles import DIRECTIONS, PEOPLE_ACTIONS, Frame

FOLDER = "capa-elfica"
CAPE_ANIM, ROBE_ANIM = 468, 469                  # the originals the shapes come from
SIZE, ANCHOR = NB.SIZE, NB.ANCHOR
PARTIAL_HUE = NB.PARTIAL_HUE
CLOTHES = ["TYPE=t_clothing", "CANUSE=CAN_U_HUMAN", "TEVENTS=t_equipitem"]
# (piece, animation, item, item copied, layer, defname, name, properties, hit points)
PIECES = [
    ("capa", 2061, 0x3410, 0x1515, 20, "i_capa_elfica", "capa elfica",
     ["VALUE=70", "WEIGHT=3.0", "REQSTR=10"], "{36 48}"),
    ("broche", 2062, 0x3411, 0x1413, 10, "i_broche_lorien", "broche de Lorien",
     ["VALUE=90", "WEIGHT=1.0"], "{36 48}"),
]
# the dyes: the colours of the grey ramp, dark to light
HUES = {
    "verde": (2909, [(0, 0, 0), (9, 13, 8), (20, 30, 17), (35, 50, 29), (52, 71, 42), (72, 94, 57),
                     (97, 119, 77), (130, 148, 104), (178, 190, 146)]),
    "gris": (2910, [(0, 0, 0), (11, 12, 11), (24, 27, 24), (41, 46, 40), (61, 67, 58), (84, 91, 79),
                    (111, 118, 103), (143, 150, 131), (188, 193, 173)]),
}
DEFAULT_HUE = HUES["verde"][0]

# the leaf of Lorien. s silver, w bright silver, g green, d dark green
BROOCH_COLOURS = {"s": (150, 164, 172), "w": (220, 230, 238), "g": (74, 140, 66), "d": (40, 88, 44),
                  "o": (14, 20, 14)}
BROOCH_GUMP = [
    "wws..........",
    "w.ws.........",
    ".wsws........",
    "..swwssss....",
    "..sgwggggs...",
    "..sggwggggs..",
    "..sdggwggggs.",
    "...sdggwgggs.",
    "...sddggwgs..",
    "....ssddgws..",
    "......sssws..",
    "..........ws.",
    "...........w.",
]
BROOCH_SMALL = ["ws.", "sgg", ".gw", "..w"]      # on the character, facing the viewer
BROOCH_SIDE = ["w", "g"]


# ---- the cloth ------------------------------------------------------------------------
def weave(u, v, block, amount):
    """Small blocks of twill that change direction like a herringbone, as the film cloth."""
    u, v = np.rint(u).astype(int), np.rint(v).astype(int)
    flip = np.where((u // block + v // block) % 2 == 0, 1, -1)
    rib = np.where((u + flip * v) % 4 < 2, 1.0, -1.0)
    fleck = hash_noise(u + 200, v + 200, 11)
    return amount * rib + np.where(fleck > .93, amount, 0) - np.where(fleck < .06, amount, 0)


def greys(value):
    """value 0 (darkest) .. 1 -> the 5-bit grey that the client dyes, as 8-bit."""
    level = np.clip(np.rint(3 + np.clip(value, 0, 1) * 25), 1, 31)
    return np.rint(level * 255 / 31).astype(np.uint8)


def cloth_pixels(out, where, value):
    out[..., :3][where] = greys(value[where])[:, None]
    out[..., 3][where] = 255


def stamp(out, pattern, x, y, outline=False):
    """A small pixel drawing with its middle at (x, y), with a dark line round it if asked."""
    h, w = len(pattern), len(pattern[0])
    marks = {}
    x0, y0 = int(np.floor(x - w / 2 + .5)), int(np.floor(y - h / 2 + .5))
    for j, row in enumerate(pattern):
        for k, mark in enumerate(row):
            if mark in BROOCH_COLOURS:
                marks[x0 + k, y0 + j] = mark
    if outline:
        for px, py in list(marks):
            for near in ((px + 1, py), (px - 1, py), (px, py + 1), (px, py - 1)):
                marks.setdefault(near, "o")
    for (px, py), mark in marks.items():
        if 0 <= px < out.shape[1] and 0 <= py < out.shape[0]:
            out[py, px] = [*BROOCH_COLOURS[mark], 255]


def hue_table(name):
    ramp = np.array(HUES[name][1], float)
    at = np.linspace(0, 31, len(ramp))
    return np.stack([np.interp(np.arange(32), at, ramp[:, k]) for k in range(3)], -1).astype(np.uint8)


def dyed(img, name):
    """What the client shows for a partial hue: greys take the dye, everything else stays."""
    out = img.copy()
    five = img[..., :3].astype(int) >> 3
    grey = (five[..., 0] == five[..., 1]) & (five[..., 1] == five[..., 2]) & (img[..., 3] > 0)
    out[..., :3][grey] = hue_table(name)[five[..., 0]][grey]
    return out


# ---- one animation frame --------------------------------------------------------------
def body_axes(shape, neck, waist):
    """For every pixel: how far down the trunk from the neck (t) and how far to the side (s)."""
    down = waist - neck
    down = down / max(np.linalg.norm(down), 1e-6)
    yy, xx = np.mgrid[:shape[0], :shape[1]]
    rx, ry = xx + .5 - neck[0], yy + .5 - neck[1]
    return rx * down[0] + ry * down[1], rx * down[1] - ry * down[0], down


def joints(base, pose, a, j, d):
    view = View(d, 1.0, ANCHOR)
    marks = prendas.sprite_marks(base, a, pose["name"], j, view)
    entry = base["actions"][pose["name"]][min(j, len(base["actions"][pose["name"]]) - 1)]
    head, chest = (np.array(entry[k]["xyz"][0]) for k in ("head", "chest"))
    neck3 = chest + .72 * (head - chest)
    forward = pose["torso"].R @ np.array([0.0, 0.0, 1.0])
    facing = float((view.m @ forward)[2])                      # > 0: we see the front
    flat = lambda p: view(np.asarray(p, float)[None])[0, :2]
    return dict(neck=np.asarray(marks["neck"], float), waist=np.asarray(marks["waist"], float), facing=facing,
                throat=flat(neck3 + forward * 4.6 + np.array([0, -1.6, 0])),
                breast=flat(chest + forward * 7.0 + np.array([0, -5.0, 0])),
                shoulders=view(np.array(pose["shoulders"]))[:, :2])


def wrap_frame(robe, at):
    """The shoulder wrap and lowered hood: the top of the original robe, open under the brooch."""
    solid = robe[..., 3] > 0
    out = np.zeros_like(robe)
    if not solid.any():
        return out
    neck = at["neck"]
    t, s, down = body_axes(solid.shape, neck, at["waist"])
    across = np.array([down[1], -down[0]])
    half = max(np.abs((at["shoulders"] - neck) @ across).max(), 4.0)
    side = np.clip(np.abs(s) / half, 0, 1)
    if at["facing"] < -.2:                                      # the back: the hood hangs to a point
        length = 13.0 - 4.5 * side
    else:
        length = 6.5 + 4.0 * side
    keep = solid & (t < length) & (np.abs(s) < half + 3.5)

    if at["facing"] > -.2:                                      # opening from the brooch downwards
        throat, breast = at["throat"], at["breast"]
        line = breast - throat
        span = max(np.linalg.norm(line), 1e-6)
        line = line / span
        yy, xx = np.mgrid[:solid.shape[0], :solid.shape[1]]
        rx, ry = xx + .5 - throat[0], yy + .5 - throat[1]
        along = rx * line[0] + ry * line[1]
        off = np.abs(rx * line[1] - ry * line[0])
        keep &= ~((along > 1.0) & (off < (along - 1.0) * .55))

    value = np.clip((robe[..., 0].astype(float) - 40) / 225, 0, 1)
    value = value + weave(s, t, 3, .055) + .02
    low = keep & ~grow_down(keep, down)                         # the hem of the wrap
    value = np.where(low, value * .45, value)
    cloth_pixels(out, keep, value)

    if at["facing"] > .35:
        stamp(out, BROOCH_SMALL, at["throat"][0], at["throat"][1] + 1)
    elif at["facing"] > -.2:
        stamp(out, BROOCH_SIDE, at["throat"][0], at["throat"][1] + 1)
    return out


def grow_down(mask, down):
    """True where the pixel one step further down the body is also in the mask."""
    dy, dx = int(round(down[1])), int(round(down[0]))
    return np.roll(mask, (-dy, -dx), (0, 1))


def cape_frame(cape, wrap, at, d):
    solid = cape[..., 3] > 0
    out = np.zeros_like(cape)
    if solid.any():
        neck = at["neck"]
        t, s, _ = body_axes(solid.shape, neck, at["waist"])
        value = np.clip((cape[..., 0].astype(float) - 30) / 185, 0, 1) * .92 + weave(s, t, 3, .045)
        value = np.where(cape[..., 0] < 24, .04, value)             # the original's own dark outline
        cloth_pixels(out, solid, value)

        ys, xs = np.nonzero(solid)
        away = np.array([xs.mean() + .5, ys.mean() + .5]) - neck
        along = away / np.linalg.norm(away) if np.linalg.norm(away) > 4 else np.array([0.0, 1.0])
        gap, _, length = prendas.far_edge(solid, neck, along)
        hem = solid & (length > 18)
        cloth_pixels(out, hem & (gap < 1.3), value * .55)           # a plain sewn hem
        cloth_pixels(out, hem & (gap >= 1.3) & (gap < 2.4), value + .10)
    if d > 0:                                                       # drawn over the body: wrap goes on top
        worn = wrap[..., 3] > 0
        shadow = solid & ~worn & np.roll(worn, 1, 0)
        cloth_pixels(out, shadow, (out[..., 0].astype(float) * 31 / 255 - 3) / 25 * .6)
        out[worn] = wrap[worn]
    return out


def job(a):
    """All frames of both pieces in one action."""
    base, posed = G["base"], G["posed"]
    result = {"capa": {}, "broche": {}}
    for d in range(DIRECTIONS):
        result["capa"][d], result["broche"][d] = [], []
        capes, robes = A.uo.block(CAPE_ANIM, a, d), A.uo.block(ROBE_ANIM, a, d)
        for i in range(len(A.uo.block(400, a, d))):
            j = min(i, len(base["actions"][PEOPLE_ACTIONS[a]]) - 1)
            at = joints(base, posed[a, j], a, j, d)
            robe = NB.on_canvas(robes[i] if i < len(robes) else None)
            cape = NB.on_canvas(capes[i] if i < len(capes) else None)
            wrap = wrap_frame(robe, at)
            for piece, img in (("broche", wrap), ("capa", cape_frame(cape, wrap, at, d))):
                frame = cropped(img, ANCHOR) if img[..., 3].any() else Frame(B.EMPTY.copy(), 0, 0)
                result[piece][d].append(frame)
    return a, result


G = {}


def prepare(uo, base):
    A.uo = uo
    G.update(base=base, posed=NB.poses(base))


# ---- paperdoll pictures -------------------------------------------------------------
def cape_gump(female):
    original = np.array(A.uo.gump((60000 if female else 50000) + CAPE_ANIM))
    solid = original[..., 3] > 0
    grey = original[..., 0].astype(float)
    out = np.zeros_like(original)
    yy, xx = np.mgrid[:solid.shape[0], :solid.shape[1]]
    edge = solid & (grey >= 28)                              # the turned outer side, lit in the original
    inside = solid & ~edge
    folds = .34 + .13 * np.sin(xx * .50 + yy * .055) + .07 * np.sin(xx * .21 - yy * .02) \
        - .16 * np.clip((115 - yy) / 40, 0, 1)               # the same cloth inside, in shade
    value = np.where(edge, np.clip((grey - 20) / 120, 0, 1) * .85 + .08, folds)
    value = value + weave(xx, yy, 5, .06)
    cloth_pixels(out, solid, value)
    for x in range(solid.shape[1]):
        rows = np.nonzero(solid[:, x])[0]
        if rows.size and rows[-1] > 180:
            bottom = rows[-1]
            cloth_pixels(out[:, x], solid[:, x] & (yy[:, x] > bottom - 2), value[:, x] * .5)
            cloth_pixels(out[:, x], solid[:, x] & (yy[:, x] >= bottom - 4) & (yy[:, x] <= bottom - 2),
                         value[:, x] + .14)
    return out


def smooth(values, mask, times=3):
    """Average each pixel with its neighbours inside the mask."""
    for _ in range(times):
        total, count = np.where(mask, values, 0.0), mask.astype(float)
        for shift in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            total = total + np.roll(np.where(mask, values, 0.0), shift, (0, 1))
            count = count + np.roll(mask.astype(float), shift, (0, 1))
        values = np.where(mask, total / np.maximum(count, 1), values)
    return values


def wrap_gump(female):
    original = np.array(A.uo.gump((60000 if female else 50000) + ROBE_ANIM))
    middle = prendas.GUMP_CENTRE + .5
    original = prendas.narrow(original, middle, 86, 14, .06)
    solid = original[..., 3] > 0
    out = np.zeros_like(original)
    yy, xx = np.mgrid[:solid.shape[0], :solid.shape[1]]
    side = np.abs(xx + .5 - middle)
    throat = 93
    # the front edge falls from the clasp outwards, over the chest and down past the upper arm
    lower = 101 + .45 * np.clip(side, 0, 34) + .8 * np.sin(xx * .35)
    opening = (yy > throat) & (side < (yy - throat) * .95)
    keep = solid & (yy < lower) & (side < 37) & ~opening
    shape = smooth(original[..., 0].astype(float), solid, 6)
    angle = np.arctan2(xx + .5 - middle, yy - (throat - 14))
    folds = .10 * np.sin(angle * 11 + np.sin(yy * .19)) + .05 * np.sin(angle * 23)
    value = np.clip((shape - 20) / 165, 0, 1) * .7 + .17 + folds * np.clip((yy - throat + 8) / 14, 0, 1)
    value = value + weave(xx, yy, 5, .06)
    for depth, factor in ((1, .42), (2, .7)):
        below = np.zeros(keep.shape, bool)
        below[:-depth] = keep[depth:]
        value = np.where(keep & ~below, value * factor, value)
    rim = keep & (np.roll(opening, 1, 1) | np.roll(opening, -1, 1))
    value = np.where(rim, value * .55, value)
    value = np.where(keep & ~prendas.grow(~solid, 1), value, value * .55)
    cloth_pixels(out, keep, value)
    stamp(out, BROOCH_GUMP, middle + 1, throat + 2, outline=True)
    return out


def paperdoll(piece, female):
    return (cape_gump if piece == "capa" else wrap_gump)(female)


# ---- the items on the ground ----------------------------------------------------------
def folded():
    """The cloak folded: two soft layers of the cloth."""
    m = Mesh()
    rows, cols = 30, 30
    u, v = np.meshgrid(np.linspace(-1, 1, cols), np.linspace(0, 1, rows))
    for layer, (dx, dz, shrink) in enumerate(((0, 0, 1.0), (.8, -1.2, .92))):
        x = u * 13.0 * shrink + dx + 1.2 * np.sin(v * 4 + layer)
        z = (v * 2 - 1) * 10.0 * shrink + dz + .8 * np.sin(u * 5 + layer)
        y = 1.0 + layer * 2.4 + .9 * np.sin(u * 7 + v * 3) * (1 - np.abs(u) ** 4) - 1.6 * np.abs(u) ** 6
        m.grid(np.stack([x, y, z], -1), 0, .09 * np.sin(u * 7 + v * 3) + .05 * layer)
    return m


def ground(piece):
    if piece == "broche":
        img = np.zeros((len(BROOCH_GUMP) + 4, 44, 4), np.uint8)
        stamp(img, BROOCH_GUMP, 22, img.shape[0] / 2, outline=True)
        return img
    grey = [dict(ramp=[(8, 8, 8), (250, 250, 250)])]
    view = View(1, 1.15, (64, 64), elevation=.75)
    big = paint(folded(), view, (128, 120), grey, grain=.04, outline=.6, levels=16)
    ys, xs = np.nonzero(big[..., 3])
    part = big[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    yy, xx = np.mgrid[:part.shape[0], :part.shape[1]]
    solid = part[..., 3] > 0
    value = part[..., 0] / 255 * .9 + weave(xx, yy, 4, .06)
    out = np.zeros_like(part)
    cloth_pixels(out, solid, value)
    stamp(out, BROOCH_GUMP, part.shape[1] * .36, part.shape[0] * .45, outline=True)
    width = max(out.shape[1], 44)
    left = (width - out.shape[1]) // 2
    return np.pad(out, ((0, 0), (left, width - out.shape[1] - left), (0, 0)))


# ---- the server's script ------------------------------------------------------------
def sphere_script():
    lines = ["// Capa elfica: generada por tools/uo-human/elven_cloak.py",
             "// En el juego: .set_capa_elfica (verde)  .set_capa_elfica_gris (la de la pelicula)", ""]
    for piece, _, item, _, layer, defname, name, props, hits in PIECES:
        lines += [f"[ITEMDEF 0{item:x}]", f"DEFNAME={defname}", f"NAME={name}", f"LAYER={layer}", *CLOTHES, *props,
                  "CATEGORY=Provisions - Armor", "SUBSECTION=Sets UOA", f"DESCRIPTION={name}", "",
                  "ON=@Create", f"HITPOINTS={hits}", f"COLOR=0{DEFAULT_HUE:x}", ""]
    for function, hue in (("set_capa_elfica", None), ("set_capa_elfica_gris", HUES["gris"][0])):
        lines.append(f"[FUNCTION {function}]")
        for row in PIECES:
            lines.append(f"SERV.NEWITEM {row[5]}")
            if hue:
                lines.append(f"NEW.COLOR=0{hue:x}")
            lines.append("NEW.CONT=<SRC.FINDLAYER.21.UID>")
        lines.append("")
    return "\r\n".join(lines + ["[EOF]", ""])


def build(uo, base, out, log=print):
    prepare(uo, base)
    folder = os.path.join(out, "uoa-custom", FOLDER)
    os.makedirs(folder, exist_ok=True)
    os.makedirs(os.path.join(out, "sphere"), exist_ok=True)

    def write(name, data):
        with open(os.path.join(folder, name), "wb") as f:
            f.write(data)

    with Pool(os.cpu_count()) as pool:
        frames = dict(pool.map(job, range(len(PEOPLE_ACTIONS))))
    log("animations drawn")
    manifest = {"animations": [], "items": [], "gumps": [], "hues": [
        {"id": number, "colors": [int(c) for c in encode.color16(hue_table(name))]}
        for name, (number, _) in HUES.items()]}
    for piece, anim, item, copy, layer, _, name, *_rest in PIECES:
        blocks = [B.block(frames[a][piece][d]) if frames[a][piece][d] else None
                  for a in range(len(PEOPLE_ACTIONS)) for d in range(DIRECTIONS)]
        write(f"{piece}.vd", encode.vd(blocks))
        manifest["animations"].append({"body": anim, "vd": f"{piece}.vd", "type": "equipment"})
        for gump_id, female in ((50000 + anim, False), (60000 + anim, True)):
            write(f"{gump_id}.gump", encode.gump(paperdoll(piece, female)))
            manifest["gumps"].append({"id": gump_id, "file": f"{gump_id}.gump"})
        write(f"{item}.art", encode.art(ground(piece)))
        manifest["items"].append({"id": f"0x{item:04X}", "copy": f"0x{copy:04X}", "name": name[:19], "layer": layer,
                                  "anim": anim, "art": f"{item}.art",
                                  "flags": A.uo.item(copy)["flags"] | PARTIAL_HUE})
        log(f"{piece}: anim {anim}, item 0x{item:04X}")
    write("manifest.json", (json.dumps(manifest, indent=1) + "\n").encode())
    with open(os.path.join(out, "sphere", "iCapaElfica.scp"), "wb") as f:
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
