# SPDX-License-Identifier: BSD-2-Clause
"""The chitin set on the shape, shading and motion of original armour: samurai helm and sleeves (their
horns and layered shoulder guards are already beetle-like), dragon breastplate, gloves and leggings
(segmented like an exoskeleton) and the cape, painted as a pair of wing cases.

The shell is painted in greys, which the dye tub recolours; joints, horns and thorns keep their colour."""
import numpy as np
from PIL import Image, ImageDraw

import armor as A
import prendas

# piece -> (original animation, kind)
PIECES = {"yelmo": 451, "peto": 680, "brazales": 478, "guantes": 681, "grebas": 683, "capa": 468}

# the default dye: a beetle's sheen, violet shadows, dark green body, bronze lights
SHEEN = [(9, 7, 14), (18, 16, 28), (20, 32, 30), (30, 48, 30), (48, 68, 34), (76, 90, 40), (112, 114, 54),
         (150, 142, 80), (188, 180, 122)]
MEMBRANE = [(12, 7, 5), (28, 16, 9), (48, 28, 12), (74, 46, 18), (104, 68, 26)]
IVORY = [(30, 22, 14), (74, 60, 40), (122, 106, 76), (168, 152, 114), (204, 190, 152), (224, 214, 182)]
AMBER = [(38, 16, 4), (92, 44, 6), (150, 84, 12), (198, 132, 28), (228, 184, 80)]


def ramp(colours, value):
    r = np.array(colours, float)
    at = np.clip(value, 0, 1) * (len(r) - 1)
    return np.stack([np.interp(at, np.arange(len(r)), r[:, k]) for k in range(3)], -1)


def hue_table():
    """The 32 colours of the default dye, in 15 bits."""
    t = ramp(SHEEN, np.arange(32) / 31)
    return ((t * 31 + 127) // 255).astype(int)


def shell(out, where, value):
    """The dyeable part: pure greys."""
    grey = (8 + np.clip(value, 0, 1) * 232).astype(int) // 8 * 8
    out[..., :3][where] = grey[where][:, None]
    out[..., 3][where] = 255


def fixed(out, where, colours, value):
    c = np.rint(ramp(colours, value[where])).astype(int)
    c[(c[:, 0] == c[:, 1]) & (c[:, 1] == c[:, 2]), 2] -= 2         # never a grey, or the dye would take it
    out[..., :3][where] = np.clip(c, 0, 255)
    out[..., 3][where] = 255


def shown(img, table=None):
    """The picture as the client will dye it."""
    table = hue_table() if table is None else table
    out = img.copy()
    c = img[..., :3].astype(int)
    m = (img[..., 3] > 0) & (c[..., 0] == c[..., 1]) & (c[..., 1] == c[..., 2])
    out[..., :3][m] = (table[c[..., 0][m] * 31 // 255] * 255 // 31).astype(np.uint8)
    return out


def light(img, solid, lo, hi):
    lum = img[..., :3].astype(float) @ A.LUMA
    return np.clip((lum - lo) / max(hi - lo, 1), 0, 1)


def gloss(v):
    """Hard, polished shell: deeper shadows and a sharp highlight."""
    return np.clip((v - .5) * 1.18 + .47 + .34 * np.clip(v - .74, 0, 1) / .26, 0, 1)


def lips(solid, v, lift=.3):
    """The lower edge of a plate: lit pixels with a dark gap right under them."""
    under = np.zeros(v.shape)
    under[:-1] = v[1:]
    below = np.zeros(solid.shape, bool)
    below[:-1] = solid[1:]
    return solid & below & (v > .42) & (v - under > lift)


def armour(piece, img, lo, hi, paperdoll=False):
    """An original armour picture (RGBA), as chitin."""
    solid = img[..., 3] > 0
    r, g, b = (img[..., k].astype(int) for k in range(3))
    v = light(img, solid, lo, hi)
    out = np.zeros_like(img)
    red = solid & (r - np.maximum(g, b) > 22) & (r > 40)
    if piece in ("peto", "guantes", "grebas"):
        shell(out, solid, gloss(v))
        fixed(out, red, MEMBRANE, np.clip((r - 30) / 170, 0, 1))          # straps and joints
        fixed(out, lips(solid, v) & ~red, IVORY, v * .7)
        if piece == "guantes":
            claws = solid & ~red & (v > .72)
            fixed(out, claws, IVORY, v)
    elif piece == "brazales":
        plate = red | (solid & (r - b > 40))
        shell(out, solid, gloss(np.clip((r - 25) / 200, 0, 1) * .84))
        fixed(out, solid & ~plate, MEMBRANE, v * 1.1)
        fixed(out, lips(solid, np.clip((r - 25) / 200, 0, 1), .25) & plate, IVORY, v + .25)
    elif piece == "yelmo":
        dome = np.clip((r - 20) / 225, 0, 1)
        shell(out, solid, gloss(dome * .7 + v * .2))
        rows = np.nonzero(solid.any(1))[0]
        if rows.size:
            yy, xx = np.mgrid[:img.shape[0], :img.shape[1]]
            if paperdoll:                      # the mandibles are the pale points away from the dome
                horns = solid & (yy < rows[0] + 17) & (g > 70) & (b > 55) & (np.abs(xx - prendas.GUMP_CENTRE - .5) > 7)
                fixed(out, solid & ~horns & (r > 150) & (g > 90) & (b < 150), AMBER, v + .1)
            else:                              # in the sprite: the top rows, away from the middle of the dome
                middle = xx[solid & (yy >= rows[0] + 3) & (yy < rows[0] + 7)]
                horns = solid & (yy < rows[0] + 4) & (np.abs(xx - (middle.mean() if middle.size else 0)) > 2.4)
            fixed(out, horns, IVORY, .3 + v * .8)
    return out


def thorns(out, solid, outward, length):
    """Short ivory thorns along the top of a shoulder guard. outward: -1 left arm, 1 right arm."""
    ys, xs = np.nonzero(solid)
    if not len(ys):
        return
    top = ys.min()
    upper = ys <= top + max(3, (ys.max() - top) * .22)
    edge = xs[upper].max() if outward > 0 else xs[upper].min()
    for k, back in enumerate((1, 5, 9)[:3 if length > 5 else 2]):
        x = edge - outward * back
        col = ys[xs == x]
        if not col.size:
            continue
        y, reach = col.min(), length - k
        for step in range(reach):
            px, py = x + outward * (step // 2), y - step
            if 0 <= px < out.shape[1] and 0 <= py < out.shape[0]:
                out[py, px] = [*ramp(IVORY, .42 + .58 * step / max(reach - 1, 1)).astype(int), 255]
                if step < reach * .6 and 0 <= px - outward < out.shape[1]:
                    out[py, px - outward] = [*ramp(IVORY, .2).astype(int), 255]


def sleeves_with_thorns(out, img, length):
    solid = img[..., 3] > 0
    groups = [g for g in A.groups_of(solid)[:2] if len(g) > 12]
    if not groups:
        return
    middle = np.concatenate(groups)[:, 0].mean()
    for g in groups:
        arm = np.zeros(solid.shape, bool)
        arm[g[:, 1], g[:, 0]] = True
        side = 1 if g[:, 0].mean() > middle + .5 else -1 if g[:, 0].mean() < middle - .5 else 0
        if side:
            thorns(out, arm, side, length)


# ---- the wing cases -------------------------------------------------------------------
def cape_frame(cloth, marks, facing, action):
    """cloth: the original cape's frame on the canvas (RGBA)."""
    solid = cloth[..., 3] > 0
    out = np.zeros_like(cloth)
    if not solid.any():
        return out
    neck = np.asarray(marks["neck"], float)
    value = np.clip((cloth[..., 0].astype(float) - 30) / 185, 0, 1)
    inner = prendas.anim_inside(solid, cloth[..., 0], neck, facing, action)
    _, u, v = A.cape_uv(A.Frame(cloth, 0, 0))
    back = facing in (3, 4)

    # a domed shell rather than folds: each half lit as a curved surface
    half = np.where(u < .5, u * 2, (1 - u) * 2)                  # 0 at the outer edge, 1 at the seam
    dome = .62 - .75 * (half - .55) ** 2 - .22 * v + np.where(u < .5, .08, -.07) + (value - .5) * .34
    shell(out, solid, gloss(dome + .02))
    yy, xx = np.mgrid[:solid.shape[0], :solid.shape[1]]
    for place in (.30, .72):                                     # the two ridges of each wing case
        ridge = solid & (np.abs(half - place) < .055) & (v > .14)
        shell(out, ridge, gloss(dome + .2))
        pits = solid & (np.abs(half - place - .11) < .05) & (yy % 3 == 0) & (v > .16)
        shell(out, pits, dome - .22)

    fixed(out, inner, MEMBRANE, .16 + value * .42)
    veins = inner & ((xx + (yy // 3)) % 7 == 0) & (v > .2)
    fixed(out, veins, MEMBRANE, .34 + value * .42)

    if back:
        seam = solid & (np.abs(u - .5) < .045)
        shell(out, seam, np.zeros(solid.shape) + .06)
        parting = solid & (np.abs(u - .5) < np.clip(v - .74, 0, 1) * .42)      # the cases open below
        out[parting] = 0
    p = np.pad(out[..., 3] > 0, 1)
    rim = (out[..., 3] > 0) & ~(p[1:-1, :-2] & p[1:-1, 2:] & p[2:, 1:-1]) & (v > .1)
    fixed(out, rim, IVORY, .18 + value * .45)
    return out


SPLIT_ROW = 112                      # paperdoll row where the two wing cases start to part
SPLIT_COLUMN = 90.5                  # and the column, between the legs


def cape_gump(original, body, female):
    """The paperdoll: the inside is the folded flight wing, the turned edges and shoulders are shell."""
    solid = original[..., 3] > 0
    grey = original[..., 0].astype(float)
    out = np.zeros_like(original)
    yy, xx = np.mgrid[:solid.shape[0], :solid.shape[1]]
    edge = prendas.gump_outside(solid, grey)
    skin = body[:solid.shape[0], :solid.shape[1], 3] > 0
    union = solid | skin
    closed = ~prendas.grow(~prendas.grow(union, 3), 3)
    holes = closed & ~union & prendas.grow(solid & ~edge, 4) & (yy > 100) & (yy < 214)
    solid = solid | holes
    grey = np.where(holes, 16, grey)
    # two wing cases, as on the character's back: they part below the waist, each ending in its own point
    off = np.abs(xx + .5 - SPLIT_COLUMN)
    half = np.clip((yy - SPLIT_ROW) * .06, 0, 2.6)
    solid &= ~((yy > SPLIT_ROW) & (off < half))
    bottom = np.where(solid.any(0), solid.shape[0] - 1 - solid[::-1].argmax(0), 0)
    solid &= ~((yy > 180) & (yy > bottom[None, :] - np.clip(9 - (off - half), 0, None)))
    edge = edge & solid
    inside = solid & ~edge
    near = np.clip(np.abs(xx - prendas.GUMP_CENTRE) / 34, 0, 1)
    folds = .14 + np.clip((grey - 16) / 70, 0, .36) * (.35 + .65 * near)
    fixed(out, inside, MEMBRANE, folds)
    for side in (-1, 1):                                          # veins fanning from the shoulder
        ox, oy = prendas.GUMP_CENTRE + side * 12, 92
        angle = np.degrees(np.arctan2((xx - ox) * side, yy - oy))
        reach = np.hypot(xx - ox, yy - oy)
        for a in (6, 16, 27):
            vein = inside & ((xx - prendas.GUMP_CENTRE) * side > 0) & (np.abs(angle - a) * reach < 42) & (reach > 40)
            fixed(out, vein, MEMBRANE, folds + .2)

    lit = np.clip((grey - 22) / 105, 0, 1)
    shell(out, edge, gloss(lit * .85 + .05))

    gap = off - half                                              # the inner edge of each wing turns out too
    turned = inside & (yy > SPLIT_ROW) & (gap < 4.6)
    shell(out, turned, gloss(np.interp(gap, (0, 1.6, 3, 4.6), (.62, .9, .6, .06))))
    seam = inside & (yy <= SPLIT_ROW) & (off < 1)
    fixed(out, seam, MEMBRANE, np.zeros(solid.shape))
    fixed(out, turned & (gap < 1), IVORY, .28 + np.clip(1 - (yy - SPLIT_ROW) / 110, 0, 1) * .2)

    p = np.pad(solid, 1)
    rim = edge & ~(p[1:-1, :-2] & p[1:-1, 2:] & p[2:, 1:-1])
    fixed(out, rim, IVORY, .2 + lit * .5)
    for x in range(solid.shape[1]):                               # ivory lip along the bottom
        rows = np.nonzero(solid[:, x])[0]
        if rows.size and rows[-1] >= 180:
            column = solid[:, x] & (yy[:, x] > rows[-1] - 3)
            fixed(out[:, x], column, IVORY, .18 + folds[:, x] * .7)

    for side, outline in zip((-1, 1), prendas.GUMP_SHOULDERS[female]):
        picture = Image.new("1", (out.shape[1], out.shape[0]), 0)
        ImageDraw.Draw(picture).polygon(outline, fill=1)
        cloth = np.array(picture, bool)
        top = np.where(cloth.any(0), cloth.argmax(0), 0)
        depth = yy - top[None, :]
        shell(out, cloth, gloss(np.clip(.78 - .08 * depth, .12, .8)))
        q = np.pad(cloth, 1)
        rim = cloth & ~(q[:-2, 1:-1] & q[2:, 1:-1] & q[1:-1, :-2] & q[1:-1, 2:])
        shell(out, rim, np.zeros(solid.shape) + .08)
    for cx, cy in prendas.GUMP_CLASPS:
        d = np.hypot(xx - cx, yy - cy)
        fixed(out, d < 2.4, AMBER, np.full(d.shape, .25))
        fixed(out, d < 1.4, AMBER, .75 - .2 * ((xx - cx) + (yy - cy)))
    return out
