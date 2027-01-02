# SPDX-License-Identifier: BSD-2-Clause
"""Builds the Rohan and Mordor sets of armor.py for <game folder>/uoa-custom, plus the server script.
(The nomad and chitin sets were redone and have their own builds, nomad_build.py and chitin_build.py.)

    python3 armor_build.py --uo <game folder> --base base.json --out <folder>

<folder>/uoa-custom/armaduras gets their new pieces (animation, paperdoll, ground art) and the hues;
<folder>/sphere gets one script with the new items, the hued originals and a .set_<name> command per set.
"""
import argparse
import json
import os

import numpy as np

import armor as A
import camera
import encode
from base import pair_points
from uofiles import DIRECTIONS, PEOPLE_ACTIONS, Frame

FOLDER = "armaduras"
REDONE = ("nomade", "quitina")                  # their numbers stay taken; these entries are no longer built
FIRST_ANIM, FIRST_ITEM = 2048, 0x3403          # handed out in the project's list of numbers
LAYER_HELM, LAYER_ARMS, LAYER_CLOAK = 6, 19, 20

PLATE = ["TYPE=t_armor", "ARMOR=30", "CANUSE=CAN_U_HUMAN"]
CLOTH = ["TYPE=t_clothing", "CANUSE=CAN_U_HUMAN", "TEVENTS=t_equipitem"]

# (set, piece, draw, donor animation, donor item, layer, defname, name, properties, hit points)
PIECES = [
    ("quitina", "yelmo", A.chitin_helm, 928, 0x1408, LAYER_HELM, "i_quitina_yelmo", "yelmo de quitina",
     PLATE + ["VALUE=225", "WEIGHT=17.0", "REQSTR=40"], "{50 60}"),
    ("quitina", "hombreras", A.chitin_shoulders, 528, 0x1410, LAYER_ARMS, "i_quitina_hombreras",
     "hombreras quitina", PLATE + ["VALUE=270", "WEIGHT=15.0", "REQSTR=40"], "{50 60}"),
    ("quitina", "capa", A.chitin_cape, 468, 0x1515, LAYER_CLOAK, "i_quitina_capa", "capa de elitros",
     CLOTH + ["VALUE=70", "WEIGHT=3.0", "REQSTR=10"], "{36 48}"),
    ("nomade", "turbante", A.nomad_head, 513, 0x278F, LAYER_HELM, "i_nomade_turbante", "turbante nomade",
     CLOTH + ["VALUE=71", "WEIGHT=2.0", "REQSTR=10"], "{36 48}"),
    ("nomade", "capa", A.nomad_cape, 468, 0x1515, LAYER_CLOAK, "i_nomade_capa", "capa nomade",
     CLOTH + ["VALUE=70", "WEIGHT=3.0", "REQSTR=10"], "{36 48}"),
    ("rohan", "yelmo", A.rohan_helm, 929, 0x140C, LAYER_HELM, "i_rohan_yelmo", "yelmo de Rohan",
     PLATE + ["VALUE=225", "WEIGHT=17.0", "REQSTR=40"], "{50 60}"),
    ("rohan", "capa", A.rohan_cape, 468, 0x1515, LAYER_CLOAK, "i_rohan_capa", "capa de Rohan",
     CLOTH + ["VALUE=70", "WEIGHT=3.0", "REQSTR=10"], "{36 48}"),
    ("mordor", "yelmo", A.mordor_helm, 563, 0x1412, LAYER_HELM, "i_mordor_yelmo", "yelmo de Mordor",
     PLATE + ["VALUE=225", "WEIGHT=17.0", "REQSTR=40"], "{50 60}"),
    ("mordor", "hombreras", A.mordor_shoulders, 528, 0x1410, LAYER_ARMS, "i_mordor_hombreras",
     "hombreras de Mordor", PLATE + ["VALUE=270", "WEIGHT=15.0", "REQSTR=40"], "{50 60}"),
    ("mordor", "capa", A.mordor_cape, 468, 0x1515, LAYER_CLOAK, "i_mordor_capa", "capa de Mordor",
     CLOTH + ["VALUE=70", "WEIGHT=3.0", "REQSTR=10"], "{36 48}"),
]

# Common pieces: the server's own item with a hue. (set, base defname, defname, name, hue, properties, hit points)
METAL = ["ARMOR=30"]
STUDDED = ["ARMOR=16"]
HUED = [
    ("quitina", "i_platemail_chest", "i_quitina_peto", "peto de quitina", "chitin",
     METAL + ["VALUE=375", "WEIGHT=25.0", "REQSTR=60"], "{50 60}"),
    ("quitina", "i_platemail_gloves", "i_quitina_guantes", "guantes de quitina", "chitin",
     METAL + ["VALUE=180", "WEIGHT=13.0", "REQSTR=30"], "{50 60}"),
    ("quitina", "i_platemail_leggings", "i_quitina_grebas", "grebas de quitina", "chitin",
     METAL + ["VALUE=300", "WEIGHT=20.0", "REQSTR=60"], "{50 60}"),
    ("nomade", "i_robe", "i_nomade_tunica", "tunica nomade", "beige", ["VALUE=121", "WEIGHT=4.1"], "{36 48}"),
    ("nomade", "i_apron_half", "i_nomade_delantal", "delantal nomade", "blue", ["VALUE=30", "WEIGHT=1.1"],
     "{36 48}"),
    ("nomade", "i_boots_calf", "i_nomade_botas", "botas nomades", "leather", ["VALUE=62", "WEIGHT=2.1"], "{36 48}"),
    ("rohan", "i_studded_tunic", "i_rohan_cota", "cota de Rohan", "scale",
     STUDDED + ["VALUE=168", "WEIGHT=8.0", "REQSTR=35"], "{35 45}"),
    ("rohan", "i_studded_sleeves", "i_rohan_mangas", "mangas de Rohan", "leather",
     STUDDED + ["VALUE=120", "WEIGHT=4.0", "REQSTR=35"], "{35 45}"),
    ("rohan", "i_leather_gloves", "i_rohan_guantes", "guantes de Rohan", "leather",
     ["ARMOR=13", "VALUE=36", "WEIGHT=1.0", "REQSTR=10"], "{30 40}"),
    ("rohan", "i_boots_thigh", "i_rohan_botas", "botas de Rohan", "leather", ["VALUE=70", "WEIGHT=2.1"],
     "{36 48}"),
    ("mordor", "i_platemail_chest", "i_mordor_peto", "peto de Mordor", "black",
     METAL + ["VALUE=375", "WEIGHT=25.0", "REQSTR=60"], "{50 60}"),
    ("mordor", "i_platemail_gloves", "i_mordor_guantes", "guantes de Mordor", "black",
     METAL + ["VALUE=180", "WEIGHT=13.0", "REQSTR=30"], "{50 60}"),
    ("mordor", "i_platemail_leggings", "i_mordor_grebas", "grebas de Mordor", "black",
     METAL + ["VALUE=300", "WEIGHT=20.0", "REQSTR=60"], "{50 60}"),
]


# ---- posing -------------------------------------------------------------------
def unit(v):
    return v / np.linalg.norm(v)


def turn_between(a, b):
    """The smallest rotation that takes direction a to direction b."""
    a, b = unit(a), unit(b)
    v, c = np.cross(a, b), float(a @ b)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1 + max(c, -.99))


class Poses:
    def __init__(self, base):
        self.actions = base["actions"]
        self.stand = self.raw("Stand", 0)

    def raw(self, name, i):
        frames = self.actions[name]
        entry = frames[min(i, len(frames) - 1)]
        return np.array(entry["head"]["xyz"][0]), np.array(entry["chest"]["xyz"][0])

    def set(self, action, i):
        head, chest = self.raw(PEOPLE_ACTIONS[action], i)
        A.MODE, A.ACTION, A.INDEX, A.SCALE = "anim", action, i, 1.0
        A.HEAD, A.CHEST = head, chest
        A.ROT = turn_between(self.stand[0] - self.stand[1], head - chest)


def nearest(mask, left, top):
    """For a grid around the art: distance from each screen point to the art, and the grid's corner."""
    ys, xs = np.nonzero(mask)
    pts = np.stack([xs + left + .5, ys + top + .5], 1)
    lo = np.floor(pts.min(0)).astype(int) - 24
    hi = np.ceil(pts.max(0)).astype(int) + 24
    gx, gy = np.meshgrid(np.arange(lo[0], hi[0]) + .5, np.arange(lo[1], hi[1]) + .5)
    d = np.full(gx.shape, np.inf)
    for x, y in pts:
        d = np.minimum(d, (gx - x) ** 2 + (gy - y) ** 2)
    return np.sqrt(d), lo


def solve_shoulders(poses):
    """Where the two shoulders are in every action and frame. Calibrated standing on the arm art, then in each
    frame the point near the posed body that lies on the arm art from all five facings."""
    poses.set(4, 0)
    views = {}
    for d in range(DIRECTIONS):
        tips = A.shoulder_tips(d, A.standing(528, d))
        if len(tips) == 2:
            views[d] = [np.array(t[:2]) for t in tips]
    xyz, _ = pair_points(views)
    offsets = sorted((p - poses.stand[1] for p in xyz), key=lambda o: o[0])
    step = np.arange(-6, 7)
    grid = np.stack(np.meshgrid(step, step, step), -1).reshape(-1, 3).astype(float)
    A.SHOULDERS.clear()
    for a, name in enumerate(PEOPLE_ACTIONS):
        arms = [A.uo.block(528, a, d) for d in range(DIRECTIONS)]
        for i in range(len(poses.actions[name])):
            poses.set(a, i)
            maps = []
            for d in range(DIRECTIONS):
                if i < len(arms[d]) and arms[d][i].img.size and arms[d][i].img[..., 3].any():
                    f = arms[d][i]
                    maps.append((camera.matrix(d), *nearest(f.img[..., 3] > 0, f.left, f.top)))
            pair = []
            for offset in offsets:
                guess = A.CHEST + A.ROT @ offset
                candidates = guess + grid
                cost = .45 * np.linalg.norm(grid, axis=1)
                for project, distance, lo in maps:
                    uv = candidates @ project.T - lo
                    x = np.clip(uv[:, 0].astype(int), 0, distance.shape[1] - 1)
                    y = np.clip(uv[:, 1].astype(int), 0, distance.shape[0] - 1)
                    cost = cost + distance[y, x]
                pair.append(candidates[np.argmin(cost)])
            if name != "Stand":
                A.SHOULDERS[a, i] = pair


# ---- animation ------------------------------------------------------------------
EMPTY = np.zeros((0, 0, 4), np.uint8)


def block(frames):
    """anim_block, thinning the colours if one action and facing needs more than a palette holds."""
    drop = 0
    while True:
        try:
            return encode.anim_block(frames)
        except ValueError as error:
            if "colours" not in str(error):
                raise
            drop += 1
            for f in frames:
                f.img[..., :3] = (f.img[..., :3] >> (3 + drop) << (3 + drop))


def animate(poses, draw, donor):
    blocks, frames_out = [], {}
    for a in range(len(PEOPLE_ACTIONS)):
        for d in range(DIRECTIONS):
            old = A.uo.block(donor, a, d)
            new = []
            for i, frame in enumerate(old):
                poses.set(a, i)
                out = draw(d) if frame.img.size else None
                new.append(out if out is not None and out.img.size else Frame(EMPTY.copy(), 0, 0))
            frames_out[a, d] = new
            blocks.append(block(new) if new else None)
    return blocks, frames_out


# ---- paperdoll and ground pictures -------------------------------------------
def picture(img):
    return Frame(img, 0, -img.shape[0])


def box(mask):
    ys, xs = np.nonzero(mask)
    return xs.min(), ys.min(), xs.max() + 1, ys.max() + 1


def view(poses, mode, donor, img, helm_donor):
    """Sets up armor.py to draw on a paperdoll or ground picture: the scale and where the head is."""
    poses.set(4, 0)
    # Seen from the front the horns and the crown spread out and read better; the rest keep the usual angle.
    facing = 0 if mode == "gump" or donor in (928, 563) else 1
    anim = A.standing(helm_donor, facing)
    ax0, ay0, ax1, ay1 = box(anim.img[..., 3] > 0)
    anim_centre = np.array([anim.left + (ax0 + ax1) / 2, anim.top + (ay0 + ay1) / 2])
    helm = A.uo.gump(50000 + helm_donor) if mode == "gump" else A.uo.art(ITEM_OF[helm_donor])
    x0, y0, x1, y1 = box((helm[..., 3] > 0) & (helm[..., :3].max(-1) > 10))
    centre = np.array([(x0 + x1) / 2, (y0 + y1) / 2], float)
    scale = (x1 - x0) / (ax1 - ax0) if mode == "gump" else (y1 - y0) / (ay1 - ay0)
    offset = anim_centre - camera.matrix(facing) @ A.HEAD
    A.MODE, A.SCALE, A.VIEW = mode, float(np.clip(scale, 1.0, 3.2)), (centre, offset, facing)
    A.PICTURE = {donor: picture(img)}


ITEM_OF = {928: 0x1408, 563: 0x1412, 929: 0x140C, 513: 0x278F, 528: 0x1410, 468: 0x1515}


def paperdoll(poses, draw, donor, gump_id):
    """The donor's paperdoll picture with the same painting, on the same canvas."""
    img = A.uo.gump(gump_id)
    helm = donor if donor not in (468, 528) else 928
    view(poses, "gump", donor, img, helm)
    out = draw(0)
    canvas = np.zeros_like(img)
    h, w = out.img.shape[:2]
    x0, y0 = max(out.left, 0), max(out.top, 0)
    x1, y1 = min(out.left + w, img.shape[1]), min(out.top + h, img.shape[0])
    part = out.img[y0 - out.top:y1 - out.top, x0 - out.left:x1 - out.left]
    canvas[y0:y1, x0:x1][part[..., 3] > 0] = part[part[..., 3] > 0]
    return canvas


def ground(poses, draw, donor, item):
    """The donor's ground art with the same painting. The bottom edge stays where it was."""
    art = A.uo.art(item)
    side, above = 14, 20
    img = np.pad(art, ((above, 0), (side, side), (0, 0)))
    helm = donor if donor not in (468, 528) else 928
    view(poses, "art", donor, img, helm)
    A.VIEW = (A.VIEW[0] + (side, above), A.VIEW[1], A.VIEW[2])    # the head was found on unpadded art
    out = draw(1)
    canvas = np.zeros_like(img)
    h, w = out.img.shape[:2]
    x0, y0 = max(out.left, 0), max(out.top, 0)
    x1, y1 = min(out.left + w, img.shape[1]), min(out.top + h, img.shape[0])
    part = out.img[y0 - out.top:y1 - out.top, x0 - out.left:x1 - out.left]
    canvas[y0:y1, x0:x1][part[..., 3] > 0] = part[part[..., 3] > 0]
    used = np.nonzero(canvas[..., 3].any(1))[0]
    return canvas[used[0]:]


# ---- the server's script ------------------------------------------------------
def sphere_script():
    lines = ["// Armaduras de Rohan y Mordor: generado por tools/uo-human/armor_build.py",
             "// En el juego: .set_rohan  .set_mordor  (o .add i_<pieza>)", ""]
    for n, (kit, piece, _, _, _, layer, defname, name, props, hits) in enumerate(PIECES):
        if kit in REDONE:
            continue
        lines += [f"[ITEMDEF 0{FIRST_ITEM + n:x}]", f"DEFNAME={defname}", f"NAME={name}", f"LAYER={layer}", *props,
                  "CATEGORY=Provisions - Armor", "SUBSECTION=Sets UOA", f"DESCRIPTION={name}", "",
                  "ON=@Create", f"HITPOINTS={hits}", ""]
    for kit, base, defname, name, hue, props, hits in HUED:
        if kit == "quitina":                          # the old nomad garments stay defined for saved items
            continue
        lines += [f"[ITEMDEF {defname}]", f"ID={base}", f"NAME={name}", *props, "CATEGORY=Provisions - Armor",
                  "SUBSECTION=Sets UOA", f"DESCRIPTION={name}", "", "ON=@Create", f"HITPOINTS={hits}",
                  f"COLOR=0{A.HUES[hue][0]:x}", ""]
    for kit in ("rohan", "mordor"):
        lines.append(f"[FUNCTION set_{kit}]")
        for defname in [p[6] for p in PIECES if p[0] == kit] + [h[2] for h in HUED if h[0] == kit]:
            lines += [f"SERV.NEWITEM {defname}", "NEW.CONT=<SRC.FINDLAYER.21.UID>"]
        lines.append("")
    return "\r\n".join(lines + ["[EOF]", ""])


def build(base, out, log=print):
    poses = Poses(base)
    folder = os.path.join(out, "uoa-custom", FOLDER)
    os.makedirs(folder, exist_ok=True)
    os.makedirs(os.path.join(out, "sphere"), exist_ok=True)

    def write(name, data):
        with open(os.path.join(folder, name), "wb") as f:
            f.write(data)

    poses.set(4, 0)
    hues = []
    for name, (number, _, _) in A.HUES.items():
        colors = [max(int(r) << 10 | int(g) << 5 | int(b), 1) for r, g, b in A.hue_colors(name)]
        hues.append({"id": number, "colors": colors})
    solve_shoulders(poses)
    log("shoulders solved")
    manifest = {"animations": [], "items": [], "gumps": [], "hues": hues}
    previews = {}
    for n, (kit, piece, draw, donor, item, *_rest) in enumerate(PIECES):
        if kit in REDONE:
            continue
        anim, new_item, slug = FIRST_ANIM + n, FIRST_ITEM + n, f"{kit}-{piece}"
        blocks, previews[slug] = animate(poses, draw, donor)
        write(f"{slug}.vd", encode.vd(blocks))
        manifest["animations"].append({"body": anim, "vd": f"{slug}.vd", "type": "equipment"})
        for gump_id, source in ((50000 + anim, 50000 + donor), (60000 + anim, 60000 + donor)):
            write(f"{gump_id}.gump", encode.gump(paperdoll(poses, draw, donor, source)))
            manifest["gumps"].append({"id": gump_id, "file": f"{gump_id}.gump"})
        write(f"{new_item}.art", encode.art(ground(poses, draw, donor, item)))
        manifest["items"].append({"id": f"0x{new_item:04X}", "copy": f"0x{item:04X}", "name": _rest[2][:19],
                                  "anim": anim, "art": f"{new_item}.art"})
        log(f"{slug}: anim {anim}, item 0x{new_item:04X}")
    write("manifest.json", (json.dumps(manifest, indent=1) + "\n").encode())
    with open(os.path.join(out, "sphere", "iArmadurasSets.scp"), "wb") as f:
        f.write(sphere_script().encode("ascii"))
    return previews


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--uo", required=True, help="game folder (read only)")
    parser.add_argument("--base", required=True, help="base.json from base.py")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    A.uo = A.Files(args.uo)
    with open(args.base) as f:
        build(json.load(f), args.out)


if __name__ == "__main__":
    main()
