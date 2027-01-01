"""Changes a body's build: grows or slims each height of the silhouette, and deepens its muscles.

The same field works on the paperdoll and on every animation frame, so a build never
moves a hand or a foot away from where the equipment expects it.
"""
import numpy as np
from PIL import Image
from scipy import ndimage

# pixels added to each side, by height from the feet up (0) to the neck (1)
BUILDS = {
    "slim":   [(0.0, 0.0), (0.15, -0.5), (0.35, -1.1), (0.52, -0.8), (0.64, -1.5), (0.76, -1.5), (0.9, -1.4), (1.0, -0.5)],
    "human":  [(0.0, 0.0), (1.0, 0.0)],
    "strong": [(0.0, 0.2), (0.15, 0.5), (0.35, 0.8), (0.52, 0.3), (0.64, 0.7), (0.76, 1.2), (0.9, 1.4), (1.0, 0.6)],
    "huge":   [(0.0, 0.2), (0.15, 0.6), (0.35, 1.1), (0.52, 0.7), (0.64, 1.3), (0.76, 2.2), (0.9, 2.5), (1.0, 1.0)],
}
RELIEF = {"slim": 0.0, "human": 0.0, "strong": 0.3, "huge": 0.45}


def level_grow(shape, build, neck_y, feet_y, unit=1.0):
    """Pixels to add per side on a standing figure, by height."""
    h, w = shape
    yy = np.mgrid[0:h, 0:w][0].astype(float)
    level = np.clip((feet_y - yy) / max(feet_y - neck_y, 1), 0, 1)
    stops, values = zip(*BUILDS[build])
    grow = ndimage.gaussian_filter(np.interp(level, stops, values) * unit, 1.5 * unit)
    grow[yy < neck_y] = 0
    return grow


def reshape(rgba, build, neck_y, feet_y, unit=1.0, relief=True):
    """A standing figure, such as the paperdoll: nothing above neck_y changes."""
    src = np.array(rgba)
    fixed = np.zeros(src.shape[:2], bool)
    fixed[:int(np.ceil(neck_y))] = True
    grow = level_grow(src.shape[:2], build, neck_y, feet_y, unit)
    return warp(src, grow, fixed, unit, RELIEF[build] if relief else 0.0)


def warp(rgba, grow, fixed, unit, relief):
    """rgba: body with skin still grey (before the hue). grow: pixels to add per side at
    each pixel. fixed: pixels left exactly as they are (the head). unit = pixels per paperdoll pixel."""
    src = np.array(rgba).astype(float)
    alpha = src[..., 3] > 0
    if not alpha.any():
        return Image.fromarray(src.astype(np.uint8))
    # the whole silhouette moves, dark outline included, so no line is added or lost
    h, w = alpha.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(float)
    # signed distance to the edge, positive outside, and the direction away from the limb
    outside, near = ndimage.distance_transform_edt(~alpha, return_indices=True)
    inside = ndimage.distance_transform_edt(alpha)
    signed = np.where(alpha, -(inside - 0.5), outside - 0.5)
    ny, nx = np.gradient(ndimage.gaussian_filter(signed, max(1.2 * unit, 0.8)))
    size = np.maximum(np.hypot(nx, ny), 1e-6)
    ny, nx = ny / size, nx / size
    new = signed - grow <= 0
    new &= ~(fixed & ~alpha)
    # each pixel is read from further in (or out), most at the edge and not at all deep inside,
    # so a limb changes width and keeps its own shading and outline
    reach = np.clip(1 - np.maximum(-signed, 0) / (2.5 * np.abs(grow) + 1.5), 0, 1)
    sy = np.rint(yy - ny * grow * reach).astype(int).clip(0, h - 1)
    sx = np.rint(xx - nx * grow * reach).astype(int).clip(0, w - 1)
    bad = ~alpha[sy, sx]
    sy, sx = np.where(bad, near[0][sy, sx], sy), np.where(bad, near[1][sy, sx], sx)
    out = np.zeros_like(src)
    out[new] = src[sy[new], sx[new]]
    out[..., 3] = np.where(new, 255, 0)
    if relief:
        lum = out[..., :3].max(-1)
        grey = (np.abs(out[..., 0] - out[..., 1]) < 2) & (np.abs(out[..., 1] - out[..., 2]) < 2) & new & (lum > 24)
        base = np.where(grey, out[..., 0], 0)
        norm = ndimage.gaussian_filter(grey.astype(float), 2.2 * unit)
        blur = ndimage.gaussian_filter(base, 2.2 * unit) / np.maximum(norm, 1e-6)
        sharp = np.clip(base + relief * (base - blur), 8, 255)
        for c in range(3):
            out[..., c] = np.where(grey, sharp, out[..., c])
    out[fixed] = src[fixed]
    return Image.fromarray(out.astype(np.uint8))


# The same builds for a body in any pose: pixels to add per side along each bone, in paperdoll
# pixels, as (distance along the bone 0..1, value). Keys follow BUILDS.
BONES = {
    "slim": {"torso": [(0, -1.5), (0.5, -1.2), (1, -0.8)], "arm": [(0, -1.4), (0.5, -1.2), (1, -0.3)],
             "leg": [(0, -0.9), (0.5, -0.9), (1, -0.2)]},
    "strong": {"torso": [(0, 1.3), (0.5, 0.6), (1, 0.3)], "arm": [(0, 1.4), (0.5, 1.1), (1, 0.3)],
               "leg": [(0, 0.6), (0.4, 0.8), (1, 0.2)]},
}


def segment(points, a, b):
    """Distance from each pixel to the segment a-b and how far along it the nearest point is."""
    ab = b - a
    t = np.clip((points - a) @ ab / max(ab @ ab, 1e-6), 0, 1)
    return np.linalg.norm(points - a - t[..., None] * ab, axis=-1), t


def bone_grow(shape, build, joints, unit):
    """joints: screen (x, y) of 'head', 'chest', 'hips', and lists 'hands' and 'feet' (may be missing)."""
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w].astype(float)
    pts = np.stack([xx + 0.5, yy + 0.5], -1)
    chest, hips = joints["chest"], joints["hips"]
    shoulders = chest + (joints["head"] - chest) * 0.35
    bones = [("torso", shoulders, hips, 0.0)]
    # a hand's arm starts at the shoulders; pixels by the torso go to the torso first
    bones += [("arm", shoulders, hand, 1.0) for hand in joints.get("hands", [])]
    feet = joints.get("feet") or [hips + (hips - chest) * 1.5]
    bones += [("leg", hips, foot, 0.0) for foot in feet]
    best = np.full((h, w), 1e9)
    grow = np.zeros((h, w))
    for part, a, b, penalty in bones:
        distance, t = segment(pts, a, b)
        distance = distance + penalty
        stops, values = zip(*BONES[build][part])
        take = distance < best
        best = np.where(take, distance, best)
        grow = np.where(take, np.interp(t, stops, values), grow)
    return ndimage.gaussian_filter(grow, 1.0) * unit
