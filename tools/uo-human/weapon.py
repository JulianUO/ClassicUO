# SPDX-License-Identifier: BSD-2-Clause
"""A new pole weapon from an original one: same hands and motion, new heads.

The donor's pixels stay where the design does not change them, and the heads are painted on the donor's own
axis in every animation frame, in the paperdoll gump and in the ground art.

    python3 weapon.py weapons/lanza-doble-larga.json --uo <game folder> --base base.json
"""
import numpy as np

import camera
from uofiles import Frame

SAMPLES = 4
PAD = 10


def pad(img):
    return np.pad(img, ((PAD, PAD), (PAD, PAD), (0, 0)))


def crop(img, left, top):
    ys, xs = np.nonzero(img[..., 3])
    if len(xs) == 0:
        return img[:0, :0], left, top
    return img[ys.min():ys.max() + 1, xs.min():xs.max() + 1], left + xs.min(), top + ys.min()


class Line:
    """A weapon's axis in one image: tip and butt in pixel-corner coordinates."""

    def __init__(self, tip, butt):
        self.tip, self.butt = np.asarray(tip, float), np.asarray(butt, float)
        self.length = float(np.linalg.norm(self.butt - self.tip))
        self.axis = (self.butt - self.tip) / max(self.length, 1e-6)
        self.normal = np.array([-self.axis[1], self.axis[0]])
        if self.normal @ (-1.0, -1.0) < 0:      # positive side faces the light, up and to the left
            self.normal = -self.normal

    def local(self, points):
        d = points - self.tip
        return d @ self.axis, d @ self.normal


def fit_line(img, tip_guess, butt_guess):
    """Snaps the projected axis sideways onto the donor's pixels, which may be off by about a pixel."""
    line = Line(tip_guess, butt_guess)
    ys, xs = np.nonzero(img[..., 3])
    if len(xs) < 6:
        return line
    t, s = line.local(np.stack([xs + 0.5, ys + 0.5], 1))
    near = np.abs(s) < 3
    if near.sum() < 6:
        return line
    shift = np.median(s[near])
    return Line(line.tip + line.normal * shift, line.butt + line.normal * shift)


def inside(poly, x, y):
    result = np.zeros(x.shape, bool)
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        cross = (y0 > y) != (y1 > y)
        if cross.any():
            with np.errstate(divide="ignore", invalid="ignore"):
                result ^= cross & (x < (x1 - x0) * (y - y0) / (y1 - y0) + x0)
    return result


def half_width(poly_half, u):
    """The outline's half width at each distance from the end: the widest edge crossing it."""
    width = np.zeros_like(u)
    for (u0, v0), (u1, v1) in zip(poly_half, poly_half[1:]):
        lo, hi = min(u0, u1), max(u0, u1)
        hit = (u >= lo) & (u <= hi)
        if hit.any():
            f = (u[hit] - u0) / (u1 - u0) if u1 != u0 else np.ones(hit.sum())
            width[hit] = np.maximum(width[hit], v0 + f * (v1 - v0))
    return width


class HeadSkin:
    """The donor's own head as a texture: distance from the tip against position across its width."""

    def __init__(self, donor, line, length):
        self.donor, self.line, self.length = donor, line, length
        h, w = donor.shape[:2]
        yy, xx = np.mgrid[0:h, 0:w]
        t, s = line.local(np.stack([xx + 0.5, yy + 0.5], -1))
        head = (donor[..., 3] > 0) & (t >= -1) & (t < length) & (np.abs(s) < 12)
        bins = max(int(np.ceil(length)), 1)
        self.widths = np.zeros(bins)
        np.maximum.at(self.widths, np.clip(t[head].astype(int), 0, bins - 1), np.abs(s[head]) + 0.5)
        self.usable = head.sum() >= 6

    def sample(self, u, across):
        """u in 0..1 along the head, across in -1..1. Returns colours and which of them exist."""
        t = u * self.length
        bins = np.clip(t.astype(int), 0, len(self.widths) - 1)
        s = across * np.maximum(self.widths[bins] - 0.5, 0)
        p = self.line.tip + t[..., None] * self.line.axis + s[..., None] * self.line.normal
        h, w = self.donor.shape[:2]
        x = np.clip(np.floor(p[..., 0]).astype(int), 0, w - 1)
        y = np.clip(np.floor(p[..., 1]).astype(int), 0, h - 1)
        found = self.donor[y, x]
        return found[..., :3], found[..., 3] > 0


def metal(color, design):
    """The design's metal: some of the donor's hue taken out, then tinted."""
    color = color.astype(float)
    grey = (color @ (0.3, 0.6, 0.1))[..., None]
    color = color + (grey - color) * design.get("desaturate", 0.0)
    return np.clip(color * np.array(design.get("tint", [1, 1, 1])), 8, 255).astype(np.uint8)


def paint(donor, line, design, length_scale, width_scale, colors, visible_everywhere=False):
    """donor: RGBA with the axis `line`. Returns a new RGBA of the same size."""
    skin = HeadSkin(donor, line, design["donor"]["head_length"] * length_scale)
    h, w = donor.shape[:2]
    out = donor.copy()
    yy, xx = np.mgrid[0:h, 0:w]
    centres = np.stack([xx + 0.5, yy + 0.5], -1)
    t, s = line.local(centres)
    opaque = donor[..., 3] > 0
    near = opaque & (np.abs(s) < 3.5 * max(width_scale, 1))
    covered = np.sort(t[near])

    half = design["head"]            # one side of the outline: [distance from the end, half width]
    head_length = max(u for u, _ in half) * length_scale
    poly = [tuple(p) for p in half] + [(u, -v) for u, v in half[::-1]]
    offsets = (np.arange(SAMPLES) + 0.5) / SAMPLES - 0.5

    for end in design.get("ends", ("tip", "butt")):
        from_end = t if end == "tip" else line.length - t
        zone = (from_end < head_length) & (from_end > -PAD) & (np.abs(s) < 14 * max(width_scale, 1))
        out[zone & (from_end < head_length - 0.5)] = 0

        hits = np.zeros((h, w))
        for dy in offsets:
            for dx in offsets:
                st, ss = line.local(centres + (dx, dy))
                u = (st if end == "tip" else line.length - st) / max(length_scale, 1e-6)
                hits += inside(poly, u, ss / width_scale)
        mask = (hits >= SAMPLES * SAMPLES * design.get("coverage", 0.45)) & zone

        if not visible_everywhere and mask.any():
            # a part of the axis the donor does not show is behind the body: hide the head there too
            if len(covered) == 0:
                mask[:] = False
            else:
                i = np.clip(np.searchsorted(covered, t), 1, len(covered) - 1) if len(covered) > 1 else np.zeros_like(t, int)
                gap = np.minimum(np.abs(t - covered[i]), np.abs(t - covered[i - 1]))
                mask &= gap <= 2.5
        if not mask.any():
            continue

        padded = np.pad(mask, 1)
        edge = mask & ~(padded[:-2, 1:-1] & padded[2:, 1:-1] & padded[1:-1, :-2] & padded[1:-1, 2:])
        thick = np.abs(s) > 0.8 * width_scale
        paint_colors = np.where((s > 0)[..., None], colors["light"], colors["base"])
        paint_colors = np.where((np.abs(s) <= 0.5 * width_scale)[..., None], colors["ridge"], paint_colors)
        if skin.usable:
            # the donor's own shading, stretched over the new outline
            u = (t if end == "tip" else line.length - t) / max(length_scale, 1e-6)
            u = np.clip(u, 0, head_length / length_scale)
            across = np.clip(s / width_scale / np.maximum(half_width(half, u), 0.5), -1, 1)
            texture, there = skin.sample(u / (head_length / length_scale), across)
            paint_colors = np.where(there[..., None], metal(texture, design), paint_colors)
        paint_colors = np.where((edge & thick)[..., None], colors["edge"], paint_colors)
        out[mask, :3] = paint_colors[mask]
        out[mask, 3] = 255
    return out


def mirror_head(donor, line, head_length):
    """The donor's own head repeated on the butt end: each pixel is sampled from its reflection."""
    h, w = donor.shape[:2]
    out = donor.copy()
    yy, xx = np.mgrid[0:h, 0:w]
    centres = np.stack([xx + 0.5, yy + 0.5], -1)
    t, s = line.local(centres)
    opaque = donor[..., 3] > 0
    covered = np.sort(t[opaque & (np.abs(s) < 3.5)])
    zone = (line.length - t < head_length) & (line.length - t > -3) & (np.abs(s) < 8)
    source = line.tip + (line.length - t)[..., None] * line.axis + s[..., None] * line.normal
    sx = np.clip(np.floor(source[..., 0]).astype(int), 0, w - 1)
    sy = np.clip(np.floor(source[..., 1]).astype(int), 0, h - 1)
    sample = donor[sy, sx]
    if len(covered) > 1:
        i = np.clip(np.searchsorted(covered, t), 1, len(covered) - 1)
        zone &= np.minimum(np.abs(t - covered[i]), np.abs(t - covered[i - 1])) <= 2.5
    else:
        zone[:] = False
    take = zone & (sample[..., 3] > 0)
    out[take] = sample[take]
    return out


def sample_colors(img, mask):
    """edge, base, light and ridge tones taken from the donor's own head."""
    pixels = img[mask & (img[..., 3] > 0), :3].astype(int)
    order = np.argsort(pixels @ (3, 6, 1))
    pick = lambda q: pixels[order[int(q * (len(order) - 1))]].astype(np.uint8)
    return {"edge": pick(0.08), "base": pick(0.5), "light": pick(0.85), "ridge": pick(0.97)}


def tinted(colors, design):
    return {k: metal(v, design) for k, v in colors.items()}


class Maker:
    def __init__(self, uo, base, design):
        self.uo, self.base, self.design = uo, base, design
        donor = design["donor"]
        self.anim, self.item = donor["anim"], donor["item"]
        lengths = []
        for frames in base["actions"].values():
            for fr in frames:
                a, b = np.array(fr["pole"]["xyz"])
                lengths.append(np.linalg.norm(a - b))
        self.length3d = float(np.median(lengths))
        stand = uo.block(self.anim, 4, 2)[0].img
        head = np.zeros(stand.shape[:2], bool)
        head[:donor["head_pixels"]] = True
        self.colors = tinted(sample_colors(stand, head), design)
        gump = uo.gump(50000 + self.anim)
        head = np.zeros(gump.shape[:2], bool)
        head[:donor["gump_head_pixels"]] = True
        self.gump_colors = tinted(sample_colors(gump, head), design)

    def frame(self, action, index, direction, frame):
        """The new weapon's version of one donor frame."""
        if not frame.img.size:
            return frame
        pose = self.base["actions"][action][index]["pole"]
        project = camera.matrix(direction)
        tip, butt = (project @ np.array(p) for p in pose["xyz"])
        img = pad(frame.img)
        origin = np.array([frame.left - PAD, frame.top - PAD], float)
        line = fit_line(img, tip - origin, butt - origin)
        scale = line.length / np.linalg.norm(np.subtract(*pose["xyz"]))
        if self.design.get("mirror"):
            out = mirror_head(img, line, self.design["mirror"] * scale)
        else:
            out = paint(img, line, self.design, scale, 1.0, self.colors)
        out, left, top = crop(out, int(origin[0]), int(origin[1]))
        return Frame(out, -left, -top - out.shape[0])

    def gump(self):
        donor = self.uo.gump(50000 + self.anim)
        img = pad(donor)
        ys, xs = np.nonzero(img[..., 3])
        top, bottom = ys.min(), ys.max()
        line = Line((np.median(xs[ys < top + 40]), top), (np.median(xs[ys > bottom - 40]), bottom + 1))
        scale = line.length / self.length3d
        if self.design.get("mirror"):
            out = mirror_head(img, line, self.design["mirror"] * scale)
        else:
            out = paint(img, line, self.design, scale, self.design.get("gump_width", 2.0), self.gump_colors)
        return out[PAD:-PAD, PAD:-PAD]

    def ground(self, item):
        img = pad(self.uo.art(item))
        points = np.argwhere(img[..., 3] > 0)[:, ::-1] + 0.5
        centre = points.mean(0)
        axis = np.linalg.svd(points - centre, full_matrices=False)[2][0]
        if axis[1] > 0:
            axis = -axis                     # tip up
        along = (points - centre) @ axis
        line = Line(centre + axis * along.max(), centre + axis * along.min())
        scale = line.length / self.length3d
        if self.design.get("mirror"):
            out = mirror_head(img, line, self.design["mirror"] * scale)
        else:
            out = paint(img, line, self.design, scale * self.design.get("ground_head", 1.0),
                        self.design.get("ground_width", 0.85), self.colors, visible_everywhere=True)
        return out[PAD:-PAD, PAD:-PAD]
