"""An orc's face on the paperdoll: the artist's own human head reshaped, so its soft shading keeps it round."""
import numpy as np
from PIL import Image
from scipy import ndimage

import head as H
import race
import shape
import uo

CX = 91.0
SS = 8


def human_head_gray():
    a = uo.gump(0x000C)
    gray = ((a >> 10) & 31).astype(float)
    alpha = (a > 0).astype(float)
    return gray[44:84, 71:111], alpha[44:84, 71:111]   # 40 x 40 around the head


def warp(k):
    """k: the "face" of a race file, how much wider or bigger than the human's each feature is."""
    gray, alpha = human_head_gray()
    gray = np.where(alpha > 0, gray, 0)
    H_, W_ = gray.shape
    yy, xx = np.mgrid[0:H_ * SS, 0:W_ * SS] / SS + 0.5 / SS
    x, y = xx + 71 - CX, yy + 44          # face coordinates: x from the middle, y as in the gump
    sx, sy = x.copy(), y.copy()           # where each output pixel is read from

    def bump(cx, cy, rx, ry):
        return np.exp(-(((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2))

    # wider jaw and skull, fading out above the neck
    low = np.clip(1 - ((y - 72) / 6.0) ** 2, 0, 1)
    up = np.clip(1 - ((y - 60) / 8.0) ** 2, 0, 1)
    sx = sx / (1 + (k["jaw"] - 1) * low + (k["skull"] - 1) * up)
    # broad flat nose and wide mouth
    for cx, cy, rx, ry, f in ((0, 69.5, 2.8, 2.2, k["nose"]), (0, 73, 4.0, 1.8, k["mouth"])):
        w = bump(cx, cy, rx, ry)
        sx = cx + (sx - cx) / (1 + (f - 1) * w)
    # heavy brow: pulls the forehead down over the eyes
    sy = sy - k["brow"] * bump(0, 63.6, 6.0, 1.8)
    # low forehead
    sy = sy - 1.2 * bump(0, 55.5, 9.0, 3.5)
    coords = [sy - 44, sx + CX - 71]
    g = ndimage.map_coordinates(gray, coords, order=3, mode="constant")
    a = ndimage.map_coordinates(alpha, coords, order=1, mode="constant")

    # painted relief: brow ridge, eye sockets, nose folds, mouth, cheek hollows
    def paint(amount, cx, cy, rx, ry, mirror=True):
        nonlocal g
        w = np.exp(-((((np.abs(x) if mirror else x) - cx) / rx) ** 2 + ((y - cy) / ry) ** 2) ** 1.5)
        g = g + amount * w

    paint(+6.0, 3.2, 62.6, 2.8, 0.9)      # brow ridge light
    paint(-6.0, 3.2, 65.0, 2.2, 1.2)      # sockets
    paint(-4.0, 0.0, 63.6, 0.6, 1.6, False)
    paint(+6.0, 0.0, 69.2, 2.0, 1.1, False)  # nose tip
    paint(-7.0, 1.7, 70.4, 0.8, 0.6)      # nostrils
    paint(-4.0, 3.2, 70.5, 0.7, 2.2)      # folds
    paint(-9.0, 0.0, 73.0, 4.2, 0.55, False)  # mouth line
    paint(+3.5, 0.0, 74.6, 3.0, 0.8, False)   # lower lip
    paint(+2.5, 4.8, 67.6, 1.8, 1.2)      # cheekbones
    paint(-3.0, 5.0, 71.5, 1.5, 2.0)
    g = np.clip(g, 1, 31)

    def down(v):
        return v.reshape(H_, SS, W_, SS).mean((1, 3))

    cover = down((a > 0.5).astype(float))
    g = down(g * (a > 0.5)) / np.maximum(cover, 1e-3)
    mat = np.where(cover > 0.5, H.SKIN, 0).astype(np.uint8)
    mat[:, :] = np.where((np.arange(H_)[:, None] + 44) <= 77, mat, 0)
    # crisper features without losing the round shading, and a touch more light
    g = g + 0.7 * (g - ndimage.gaussian_filter(np.where(cover > 0.5, g, g.mean()), 1.0)) + 2.0
    full_g = np.zeros((237, 260), np.uint8)
    full_m = np.zeros((237, 260), np.uint8)
    full_g[44:84, 71:111] = np.clip(g, 1, 31).astype(np.uint8)
    full_m[44:84, 71:111] = mat
    return full_g, full_m


def accents(a, k, table):
    """The few pixels that carry the expression, placed by hand."""
    def put(x, y, c):
        a[y, x] = (*[int(v) for v in c], 255)

    dark = table[3]
    for s in (-1, 1):
        ex = 91 + 3 * s
        put(ex, 65, k["iris"])
        put(ex - s, 65, dark)
        put(ex + s, 65, dark)
        for dx in (-1, 0, 1):
            put(ex + dx, 64, dark)
        put(ex + 2 * s, 63, dark)
        put(91 + 2 * s, 70, dark)               # nostrils
    # small lower tusks at the corners of the mouth
    ivory, shade = (188, 178, 142), (132, 120, 92)
    for s in (-1, 1):
        put(91 + 3 * s, 72, ivory)
        put(91 + 3 * s, 73, shade)
        if k["long_tusks"]:
            put(91 + 3 * s, 71, ivory)


EAR = {
    "mordor": ["OO......", "OHOO....", ".OHHOO..", "..OMSHO.", "..OMMSMO", "...OOMSM", ".....OMS", "......OO"],
    "uruk": ["OO.....", "OHOO...", ".OMHO..", ".OMSMO.", "..OMSMO", "...OMSO", "....OOS"],
}


def ears(img, k, table):
    shades = {"H": 21, "M": 16, "S": 9}
    layer = np.zeros((237, 260, 4), np.uint8)
    for row, line in enumerate(EAR[k["ears"]]):
        for col, c in enumerate(line):
            if c == ".":
                continue
            rgb = race.OUTLINE[:3] if c == "O" else tuple(table[shades[c]])
            left = 91 - k["ear_half"] - len(line) + 2 + col
            for x in (left, 182 - left):
                layer[59 + row, x] = (*rgb, 255)
    under = Image.fromarray(layer)
    under.alpha_composite(img)
    return under


def gump(k, table, build):
    """The paperdoll body of an orc with the skin ramp "table" (race.GREY leaves it to the hue)."""
    grey = uo.gump_img(uo.gump(0x000C))
    if build != "human":
        grey = shape.reshape(grey, build, race.NECK_Y + 4, 221)
    body = race.tint(np.array(grey), table)
    body[:race.NECK_Y + 1, 70:115] = 0
    img = Image.fromarray(body)
    gray, mat = warp(k)
    a = race.outline(race.paint(gray, mat, table, k["iris"]))
    accents(a, k, table)
    race.over_body(img, Image.fromarray(a), 70)
    return ears(img, k, table)
