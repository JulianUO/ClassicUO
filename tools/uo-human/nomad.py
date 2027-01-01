# SPDX-License-Identifier: BSD-2-Clause
"""The nomad set, modelled from scratch: wrapped turban, fringed cape, face mask, neck wrap.

    python3 nomad.py --uo <game folder> --out sample.png
"""
import argparse

import numpy as np
from PIL import Image, ImageDraw

import armor as A
from cloth import Capsule, Mesh, View, cropped, drape, paint, unit
from uofiles import Frame

# ---- the standing body, in body units -------------------------------------------
HEAD = np.array([-.5, 58.9, .4])
HEAD_R = np.array([3.7, 4.3, 4.1])


def body_capsules():
    parts = [Capsule((-.5, 52.5, 0), (-.5, 56, .2), 2.4),
             Capsule((-6.5, 49, -.3), (5.5, 49, -.3), 3.2, depth=1.05),
             Capsule((-.5, 49, 0), (-.5, 41, 0), 7.3, 6.4, depth=.62),
             Capsule((-.5, 41, 0), (-.5, 33, 0), 6.4, 5.2, depth=.66),
             Capsule((-.5, 33, 0), (-.5, 27, 0), 5.2, 6.2, depth=.7)]
    for s in (-1, 1):
        parts += [Capsule((s * 9 - .5, 49, 0), (s * 10.4 - .5, 40, -.5), 2.7, 2.1),
                  Capsule((s * 10.4 - .5, 40, -.5), (s * 10.6 - .5, 31, 1.5), 2.1, 1.5),
                  Capsule((s * 3.4 - .5, 27, 0), (s * 3.9 - .5, 14, 0), 3.4, 2.5),
                  Capsule((s * 3.9 - .5, 14, 0), (s * 4.6 - .5, 1.5, 0), 2.5, 1.7)]
    return parts


def dummy(skirt=False):
    """The body as a mesh, only to hide what is behind it. skirt fills the space between the legs."""
    m = Mesh()
    if skirt:
        path = np.array([[-.5, y, 0] for y in np.linspace(28, 6, 6)])
        m.tube(path, np.linspace(5.5, 5.0, 6), 0, sides=12)
    m.ellipsoid(HEAD, HEAD_R, 0, 11, 16)
    for c in body_capsules():
        d = c.b - c.a
        path = c.a + d * np.linspace(0, 1, 5)[:, None]
        radii = np.linspace(c.ra, c.rb, 5)
        a = np.linspace(0, 2 * np.pi, 12, endpoint=False)
        side = unit(np.cross(unit(d), [0, 0, 1.0]))
        other = np.cross(unit(d), side)
        ring = np.cos(a)[:, None] * side + np.sin(a)[:, None] * other
        ring = ring * [1, 1, c.depth]
        m.grid(path[:, None] + ring[None] * radii[:, None, None], 0, wrap=True)
        for end, r in ((c.a, c.ra), (c.b, c.rb)):
            m.ellipsoid(end, np.array([r, r, r * c.depth]), 0, 7, 12)
    return m


# ---- materials -------------------------------------------------------------------
INDIGO, LINING, OCHRE, IVORY, BRASS, TURQ, LEATHER, DARK, CAPECLOTH, EYEWHITE = range(10)
MATERIALS = [
    dict(ramp=[(9, 9, 15), (19, 22, 38), (31, 38, 62), (43, 55, 86), (59, 75, 108), (82, 98, 132),
               (112, 126, 152)]),
    dict(ramp=[(12, 6, 5), (32, 15, 11), (58, 27, 17), (86, 41, 24), (116, 60, 34), (144, 84, 50)]),
    dict(ramp=[(24, 15, 7), (58, 38, 17), (96, 66, 30), (134, 98, 48), (170, 134, 76), (198, 166, 106)]),
    dict(ramp=[(40, 33, 25), (84, 73, 56), (128, 115, 91), (168, 155, 126), (200, 190, 162)]),
    dict(ramp=[(17, 11, 7), (46, 31, 17), (82, 57, 29), (120, 87, 45), (160, 123, 68), (196, 163, 102),
               (224, 201, 148)], gloss=.35, grain=.6),
    dict(ramp=[(6, 24, 24), (16, 58, 58), (34, 100, 94), (70, 146, 132), (140, 198, 180)], gloss=.4, grain=.4),
    dict(ramp=[(13, 8, 6), (36, 23, 15), (60, 40, 26), (86, 60, 40), (114, 84, 58)]),
    dict(ramp=[(6, 5, 6), (12, 10, 11), (20, 17, 18)], grain=.3),
]
MATERIALS.append(dict(MATERIALS[INDIGO], back=LINING))                    # CAPECLOTH
MATERIALS.append(dict(ramp=[(60, 50, 44), (120, 108, 96), (172, 160, 146)], grain=.2))      # EYEWHITE


def rng(seed):
    return np.random.default_rng(seed)


def fringe(mesh, edge, length, thick, mats, seed=3, knot=True, lean=(0, 0, 0)):
    """Loose threads hanging from a line of points, each its own length and sway."""
    r = rng(seed)
    for n, p in enumerate(edge):
        sway = np.array([r.uniform(-.35, .35), 0, r.uniform(-.35, .35)]) + lean
        long = length * r.uniform(.82, 1.12)
        path = p + np.array([[0, 0, 0], sway * .4 + [0, -long * .5, 0], sway + [0, -long, 0]])
        path[:, 1] = np.maximum(path[:, 1], .3)
        mat = mats[n % len(mats)]
        mesh.tube(path, [thick, thick * .8, thick * .55], mat, sides=5, tone=.06)
        if knot:
            mesh.ellipsoid(p + [0, -.5, 0], np.array([1, .8, 1]) * thick * 1.5, OCHRE, 5, 7)


def resample(line, count):
    d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    at = np.linspace(0, d[-1], count)
    return np.stack([np.interp(at, d, line[:, k]) for k in range(3)], -1)


# ---- turban -----------------------------------------------------------------------
def band(mesh, centre, radius, height, pitch, roll, width, thick, mat=INDIGO, tone=0.0, sag=0.0, phase=0.0):
    """One turn of cloth around the head: a flattened roll with soft creases along it.
    height is at the middle of the turn; pitch raises the front, roll raises one side."""
    a = np.linspace(0, 2 * np.pi, 56, endpoint=False)          # 0 = front
    y = height + pitch * np.cos(a) + roll * np.sin(a) - sag * np.clip(-np.cos(a), 0, 1)
    top = HEAD_R[1] + 2.6
    shrink = np.sqrt(np.clip(1 - (np.clip(y, 0, None) / top) ** 2, .12, 1))
    ring = np.stack([np.sin(a) * radius[0] * shrink, y, np.cos(a) * radius[2] * shrink], -1)
    out = unit(np.stack([np.sin(a), np.clip(y, 0, None) / top, np.cos(a)], -1))
    up = unit(np.array([0, 1.0, 0]) - out * out[:, 1:2])
    phi = np.linspace(-1, 1, 9)
    crease = .22 * np.sin(phi * 7 + a[:, None] * 2 + phase)
    bulge = thick * (np.sqrt(np.clip(1 - phi ** 2, 0, 1))[None] + crease * (1 - phi[None] ** 2))
    pts = centre + ring[:, None] + up[:, None] * (phi[None, :, None] * width / 2) + out[:, None] * bulge[..., None]
    shading = tone + np.where(np.abs(phi) > .7, -.2, .03)[None] + .07 * np.sin(phi * 7 + a[:, None] * 2 + phase)
    mesh.grid(pts.transpose(1, 0, 2), mat, shading.T, wrap=True)


def turban():
    m = Mesh()
    c = HEAD + [0, .4, -.2]
    m.ellipsoid(c + [0, 3.0, -.5], np.array([4.6, 4.1, 4.9]), INDIGO, 11, 18, tone=-.05)
    r = np.array([4.65, 0, 5.0])
    # crossing turns, as a real wrap: each one leans the other way from the last
    band(m, c, r * 1.00, 2.0, .35, .15, 2.2, .75, sag=1.2, tone=-.04)
    band(m, c, r * 1.04, 3.1, 1.15, 1.35, 2.5, .85, phase=1.0)
    band(m, c, r * 1.05, 3.4, 1.05, -1.5, 2.5, .95, phase=2.6, tone=.03)
    band(m, c, r * 0.98, 5.0, .2, 1.1, 2.4, .9, phase=4.0)
    band(m, c, r * 0.92, 5.6, -.5, -1.0, 2.3, .85, phase=5.2, tone=.04)
    band(m, c, r * 0.72, 6.9, .4, .5, 2.2, .8, phase=.5)
    # a woven ochre cord holding it, and a small brass clasp off centre
    band(m, c, r * 1.17, 2.9, .9, -.55, .75, .35, mat=OCHRE)
    m.ellipsoid(c + [-2.1, 3.8, 5.1], np.array([.95, 1.15, .6]), BRASS, 7, 10)
    m.ellipsoid(c + [-2.1, 3.8, 5.6], np.array([.45, .55, .35]), TURQ, 6, 8)

    # the loose end: falls from the back of the wrap over the shoulder blade, fringed
    rows, cols = 18, 13
    u, v = np.meshgrid(np.linspace(-.5, .5, cols), np.linspace(0, 1, rows))
    width = 4.5 + 4.5 * v
    flat = np.stack([u * width, v * 13], -1)
    anchor = c + [1.8, 2.4, -4.8]
    start = anchor + np.stack([u * width + 3 * v, -v * 12, -1.5 - 2.5 * v + .8 * np.sin(u * 13)], -1)
    pinned = np.zeros((rows, cols), bool)
    pinned[0] = True
    cloth = drape(start, flat, pinned, body_capsules() + [Capsule(HEAD, HEAD, 4.4)], steps=260)
    tone = .08 * np.sin(u * 20)
    mat = INDIGO
    m.grid(cloth, mat, tone)
    fringe(m, cloth[-1, ::2], 3.2, .3, [INDIGO], seed=11, knot=False)
    return m


# ---- neck wrap --------------------------------------------------------------------
def neck_wrap():
    m = Mesh()
    c = np.array([-.5, 0, .2])
    a = np.linspace(0, 2 * np.pi, 56, endpoint=False)

    def roll(height, rx, rz, dip, thick, width, phase, tone=0.0):
        front = np.clip(np.cos(a), 0, 1)
        y = height - dip * front ** 2 + .35 * np.sin(2 * a + phase)
        ring = np.stack([np.sin(a) * rx, y, np.cos(a) * rz], -1)
        out = unit(np.stack([np.sin(a) / rx, np.full(len(a), .12), np.cos(a) / rz], -1))
        phi = np.linspace(-1, 1, 9)
        crease = .25 * np.sin(phi * 6 + a[:, None] * 3 + phase)
        bulge = thick * (np.sqrt(np.clip(1 - phi ** 2, 0, 1))[None] + crease * (1 - phi[None] ** 2))
        up = unit(np.array([0, 1.0, 0]) - out * out[:, 1:2])
        pts = c + ring[:, None] + up[:, None] * (phi[None, :, None] * width / 2) + out[:, None] * bulge[..., None]
        shade = tone + np.where(np.abs(phi) > .8, -.16, 0)[None] + .06 * np.sin(phi * 6 + a[:, None] * 3 + phase)
        m.grid(pts.transpose(1, 0, 2), INDIGO, shade.T, wrap=True)

    roll(55.2, 3.3, 3.5, .6, .8, 2.0, 0.0, .03)
    roll(53.6, 4.0, 4.0, 1.2, 1.0, 2.3, 2.0, -.02)
    roll(52.0, 5.4, 4.7, 2.2, 1.1, 2.4, 4.1, .02)

    # the kerchief that falls on the chest from under the rolls, pointed, edged and fringed
    rows, cols = 16, 33
    u, v = np.meshgrid(np.linspace(-1, 1, cols), np.linspace(0, 1, rows))
    x = u * (7.6 - 1.2 * v)
    drop = (1 - np.abs(u) ** 1.15) * 8.0 + 2.4
    y = 52.4 - v * drop - np.abs(u) * .5
    fold = np.sin(x * 1.25 + v * 6)
    z = 5.6 - .055 * x ** 2 + .6 * fold * v + .45 * np.sin(v * 14) * (1 - np.abs(u))
    pts = np.stack([x - .5, y, z], -1)
    mat = np.where((v > .70) & (v < .85), OCHRE, np.where((v > .91) & (v < .97), IVORY, INDIGO))
    m.grid(pts, mat, .10 * fold * v + .09 * np.sin(v * 14))
    fringe(m, pts[-1, 1::2], 2.9, .28, [INDIGO, IVORY, OCHRE], seed=5)
    return m


# ---- mask -------------------------------------------------------------------------
def face(az, y, lift=0.0):
    """A point on the front of the head: az radians from straight ahead, y above the head's middle."""
    y = np.asarray(y, float)
    k = np.sqrt(np.clip(1 - (y / (HEAD_R[1] + .5)) ** 2, .1, 1))
    return np.stack([HEAD[0] + np.sin(az) * (HEAD_R[0] + .45 + lift) * k, HEAD[1] + y,
                     HEAD[2] + np.cos(az) * (HEAD_R[2] + .45 + lift) * k], -1)


def mask():
    """A hammered bronze half mask: engraved brow, narrow eye slits, nose blade, turquoise inlays,
    and under it a veil of fine chains that end in small coins."""
    m = Mesh()
    rows, cols = 34, 65
    u = np.linspace(-1, 1, cols)
    az = u * np.radians(72)
    top = 1.8 - .45 * np.abs(u) ** 2 + .5 * np.exp(-(u / .14) ** 2)
    bottom = -.95 - .85 * np.exp(-(u / .17) ** 2) - .35 * np.exp(-((np.abs(u) - .55) / .2) ** 2) + .5 * np.abs(u) ** 2
    v = np.linspace(0, 1, rows)[:, None]
    y = top[None] + (bottom - top)[None] * v
    a = np.broadcast_to(az, y.shape)
    nose = np.exp(-(a / .12) ** 2) * np.clip((.8 - y) / 2.4, 0, 1)
    pts = face(a, y, .15 + 1.0 * nose)

    def slit(az_, y_):                                   # almond, outer corner raised
        t = np.abs(az_) - .40
        return (t / .25) ** 2 + ((y_ - .15 - t * .9) / .38) ** 2

    eye = slit(a, y)
    rim = (eye >= 1) & (eye < 2.4)
    engrave = ((np.abs(y - (1.15 - .55 * np.abs(a) ** 1.5)) < .13)
               | (np.abs(y + .55 - .25 * np.abs(np.sin(a * 6))) < .11))
    hammer = .06 * np.sin(a * 19 + y * 5) * np.sin(y * 9 - a * 7)
    tone = hammer + np.where(engrave, -.24, 0) + np.where(rim, -.24, 0) + .12 * nose + .07
    keep = (eye > 1)[:-1, :-1] & (eye > 1)[1:, 1:]
    m.grid(pts, BRASS, tone, keep=keep)
    for s in (-1, 1):                                    # the eyes behind the slits
        ax, ay = np.meshgrid(s * .40 + np.linspace(-.26, .26, 13), np.linspace(-.45, .45, 7))
        ay = ay + .15 + (np.abs(ax) - .40) * .9
        glint = (np.abs(np.abs(ax) - .34) < .05) & (ax * s > 0)       # dark slits with one spark of eye
        m.grid(face(ax, ay, -.25), np.where(glint, EYEWHITE, DARK))
    m.tube(face(az, top), .27, BRASS, sides=6, tone=.10)
    m.tube(face(az, bottom, .1), .24, BRASS, sides=6, tone=.08)
    m.tube(face(np.zeros(9), np.linspace(2.0, -1.8, 9), .2 + 1.05 * np.clip(np.linspace(-.5, 1.3, 9), 0, 1)),
           .22, BRASS, sides=6, tone=.14)
    m.ellipsoid(face(0, 1.7, .55), np.array([.7, .95, .45]), TURQ, 7, 10)
    for s in (-1, 1):
        m.ellipsoid(face(s * .55, 1.22, .35), np.array([.36, .36, .25]), TURQ, 5, 8)
    # the veil: chains of links, longer towards the chin, each closed by a coin
    for k, x in enumerate(np.linspace(-.98, .98, 7)):
        u0 = x / np.radians(72)
        edge = (-.95 - .85 * np.exp(-(u0 / .17) ** 2) - .35 * np.exp(-((abs(u0) - .55) / .2) ** 2) + .5 * u0 ** 2)
        end = -5.3 + 2.3 * (x / 1.05) ** 2 + (.35 if k % 2 else 0)
        for t in np.arange(edge - .45, end, -.62):
            m.ellipsoid(face(x, t, .3), np.array([.2, .34, .2]), BRASS, 4, 6, tone=-.06)
        m.ellipsoid(face(x, end - .15, .4), np.array([.6, .66, .28]), BRASS, 5, 8, tone=.14 if k % 2 else .02)
    m.tube(face(az * .8, -2.7 - .9 * (1 - np.abs(u) ** 2), .3), .13, BRASS, sides=4, tone=-.05)
    for s in (-1, 1):                                    # temple drops and the strap round the back
        for i, t in enumerate(np.arange(.2, -2.2, -.6)):
            m.ellipsoid(face(s * np.radians(75), t, .25), np.array([.28, .34, .28]), TURQ if i == 3 else BRASS, 4, 6)
        a = s * np.linspace(np.radians(71), np.pi, 14)
        m.tube(face(a, .55 + .35 * np.sin(np.linspace(0, np.pi / 2, 14)), .1), .28, LEATHER, sides=5)
    return m


# ---- cape -------------------------------------------------------------------------
def cape(spread=False):
    """spread: the paperdoll draws it opened out behind the body, as the original cloaks are."""
    rows, cols = 40, 49
    u, v = np.meshgrid(np.linspace(-1, 1, cols), np.linspace(0, 1, rows))
    # where it hangs from: round the back of the neck and forward over both shoulders
    line = np.array([[-8.6, 50.6, 3.4], [-10.0, 52.0, .2], [-7.0, 52.8, -3.3], [-3.0, 53.2, -4.6], [-.5, 53.0, -4.9],
                     [2.0, 53.2, -4.6], [6.0, 52.8, -3.3], [9.0, 52.0, .2], [7.6, 50.6, 3.4]])
    hold = resample(line, cols)
    width = 36 + 40 * v ** .8                           # cut wider than it hangs, so it falls in folds
    length = 43.0
    flat = np.stack([u * width / 2, v * length], -1)
    fall = np.stack([u * (12 + 7 * v), np.full(u.shape, 0.0),
                     -5.5 - 5.0 * v + (2.2 * np.sin(u * np.pi * 4.5)) * np.minimum(v * 3, 1)], -1)
    start = fall.copy()
    start[..., 1] = hold[None, :, 1] - v * length
    blend = np.clip(1 - v * 4, 0, 1)[..., None]
    start = start * (1 - blend) + (hold[None] + start * [0, 1, 0] - hold[None] * [0, 1, 0]) * blend
    start[0] = hold
    pinned = np.zeros((rows, cols), bool)
    pinned[0] = True
    wind = np.zeros((rows, cols, 3))
    if spread:
        wind[..., 0] = .0085 * np.sign(u) * np.abs(u) ** .7 * np.clip(v * 1.5, 0, 1)
    else:
        wind[..., 2] = -.012 * v                        # a light breeze from the front
    cloth = drape(start, flat, pinned, body_capsules(), steps=520, wind=wind)

    m = Mesh()
    band_ = (v > .80) & (v < .90)
    step = ((np.floor(u * 22) + np.floor(v * 60)) % 2 == 0)
    mat = np.where(band_, OCHRE, CAPECLOTH)
    mat = np.where(((v > .775) & (v < .80)) | ((v > .90) & (v < .925)), IVORY, mat)
    mat = np.where((v > .828) & (v < .872) & (np.abs((u * 11) % 2 - 1) < np.abs(v - .85) * 38), CAPECLOTH, mat)
    mat = np.where((v > .945) & (v < .975), OCHRE, mat)
    tone = np.where(band_ & step, -.05, 0) + np.where(v > .985, -.1, 0)
    m.grid(cloth, mat, tone)
    m.tube(cloth[0], .75, INDIGO, sides=8, tone=.04)            # the rolled collar it hangs from
    m.tube(cloth[0] + [0, .45, 0], .3, OCHRE, sides=6)
    hem = cloth[-1]
    fringe(m, resample(hem, 40), 7.0, .42, [IVORY, OCHRE, CAPECLOTH, OCHRE], seed=23)
    for end in (cloth[0, 0], cloth[0, -1]):                      # brass discs and tassels on the shoulders
        m.ellipsoid(end + [0, 0, .6], np.array([1.4, 1.4, .8]), BRASS, 8, 12)
        fringe(m, end + np.array([[-.5, -1.2, .6], [.1, -1.4, .8], [.6, -1.2, .6]]), 4.5, .3,
               [OCHRE, INDIGO, OCHRE], seed=31, knot=False)
    return m


PIECES = {"turbante": (turban, 6), "mascara": (mask, 18), "cuello": (neck_wrap, 10), "capa": (cape, 20)}


# ---- drawing ------------------------------------------------------------------------
GUMP_SCALE, GUMP_ORIGIN = 2.62, (92.9, 221.0)


def gump_picture(mesh, behind=False):
    """On the paperdoll's canvas. The cloak is drawn behind the body by the client, so it needs no hiding."""
    return paint(mesh, View(0, GUMP_SCALE, GUMP_ORIGIN, elevation=0.0), (260, 237), MATERIALS,
                 occluder=None if behind else dummy(), grain=.04, outline=.68, levels=24)


def sprite(mesh, d, body, skirt=False):
    """On the animation, hidden by the body as the client's body art has it."""
    size, anchor = (96, 104), (48, 84)
    view = View(d, 1.0, anchor)
    depth = np.full(size[::-1], -np.inf)
    mask_ = np.zeros(size[::-1], bool)
    x, y = anchor[0] + body.left, anchor[1] + body.top
    mask_[y:y + body.img.shape[0], x:x + body.img.shape[1]] = body.img[..., 3] > 0
    chest = view(np.array([[-.5, 45, 0]]))[0, 2]
    depth[mask_] = chest
    small = list(MATERIALS)
    small[BRASS] = dict(small[BRASS], ramp=small[BRASS]["ramp"][1:] + [(236, 220, 172)])
    img = paint(mesh, view, size, small, occluder=dummy(skirt), occluder_depth=depth, grain=.035,
                outline=.6, levels=12)
    return cropped(img, anchor)


# ---- the sample sheet ---------------------------------------------------------------
BG = (96, 86, 66)


def put(canvas, img):
    m = img[..., 3] > 0
    canvas[m] = img[..., :3][m]


def paperdoll(uo, gumps, wear, robe):
    c = np.zeros((237, 260, 3), np.uint8)
    c[:] = BG
    if "capa" in wear:
        put(c, gumps["capa"])
    body = uo.gump(12)
    put(c, A.skin(Frame(body, 0, -237)).img)
    if robe is not None:
        put(c, robe)
    for name in ("cuello", "mascara", "turbante"):
        if name in wear:
            put(c, gumps[name])
    return c[30:232, 36:150]


def figure(uo, sprites, wear, d, robe):
    c = np.zeros((88, 66, 3), np.uint8)
    c[:] = BG
    order = ["body", "robe", "cuello", "mascara", "capa", "turbante"]
    if d == 0:                                   # the client's order facing the camera: cloak first
        order = ["capa", "body", "robe", "cuello", "mascara", "turbante"]
    for name in order:
        if name == "body":
            frame = A.skin(uo.block(400, 4, d)[0])
        elif name == "robe":
            frame = robe(d) if robe else None
        else:
            frame = sprites[name, d] if name in wear else None
        if frame is not None:
            A.blit(c, frame, 33, 74)
    return c


def sheet(uo, path):
    A.uo, A.MODE, A.ACTION, A.INDEX = uo, "anim", 4, 0
    gumps = {name: gump_picture(cape(spread=True) if name == "capa" else make(), behind=name == "capa")
             for name, (make, _) in PIECES.items()}
    sprites = {}
    for name, (make, _) in PIECES.items():
        mesh = make()
        for d in range(5):
            sprites[name, d] = sprite(mesh, d, uo.block(400, 4, d)[0], skirt=name == "capa" and d in (1, 2))

    # a plain original robe, dyed sand, to show the pieces the way they would be worn
    sand = [(20, 15, 10), (60, 46, 30), (108, 86, 56), (150, 126, 86), (186, 164, 120), (212, 194, 154)]

    def dye(img):
        out = img.copy()
        m = img[..., 3] > 0
        grey = img[..., :3].astype(float) @ [.3, .59, .11]
        low, high = np.percentile(grey[m], [2, 98])
        from cloth import ramp_colors
        out[..., :3][m] = ramp_colors(sand, (grey[m] - low) / (high - low))
        return out

    robe_gump = dye(uo.gump(50469))

    def robe(d):
        f = uo.block(469, 4, d)[0]
        return Frame(dye(f.img), f.cx, f.cy)

    every = list(PIECES)
    dolls = [("el set completo", every, True), ("turbante", ["turbante"], False), ("máscara", ["mascara"], False),
             ("cuello", ["cuello"], False), ("capa", ["capa"], False), ("las cuatro, sin túnica", every, False)]
    top = np.hstack([paperdoll(uo, gumps, wear, robe_gump if r else None) for _, wear, r in dolls])
    top = Image.fromarray(top).resize((top.shape[1] * 3, top.shape[0] * 3), Image.NEAREST)
    rows = [("puesto, con túnica", every, robe), ("sin túnica", every, None),
            ("cuello y turbante solos", ["cuello", "turbante"], None)]
    grids = []
    for _, wear, r in rows:
        grids.append(np.hstack([figure(uo, sprites, wear, d, r) for d in range(5)]))
    low = np.vstack(grids)
    low = Image.fromarray(low).resize((low.shape[1] * 5, low.shape[0] * 5), Image.NEAREST)
    w = max(top.width, low.width)
    out = Image.new("RGB", (w, 44 + top.height + 44 + low.height), BG)
    draw = ImageDraw.Draw(out)
    font = A.load_font(22)
    for i, (label, _, _) in enumerate(dolls):
        cell = top.width / len(dolls)
        x = (w - top.width) / 2 + i * cell + (cell - draw.textlength(label, font=font)) / 2
        draw.text((x, 10), label, fill=(245, 238, 220), font=font)
    out.paste(top, ((w - top.width) // 2, 44))
    y = 44 + top.height
    draw.text((20, y + 10), "En el juego, parado, las 5 direcciones: con túnica, sin túnica, sin capa ni máscara",
              fill=(245, 238, 220), font=font)
    out.paste(low, ((w - low.width) // 2, y + 44))
    out.save(path)
    return gumps, sprites


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--uo", required=True, help="game folder (read only)")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    sheet(A.Files(args.uo), args.out)


if __name__ == "__main__":
    main()
