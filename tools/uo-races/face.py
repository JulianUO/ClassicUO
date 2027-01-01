"""Two ways to a rounder, better defined orc face on the paperdoll, compared side by side."""
import numpy as np
from PIL import Image
from scipy import ndimage
import uo, race, head as H
import shape as B

CX, EYE_Y = 91.0, 65.0
SS = 8


def human_head_gray():
    a = uo.gump(0x000C)
    gray = ((a >> 10) & 31).astype(float)
    alpha = (a > 0).astype(float)
    return gray[44:84, 71:111], alpha[44:84, 71:111]   # 40 x 40 around the head


def warp(kind):
    """Reshapes the artist's own human head: its soft shading keeps the face round and readable."""
    gray, alpha = human_head_gray()
    gray = np.where(alpha > 0, gray, 0)
    H_, W_ = gray.shape
    yy, xx = np.mgrid[0:H_ * SS, 0:W_ * SS] / SS + 0.5 / SS
    x, y = xx + 71 - CX, yy + 44          # face coordinates: x from the middle, y as in the gump
    sx, sy = x.copy(), y.copy()           # where each output pixel is read from

    def bump(cx, cy, rx, ry):
        return np.exp(-(((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2))

    k = {"mordor": dict(jaw=1.18, nose=1.7, mouth=1.4, skull=1.05, brow=1.5),
         "uruk": dict(jaw=1.34, nose=1.55, mouth=1.5, skull=1.12, brow=1.8)}[kind]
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


def sculpted(kind):
    """The same face built as a smooth solid: round skull, brow, cheeks, short broad nose, closed lips."""
    uruk = kind == "uruk"

    def f(p):
        m = H.mirror(p)
        el, cap, sm = H.ell, H.cap, H.smin
        d = el(p, np.array([0, 2.6, -0.6]), np.array([8.0 if uruk else 7.6, 7.8, 8.4]))
        d = sm(d, el(p, np.array([0, -4.0, 0.8]), np.array([8.0 if uruk else 6.8, 6.0, 6.6])), 3.5)
        d = sm(d, el(m, np.array([4.4, -2.0, 4.6]), np.array([3.0, 2.4, 2.8])), 2.0)
        d = sm(d, cap(m, (0.0, 1.8, 7.0), (5.6, 2.6, 5.4), 1.9, 1.5), 1.2)
        d = H.carve(d, el(m, np.array([3.1, -0.5, 8.2]), np.array([2.2, 1.5, 2.2])), 0.9)
        d = sm(d, el(m, np.array([3.0, -0.6, 5.9]), np.array([1.6, 1.1, 1.4])), 0.4)   # eyeballs
        d = sm(d, el(p, np.array([0, -2.9, 7.9]), np.array([2.7, 1.9, 2.1])), 1.0)     # nose
        d = sm(d, el(m, np.array([1.8, -3.2, 7.5]), np.array([1.4, 1.2, 1.4])), 0.6)
        d = sm(d, cap(p, (0, 0.8, 7.2), (0, -2.4, 8.6), 0.9, 1.1), 0.8)
        d = sm(d, cap(m, (0, -5.4, 7.7), (3.6, -5.9, 6.0), 0.95, 0.6), 0.5)            # upper lip
        d = sm(d, cap(m, (0, -7.0, 7.4), (3.2, -6.5, 6.0), 1.15, 0.6), 0.5)            # lower lip
        d = H.carve(d, cap(m, (0, -6.2, 8.4), (3.8, -6.1, 6.6), 0.45, 0.35), 0.3)
        d = sm(d, el(p, np.array([0, -8.8, 4.6]), np.array([3.8 if uruk else 3.0, 2.0, 3.0])), 1.5)
        ear_tip = (10.0, 2.8, -2.4) if uruk else (11.4, 3.6, -2.8)
        d = sm(d, cap(m, (7.2, -0.8, -0.8), ear_tip, 2.0, 0.4), 0.9)
        d = sm(d, cap(p, (0, -6.0, -2.5), (0, -13.0, -2.0), 4.6, 5.0), 1.8)
        return d, np.full(d.shape, H.SKIN, np.uint8)

    saved = H.noise
    H.noise = lambda p, s, seed: np.full(p.shape[:-1], 0.5)   # smooth skin
    try:
        return H.render(f, 260, 100, (91.0, 65.0), yaw=-8, elevation=4, scale=1.0, gain=1.2,
                        light=(-0.5, 0.6, 0.62))
    finally:
        H.noise = saved


IRIS = {"mordor": (200, 150, 40), "uruk": (190, 80, 24)}


def accents(a, kind, table):
    """The few pixels that carry the expression, placed by hand."""
    def put(x, y, c):
        a[y, x] = (*[int(v) for v in c], 255)

    dark, mid = table[3], table[9]
    for s in (-1, 1):
        ex = 91 + 3 * s
        put(ex, 65, IRIS[kind])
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
        if kind == "uruk":
            put(91 + 3 * s, 71, ivory)


EAR = {
    "mordor": ["OO......", "OHOO....", ".OHHOO..", "..OMSHO.", "..OMMSMO", "...OOMSM", ".....OMS", "......OO"],
    "uruk": ["OO.....", "OHOO...", ".OMHO..", ".OMSMO.", "..OMSMO", "...OMSO", "....OOS"],
}


def ears(img, kind, table, half):
    shades = {"H": 21, "M": 16, "S": 9}
    layer = np.zeros((237, 260, 4), np.uint8)
    for row, line in enumerate(EAR[kind]):
        for col, c in enumerate(line):
            if c == ".":
                continue
            rgb = race.OUTLINE[:3] if c == "O" else tuple(table[shades[c]])
            left = 91 - half - len(line) + 2 + col
            for x in (left, 182 - left):
                layer[59 + row, x] = (*rgb, 255)
    under = Image.fromarray(layer)
    under.alpha_composite(img)
    return under


def gump(kind, hue, method, shape="human"):
    table = race.ramp(hue)
    grey = uo.gump_img(uo.gump(0x000C))
    if shape != "human":
        grey = B.reshape(grey, shape, race.NECK_Y + 4, 221)
    body = race.tint(np.array(grey), hue)
    body[:race.NECK_Y + 1, 70:115] = 0
    img = Image.fromarray(body)
    gray, mat = warp(kind) if method == "warp" else sculpted(kind)
    gray = np.pad(gray, ((0, 237 - gray.shape[0]), (0, 0)))
    mat = np.pad(mat, ((0, 237 - mat.shape[0]), (0, 0)))
    a = race.paint(gray, mat, hue, IRIS[kind])
    a = race.outline(a)
    if method == "warp":
        accents(a, kind, table)
    else:
        accents(a, kind, table)
    race.over_body(img, Image.fromarray(a), 70)
    if method == "warp":
        img = ears(img, kind, table, 8 if kind == "uruk" else 7)
    return img
