"""Skin colours of a race: 32 colours, one for each grey of the human body, darkest first.

Nothing is stored: a ramp is sampled from the client's own art or from a reference image when the race is built.
A colour is (r, g, b) in the client's 0..31 steps.
"""
import numpy as np
from PIL import Image

import uo

LUMA = np.array([0.3, 0.59, 0.11])


def _steps_of(value):
    return (value >> 10 & 31, value >> 5 & 31, value & 31)


def _human_levels():
    """For each grey 0..31, how much of the human body's skin is darker (0..1)."""
    greys = []
    for group in (0, 4):
        for d in range(5):
            for frame in uo.anim(400, group, d)[::3]:
                greys += [r for r, g, b in map(_steps_of, frame["pix"].values()) if r == g == b and r > 0]
    count = np.bincount(greys, minlength=32).astype(float)
    return (np.cumsum(count) - count / 2) / count.sum()


def _body_skin(body):
    """The skin pixels of one of the client's creatures: warm colours above its boots."""
    skin = []
    for d in range(5):
        for group in (0, 1):
            for frame in uo.anim(body, group, d)[::3]:
                bottom = max(y for _x, y in frame["pix"])
                for (_x, y), value in frame["pix"].items():
                    r, g, b = _steps_of(value)
                    if y < bottom - 14 and r >= g > b and r - b >= 4 and r + g + b > 9:
                        skin.append((r, g, b))
    return np.array(skin, float)


def _image_skin(path, box):
    """The opaque pixels of a box of the reference image: take the box from bare skin only."""
    pixels = np.array(Image.open(path).convert("RGBA").crop(box))
    return pixels[pixels[..., 3] > 127][:, :3] * (31 / 255)


def sample(spec, folder="."):
    """spec is the "ramp" of a race file:

    {"body": 17}                                  the skin of a creature of the client
    {"image": "ref.png", "box": [x0, y0, x1, y1]} the skin in a reference image
    {"stops": [[0, [r, g, b]], ..., [31, [..]]]}  written by hand, in 0..255

    and optionally "tint": [r, g, b] factors and "gamma" (above 1 darkens the middle).
    """
    if "stops" in spec:
        index, colors = zip(*spec["stops"])
        ramp = np.array([[np.interp(i, index, [c[k] for c in colors]) for k in range(3)] for i in range(32)]) / 8
        return np.clip(np.floor(ramp), 0, 31).astype(np.uint8)
    if "image" in spec:
        import os
        skin = _image_skin(os.path.join(folder, spec["image"]), spec["box"])
    else:
        skin = _body_skin(spec["body"])
    skin = skin[np.argsort(skin @ LUMA)]
    window = int(len(skin) * 0.03) + 1
    ramp = []
    for q in _human_levels():
        at = int(q * (len(skin) - 1))
        ramp.append(skin[max(0, at - window):at + window + 1].mean(0))
    ramp = np.maximum.accumulate(np.array(ramp), axis=0)       # greys the human never uses
    ramp = 31 * (ramp / 31) ** spec.get("gamma", 1.0) * np.array(spec.get("tint", [1, 1, 1]))
    return np.clip(np.round(ramp), 0, 31).astype(np.uint8)


def rgb8(ramp):
    return (ramp << 3) | (ramp >> 2)


def color15(ramp):
    return [int(r) << 10 | int(g) << 5 | int(b) or 1 for r, g, b in ramp]
