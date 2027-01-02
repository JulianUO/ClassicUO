# SPDX-License-Identifier: BSD-2-Clause
"""The nomad robe and cape, on the shape, folds and motion of the original robe and cape.

The client's own art gives the silhouette and the shading (read at build time, never stored here); this
file narrows the robe, maps its greys onto the set's dyes and paints the sash, the woven hem and the
fringe."""
import numpy as np

from nomad import BRASS, INDIGO, IVORY, LINING, MATERIALS, OCHRE

ROBE_ITEM_ANIM, CAPE_ITEM_ANIM = 469, 468
GUMP_CENTRE, GUMP_WAIST = 92.0, (118, 127)
GUMP_CUFFS = ((58, 128), (127, 135))
GUMP_CLASPS = ((84, 83), (101, 83))


def dye(material, value):
    """The set's ramp for a material, read at value (0 darkest .. 1 lightest)."""
    ramp = np.array(MATERIALS[material]["ramp"], float)
    at = np.clip(value, 0, 1) * (len(ramp) - 1)
    return np.stack([np.interp(at, np.arange(len(ramp)), ramp[:, k]) for k in range(3)], -1)


def grow(mask, times=1):
    for _ in range(times):
        wide = mask.copy()
        wide[1:] |= mask[:-1]
        wide[:-1] |= mask[1:]
        wide[:, 1:] |= mask[:, :-1]
        wide[:, :-1] |= mask[:, 1:]
        mask = wide
    return mask


def narrow(img, centre, first_row, ramp_rows, amount):
    """Pull every row under first_row towards the centre column, by up to amount."""
    out = img.copy()
    h, w = img.shape[:2]
    x = np.arange(w)
    for y in range(int(first_row), h):
        f = 1 - amount * min((y - first_row) / ramp_rows, 1.0)
        src = np.rint(centre + (x + .5 - centre) / f - .5).astype(int)
        inside = (src >= 0) & (src < w)
        out[y] = 0
        out[y, inside] = img[y, src[inside]]
    return out


def paint(out, where, material, value, boost=0.0):
    out[..., :3][where] = dye(material, value[where] + boost)
    out[..., 3][where] = 255


def far_edge(mask, origin, along):
    """For each pixel of mask: its distance along `along` to the far edge of the cloth, and its lane."""
    ys, xs = np.nonzero(mask)
    rx, ry = xs + .5 - origin[0], ys + .5 - origin[1]
    t = rx * along[0] + ry * along[1]
    lane = np.rint(rx * -along[1] + ry * along[0]).astype(int)
    reach = {}
    for k, v in zip(lane, t):
        reach[k] = max(v, reach.get(k, -1e9))
    gap, lanes = np.zeros(mask.shape), np.zeros(mask.shape, int)
    length = np.zeros(mask.shape)
    for y, x, v, k in zip(ys, xs, t, lane):
        near = max(reach.get(k + d, -1e9) for d in (-1, 0, 1))      # a ragged edge makes no gaps
        top = min(reach[k] + 1.0, near)
        gap[y, x], lanes[y, x], length[y, x] = top - v, k, top
    return gap, lanes, length


# ---- animation frames ---------------------------------------------------------------
def robe_frame(cloth, marks, hands, facing):
    """cloth: the original robe's frame on the canvas (RGBA). marks: neck and waist on the canvas."""
    neck, waist = np.asarray(marks["neck"], float), np.asarray(marks["waist"], float)
    down = waist - neck
    down = down / max(np.linalg.norm(down), 1e-6)
    upright = down[1] > .82

    def belt_of(img):
        solid = img[..., 3] > 0
        return solid & (np.abs(img[..., 0].astype(int) - img[..., 2]) > 6)

    belt = belt_of(cloth)
    if belt.sum() > 3:
        ys, xs = np.nonzero(belt)
        middle = np.array([np.median(xs) + .5, np.median(ys) + .5])
    else:
        middle = waist
    if upright:
        cloth = narrow(cloth, middle[0], middle[1] + 2, 9, .13)
        belt = belt_of(cloth)
    solid = cloth[..., 3] > 0
    value = np.clip((cloth[..., 0].astype(float) - 35) / 235, 0, 1)
    out = np.zeros_like(cloth)
    paint(out, solid, INDIGO, value)
    yy, xx = np.mgrid[:cloth.shape[0], :cloth.shape[1]]
    t = (xx + .5 - middle[0]) * down[0] + (yy + .5 - middle[1]) * down[1]

    gap, lane, length = far_edge(solid, middle, down)
    hem = solid & (t > 6) & (length > 9) & (gap < 4.6)
    paint(out, hem, OCHRE, value, .06)
    paint(out, hem & (gap >= 1.6) & (gap < 3.4) & (lane % 4 < 2), LINING, value, .14)
    paint(out, solid & (t > 6) & (length > 9) & (gap >= 4.6) & (gap < 5.6), IVORY, value)

    sash = belt | (solid & (np.abs(t) < 1.6))
    paint(out, sash, LINING, value, .25)
    paint(out, sash & (t < -.6), OCHRE, value, .05)
    if facing in (0, 1):
        side = (xx + .5 - middle[0]) * down[1] - (yy + .5 - middle[1]) * down[0]
        tail = solid & (side >= 1) & (side < 3) & (t > 1) & (t < 11)
        paint(out, tail, LINING, value, .15)
        paint(out, tail & (t > 9), OCHRE, value)
    if hands is not None:
        paint(out, solid & grow(hands, 2), OCHRE, value, .08)
    return out


def cape_frame(cloth, marks, facing, action):
    """cloth: the original cape's frame on the canvas (RGBA). action: its name in base.json.

    The inside is burgundy. We look at it when the character faces us and the cape hangs behind (or lies under
    them, falling backwards); running, riding and fallen forwards we look at the outside from above."""
    solid = cloth[..., 3] > 0
    out = np.zeros_like(cloth)
    if not solid.any():
        return out
    neck = np.asarray(marks["neck"], float)
    ys, xs = np.nonzero(solid)
    away = np.array([xs.mean() + .5, ys.mean() + .5]) - neck
    along = away / np.linalg.norm(away) if np.linalg.norm(away) > 4 else np.array([0.0, 1.0])
    value = np.clip((cloth[..., 0].astype(float) - 30) / 185, 0, 1)
    gold = solid & (np.abs(cloth[..., 0].astype(int) - cloth[..., 2]) > 24)
    paint(out, solid, INDIGO, value)
    flying = action.startswith("Run") or action.startswith("OnmountRide")
    inner = np.zeros(solid.shape, bool)
    if facing in (0, 1) and not flying and action != "Die2":
        inner = solid.copy()
    elif action == "Die1" and facing == 2:                 # half of it turned over: the shadowed part
        inner = solid & (cloth[..., 0] < 62)
    paint(out, inner, LINING, value, .12)
    gap, lane, length = far_edge(solid, neck, along)
    long = solid & (length > 18)
    hem = long & (gap < 6.6)
    paint(out, hem, OCHRE, value, .05)
    paint(out, hem & (gap >= 2.4) & (gap < 4.4) & (lane % 4 < 2), LINING, value, .12)
    paint(out, hem & (gap >= 5.2), IVORY, value)
    paint(out, hem & (gap < 1.2), LINING, value, .1)
    if flying and facing in (0, 1, 2):                     # a sliver of lining under the flying edge
        under = solid.copy()
        under[:-1] &= ~solid[1:]
        paint(out, under, LINING, value, .16)
    paint(out, gold, BRASS, value, .1)

    fall = along * .35 + np.array([0.0, .65])
    fall /= np.linalg.norm(fall)
    h, w = solid.shape
    for y, x in zip(*np.nonzero(long & (gap < 1.0))):
        k = lane[y, x]
        if k % 2:
            continue
        colour = dye((OCHRE, IVORY, LINING, OCHRE)[(k // 2) % 4], .6)
        for step in range(1, 5 if k % 4 else 4):
            px, py = int(x + .5 + fall[0] * step), int(y + .5 + fall[1] * step)
            if 0 <= px < w and 0 <= py < h and not solid[py, px]:
                out[py, px] = [*colour * (1 - .08 * step), 255]
    return out


# ---- paperdoll pictures -------------------------------------------------------------
def robe_gump(original):
    cloth = narrow(original, GUMP_CENTRE, GUMP_WAIST[1] + 1, 22, .15)
    solid = cloth[..., 3] > 0
    value = np.clip((cloth[..., 0].astype(float) - 15) / 165, 0, 1)
    out = np.zeros_like(cloth)
    paint(out, solid, INDIGO, value)
    yy, xx = np.mgrid[:cloth.shape[0], :cloth.shape[1]]

    for x in range(cloth.shape[1]):                          # the woven hem follows the original's
        rows = np.nonzero(solid[:, x])[0]
        if not rows.size or rows[-1] < 185:
            continue
        gap = rows[-1] - yy[:, x]
        column = solid[:, x] & (gap >= 0)
        paint(out[:, x], column & (gap >= 2) & (gap < 12), OCHRE, value[:, x], .04)
        diamond = np.abs(gap - 7) + np.abs((x % 10) - 5) * 1.0
        paint(out[:, x], column & (gap >= 2) & (gap < 12) & (diamond <= 4), LINING, value[:, x], .1)
        paint(out[:, x], column & (gap >= 13) & (gap < 15), IVORY, value[:, x])

    for x in range(79, 107):                                 # trim round the neck opening
        rows = np.nonzero(solid[:, x])[0]
        if rows.size and rows[0] < 98:
            band = solid[:, x] & (yy[:, x] > rows[0]) & (yy[:, x] <= rows[0] + 3)
            paint(out[:, x], band, OCHRE, value[:, x], .08)

    waist = solid & (yy >= GUMP_WAIST[0]) & (yy <= GUMP_WAIST[1]) & (xx >= 66) & (xx <= 120) & ~cuffs(solid, xx, yy)
    paint(out, waist, LINING, value, .22)
    paint(out, waist & ((yy == GUMP_WAIST[0]) | (yy == GUMP_WAIST[0] + 5)), OCHRE, value, .05)
    for left, top, end, width in ((97, 127, 160, 4), (102, 127, 150, 3)):
        lean = ((yy - top) * .08).astype(int)
        tail = solid & (yy > top) & (yy < end) & (xx - lean >= left) & (xx - lean < left + width)
        paint(out, tail, LINING, value, .12)
        paint(out, tail & (xx - lean == left), LINING, value, -.15)
        paint(out, tail & (yy >= end - 5), OCHRE, value, .05)

    paint(out, cuffs(solid, xx, yy), OCHRE, value, .06)
    return out


def cuffs(solid, xx, yy):
    near = np.zeros(solid.shape, bool)
    for cx, cy in GUMP_CUFFS:
        near |= (np.hypot(xx - cx, yy - cy) < 8.5) & (yy > cy - 5)
    return solid & near


def cape_gump(original):
    solid = original[..., 3] > 0
    grey = original[..., 0].astype(float)
    out = np.zeros_like(original)
    yy, xx = np.mgrid[:solid.shape[0], :solid.shape[1]]
    edge = solid & (grey >= 28)                              # the turned outer side, lit in the original
    inside = solid & ~edge
    folds = .36 + .17 * np.sin(xx * .50 + yy * .055) + .09 * np.sin(xx * .21 - yy * .02) \
        - .20 * np.clip((115 - yy) / 40, 0, 1)
    paint(out, inside, LINING, folds, .16)
    paint(out, edge, INDIGO, np.clip((grey - 22) / 105, 0, 1))
    value = np.where(edge, np.clip((grey - 22) / 105, 0, 1), folds + .12)

    for x in range(solid.shape[1]):
        rows = np.nonzero(solid[:, x])[0]
        if not rows.size or rows[-1] < 180:
            continue
        bottom = rows[-1]
        gap = bottom - yy[:, x]
        column = solid[:, x] & (gap >= 0)
        paint(out[:, x], column & (gap < 15), OCHRE, value[:, x], .04)
        paint(out[:, x], column & (gap < 2), LINING, value[:, x], .1)
        diamond = np.abs(gap - 7) * .8 + np.abs((x % 10) - 5)
        paint(out[:, x], column & (gap >= 3) & (gap < 12) & (diamond <= 4), LINING, value[:, x], .1)
        paint(out[:, x], column & ((gap == 13) | (gap == 14)), IVORY, value[:, x])
        paint(out[:, x], column & (gap >= 15) & (gap < 17), LINING, value[:, x], .15)
        if x % 2 == 0:
            colour = dye((OCHRE, IVORY, LINING, OCHRE)[(x // 2) % 4], .6)
            for step in range(1, 10 if x % 4 else 8):
                y = bottom + step
                if y < solid.shape[0] and not solid[y, x]:
                    out[y, x] = [*colour * (1 - .035 * step), 255]

    for cx, cy in GUMP_CLASPS:
        d = np.hypot(xx - cx, yy - cy)
        paint(out, d < 2.3, BRASS, np.full(d.shape, .25))
        paint(out, d < 1.3, BRASS, .6 - .18 * ((xx - cx) + (yy - cy)))
    return out


# ---- where the body is in one animation frame ---------------------------------------
def sprite_marks(base, action, name, i, view):
    """Neck and waist on the canvas, from the 3D joints of base.json. view projects 3D to the image."""
    frames = base["actions"][name]
    i = min(i, len(frames) - 1)
    head, chest, hips = (np.array(frames[i][k]["xyz"][0]) for k in ("head", "chest", "hips"))
    flat = lambda p: view(np.asarray(p, float)[None])[0, :2]
    return dict(neck=flat(chest + .72 * (head - chest)), waist=flat(chest + .3 * (hips - chest)))
