"""Race previews built on the client's own human body and equipment."""
import json
import os
import numpy as np
from PIL import Image
import uo
import head as H
import build as B


BASE = json.load(open(os.environ.get("UO_BASE", "base.json")))["actions"]
OUTLINE = (8, 8, 12, 255)
EYES = {"mordor": (178, 132, 34), "moria": (170, 184, 118), "uruk": (168, 66, 22), "elf": (104, 128, 150)}


def _make_ramp(stops):
    idx, cols = zip(*stops)
    v = np.array([[np.interp(i, idx, [c[k] for c in cols]) for k in range(3)] for i in range(32)])
    return (v.astype(np.uint8) >> 3 << 3) | (v.astype(np.uint8) >> 5)


# A fair skin the client's hue file does not have; it would be added to it as a new hue.
PALE = _make_ramp([(0, (8, 6, 8)), (5, (74, 54, 52)), (10, (126, 100, 92)), (16, (180, 154, 140)),
                   (22, (212, 191, 176)), (31, (244, 232, 220))])


def ramp(hue):
    if isinstance(hue, np.ndarray):
        return hue
    return np.array([uo.c16(v) for v in uo.hue_table(hue)], np.uint8)


def paint(gray, material, hue, eye, shade_eye=False):
    table = ramp(hue)
    out = np.zeros(gray.shape + (4,), np.uint8)
    for (y, x), m in np.ndenumerate(material):
        if not m:
            continue
        g = int(gray[y, x])
        if m == H.SKIN:
            rgb = table[g]
        elif m == H.EYE:
            rgb = eye
        elif m == H.IVORY:
            k = 0.55 + 0.45 * g / 31
            rgb = (int(198 * k), int(188 * k), int(148 * k))
        elif m == H.DARK:
            rgb = (28, 10, 10)
        else:  # PAINT
            k = 0.5 + 0.5 * g / 31
            rgb = (int(150 * k), int(146 * k), int(132 * k))
        out[y, x] = (*rgb, 255)
    return out


def outline(a):
    solid = a[..., 3] > 0
    wide = np.pad(solid, 1)
    grown = solid | wide[:-2, 1:-1] | wide[2:, 1:-1] | wide[1:-1, :-2] | wide[1:-1, 2:]
    out = a.copy()
    out[grown & ~solid] = OUTLINE
    return out


# ---------------------------------------------------------------- paperdoll

GUMP_HEAD = (91.0, 64.5)  # middle of the male body gump's head
NECK_Y = 77               # last row of the human chin


def gump_body(hue):
    a = uo.gump(0x000C)
    return np.array(uo.gump_img(a, hue, True))


def orc_gump(kind, hue, scale=1.0):
    body = gump_body(hue)
    # the human head goes; the neck stays so every gorget and collar still fits
    body[:NECK_Y + 1, 70:115] = 0
    img = Image.fromarray(body)
    s = {"mordor": 1.0, "moria": 1.0, "uruk": 1.04}[kind] * scale
    center = (GUMP_HEAD[0], GUMP_HEAD[1] + (1.0 if kind != "moria" else 1.5))
    gray, mat = H.render(lambda p: H.orc(p, kind), 260, 100, center, yaw=-8, elevation=4, scale=s)
    head = outline(paint(gray, mat, hue, EYES[kind]))
    layer = np.zeros((237, 260, 4), np.uint8)
    layer[:100] = head
    over_body(img, Image.fromarray(layer), GUMP_HEAD[1] + 6)
    return img


EAR = [
    "O....",
    "OHO..",
    ".OHO.",
    ".OHMO",
    ".OMSS",
    ".OMSS",
    ".OSMS",
    "..OMS",
    "...OS",
]


def elf_ear_pixels(hue):
    table = ramp(hue)
    shades = {"H": 21, "M": 16, "S": 10}
    layer = np.zeros((237, 260, 4), np.uint8)
    for row, line in enumerate(EAR):
        for col, c in enumerate(line):
            if c == ".":
                continue
            rgb = OUTLINE[:3] if c == "O" else tuple(table[shades[c]])
            for x in (81 + col, 101 - col):
                layer[57 + row, x] = (*rgb, 255)
    return Image.fromarray(layer)


def elf_gump(hue, shape="human"):
    grey = uo.gump_img(uo.gump(0x000C))
    if shape != "human":
        grey = B.reshape(grey, shape, NECK_Y + 4, 221)
    body = tint(np.array(grey), hue)
    # a slightly narrower face than the human one
    y0, y1, x0, x1 = 50, 79, 78, 106
    part = np.array(Image.fromarray(body[y0:y1, x0:x1]).resize((x1 - x0 - 2, y1 - y0), Image.BICUBIC))
    part[..., 3] = np.where(part[..., 3] > 110, 255, 0)
    body[y0:y1 - 3, x0:x1] = 0
    face = np.zeros((237, 260, 4), np.uint8)
    face[y0:y1, x0 + 1:x1 - 1] = part
    img = Image.fromarray(body)
    img.alpha_composite(Image.fromarray(face))
    img.alpha_composite(elf_ear_pixels(hue))
    for x in (88, 94):
        img.putpixel((x, 65), (*EYES["elf"], 255))
    return img


def over_body(img, layer, chin):
    """Puts a head on a body without drawing its outline across the neck."""
    body = np.array(img)
    top = np.array(layer)
    ring = (top[..., :3] == OUTLINE[:3]).all(-1) & (body[..., 3] > 0)
    ring[:int(chin)] = False
    top[ring] = 0
    img.alpha_composite(Image.fromarray(top))


def tint(img, hue):
    """Applies a skin ramp to the grey pixels of a body, as the client does with a hue."""
    out = img.copy()
    if hue is None:
        return out
    table = ramp(hue)
    grey = (out[..., 3] > 0) & (out[..., 0] == out[..., 1]) & (out[..., 1] == out[..., 2])
    out[grey, :3] = table[out[grey, 0] >> 3]
    return out


def dress_gump(img, items):
    out = img.copy()
    for anim_id, hue in items:
        g = uo.gump(50000 + anim_id)
        if g is None:
            print("no gump", anim_id)
            continue
        out.alpha_composite(uo.gump_img(g, hue, False))
    return out


# ---------------------------------------------------------------- animation

def camera_matrix(d):
    yaw = np.radians(-45.0 * d)
    turn = np.array([[np.cos(yaw), 0, np.sin(yaw)], [0, 1, 0], [-np.sin(yaw), 0, np.cos(yaw)]])
    e = np.radians(27.0)
    return np.array([[1, 0, 0], [0, -np.cos(e), np.sin(e)]]) @ turn


def head_anchor(action, frame, d):
    xyz = np.array(BASE[action][frame]["head"]["xyz"][0])
    return camera_matrix(d) @ xyz


ANIM_SIZE, ANIM_ORIGIN = (80, 96), (40, 82)
GROUPS = {"WalkUnarmed": 0, "WalkArmed": 1, "Stand": 4, "AttackOnehanded": 9}
_head_cache = {}


def anim_head(race, d, anchor, hue):
    ox, oy = ANIM_ORIGIN
    cx, cy = ox + anchor[0], oy + anchor[1]
    fx, fy = cx - np.floor(cx), cy - np.floor(cy)
    key = (race, d, round(fx * 2), round(fy * 2), hue.tobytes() if isinstance(hue, np.ndarray) else hue)
    if key not in _head_cache:
        sculpt = H.elf_ears if race == "elf" else (lambda p: H.orc(p, race))
        s = {"moria": 0.50, "mordor": 0.50, "uruk": 0.53, "elf": 0.52}[race]
        gray, mat = H.render(sculpt, 20, 20, (10 + fx, 10 + fy), yaw=-45.0 * d, elevation=27, scale=s, gain=1.05)
        h = paint(gray, mat, hue, EYES[race])
        _head_cache[key] = h if race == "elf" else outline(h)
    return Image.fromarray(_head_cache[key]), (int(np.floor(cx)) - 10, int(np.floor(cy)) - 10)


def body_frame(group, d, frame, hue, cut_head_at=None, shape="human"):
    frames = uo.anim(400, group, d)
    fr = frames[frame % len(frames)]
    grey = uo.layer(ANIM_SIZE, ANIM_ORIGIN, fr, None, False)
    if shape != "human":
        # an animation pixel is about 2.6 paperdoll pixels of the same body
        neck = ANIM_ORIGIN[1] + min(y for _x, y in fr["pix"]) + 10
        grey = B.reshape(grey, shape, neck, ANIM_ORIGIN[1] + 2, unit=0.55)
    img = tint(np.array(grey), hue)
    if cut_head_at is not None:
        cx, cy = ANIM_ORIGIN[0] + cut_head_at[0], ANIM_ORIGIN[1] + cut_head_at[1]
        yy, xx = np.mgrid[0:ANIM_SIZE[1], 0:ANIM_SIZE[0]]
        gone = (yy <= cy + 3.6) & (np.abs(xx - cx) <= 6.5)
        img[gone] = 0
    return Image.fromarray(img)


def sprite(race, hue, items, d, action="Stand", frame=0, hair=None, shape="human"):
    """race: 'human', 'elf', 'mordor', 'moria', 'uruk'. items are (anim id, hue), drawn in order."""
    group = GROUPS[action]
    anchor = head_anchor(action, frame, d)
    anchor = (anchor[0], anchor[1])
    orcish = race in ("mordor", "moria", "uruk")
    img = body_frame(group, d, frame, hue, anchor if orcish else None, shape)
    if race == "elf":
        # ears behind the head: only the points show past its edge
        ears, at = anim_head("elf", d, anchor, hue)
        back = Image.new("RGBA", ANIM_SIZE, (0, 0, 0, 0))
        back.alpha_composite(ears, at)
        back.alpha_composite(img)
        img = back
    if orcish:
        h, at = anim_head(race, d, anchor, hue)
        layer = Image.new("RGBA", ANIM_SIZE, (0, 0, 0, 0))
        layer.alpha_composite(h, at)
        over_body(img, layer, ANIM_ORIGIN[1] + anchor[1] + 1)
    draw = list(items)
    if hair:
        draw.append(hair)
    for anim_id, item_hue in draw:
        frames = uo.equip(anim_id, group, d)
        if not frames:
            continue
        img.alpha_composite(uo.layer(ANIM_SIZE, ANIM_ORIGIN, frames[frame % len(frames)], item_hue, False))
    return img
