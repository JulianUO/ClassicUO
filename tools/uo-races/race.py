"""Race previews built on the client's own human body and equipment."""
import numpy as np
from PIL import Image
import uo
import head as H
import shape as B

OUTLINE = (0, 0, 8, 255)  # one step of blue, so no skin hue ever recolours it
EYES = {"mordor": (178, 132, 34), "moria": (170, 184, 118), "uruk": (168, 66, 22), "elf": (104, 128, 150)}


def _make_ramp(stops):
    idx, cols = zip(*stops)
    v = np.array([[np.interp(i, idx, [c[k] for c in cols]) for k in range(3)] for i in range(32)])
    return (v.astype(np.uint8) >> 3 << 3) | (v.astype(np.uint8) >> 5)


# A fair skin the client's hue file does not have; it would be added to it as a new hue.
PALE = _make_ramp([(0, (8, 6, 8)), (5, (74, 54, 52)), (10, (126, 100, 92)), (16, (180, 154, 140)),
                   (22, (212, 191, 176)), (31, (244, 232, 220))])


# Skin left grey: the client colours it with the mobile's hue, as it does a human's.
GREY = np.array([[(i << 3) | (i >> 2)] * 3 for i in range(32)], np.uint8)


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

NECK_Y = 77               # last row of the human chin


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


# ---------------------------------------------------------------- animation

def camera_matrix(d):
    yaw = np.radians(-45.0 * d)
    turn = np.array([[np.cos(yaw), 0, np.sin(yaw)], [0, 1, 0], [-np.sin(yaw), 0, np.cos(yaw)]])
    e = np.radians(27.0)
    return np.array([[1, 0, 0], [0, -np.cos(e), np.sin(e)]]) @ turn
