# SPDX-License-Identifier: BSD-2-Clause
"""Small 3D garments rendered as UO pixel art: triangle meshes, a cloth that drapes, a depth buffer.

World units are the body's pixels (see camera.py): x sideways, y up, z forward.
"""
import numpy as np

from camera import ELEVATION
from uofiles import Frame

SUPER = 3


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


# ---- meshes ---------------------------------------------------------------------
class Mesh:
    """Vertices, triangles, and per vertex a material number, a texture coordinate and a tone offset."""

    def __init__(self):
        self.v, self.t, self.mat, self.tone = [], [], [], []
        self.count = 0

    def add(self, verts, tris, mat, tone=0.0):
        n = len(verts)
        self.v.append(np.asarray(verts, float))
        self.t.append(np.asarray(tris, int) + self.count)
        self.mat.append(np.broadcast_to(mat, n).astype(int))
        self.tone.append(np.broadcast_to(tone, n).astype(float))
        self.count += n

    def grid(self, pts, mat, tone=0.0, wrap=False, keep=None):
        """pts [rows, cols, 3] -> two triangles per cell. keep[rows-1, cols-1] drops cells."""
        rows, cols = pts.shape[:2]
        idx = np.arange(rows * cols).reshape(rows, cols)
        if wrap:
            idx = np.concatenate([idx, idx[:, :1]], 1)
        a, b = idx[:-1, :-1], idx[:-1, 1:]
        c, d = idx[1:, :-1], idx[1:, 1:]
        cells = np.stack([np.stack([a, b, c], -1), np.stack([b, d, c], -1)], -2)
        if keep is not None:
            cells = cells[keep]
        mat = np.broadcast_to(mat, (rows, cols)).reshape(-1)
        tone = np.broadcast_to(tone, (rows, cols)).reshape(-1)
        self.add(pts.reshape(-1, 3), cells.reshape(-1, 3), mat, tone)

    def tube(self, path, radii, mat, sides=7, tone=0.0, squash=1.0):
        path = np.asarray(path, float)
        radii = np.broadcast_to(radii, len(path))
        ahead = unit(np.gradient(path, axis=0))
        side = unit(np.cross(ahead, np.where(np.abs(ahead[:, 1:2]) > .9, [[1, 0, 0]], [[0, 1, 0]])))
        other = np.cross(ahead, side)
        a = np.linspace(0, 2 * np.pi, sides, endpoint=False)
        ring = (np.cos(a)[None, :, None] * side[:, None] + squash * np.sin(a)[None, :, None] * other[:, None])
        self.grid(path[:, None] + ring * radii[:, None, None], mat, tone, wrap=True)

    def ellipsoid(self, centre, radii, mat, rows=9, cols=14, tone=0.0):
        p = np.linspace(-np.pi / 2, np.pi / 2, rows)
        a = np.linspace(0, 2 * np.pi, cols, endpoint=False)
        pts = np.stack([np.cos(p)[:, None] * np.cos(a), np.repeat(np.sin(p)[:, None], cols, 1),
                        np.cos(p)[:, None] * np.sin(a)], -1) * radii + centre
        self.grid(pts, mat, tone, wrap=True)

    def arrays(self):
        if not self.v:
            return np.zeros((0, 3)), np.zeros((0, 3), int), np.zeros(0, int), np.zeros(0)
        return (np.concatenate(self.v), np.concatenate(self.t), np.concatenate(self.mat),
                np.concatenate(self.tone))


# ---- cloth that drapes ----------------------------------------------------------
class Capsule:
    def __init__(self, a, b, ra, rb=None, depth=1.0):
        """depth scales z: a torso is wider than it is deep."""
        self.a, self.b = np.array(a, float), np.array(b, float)
        self.ra, self.rb, self.depth = ra, ra if rb is None else rb, depth

    def push(self, p, margin):
        s = np.array([1, 1, 1 / self.depth])
        q, a, b = p * s, self.a * s, self.b * s
        ab = b - a
        t = np.clip((q - a) @ ab / max(ab @ ab, 1e-9), 0, 1)
        near = a + t[..., None] * ab
        away = q - near
        dist = np.linalg.norm(away, axis=-1)
        radius = self.ra + (self.rb - self.ra) * t + margin
        inside = dist < radius
        q = np.where(inside[..., None], near + away * (radius / np.maximum(dist, 1e-6))[..., None], q)
        return q / s


def links(rows, cols):
    """Constraint groups; inside a group no particle appears twice, so each group solves at once."""
    idx = np.arange(rows * cols).reshape(rows, cols)
    groups = []
    for dr, dc, stiff in ((0, 1, 1.0), (1, 0, 1.0), (1, 1, .5), (1, -1, .5), (0, 2, .12), (2, 0, .12)):
        r0, r1 = np.arange(rows - dr), np.arange(max(-dc, 0), cols - max(dc, 0))
        a = idx[np.ix_(r0, r1)]
        b = idx[np.ix_(r0 + dr, r1 + dc)]
        along = r0 if dr else r1 - r1[0]
        step = dr if dr else abs(dc)
        for phase in (0, 1):
            pick = (along // step) % 2 == phase
            sub = (a[pick], b[pick]) if dr else (a[:, pick], b[:, pick])
            groups.append((sub[0].ravel(), sub[1].ravel(), stiff))
    return groups


def drape(start, flat, pinned, bodies, steps=500, gravity=.05, margin=.5, floor=.5, wind=None):
    """start [rows, cols, 3]: where the cloth begins; flat [rows, cols, 2]: how it was cut; pinned: bool mask."""
    rows, cols = pinned.shape
    p = start.reshape(-1, 3).copy()
    old = p.copy()
    pin = pinned.ravel()
    held = p[pin].copy()
    cut = flat.reshape(-1, 2)
    groups = [(a, b, np.linalg.norm(cut[a] - cut[b], axis=1), s) for a, b, s in links(rows, cols)]
    weight = (~pin).astype(float)
    for step in range(steps):
        move = (p - old) * .94
        old = p.copy()
        p = p + move * weight[:, None]
        p[:, 1] -= gravity * weight
        if wind is not None:
            p = p + wind.reshape(-1, 3) * weight[:, None]
        for _ in range(6):
            for a, b, rest, stiff in groups:
                d = p[b] - p[a]
                length = np.maximum(np.linalg.norm(d, axis=1), 1e-9)
                wa, wb = weight[a], weight[b]
                k = stiff * (length - rest) / (length * np.maximum(wa + wb, 1e-9))
                p[a] += d * (k * wa)[:, None]
                p[b] -= d * (k * wb)[:, None]
        for body in bodies:
            p = body.push(p, margin)
        p[:, 1] = np.maximum(p[:, 1], floor)
        p[pin] = held
    return p.reshape(rows, cols, 3)


# ---- camera and painting --------------------------------------------------------
class View:
    """u = ox + scale * right, v = oy - scale * up. yaw turns the figure, elevation tips the camera."""

    def __init__(self, direction=0, scale=1.0, origin=(0.0, 0.0), elevation=ELEVATION):
        yaw = np.radians(-45.0 * direction)
        turn = np.array([[np.cos(yaw), 0, np.sin(yaw)], [0, 1, 0], [-np.sin(yaw), 0, np.cos(yaw)]])
        e = elevation
        camera = np.array([[1, 0, 0], [0, np.cos(e), -np.sin(e)], [0, np.sin(e), np.cos(e)]])
        self.m = camera @ turn                       # rows: right, up, towards the viewer
        self.scale, self.origin = scale, origin

    def __call__(self, p):
        q = p @ self.m.T
        return np.stack([self.origin[0] + self.scale * q[:, 0], self.origin[1] - self.scale * q[:, 1],
                         q[:, 2]], -1)


def normals(v, t):
    n = np.zeros_like(v)
    face = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    for k in range(3):
        np.add.at(n, t[:, k], face)
    return unit(n)


def raster(screen, t, attrs, w, h):
    """Nearest surface at each sample: depth, interpolated attributes, and which triangle."""
    depth = np.full((h, w), -np.inf)
    out = np.zeros((h, w, attrs.shape[1]))
    for tri in t:
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = screen[tri]
        lx, hx = int(max(np.floor(min(x0, x1, x2) - .5), 0)), int(min(np.ceil(max(x0, x1, x2)), w - 1))
        ly, hy = int(max(np.floor(min(y0, y1, y2) - .5), 0)), int(min(np.ceil(max(y0, y1, y2)), h - 1))
        area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if hx < lx or hy < ly or abs(area) < 1e-6:
            continue
        xs = np.arange(lx, hx + 1) + .5
        ys = (np.arange(ly, hy + 1) + .5)[:, None]
        b1 = ((xs - x0) * (y2 - y0) - (x2 - x0) * (ys - y0)) / area
        b2 = ((x1 - x0) * (ys - y0) - (xs - x0) * (y1 - y0)) / area
        b0 = 1 - b1 - b2
        inside = (b0 >= -1e-4) & (b1 >= -1e-4) & (b2 >= -1e-4)
        z = b0 * z0 + b1 * z1 + b2 * z2
        window = depth[ly:hy + 1, lx:hx + 1]
        win = inside & (z > window)
        if not win.any():
            continue
        window[win] = z[win]
        value = (b0[..., None] * attrs[tri[0]] + b1[..., None] * attrs[tri[1]] + b2[..., None] * attrs[tri[2]])
        out[ly:hy + 1, lx:hx + 1][win] = value[win]
    return depth, out


LIGHT = unit(np.array([-.45, .62, .64]))          # right, up, towards the viewer


def hash_noise(x, y, seed):
    n = (x.astype(np.int64) * 374761393 + y.astype(np.int64) * 668265263 + seed * 2246822519) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 1023) / 1023.0


def ramp_colors(ramp, tone):
    ramp = np.asarray(ramp, float)
    x = np.clip(tone, 0, 1) * (len(ramp) - 1)
    i = np.minimum(x.astype(int), len(ramp) - 2)
    return ramp[i] + (ramp[i + 1] - ramp[i]) * (x - i)[..., None]


def paint(mesh, view, size, materials, occluder=None, occluder_depth=None, grain=.045, outline=.55,
          levels=14, seed=7):
    """-> RGBA [h, w, 4]. materials: list of dicts {ramp, gloss, grain}. occluder: Mesh that hides."""
    w, h = size
    v, t, mat, tone = mesh.arrays()
    img = np.zeros((h, w, 4), np.uint8)
    if not len(v):
        return img
    big = View.__new__(View)
    big.m, big.scale, big.origin = view.m, view.scale * SUPER, (view.origin[0] * SUPER, view.origin[1] * SUPER)
    screen = big(v)
    n = normals(v, t) @ view.m.T
    attrs = np.concatenate([n, tone[:, None], np.zeros((len(v), 1))], 1)
    # material is constant over a triangle: give every triangle its own corners
    screen, attrs = screen[t].reshape(-1, 3), attrs[t].reshape(-1, 5)
    tris = np.arange(len(screen)).reshape(-1, 3)
    attrs[:, 4] = np.repeat(mat[t[:, 0]], 3)
    depth, value = raster(screen, tris, attrs, w * SUPER, h * SUPER)
    hit = np.isfinite(depth)
    if occluder is not None:
        ov, ot, _, _ = occluder.arrays()
        front, _ = raster(big(ov), ot, np.zeros((len(ov), 1)), w * SUPER, h * SUPER)
        if occluder_depth is not None:                  # the body art where the dummy falls short of it
            extra = np.repeat(np.repeat(occluder_depth, SUPER, 0), SUPER, 1)
            front = np.where(np.isfinite(front), front, extra)
        hit &= depth >= front - .35

    normal = unit(value[..., :3])
    normal = np.where(normal[..., 2:] < 0, -normal, normal)            # cloth is seen from both sides
    backface = value[..., 2] < 0
    lambert = np.clip(normal @ LIGHT, 0, 1)
    half = unit(LIGHT + np.array([0, 0, 1]))
    index = np.round(value[..., 4]).astype(int)
    for i, m in enumerate(materials):                                  # a cloth with a lining
        if "back" in m:
            index = np.where((index == i) & backface, m["back"], index)
    shade = .14 + .74 * lambert + value[..., 3] - .12 * backface
    for i, m in enumerate(materials):
        if m.get("gloss"):
            shade = np.where(index == i, shade + m["gloss"] * np.clip(normal @ half, 0, 1) ** 14, shade)

    # soft shadow where something nearby is in front: folds, overlapping wraps
    z = np.where(hit, depth, np.nan)
    occl = np.zeros(z.shape)
    for radius in (max(int(view.scale * SUPER * .6), 1), max(int(view.scale * SUPER * 1.6), 2)):
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1)):
            near = np.roll(z, (dy * radius, dx * radius), (0, 1))
            occl += np.clip(np.nan_to_num(near - z - .25) / 2.5, 0, 1)
    shade = shade - np.clip(occl * .085, 0, .3)

    def blocks(a):
        return a.reshape(h, SUPER, w, SUPER, -1).swapaxes(1, 2).reshape(h, w, SUPER * SUPER, -1)

    cover = blocks(hit[..., None].astype(float))[..., 0]
    solid = cover.mean(-1) >= .45
    if not solid.any():
        return img
    idx = blocks(index[..., None])[..., 0]
    votes = np.stack([((idx == i) * cover).sum(-1) for i in range(len(materials))], -1)
    chosen = votes.argmax(-1)
    own = (idx == chosen[..., None]) * cover
    tone2 = (blocks(shade[..., None])[..., 0] * own).sum(-1) / np.maximum(own.sum(-1), 1)
    zz = (blocks(np.nan_to_num(z)[..., None])[..., 0] * cover).sum(-1) / np.maximum(cover.sum(-1), 1)
    zz = np.where(solid, zz, -1e9)

    yy, xx = np.mgrid[0:h, 0:w]
    rough = np.array([m.get("grain", 1.0) for m in materials])[chosen]
    tone2 = tone2 + (hash_noise(xx, yy, seed) - .5) * 2 * grain * rough
    # a dark line where one layer passes over another
    step = np.zeros(solid.shape, bool)
    for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0)):
        step |= np.roll(zz, (dy, dx), (0, 1)) - zz > 1.6
    tone2 = np.where(step & solid, tone2 * .68, tone2)
    p = np.pad(solid, 1)
    edge = solid & ~(p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:])
    tone2 = np.where(edge, tone2 * outline, tone2)
    tone2 = np.round(np.clip(tone2, 0, 1) * levels) / levels
    rgb = np.zeros((h, w, 3))
    for i, m in enumerate(materials):
        pick = chosen == i
        rgb[pick] = ramp_colors(m["ramp"], tone2[pick])
    img[..., :3] = np.clip(rgb, 1, 245).astype(np.uint8)
    img[..., 3] = solid * 255
    img[~solid] = 0
    return img


def cropped(img, anchor):
    """The drawn part as a client frame; anchor is the mobile's anchor in the image."""
    ys, xs = np.nonzero(img[..., 3])
    if not len(ys):
        return Frame(np.zeros((0, 0, 4), np.uint8), 0, 0)
    part = img[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    left, top = xs.min() - anchor[0], ys.min() - anchor[1]
    return Frame(part.copy(), int(-left), int(-(top + part.shape[0])))
