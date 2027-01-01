# SPDX-License-Identifier: BSD-2-Clause
"""Four armor sets: only the signature pieces get new art, the rest is an original garment with a hue.

Prototype that renders the standing approval sheet (original platemail beside each set) at game pixel size.
Only the Stand action is built; the full 35 actions, gumps and items come after the sample is approved.
Common pieces are drawn exactly as the client will hue them (full hue: the red channel picks one of 32 colours).

    python3 armor.py --uo <game folder> --base base.json --out sample.png
"""
import argparse
import json
import struct

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import camera
from uofiles import Frame, UoFiles

uo = HEAD = CHEST = None
# What is being drawn. "anim": a frame of an action; "gump"/"art": the paperdoll or ground picture, where
# mold() returns that picture and VIEW projects the head's 3D points onto it.
MODE, ACTION, INDEX, SCALE = "anim", 4, 0, 1.0
ROT = np.eye(3)            # how the upper body leans away from standing
VIEW = None                # (centre on the picture, offset of that centre from HEAD on screen, facing)
PICTURE = {}               # gump/art mode: animation body -> the donor picture as a Frame
SHOULDERS = {}             # (action, index) -> the two shoulders in 3D


class Files(UoFiles):
    """UoFiles that follows Bodyconv.def as the client does (the ninja hood, 513, lives in anim4)."""

    def __init__(self, folder):
        super().__init__(folder)
        self.moved = {}
        with open(self.path("Bodyconv.def"), errors="ignore") as f:
            for line in f:
                fields = line.split("#")[0].split()
                if len(fields) > 1 and fields[0].isdigit():
                    for n, value in enumerate(fields[1:5], 2):
                        if value.isdigit():
                            self.moved[int(fields[0])] = (n, int(value))

    def block(self, body, action, direction):
        if body not in self.moved:
            return super().block(body, action, direction)
        n, index = self.moved[body]
        own = self._aidx, self._anim
        self._aidx, self._anim = self._table(f"anim{n}.idx"), self._map(f"anim{n}.mul")
        try:
            return super().block(index, action, direction)
        finally:
            self._aidx, self._anim = own


def fr(body, d):
    if MODE != "anim":
        return PICTURE[body]
    frames = uo.block(body, ACTION, d)
    return frames[min(INDEX, len(frames) - 1)] if frames else None


def P(p, d):
    """Screen position of a 3D point."""
    if MODE == "anim":
        return camera.matrix(d) @ p
    centre, offset, facing = VIEW
    rel = p - HEAD
    if MODE == "gump":                          # the paperdoll is drawn straight on
        flat = np.array([rel[0], -rel[1] + .25 * rel[2]])
    else:
        flat = camera.matrix(facing) @ rel
    return centre + SCALE * (flat - offset)


def at(x, y, z):
    """A point given from the head, following how the body leans."""
    return HEAD + ROT @ np.array([x, y, z], float)


def upright():
    return ROT[1, 1] > .75


def solid(frame):
    """Opaque pixels that are art, not the black a paperdoll picture uses to hide hair."""
    m = frame.img[..., 3] > 0
    if MODE == "gump":
        m = m & (frame.img[..., :3].max(-1) > 10)
    return m


def blit(canvas, frame, ax, ay):
    if frame is None or not frame.img.size:
        return
    h, w = frame.img.shape[:2]
    x, y = ax + frame.left, ay + frame.top
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, canvas.shape[1]), min(y + h, canvas.shape[0])
    if x1 <= x0 or y1 <= y0:
        return
    part = frame.img[y0 - y:y1 - y, x0 - x:x1 - x]
    solid = part[..., 3] > 0
    canvas[y0:y1, x0:x1][solid] = part[solid, :3]


# Ramps taken from tones of the original art, dark to light.
R = dict(
    chitin=[(12, 14, 8), (28, 38, 18), (46, 62, 28), (68, 90, 42), (100, 124, 62), (156, 170, 102)],
    horn=[(28, 18, 8), (66, 48, 28), (106, 86, 56), (140, 118, 82), (176, 154, 112)],
    gold=[(24, 16, 8), (62, 40, 14), (104, 74, 28), (142, 108, 46), (184, 150, 78), (214, 190, 122)],
    scale=[(18, 12, 8), (50, 36, 22), (86, 64, 36), (118, 92, 52), (152, 124, 76), (180, 158, 108)],
    leather=[(14, 10, 8), (40, 26, 18), (66, 46, 32), (90, 66, 46), (122, 96, 72)],
    black=[(9, 8, 9), (20, 19, 22), (32, 31, 36), (46, 44, 50), (68, 64, 70), (112, 104, 102)],
    red=[(14, 4, 4), (30, 6, 6), (46, 10, 8), (66, 14, 12), (92, 26, 20)],
    green=[(8, 14, 8), (18, 34, 16), (30, 54, 24), (46, 76, 34), (74, 102, 50)],
    beige=[(34, 26, 16), (74, 60, 40), (112, 94, 66), (148, 126, 90), (178, 158, 118), (204, 188, 148)],
    blue=[(8, 10, 22), (16, 26, 48), (28, 44, 76), (46, 66, 104), (72, 96, 136), (108, 130, 162)],
    mane=[(46, 32, 18), (94, 74, 48), (138, 116, 82), (178, 158, 116), (212, 198, 158)],
    ember=[(60, 10, 4), (130, 36, 6), (184, 82, 10), (214, 140, 28), (232, 196, 80)],
)
# Hues for the common pieces: name -> (hue number, garment that sets the ramp's range, gamma).
HUES = dict(chitin=(2900, 527, .75), beige=(2901, 469, 1.1), blue=(2902, 466, 1.0),
            leather=(2903, 476, .9), scale=(2904, 521, .9), black=(2905, 527, .9))
LUMA = np.array([.3, .6, .1])
_ranges = {}


def lum(c):
    return c.astype(float) @ LUMA


def mold(anim, d):
    return fr(anim, d)


def span(anim, channel):
    """2nd and 98th percentile of a garment's standing frames, by luminance or by the red channel."""
    if (anim, channel) not in _ranges:
        colors = np.concatenate([f.points()[1] for d in range(5) for f in [standing(anim, d)]
                                 if f is not None and f.img.size])
        values = lum(colors) if channel == "luma" else colors[:, 0].astype(float)
        _ranges[anim, channel] = np.percentile(values, 2), np.percentile(values, 98)
    return _ranges[anim, channel]


def ramp_map(ramp, t):
    r = np.array(R[ramp], float)
    x = np.clip(t, 0, 1) * (len(r) - 1)
    k = np.minimum(x.astype(int), len(r) - 2)
    f = (x - k)[..., None]
    return (r[k] * (1 - f) + r[k + 1] * f).astype(np.uint8)


def shade_of(anim, frame, gamma=1.0):
    """The garment's own light, 0..1, per pixel."""
    if MODE == "anim":
        lo, hi = span(anim, "luma")
    else:                                       # pictures are lit differently from the animation
        values = lum(frame.img[..., :3][solid(frame)])
        lo, hi = np.percentile(values, 2), np.percentile(values, 98)
    return np.clip((lum(frame.img[..., :3]) - lo) / (hi - lo), 0, 1) ** gamma


def recolor(anim, frame, ramp, gamma=1.0):
    """Same pixels as the original; only the colour changes, following its luminance (for new pieces)."""
    if frame is None or not frame.img.size:
        return frame
    img = frame.img.copy()
    m = solid(frame)
    img[..., :3][m] = ramp_map(ramp, shade_of(anim, frame, gamma)[m])
    return Frame(img, frame.cx, frame.cy)


def standing(anim, d):
    """The standing frame, whatever is being drawn."""
    frames = uo.block(anim, 4, d)
    return frames[0] if frames else None


def hue_colors(name):
    """The 32 colours that go in the manifest for one of our hues, in the client's 15 bits."""
    _, anim, gamma = HUES[name]
    lo, hi = span(anim, "red")
    t = np.clip((np.arange(32) * 255 / 31 - lo) / (hi - lo), 0, 1) ** gamma
    return (ramp_map(name, t).astype(int) * 31 + 127) // 255


def apply_table(frame, table, only_grey=False):
    img = frame.img.copy()
    c = img[..., :3].astype(int)
    m = img[..., 3] > 0
    if only_grey:
        m &= (c[..., 0] == c[..., 1]) & (c[..., 1] == c[..., 2])
    img[..., :3][m] = table[(c[..., 0][m] * 31 + 127) // 255]
    return Frame(img, frame.cx, frame.cy)


def dyed(anim, name):
    """A common piece: the original garment with our hue, no new art."""
    return lambda d: apply_table(mold(anim, d), (hue_colors(name) * 255 // 31).astype(np.uint8))


def skin(frame, hue=1002):
    i = hue - 1
    with open(uo.path("hues.mul"), "rb") as f:
        f.seek((i // 8) * (4 + 8 * 88) + 4 + (i % 8) * 88)
        words = struct.unpack("<32H", f.read(64))
    table = np.array([(((c >> 10) & 31), ((c >> 5) & 31), (c & 31)) for c in words]) * 255 // 31
    return apply_table(frame, table.astype(np.uint8), only_grey=True)


# ---- small painted parts, anchored in 3D ------------------------------------
SS = 4
LIGHT = np.array([-0.55, -0.83])          # from above and a little to the left, as the originals


def V(x, y, z):
    return np.array([x, y, z], float)


def depth(p, d):
    yaw = np.radians(-45.0 * d)
    z = -np.sin(yaw) * p[0] + np.cos(yaw) * p[2]
    return z * np.cos(camera.ELEVATION) + p[1] * np.sin(camera.ELEVATION)


def canvas_grid(box):
    x0, y0, x1, y1 = box
    off = (np.arange(SS) + .5) / SS
    xs = (np.arange(x0, x1)[:, None] + off).ravel()
    ys = (np.arange(y0, y1)[:, None] + off).ravel()
    return np.meshgrid(xs, ys)


class Part:
    def __init__(self, mask, t, left, top, z, ramp):
        self.mask, self.t, self.left, self.top, self.z, self.ramp = mask, t, left, top, z, ramp

    def frame(self, outline=True):
        m = self.mask
        p = np.pad(m, 1)
        edge = m & ~(p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:])
        t = self.t.copy()
        if outline:
            shadow_side = m & ~np.pad(m, ((0, 1), (0, 1)))[1:, 1:]
            t[edge] *= .55
            t[shadow_side] = 0.02
        n = len(R[self.ramp]) - 1 if MODE != "gump" else 12     # hard bands; the paperdoll is softer
        t = np.round(np.clip(t, 0, 1) * n) / n
        img = np.zeros((*m.shape, 4), np.uint8)
        img[..., :3] = ramp_map(self.ramp, t)
        img[..., 3] = m * 255
        return Frame(img, -self.left, -(self.top + m.shape[0]))


def finish(inside, val, box, z, ramp, cover=.45):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    i = inside.reshape(h, SS, w, SS).sum((1, 3))
    v = np.where(inside, val, 0).reshape(h, SS, w, SS).sum((1, 3))
    return Part(i >= SS * SS * cover, np.where(i > 0, v / np.maximum(i, 1), 0), x0, y0, z, ramp)


def bounds(points, radius):
    return (int(np.floor((points[:, 0] - radius).min())) - 1, int(np.floor((points[:, 1] - radius).min())) - 1,
            int(np.ceil((points[:, 0] + radius).max())) + 1, int(np.ceil((points[:, 1] + radius).max())) + 1)


def stroke(uv, radii, ramp, z, base, gain, cover):
    """A tapered line through screen points: horns, thorns, manes."""
    uv, radii = np.asarray(uv, float), np.asarray(radii, float)
    box = bounds(uv, radii)
    xx, yy = canvas_grid(box)
    best = np.full(xx.shape, np.inf)
    val = np.zeros(xx.shape)
    for c, r in zip(uv, radii):
        dx, dy = xx - c[0], yy - c[1]
        q = np.hypot(dx, dy) / max(r, 1e-3)
        sel = q < best
        best = np.where(sel, q, best)
        val = np.where(sel, base + gain * (dx * LIGHT[0] + dy * LIGHT[1]) / max(r, 1e-3), val)
    return finish(best <= 1, val, box, z, ramp, cover)


def smooth(points, radii):
    """Catmull-Rom through the control points, 8 steps per stretch."""
    points = [np.array(p, float) for p in points]
    out, rad = [], []
    for i in range(len(points) - 1):
        p0, p1, p2, p3 = (points[max(i - 1, 0)], points[i], points[i + 1], points[min(i + 2, len(points) - 1)])
        for k in range(8):
            u = k / 8
            out.append(.5 * (2 * p1 + (-p0 + p2) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u
                             + (-p0 + 3 * p1 - 3 * p2 + p3) * u ** 3))
            rad.append(radii[i] * (1 - u) + radii[i + 1] * u)
    return out + [points[-1]], rad + [radii[-1]]


def tube(d, points, radii, ramp, base=.55, gain=.4, cover=.42):
    centres, rad = smooth(points, radii)
    return stroke([P(p, d) for p in centres], np.array(rad) * SCALE, ramp, np.mean([depth(p, d) for p in centres]),
                  base, gain, cover)


def blob(d, c, rx, ry, rz, ramp, base=.5, gain=.45, stripes=0, zbias=0):
    """An ellipsoid: turban, jewel. stripes = marked turns of cloth."""
    u0 = P(c, d)
    yaw = np.radians(-45.0 * d)
    ry_s = np.hypot(ry * np.cos(camera.ELEVATION), rz * np.sin(camera.ELEVATION)) * SCALE
    rx_s = np.hypot(rx * np.cos(yaw), rz * np.sin(yaw)) * SCALE
    box = (int(np.floor(u0[0] - rx_s)) - 1, int(np.floor(u0[1] - ry_s)) - 1,
           int(np.ceil(u0[0] + rx_s)) + 1, int(np.ceil(u0[1] + ry_s)) + 1)
    xx, yy = canvas_grid(box)
    nx, ny = (xx - u0[0]) / rx_s, (yy - u0[1]) / ry_s
    q = nx * nx + ny * ny
    val = base + gain * (nx * LIGHT[0] + ny * LIGHT[1] + np.sqrt(np.clip(1 - q, 0, 1)) * .25)
    if stripes:
        val = val - .22 * (((yy + (xx - u0[0]) * .45) % (stripes * SCALE)) < SCALE)
    return finish(q <= 1, val, box, depth(c, d) + zbias, ramp, .5)


def oval(x, y, rx, ry, ramp, base=.5, gain=.45):
    """A flat plate in screen space (pauldrons), lit like the rest."""
    box = (int(np.floor(x - rx)) - 1, int(np.floor(y - ry)) - 1, int(np.ceil(x + rx)) + 1,
           int(np.ceil(y + ry)) + 1)
    xx, yy = canvas_grid(box)
    nx, ny = (xx - x) / rx, (yy - y) / ry
    return finish(nx * nx + ny * ny <= 1, base + gain * (nx * LIGHT[0] + ny * LIGHT[1]), box, 0, ramp, .5)


def spike(x, y, dx, dy, r, ramp, base=.6):
    points, radii = smooth([(x, y), (x + dx * .55, y + dy * .62), (x + dx, y + dy)], [r, r * .6, .35])
    return stroke(points, radii, ramp, 0, base, .4, .4)


def merge(layers):
    """Several frames (back to front) into one: one piece is one animation."""
    layers = [l for l in layers if l is not None and l.img.size]
    if not layers:
        return Frame(np.zeros((0, 0, 4), np.uint8), 0, 0)
    left = min(l.left for l in layers)
    top = min(l.top for l in layers)
    w = max(l.left + l.img.shape[1] for l in layers) - left
    h = max(l.top + l.img.shape[0] for l in layers) - top
    img = np.zeros((h, w, 4), np.uint8)
    for layer in layers:
        lh, lw = layer.img.shape[:2]
        y, x = layer.top - top, layer.left - left
        m = layer.img[..., 3] > 0
        img[y:y + lh, x:x + lw][m] = layer.img[m]
    return Frame(img, -left, -(top + h))


def hide_behind(frame, body, below):
    img = frame.img.copy()
    solid = body.img[..., 3] > 0
    for y, x in zip(*np.nonzero(img[..., 3])):
        v, bx, by = frame.top + y, frame.left + x - body.left, frame.top + y - body.top
        if v > below and 0 <= by < solid.shape[0] and 0 <= bx < solid.shape[1] and solid[by, bx]:
            img[y, x] = 0
    return Frame(img, frame.cx, frame.cy)


def with_parts(d, base, parts, anchor):
    if base is None or not base.img.size:
        return base
    z = depth(anchor, d)
    back = [p.frame() for p in parts if p.z < z - .6]
    front = [p.frame() for p in parts if p.z >= z - .6]
    if MODE == "gump":                        # the hair-hiding black stays under everything painted
        art = solid(base)
        black, colored = base.img.copy(), base.img.copy()
        black[art] = 0
        colored[~art] = 0
        return merge([Frame(black, base.cx, base.cy)] + back + [Frame(colored, base.cx, base.cy)] + front)
    if MODE == "anim" and upright() and depth(V(0, 0, 1), d) > .2:   # facing us: the body covers what hangs behind
        neck = P(at(0, -8, 0), d)[1]
        back = [hide_behind(f, fr(400, d), neck) for f in back]
    return merge(back + [base] + front)


# ---- signature pieces: helmets ----------------------------------------------
def chitin_helm(d):
    parts = [tube(d, [at(0, 4, 3), at(0, 10, 5.5), at(0, 14.5, 3.5), at(0, 15.5, -1)],
                  [2.2, 1.6, 1.1, .45], "horn")]
    for s in (-1, 1):
        parts.append(tube(d, [at(s * 4.2, -1.5, 3), at(s * 6, -4.5, 5.5), at(s * 3, -7, 7.5)],
                          [1.7, 1.3, .45], "horn", gain=.45))
    return with_parts(d, recolor(928, mold(928, d), "chitin"), parts, HEAD)


def mordor_helm(d):
    parts = []
    for x, z, h, lean in ((0, 3.2, 9, 0), (-3.4, 1.5, 7, -2.2), (3.4, 1.5, 7, 2.2), (0, -3.2, 6, 0),
                          (-3.8, -1.5, 4.5, -2.5), (3.8, -1.5, 4.5, 2.5)):
        parts.append(tube(d, [at(x, 4, z), at(x + lean * .4, 4 + h * .55, z), at(x + lean, 4 + h, z)], [1.25, .8, .35], "black",
                          base=.75, gain=.35, cover=.38))
    return with_parts(d, recolor(563, mold(563, d), "black", .9), parts, HEAD)


def rohan_helm(d):
    crest = [tube(d, [at(0, 6, 2), at(0, 11, 0), at(0, 11, -4), at(0, 6, -8), at(0, -1, -9),
                      at(0, -8, -10)], [1.4, 2.4, 2.8, 2.6, 2.0, .7], "mane")]
    return with_parts(d, recolor(929, mold(929, d), "gold"), crest, HEAD)


def nomad_head(d):
    if MODE == "anim":                          # the end of the cloth hangs down the back
        tail, thick = [at(1, 2, -5), at(2, -6, -7), at(2.5, -14, -7), at(3, -21, -6.5)], [2.2, 2.6, 2.4, 1.3]
    else:                                       # pictures seen from the front: thrown over one shoulder
        tail, thick = [at(4, 1, -3), at(6.5, -4, -1), at(8, -9, 0)], [1.8, 2.0, 1.1]
    parts = [tube(d, tail, thick, "blue", base=.4, gain=.35),
             blob(d, at(0, 4.2, -.5), 6.6, 4.6, 6.6, "blue", stripes=3)]
    if depth(V(0, 0, 1), d) > .3:
        parts.append(blob(d, at(0, 3.5, 6.2), 1.5, 1.7, 1.3, "gold", base=.7, zbias=1))
    return with_parts(d, recolor(513, mold(513, d), "blue", .8), parts, HEAD)


def groups_of(m):
    """Connected groups of pixels, largest first, as arrays of (x, y)."""
    seen = np.zeros_like(m)
    groups = []
    for y, x in zip(*np.nonzero(m)):
        if seen[y, x]:
            continue
        stack, pixels = [(y, x)], []
        seen[y, x] = True
        while stack:
            a, b = stack.pop()
            pixels.append((b, a))
            for ny in range(max(a - 1, 0), min(a + 2, m.shape[0])):
                for nx in range(max(b - 1, 0), min(b + 2, m.shape[1])):
                    if m[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
        groups.append(np.array(pixels))
    return sorted(groups, key=len, reverse=True)


# ---- signature pieces: shoulders --------------------------------------------
def shoulder_tips(d, frame):
    """The highest point of each of the two arms in the arm garment, and which way is outwards."""
    groups = groups_of(solid(frame))
    if not groups:
        return []
    middle = P(CHEST, d)[0] if MODE == "anim" else frame.left + np.concatenate(groups[:2])[:, 0].mean()
    tips = []
    for g in groups[:2]:
        if len(g) < 12:
            continue
        top = g[:, 1].min()
        x = g[g[:, 1] <= top + 3 * SCALE][:, 0].mean() + .5
        side = 1 if g[:, 0].mean() + frame.left > middle else -1
        tips.append((frame.left + x, frame.top + top + 2.0 * SCALE, side))
    return tips


def shoulder_points(d, arms):
    """Where to hang each pauldron. Standing, the top of the arm art; in motion, the shoulders solved in 3D
    (arm art alone would take a raised hand for a shoulder)."""
    if MODE != "anim" or (ACTION, INDEX) not in SHOULDERS:
        return shoulder_tips(d, arms)
    m = arms.img[..., 3] > 0
    ys, xs = np.nonzero(m)
    chest = P(CHEST, d)[0]
    points = []
    for k, shoulder in enumerate(SHOULDERS[ACTION, INDEX]):
        u, v = P(shoulder, d)
        near = (np.abs(xs + arms.left + .5 - u) < 3) & (np.abs(ys + arms.top + 2.0 - v) < 4)
        if near.any():                                   # sit on the arm art just below
            v = ys[near].min() + arms.top + 2.0
        side = 1 if u > chest + .5 else -1 if u < chest - .5 else (1 if k else -1)
        points.append((u, v, side))
    return points


def roll(d):
    """How far the body's up direction is tipped on screen, as a 2x2 turn for painted offsets."""
    if MODE != "anim":
        return np.eye(2)
    up, straight = camera.matrix(d) @ ROT[:, 1], camera.matrix(d) @ V(0, 1, 0)
    if np.linalg.norm(up) < .35:
        return np.eye(2)
    angle = np.arctan2(up[0], -up[1]) - np.arctan2(straight[0], -straight[1])
    return np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])


def pauldron(d, arms, spikes, plates):
    """spikes: (x, y, dx, dy, radius, ramp, base) and plates: (dx, dy, rx, ry, ramps), from the shoulder,
    x growing outwards."""
    layers = [arms]
    turn = roll(d)
    for x, y, s in shoulder_points(d, arms):
        def place(dx, dy):
            return np.array([x, y]) + turn @ np.array([s * dx, dy]) * SCALE
        for px, py, dx, dy, r, ramp, base in spikes:
            a, b = place(px, py), place(px + dx, py + dy)
            layers.append(spike(a[0], a[1], b[0] - a[0], b[1] - a[1], r * SCALE, ramp, base).frame(False))
        for dx, dy, rx, ry, looks in plates:
            cx, cy = place(dx, dy)
            for drop, ramp, base, gain, outline in looks:
                layers.append(oval(cx, cy + drop * SCALE, rx * SCALE, ry * SCALE, ramp, base, gain).frame(outline))
    return merge(layers)


def chitin_shoulders(d):
    """Beetle shells: three overlapping plates with a pale rim and two curved thorns."""
    arms = recolor(528, mold(528, d), "chitin")
    if arms is None or not arms.img.size:
        return arms
    looks = ((1.0, "horn", .5, .45, True), (-.2, "chitin", .68, .55, True))
    return pauldron(d, arms, [(1, -2, 5, -7, 1.8, "horn", .6), (3, 0, 7, -2.5, 1.5, "horn", .6)],
                    [(3.2, 7.4, 3.6, 2.8, looks), (2.0, 3.8, 4.8, 3.4, looks), (0, 0, 5.8, 4.2, looks)])


def mordor_shoulders(d):
    """Heavy black pauldrons with three long spikes each."""
    arms = recolor(528, mold(528, d), "black", .9)
    if arms is None or not arms.img.size:
        return arms
    looks = ((.9, "black", .95, .2, False), (-.2, "black", .5, .55, True))
    return pauldron(d, arms, [(0, -1.5, 2, -9, 2.7, "black", .72), (2, -.5, 7, -6, 2.7, "black", .72),
                              (3, 2, 8, 0, 2.3, "black", .72)],
                    [(2.2, 4.8, 4.4, 3.0, looks), (.4, .8, 5.8, 4.2, looks)])


# ---- signature pieces: capes (the original cloak's motion, new cut and decoration) ----
def cape_uv(frame):
    """For each pixel of the cape: u across its row (0..1) and v down its length (0..1)."""
    m = solid(frame)
    rows = np.nonzero(m.any(1))[0]
    u, v = np.zeros(m.shape), np.zeros(m.shape)
    for y in rows:
        xs = np.nonzero(m[y])[0]
        u[y, xs] = (xs - xs[0] + .5) / (xs[-1] - xs[0] + 1)
        v[y, xs] = (y - rows[0] + .5) / (rows[-1] - rows[0] + 1)
    return m, u, v


def cut(frame, keep):
    """Removes pixels and gives the new edges a dark outline."""
    img = frame.img.copy()
    before = img[..., 3] > 0
    gone = before & ~keep
    img[gone] = 0
    for g in groups_of(img[..., 3] > 0):        # no loose specks left behind
        if len(g) < 5 * SCALE ** 2:
            img[g[:, 1], g[:, 0]] = 0
    p = np.pad(gone, 1)
    edge = (img[..., 3] > 0) & (p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:])
    img[..., :3][edge] = img[..., :3][edge] // 2
    return Frame(img, frame.cx, frame.cy)


def emblem(frame, d, art, colors, shade, at=.36):
    """A pixel drawing on the back of the cape; only facings that show the back have it."""
    width = {3: .8, 4: 1.0}.get(d) if MODE == "anim" else 1.0 if MODE == "art" else None
    if not width or not upright():
        return frame
    m = frame.img[..., 3] > 0
    img = frame.img.copy()
    rows = np.nonzero(m.any(1))[0]
    cy = int(rows[0] + (rows[-1] - rows[0]) * at)
    xs = np.nonzero(m[cy])[0]
    cx = (xs[0] + xs[-1] + 1) / 2
    k = max(int(round(SCALE)), 1)
    art = ["".join(c * k for c in row) for row in art for _ in range(k)]
    w, h = len(art[0]), len(art)
    for j in range(h):
        for i in range(int(round(w * width))):
            key = art[j][min(int(i / width), w - 1)]
            x, y = int(round(cx - w * width / 2)) + i, cy - h // 2 + j
            if key != "." and 0 <= y < m.shape[0] and 0 <= x < m.shape[1] and m[y, x]:
                img[y, x, :3] = (np.array(colors[key]) * (.62 + .5 * shade[y, x])).clip(0, 235)
    return Frame(img, frame.cx, frame.cy)


HORSE = ["..........w....",
         ".........www...",
         "........wwwww..",
         ".......wwwwkww.",
         "......wwww.www.",
         ".ww..wwwww..ww.",
         "ww.wwwwwww.....",
         "w.wwwwwwwww....",
         "w.wwwwwwwwwww..",
         "...www...ww.ww.",
         "..ww......ww...",
         "..w........w...",
         ".ww.......ww..."]
EYE = ["....ooooo....",
       "..ooyykyyoo..",
       ".oyyyykyyyyo.",
       "oyyyyykyyyyyo",
       ".oyyyykyyyyo.",
       "..ooyykyyoo..",
       "....ooooo...."]


def chitin_cape(d):
    """Beetle wing cases: two pointed halves that open downwards, ridged, with a pale rim."""
    cloak = mold(468, d)
    if cloak is None or not cloak.img.size:
        return cloak
    m, u, v = cape_uv(cloak)
    shade = shade_of(468, cloak)
    half = np.where(u < .5, u * 2, (1 - u) * 2)                 # 0 at the outer edge, 1 at the seam
    img = cloak.img.copy()
    # a hard domed shell, not cloth: each half is lit as a curved surface, with one ridge and no folds
    dome = .6 - .8 * (half - .55) ** 2 - .24 * v + np.where(u < .5, .1, -.06) + (shade - .5) * .12
    dome = np.where(np.abs(half - .52) < .07, dome + .22, dome)
    img[..., :3][m] = ramp_map("chitin", dome[m])
    for hu, hv in ((.22, .40), (.78, .40), (.24, .60), (.76, .60)):      # amber markings
        spot = m & (((u - hu) / .09) ** 2 + ((v - hv) / .055) ** 2 <= 1)
        img[..., :3][spot] = ramp_map("horn", (dome + .15)[spot])
    keep = v <= .96 - .36 * np.abs(half - .6)                   # two pointed tips
    if MODE == "anim" and d in (3, 4):                          # the back shows: the halves part below
        keep &= np.abs(u - .5) > np.clip(v - .66, 0, 1) * .5
        img[..., :3][m & (np.abs(u - .5) < .05) & (v <= .7)] = R["chitin"][0]
    out = cut(Frame(img, cloak.cx, cloak.cy), keep & m)
    solid = out.img[..., 3] > 0
    p = np.pad(solid, 1)
    rim = solid & ~(p[1:-1, :-2] & p[1:-1, 2:] & p[2:, 1:-1]) & (v > .12)
    out.img[..., :3][rim] = R["chitin"][0]
    lip = solid & ~rim & ~np.pad(solid, ((0, 2), (0, 0)))[2:, :]         # pale lip along the bottom
    out.img[..., :3][lip] = R["horn"][2]
    return out


def nomad_cape(d):
    """A short travelling cape in blue and sand stripes, with a fringe."""
    cloak = mold(468, d)
    if cloak is None or not cloak.img.size:
        return cloak
    m, u, v = cape_uv(cloak)
    shade = shade_of(468, cloak)
    img = cloak.img.copy()
    y = np.nonzero(m)[0].min()
    row = ((np.arange(m.shape[0])[:, None] - y) / SCALE + np.round(np.abs(u - .5) * 5)).astype(int)
    stripe = (row % 9) < 4
    sand = stripe & m
    blue = ~stripe & m
    img[..., :3][blue] = ramp_map("blue", (shade * 1.05)[blue])
    img[..., :3][sand] = ramp_map("beige", (shade * .8 + .08)[sand])
    thread = ((row % 9) == 5) & m
    img[..., :3][thread] = ramp_map("gold", (shade * .6 + .2)[thread])
    columns = (np.arange(m.shape[1]) // max(int(round(SCALE)), 1))[None, :] % 2 == 0
    keep = (v <= .72) | ((v <= .82) & columns)
    return cut(Frame(img, cloak.cx, cloak.cy), keep & m)


def rohan_cape(d):
    """Green cape with the white horse, a fur collar and a gold hem."""
    cloak = mold(468, d)
    if cloak is None or not cloak.img.size:
        return cloak
    m, u, v = cape_uv(cloak)
    shade = shade_of(468, cloak)
    img = recolor(468, cloak, "green", 1.1).img
    k = max(int(round(SCALE)), 1)
    hem = m & ~np.pad(m, ((0, 2 * k), (0, 0)))[2 * k:, :]      # the two lowest pixels of each column
    img[..., :3][hem] = ramp_map("gold", (shade * .6 + .3)[hem])
    out = emblem(Frame(img, cloak.cx, cloak.cy), d, HORSE, {"w": (214, 210, 190), "k": (30, 54, 24)}, shade)
    ys, xs = np.nonzero(m & (v < .17))
    if not len(ys) or MODE == "art":                          # folded on the ground the collar would not show
        return out
    fur = np.zeros((m.shape[0] + 2 * k, m.shape[1] + 2 * k, 4), np.uint8)
    for yy, xx in zip(ys, xs):
        fur[yy:yy + 2 * k + 1, xx:xx + 2 * k + 1, 3] = 255     # a thick roll, wider than the cloth
    fy, fx = np.nonzero(fur[..., 3])
    noise = (((fx // k) * 7 + (fy // k) * 13 + (fx // k) * (fy // k) * 3) % 5) / 5.0
    fur[fy, fx, :3] = ramp_map("mane", .22 + noise * .5 - (fy - fy.min()) / k * .04)
    left, top = out.left - k, out.top - k
    return merge([out, Frame(fur, -left, -(top + fur.shape[0]))])


def mordor_cape(d):
    """A torn dark-red cape with the Eye."""
    cloak = mold(468, d)
    if cloak is None or not cloak.img.size:
        return cloak
    m, u, v = cape_uv(cloak)
    shade = shade_of(468, cloak)
    img = recolor(468, cloak, "red", 1.1).img
    out = emblem(Frame(img, cloak.cx, cloak.cy), d, EYE,
                 {"o": (150, 52, 8), "y": (220, 150, 36), "k": (14, 6, 4)}, shade, at=.34)
    tooth = 1 - np.abs(2 * ((u * 4.3 + .15) % 1) - 1)            # 0..1 triangle wave
    keep = v <= .66 + .34 * tooth ** 1.4
    for hu, hv, r in ((.24, .62, .05), (.72, .52, .04), (.56, .70, .035)):
        keep &= ((u - hu) ** 2 + ((v - hv) * 1.6) ** 2) > r ** 2
    return cut(out, keep & m)


# ---- the sets: layer -> frame(d). NEW lists the pieces that need new art ----------
SETS = {
    "platemail": {"Legs": lambda d: mold(529, d), "Arms": lambda d: mold(528, d), "Torso": lambda d: mold(527, d),
                  "Gloves": lambda d: mold(530, d), "Helmet": lambda d: mold(563, d)},
    "quitina": {"Legs": dyed(529, "chitin"), "Arms": chitin_shoulders, "Torso": dyed(527, "chitin"),
                "Gloves": dyed(530, "chitin"), "Helmet": chitin_helm, "Cloak": chitin_cape},
    "nómade": {"Shoes": dyed(477, "leather"), "Robe": dyed(469, "beige"), "Waist": dyed(466, "blue"),
               "Helmet": nomad_head, "Cloak": nomad_cape},
    "Rohan": {"Shoes": dyed(476, "leather"), "Arms": dyed(523, "leather"), "Torso": dyed(521, "scale"),
              "Gloves": dyed(545, "leather"), "Helmet": rohan_helm, "Cloak": rohan_cape},
    "Mordor": {"Legs": dyed(529, "black"), "Arms": mordor_shoulders, "Torso": dyed(527, "black"),
               "Gloves": dyed(530, "black"), "Helmet": mordor_helm, "Cloak": mordor_cape},
}
NEW = {"platemail": [], "quitina": ["yelmo", "hombreras", "capa"], "nómade": ["turbante", "capa"],
       "Rohan": ["yelmo", "capa"], "Mordor": ["yelmo", "hombreras", "capa"]}
DYED = {"platemail": [], "quitina": ["peto, guantes", "grebas"], "nómade": ["túnica, delantal", "botas"],
        "Rohan": ["cota, mangas", "guantes, botas"], "Mordor": ["peto, guantes", "grebas"]}
ORDER = ["Shirt", "Pants", "Shoes", "Legs", "Arms", "Torso", "Tunic", "Gloves", "Skirt", "Robe", "Waist", "Helmet"]


def dress(name, d):
    parts = SETS[name]
    order = [l for l in ORDER if l in parts]
    if "Robe" in parts:
        order = [l for l in order if l not in ("Torso", "Arms")]
    if "Cloak" in parts:                       # the client moves the cloak by facing
        order.insert(0 if d == 0 else order.index("Helmet"), "Cloak")
    return [skin(fr(400, d))] + [parts[l](d) for l in order]


BG = (96, 86, 66)


def render(name, d, w=80, h=112):
    cell = np.zeros((h, w, 3), np.uint8)
    cell[:] = BG
    for frame in dress(name, d):
        blit(cell, frame, w // 2, h - 18)
    return cell


def load_font(size):
    try:                                       # Pillow's built-in font has no accents
        return ImageFont.truetype("DejaVuSans-Bold.ttf", size)
    except OSError:
        return ImageFont.load_default(size=size)


def sheet(path, facings=(1, 3), w=80, h=112, scale=4):
    font, small_font = load_font(20), load_font(17)
    top = h * scale * len(facings)
    img = Image.new("RGB", (w * scale * len(SETS), top + 290), BG)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, w * scale, img.height], fill=(80, 72, 56))

    def centred(i, y, text, fnt, color):
        draw.text((i * w * scale + (w * scale - draw.textlength(text, font=fnt)) / 2, y), text, fill=color, font=fnt)

    for i, name in enumerate(SETS):
        for r, d in enumerate(facings):
            big = Image.fromarray(render(name, d, w, h)).resize((w * scale, h * scale), Image.NEAREST)
            img.paste(big, (i * w * scale, r * h * scale))
        centred(i, top + 10, name if NEW[name] else "platemail de hoy", font, (245, 238, 220))
        if NEW[name]:
            centred(i, top + 44, "NUEVO (dibujo propio):", small_font, (240, 196, 92))
            centred(i, top + 66, ", ".join(NEW[name]), small_font, (240, 196, 92))
            centred(i, top + 100, "ORIGINAL TEÑIDO:", small_font, (196, 188, 168))
            for k, line in enumerate(DYED[name]):
                centred(i, top + 122 + 22 * k, line, small_font, (196, 188, 168))
        for k, d in enumerate(facings):        # the same at game size
            small = render(name, d, 64, 100)
            mask = Image.fromarray(((small != BG).any(2) * 255).astype(np.uint8))
            img.paste(Image.fromarray(small), (i * w * scale + w * scale // 2 - 68 + k * 72, top + 180), mask)
    draw.text((10, top + 260), "tamaño real", fill=(190, 180, 160), font=small_font)
    img.save(path)


def main():
    global uo, HEAD, CHEST
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--uo", required=True, help="game folder (read only)")
    parser.add_argument("--base", required=True, help="base.json from base.py")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    uo = Files(args.uo)
    with open(args.base) as f:
        pose = json.load(f)["actions"]["Stand"][0]
    HEAD = np.array(pose["head"]["xyz"][0])
    CHEST = np.array(pose["chest"]["xyz"][0])
    sheet(args.out)


if __name__ == "__main__":
    main()
