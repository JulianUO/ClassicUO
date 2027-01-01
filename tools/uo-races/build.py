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


def reshape(rgba, build, neck_y, feet_y, unit=1.0, relief=True):
    """rgba: body with skin still grey (before the hue). unit = pixels per paperdoll pixel."""
    src = np.array(rgba).astype(float)
    alpha = src[..., 3] > 0
    if not alpha.any():
        return rgba
    # the whole silhouette moves, dark outline included, so no line is added or lost
    h, w = alpha.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(float)
    level = np.clip((feet_y - yy) / max(feet_y - neck_y, 1), 0, 1)
    stops, values = zip(*BUILDS[build])
    grow = ndimage.gaussian_filter(np.interp(level, stops, values) * unit, 1.5 * unit)
    grow[yy < neck_y] = 0
    # signed distance to the edge, positive outside, and the direction away from the limb
    outside, near = ndimage.distance_transform_edt(~alpha, return_indices=True)
    inside = ndimage.distance_transform_edt(alpha)
    signed = np.where(alpha, -(inside - 0.5), outside - 0.5)
    ny, nx = np.gradient(ndimage.gaussian_filter(signed, max(1.2 * unit, 0.8)))
    size = np.maximum(np.hypot(nx, ny), 1e-6)
    ny, nx = ny / size, nx / size
    new = signed - grow <= 0
    new &= ~((yy < neck_y) & ~alpha)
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
    if relief and RELIEF[build]:
        lum = out[..., :3].max(-1)
        grey = (np.abs(out[..., 0] - out[..., 1]) < 2) & (np.abs(out[..., 1] - out[..., 2]) < 2) & new & (lum > 24)
        base = np.where(grey, out[..., 0], 0)
        norm = ndimage.gaussian_filter(grey.astype(float), 2.2 * unit)
        blur = ndimage.gaussian_filter(base, 2.2 * unit) / np.maximum(norm, 1e-6)
        sharp = np.clip(base + RELIEF[build] * (base - blur), 8, 255)
        for c in range(3):
            out[..., c] = np.where(grey, sharp, out[..., c])
    out[yy < neck_y] = src[yy < neck_y]
    return Image.fromarray(out.astype(np.uint8))
