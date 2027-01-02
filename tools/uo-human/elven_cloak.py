# SPDX-License-Identifier: BSD-2-Clause
"""The elven cloak of the films, for <game folder>/uoa-custom: every action and facing, plus the server script.

    python3 elven_cloak.py --uo <game folder> --base base.json --out <folder>

Two items. The cloak (layer 20) is the original cape (anim 468) with its shape and motion, woven and with its
chain turned into a cloth strap and a leaf brooch. The client draws a cloak behind the body when the character
faces the viewer, so the brooch is also a small item of its own on the neck layer. The original art is read at
build time and never stored here.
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
CAPE_ANIM = 468                                  # the original the shape comes from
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
DEFAULT_HUE = HUES["gris"][0]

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
BROOCH_DOLL = [                                  # on the paperdoll
    "ww.....",
    ".wss...",
    ".sgwgs.",
    ".sggwgs",
    "..sgsws",
    "....s.w",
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


def grain(x, y):
    """The cloth seen close: a faint twill and an uneven yarn, nothing that reads as a pattern."""
    x, y = np.rint(x).astype(int), np.rint(y).astype(int)
    twill = np.where((x + y) % 3 == 0, .018, -.009)
    yarn = (hash_noise(x + 200, y + 200, 11) + hash_noise(x // 2 + 300, y + 300, 5) - 1) * .028
    return twill + yarn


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


def brooch_frame(shape, at):
    """The brooch alone, at the throat, while we can see the front."""
    out = np.zeros(shape, np.uint8)
    if at["facing"] > .35:
        stamp(out, BROOCH_SMALL, at["throat"][0], at["throat"][1] + 1, outline=True)
    elif at["facing"] > -.2:
        stamp(out, BROOCH_SIDE, at["throat"][0], at["throat"][1] + 1, outline=True)
    return out


def cape_frame(cape, at):
    """The original frame, woven, with a sewn hem; its chain becomes a cloth strap with the brooch."""
    solid = cape[..., 3] > 0
    out = np.zeros_like(cape)
    if not solid.any():
        return out
    neck = at["neck"]
    t, s, _ = body_axes(solid.shape, neck, at["waist"])
    chain = solid & (np.abs(cape[..., 0].astype(int) - cape[..., 2]) > 24)
    value = np.clip((cape[..., 0].astype(float) - 30) / 185, 0, 1) * .92 + .06 + weave(s, t, 3, .055)
    value = np.where(cape[..., 0] < 24, .04, value)             # the original's own dark outline
    value = np.where(chain, .46 + weave(s, t, 3, .045), value)
    cloth_pixels(out, solid, value)

    ys, xs = np.nonzero(solid)
    away = np.array([xs.mean() + .5, ys.mean() + .5]) - neck
    along = away / np.linalg.norm(away) if np.linalg.norm(away) > 4 else np.array([0.0, 1.0])
    gap, _, length = prendas.far_edge(solid, neck, along)
    hem = solid & (length > 18)
    cloth_pixels(out, hem & (gap < 1.3), value * .55)
    cloth_pixels(out, hem & (gap >= 1.3) & (gap < 2.4), value + .10)
    if at["facing"] > -.2:
        brooch = brooch_frame(out.shape, at)
        out[brooch[..., 3] > 0] = brooch[brooch[..., 3] > 0]
    return out


def job(a):
    """All frames of both pieces in one action."""
    base, posed = G["base"], G["posed"]
    result = {"capa": {}, "broche": {}}
    for d in range(DIRECTIONS):
        result["capa"][d], result["broche"][d] = [], []
        capes = A.uo.block(CAPE_ANIM, a, d)
        for i in range(len(A.uo.block(400, a, d))):
            j = min(i, len(base["actions"][PEOPLE_ACTIONS[a]]) - 1)
            at = joints(base, posed[a, j], a, j, d)
            cape = NB.on_canvas(capes[i] if i < len(capes) else None)
            for piece, img in (("broche", brooch_frame(cape.shape, at)), ("capa", cape_frame(cape, at))):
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
    folds = .17 + .06 * np.sin(xx * .50 + yy * .055) + .03 * np.sin(xx * .21 - yy * .02) \
        - .05 * np.clip((115 - yy) / 40, 0, 1)               # the inside stays in shade, never black
    lit = np.clip((grey - 20) / 120, 0, 1) * .85 + .08
    turned = edge.astype(float)                              # no hard line between inside and outside
    for _ in range(5):
        turned = sum(np.roll(turned, shift, axis) for shift, axis in ((1, 0), (-1, 0), (1, 1), (-1, 1))) / 4
    weight = np.clip(np.where(edge, .35 + turned, turned * .8), 0, 1)
    value = folds + (lit - folds) * weight
    body = np.array(A.uo.gump(13 if female else 12))[..., 3] > 0
    for reach in (2, 5):                                     # the wearer's shadow on the cloth
        value = np.where(prendas.grow(body, reach), value - .035, value)
    value = value + grain(xx, yy)
    cloth_pixels(out, solid, value)
    for x in range(solid.shape[1]):
        rows = np.nonzero(solid[:, x])[0]
        if rows.size and rows[-1] > 180:
            bottom = rows[-1]
            cloth_pixels(out[:, x], solid[:, x] & (yy[:, x] > bottom - 2), value[:, x] * .5)
            cloth_pixels(out[:, x], solid[:, x] & (yy[:, x] >= bottom - 4) & (yy[:, x] <= bottom - 2),
                         value[:, x] + .14)
    shoulders(out, female)
    stamp(out, BROOCH_DOLL, CLASP[0], CLASP[1] + 1, outline=True)
    return out


def brooch_gump(female):
    out = np.zeros_like(np.array(A.uo.gump((60000 if female else 50000) + CAPE_ANIM)))
    stamp(out, BROOCH_DOLL, CLASP[0], CLASP[1] + 1, outline=True)
    return out


CLASP = (92, 89)                                 # where the two edges meet, on the paperdoll
# each side: the cloth lying on the shoulder, from the neck over the top of the arm and back to the clasp
SHOULDERS = (                                     # wider than the body: its outline trims the cloth
    [(86, 80), (78, 80), (64, 82), (58, 90), (59, 99), (65, 99), (69, 97), (73, 94), (78, 91), (84, 89), (92, 89)],
    [(98, 80), (106, 80), (119, 82), (126, 90), (125, 100), (119, 100), (115, 98), (111, 95), (106, 91), (100, 89),
     (92, 89)])
RIDGE = (((82, 82), (70, 85), (65, 93)), ((102, 82), (114, 85), (120, 93)))
# and what falls from the shoulder behind the arm down to the sides of the original cape
DRAPES = (
    [(69, 86), (65, 93), (63, 104), (62, 122), (63, 130), (74, 126), (76, 100)],
    [(115, 86), (119, 94), (121, 106), (123, 122), (122, 130), (110, 126), (108, 100)])
FOLDS = (                                        # one crease from the clasp to the outer hem
    [((88, 87), (77, 86)), ((77, 86), (68, 90))],
    [((96, 87), (107, 86)), ((107, 86), (116, 90))])


def polygon(shape, points):
    """The pixels whose middle is inside the polygon."""
    yy, xx = np.mgrid[:shape[0], :shape[1]]
    px, py = xx + .5, yy + .5
    inside = np.zeros(shape, bool)
    for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]):
        if y0 != y1:
            crosses = (py >= min(y0, y1)) & (py < max(y0, y1))
            inside ^= crosses & (px < x0 + (py - y0) * (x1 - x0) / (y1 - y0))
    return inside


def distance(shape, a, b):
    yy, xx = np.mgrid[:shape[0], :shape[1]]
    ab = np.subtract(b, a).astype(float)
    t = np.clip(((xx - a[0]) * ab[0] + (yy - a[1]) * ab[1]) / (ab @ ab), 0, 1)
    return np.hypot(xx - a[0] - t * ab[0], yy - a[1] - t * ab[1])


def shoulders(out, female):
    """The cloth over both shoulders, on the body's own outline, running into the fall of the cape."""
    body = np.array(A.uo.gump(13 if female else 12))[..., 3] > 0
    yy, xx = np.mgrid[:body.shape[0], :body.shape[1]]
    shape = body.shape

    for points, side in zip(DRAPES, (-1, 1)):                # behind: only where the body is not
        drape = polygon(shape, points) & ~body & (out[..., 3] == 0)
        value = .21 + .07 * np.sin(xx * .55 + yy * .06) + grain(xx, yy)
        cloth_pixels(out, drape, value)

    for side, points in enumerate(SHOULDERS):
        cover = polygon(shape, points) & prendas.grow(body, 1)
        # light along the ridge of the shoulder, shade towards the hem and the neck
        ridge = np.minimum(distance(shape, RIDGE[side][0], RIDGE[side][1]),
                           distance(shape, RIDGE[side][1], RIDGE[side][2]))
        value = .48 - .020 * np.minimum(ridge, 9) - .08 * np.clip((np.abs(xx - CLASP[0]) - 20) / 7, 0, 1)
        for crease in FOLDS:
            near = np.minimum(*[distance(shape, *part) for part in crease])
            value = value - .15 * np.clip(1.6 - near, 0, 1) + .07 * np.clip(1.6 - np.abs(near - 2.2), 0, 1)
        value = value + grain(xx, yy)
        inner = cover & ~prendas.grow(~cover, 1)
        rim = cover & ~inner
        value = np.where(cover & prendas.grow(~cover, 2) & inner, value + .04, value)      # the sewn hem
        value = np.where(rim, value * .45, value)
        cloth_pixels(out, cover, value)



def paperdoll(piece, female):
    return (cape_gump if piece == "capa" else brooch_gump)(female)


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
    value = part[..., 0] / 255 * .9 + grain(xx, yy)
    out = np.zeros_like(part)
    cloth_pixels(out, solid, value)
    stamp(out, BROOCH_DOLL, part.shape[1] * .36, part.shape[0] * .45, outline=True)
    width = max(out.shape[1], 44)
    left = (width - out.shape[1]) // 2
    return np.pad(out, ((0, 0), (left, width - out.shape[1] - left), (0, 0)))


# ---- the server's script ------------------------------------------------------------
def sphere_script():
    lines = ["// Capa elfica: generada por tools/uo-human/elven_cloak.py",
             "// En el juego: .set_capa_elfica (gris, la de la pelicula)  .set_capa_elfica_verde", ""]
    for piece, _, item, _, layer, defname, name, props, hits in PIECES:
        lines += [f"[ITEMDEF 0{item:x}]", f"DEFNAME={defname}", f"NAME={name}", f"LAYER={layer}", *CLOTHES, *props,
                  "CATEGORY=Provisions - Armor", "SUBSECTION=Sets UOA", f"DESCRIPTION={name}", "",
                  "ON=@Create", f"HITPOINTS={hits}", f"COLOR=0{DEFAULT_HUE:x}", ""]
    for function, hue in (("set_capa_elfica", None), ("set_capa_elfica_verde", HUES["verde"][0])):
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
