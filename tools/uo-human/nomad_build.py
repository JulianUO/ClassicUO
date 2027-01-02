# SPDX-License-Identifier: BSD-2-Clause
"""The nomad set for <game folder>/uoa-custom, every action and facing, plus the server script.

    python3 nomad_build.py --uo <game folder> --base base.json --out <folder>

Rigid pieces (turban, mask, neck wrap) follow the head or the chest of base.json; the robe and the cape
take the shape and motion of the original ones (prendas.py).
"""
import argparse
import json
import os
from multiprocessing import Pool

import numpy as np

import armor as A
import armor_build as B
import encode
import nomad as N
import prendas
from cloth import Mesh, View, cropped, paint
from uofiles import DIRECTIONS, PEOPLE_ACTIONS, Frame

FOLDER = "nomade"
CLOTHES = ["TYPE=t_clothing", "CANUSE=CAN_U_HUMAN", "TEVENTS=t_equipitem"]
# (piece, animation, item, item copied, layer, defname, name, properties, hit points)
PIECES = [
    ("turbante", 2051, 0x3406, 0x278F, 6, "i_nomade_turbante", "turbante nomade",
     ["VALUE=71", "WEIGHT=2.0", "REQSTR=10"], "{36 48}"),
    ("mascara", 2058, 0x340D, 0x1087, 18, "i_nomade_mascara", "mascara nomade",
     ["VALUE=120", "WEIGHT=2.0", "REQSTR=10"], "{36 48}"),
    ("cuello", 2059, 0x340E, 0x1413, 10, "i_nomade_cuello", "cuello nomade",
     ["VALUE=40", "WEIGHT=1.0"], "{36 48}"),
    ("capa", 2052, 0x3407, 0x1515, 20, "i_nomade_capa", "capa nomade",
     ["VALUE=70", "WEIGHT=3.0", "REQSTR=10"], "{36 48}"),
    ("robe", 2060, 0x340F, 0x1F03, 22, "i_nomade_robe", "robe nomade",
     ["VALUE=121", "WEIGHT=4.1", "REQSTR=10"], "{36 48}"),
]
SIZE, ANCHOR = (160, 152), (80, 108)
STAND = 4
G = {}                                           # shared with the worker processes


def turn_y(a):
    return np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])


class Rigid:
    """From the standing body to a posed one: p -> to + R (p - frm)."""

    def __init__(self, R, frm, to):
        self.R, self.frm, self.to = R, frm, to

    def __call__(self, p):
        return (p - self.frm) @ self.R.T + self.to

    def back(self, p):
        return (p - self.to) @ self.R + self.frm


class Fixed:
    def __init__(self, v, t, mat, tone):
        self.data = v, t, mat, tone

    def arrays(self):
        return self.data


def moved(mesh, move):
    v, t, mat, tone = mesh.arrays()
    return Fixed(move(v), t, mat, tone)


def poses(base):
    """For every action and frame: how the chest and the head moved, and where the shoulders are."""
    stand = base["actions"]["Stand"][0]
    head0, chest0 = np.array(stand["head"]["xyz"][0]), np.array(stand["chest"]["xyz"][0])
    A.MODE = "anim"
    rest = N.stand_shoulders(base)
    helper = B.Poses(base)
    B.solve_shoulders(helper)
    across0 = rest[1] - rest[0]
    out = {}
    for a, name in enumerate(PEOPLE_ACTIONS):
        frames = base["actions"][name]
        pairs, tilts, yaws, joints = [], [], [], []
        for i in range(len(frames)):
            head, chest = np.array(frames[i]["head"]["xyz"][0]), np.array(frames[i]["chest"]["xyz"][0])
            pair = rest if a == STAND else A.SHOULDERS[a, i]
            tilt = B.turn_between(head0 - chest0, head - chest)
            across = tilt.T @ (pair[1] - pair[0])
            yaw = np.arctan2(-across[2], across[0]) - np.arctan2(-across0[2], across0[0])
            yaw = np.clip((yaw + np.pi) % (2 * np.pi) - np.pi, -.9, .9)
            pairs.append(pair)
            tilts.append(tilt)
            yaws.append(yaw)
            joints.append((head, chest))
        for i in range(len(frames)):
            near = [yaws[j] for j in (i - 1, i, i + 1) if 0 <= j < len(frames)]
            yaw = 0.0 if a == STAND else float(np.median(near)) if len(near) == 3 else float(np.mean(near))
            head, chest = joints[i]
            torso = Rigid(tilts[i] @ turn_y(yaw), chest0, chest)
            neck = Rigid(tilts[i] @ turn_y(yaw * .5), head0, head)
            out[a, i] = dict(torso=torso, head=neck, shoulders=pairs[i], name=name)
    return out


def body_frame(a, i, d):
    frames = A.uo.block(400, a, d)
    return frames[i] if frames and i < len(frames) else None


def render(piece, mesh, pose, body, d):
    view = View(d, 1.0, ANCHOR)
    depth = np.full(SIZE[::-1], -np.inf)
    solid = np.zeros(SIZE[::-1], bool)
    x, y = ANCHOR[0] + body.left, ANCHOR[1] + body.top
    solid[y:y + body.img.shape[0], x:x + body.img.shape[1]] = body.img[..., 3] > 0
    depth[solid] = view(pose["torso"](np.array([[-.5, 45, 0]])))[0, 2]
    head, trunk = G["dummy_head"], G["dummy_trunk"]
    hv, ht, hm, htone = moved(head, pose["head"]).arrays()
    tv, tt, tm, ttone = moved(trunk, pose["torso"]).arrays()
    occluder = Fixed(np.concatenate([hv, tv]), np.concatenate([ht, tt + len(hv)]), np.concatenate([hm, tm]),
                     np.concatenate([htone, ttone]))
    small = list(N.MATERIALS)
    small[N.BRASS] = dict(small[N.BRASS], ramp=small[N.BRASS]["ramp"][1:] + [(236, 220, 172)])
    img = paint(mesh, view, SIZE, small, occluder=occluder, occluder_depth=depth, grain=.035, outline=.6,
                levels=12)
    return cropped(img, ANCHOR)


GLOVES = 545                                    # leather gloves: the client's own map of where hands are


def on_canvas(frame):
    canvas = np.zeros((SIZE[1], SIZE[0], 4), np.uint8)
    if frame is not None and frame.img.size:
        x, y = ANCHOR[0] + frame.left, ANCHOR[1] + frame.top
        h, w = frame.img.shape[:2]
        canvas[y:y + h, x:x + w] = frame.img
    return canvas


def hand_tips(glove, shoulders):
    """The far end of each glove: the gloves reach up the forearm, the hand is their tip."""
    hands = on_canvas(glove)[..., 3] > 0
    keep = np.zeros(hands.shape, bool)
    for group in A.groups_of(hands):
        far = np.linalg.norm(group[:, None] + .5 - shoulders[None], axis=2).min(1)
        tip = group[far >= far.max() - 3.6]
        keep[tip[:, 1], tip[:, 0]] = True
    return keep


def garment_frame(piece, base, pose, a, i, j, d):
    """The robe or the cape: the original's frame, narrowed and dyed (prendas.py)."""
    anim = prendas.ROBE_ITEM_ANIM if piece == "robe" else prendas.CAPE_ITEM_ANIM
    originals = A.uo.block(anim, a, d)
    if not originals or i >= len(originals):
        return Frame(B.EMPTY.copy(), 0, 0)
    view = View(d, 1.0, ANCHOR)
    marks = prendas.sprite_marks(base, a, pose["name"], j, view)
    if piece == "capa":
        img = prendas.cape_frame(on_canvas(originals[i]), marks, d, pose["name"])
    else:
        gloves = A.uo.block(GLOVES, a, d)
        tips = None
        if gloves and i < len(gloves):
            tips = hand_tips(gloves[i], view(np.array(pose["shoulders"]))[:, :2])
        img = prendas.robe_frame(on_canvas(originals[i]), marks, tips, d)
    return cropped(img, ANCHOR) if img[..., 3].any() else Frame(B.EMPTY.copy(), 0, 0)


def job(task):
    piece, a, result = painted_job(task)
    return piece, a, {d: [Frame(dyeable(f.img), f.cx, f.cy) for f in frames] for d, frames in result.items()}


def painted_job(task):
    """All the frames of one piece in one action: {facing: [Frame]}."""
    piece, a = task
    base, posed = G["base"], G["posed"]
    result = {}
    meshes = {}
    for d in range(DIRECTIONS):
        result[d] = []
        for i in range(len(A.uo.block(400, a, d))):
            body = body_frame(a, i, d)
            j = min(i, len(base["actions"][PEOPLE_ACTIONS[a]]) - 1)
            pose = posed[a, j]
            if body is None or not body.img.size:
                result[d].append(Frame(B.EMPTY.copy(), 0, 0))
                continue
            if piece in ("robe", "capa"):
                result[d].append(garment_frame(piece, base, pose, a, i, j, d))
                continue
            if j not in meshes:
                meshes[j] = moved(G["rigid"][piece], pose["torso" if piece == "cuello" else "head"])
            result[d].append(render(piece, meshes[j], pose, body, d))
    return piece, a, result


def split_dummy():
    head = Mesh()
    head.ellipsoid(N.HEAD, N.HEAD_R, 0, 11, 16)
    return head, N.dummy()


def prepare(uo, base):
    A.uo = uo
    posed = poses(base)
    head, trunk = split_dummy()
    G.update(base=base, posed=posed, dummy_head=head, dummy_trunk=trunk,
             rigid={"turbante": N.turban(), "mascara": N.mask(), "cuello": N.neck_wrap()})


# ---- dyeing -------------------------------------------------------------------------
# The cloth is stored in greys, which the client dyes (the items are partial hue, as the GM robe); gold,
# ivory, turquoise, sash and lining are stored in colour and keep it.
PARTIAL_HUE = 0x40000                            # tiledata flag
LIGHTNESS = np.array([.3, .59, .11])
CLOTH = np.array([(0, 0, 0), *N.MATERIALS[N.INDIGO]["ramp"], (190, 205, 230)], float)
SAFFRON = np.array([(0, 0, 0), (22, 15, 3), (54, 38, 6), (96, 70, 10), (140, 106, 16), (182, 142, 28),
                    (214, 178, 52), (238, 212, 98), (255, 244, 180)], float)
SAND = np.array([(0, 0, 0), (30, 22, 14), (66, 50, 33), (106, 84, 56), (146, 120, 84), (180, 154, 112),
                 (208, 185, 140), (230, 211, 168), (250, 240, 214)], float)
LEVELS = np.array([1, *np.linspace(4, 28, len(CLOTH) - 2), 31])    # the grey (5 bits) of each cloth tone
HUES = {"azul": (2906, CLOTH), "amarillo": (2907, SAFFRON), "arena": (2908, SAND)}
# what each piece is created with: the set is blue and its robe sand
DEFAULT_HUE = {row[0]: HUES["arena" if row[0] == "robe" else "azul"][0] for row in PIECES}


def dyeable(img):
    """The blue cloth as greys; nothing else may be a pure grey, or it would take the dye too."""
    rgb = img[..., :3].astype(int)
    cloth = (rgb[..., 2] > rgb[..., 0]) & (rgb[..., 2] > rgb[..., 1] + 1)
    out = img.copy()
    level = np.rint(np.interp(rgb @ LIGHTNESS, CLOTH @ LIGHTNESS, LEVELS))
    out[..., :3][cloth] = np.rint(level * 255 / 31).astype(np.uint8)[cloth][:, None]
    five = (rgb * 31 + 127) // 255
    neutral = ~cloth & (five[..., 0] == five[..., 1]) & (five[..., 1] == five[..., 2]) & (five[..., 0] > 0)
    warm = np.where(five[..., 0] < 31, five[..., 0] + 1, 31)
    out[..., 0][neutral] = np.rint(warm * 255 / 31).astype(np.uint8)[neutral]
    out[..., 2][neutral & (warm == 31)] = 247
    return out


def hue_table(name):
    """The 32 colours of one of the set's own dyes, one for each grey of the cloth."""
    ramp = HUES[name][1]
    at = np.linspace(0, 1, len(ramp))
    # the same positions on the ramp whatever the dye, so every dye shades as the blue one does
    tone = np.interp(np.interp(np.arange(32), LEVELS, CLOTH @ LIGHTNESS), CLOTH @ LIGHTNESS,
                     np.linspace(0, 1, len(CLOTH)))
    return np.stack([np.interp(tone, at, ramp[:, k]) for k in range(3)], -1).astype(np.uint8)


# ---- paperdoll and ground pictures ------------------------------------------------
FEMALE_VIEW = (2.49, (92.4, 215.3))


def paperdoll(piece, female):
    return dyeable(painted_doll(piece, female))


def painted_doll(piece, female):
    if piece in ("robe", "capa"):
        anim = prendas.ROBE_ITEM_ANIM if piece == "robe" else prendas.CAPE_ITEM_ANIM
        original = np.array(A.uo.gump((60000 if female else 50000) + anim))
        if piece == "robe":
            return prendas.robe_gump(original)
        return prendas.cape_gump(original, np.array(A.uo.gump(13 if female else 12)), female)
    mesh = {"turbante": N.turban, "mascara": N.mask, "cuello": N.neck_wrap}[piece]()
    scale, origin = FEMALE_VIEW if female else (N.GUMP_SCALE, N.GUMP_ORIGIN)
    return paint(mesh, View(0, scale, origin, elevation=0.0), (260, 237), N.MATERIALS,
                 occluder=N.dummy(), grain=.04, outline=.68, levels=24)


def folded(robe):
    """The cape or the robe lying folded: a soft slab, its woven band to one side."""
    m = Mesh()
    rows, cols = 30, 30
    u, v = np.meshgrid(np.linspace(-1, 1, cols), np.linspace(0, 1, rows))
    half_w, half_d = 13.0, 10.0
    for layer, (dx, dz, shrink) in enumerate(((0, 0, 1.0), (.8, -1.2, .93))):
        x = u * half_w * shrink + dx + 1.2 * np.sin(v * 4 + layer)
        z = (v * 2 - 1) * half_d * shrink + dz + .8 * np.sin(u * 5 + layer)
        y = 1.0 + layer * 2.4 + .9 * np.sin(u * 7 + v * 3) * (1 - np.abs(u) ** 4) - 1.6 * np.abs(u) ** 6
        mat = np.where((u > .45) & (u < .75), N.OCHRE, N.INDIGO)
        mat = np.where(((u > .39) & (u < .45)) | ((u > .75) & (u < .80)), N.IVORY, mat)
        mat = np.where((u > .54) & (u < .66) & (np.abs((v * 6) % 1 - .5) < np.abs(u - .6) * 5), N.INDIGO, mat)
        if not robe and not layer:                   # the red inside shows along the bottom fold
            mat = np.where(mat == N.INDIGO, N.LINING, mat)
        if robe and layer:
            mat = np.where(np.abs(v - .5) < .13, N.LINING, mat)
            mat = np.where(np.abs(v - .5) < .03, N.OCHRE, mat)
        m.grid(np.stack([x, y, z], -1), mat, .07 * np.sin(u * 7 + v * 3))
    if not robe:
        edge = np.stack([np.full(16, half_w + .5), np.full(16, 1.4), np.linspace(-half_d, half_d, 16)], -1)
        for n, p in enumerate(edge):
            m.tube(np.array([p, p + [2.4, -.6, .2], p + [4.6, -1.0, .5]]), .4,
                   [N.IVORY, N.OCHRE, N.INDIGO, N.OCHRE][n % 4], sides=5)
    return m


def ground(piece):
    return dyeable(painted_ground(piece))


def painted_ground(piece):
    size = (64, 60)
    if piece in ("capa", "robe"):
        mesh, view = folded(piece == "robe"), View(1, 1.15, (32, 34), elevation=.75)
    elif piece == "turbante":
        mesh, view = N.turban(), View(1, 1.9, (32, 30 + 1.9 * N.HEAD[1] * .9), elevation=.45)
    elif piece == "mascara":
        mesh, view = N.mask(), View(0, 2.3, (33, 30 + 2.3 * N.HEAD[1] * .93), elevation=.35)
    else:
        mesh, view = N.neck_wrap(), View(0, 1.5, (32, 28 + 1.5 * 47 * .86), elevation=.55)
    big = (size[0] * 2, size[1] * 2)
    view.origin = (view.origin[0] + size[0] / 2, view.origin[1] + size[1] / 2)
    img = paint(mesh, view, big, N.MATERIALS, grain=.04, outline=.6, levels=16)
    ys, xs = np.nonzero(img[..., 3])
    part = img[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    width = max(part.shape[1], 44)
    left = (width - part.shape[1]) // 2
    return np.pad(part, ((0, 0), (left, width - part.shape[1] - left), (0, 0)))


# ---- the server's script ------------------------------------------------------------
def sphere_script():
    lines = ["// Set nomade: generado por tools/uo-human/nomad_build.py", "// En el juego: .set_nomade  .set_nomade_amarillo  (la tela se tine con cualquier tina)", ""]
    for piece, _, item, _, layer, defname, name, props, hits in PIECES:
        lines += [f"[ITEMDEF 0{item:x}]", f"DEFNAME={defname}", f"NAME={name}", f"LAYER={layer}", *CLOTHES, *props,
                  "CATEGORY=Provisions - Armor", "SUBSECTION=Sets UOA", f"DESCRIPTION={name}", "",
                  "ON=@Create", f"HITPOINTS={hits}", f"COLOR=0{DEFAULT_HUE[piece]:x}", ""]
    for function, hue in (("set_nomade", None), ("set_nomade_amarillo", HUES["amarillo"][0])):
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
    log("poses solved")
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
    manifest = {"animations": [], "items": [], "gumps": [], "hues": [
        {"id": number, "colors": [int(c) for c in encode.color16(hue_table(name))]}
        for name, (number, _) in HUES.items()]}
    for piece, anim, item, copy, layer, _, name, *_rest in PIECES:
        blocks = [B.block(frames[piece, a][d]) if frames[piece, a][d] else None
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
    with open(os.path.join(out, "sphere", "iNomade.scp"), "wb") as f:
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
