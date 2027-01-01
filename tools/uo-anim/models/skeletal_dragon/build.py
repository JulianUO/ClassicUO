#!/usr/bin/env python3
"""Builds skeletal_dragon.glb: bones, skull and torn wings laid over the poses in poses.json.

The poses and proportions are the game's own dragon (see joints_stand.py and
poses.py); the look follows a picture of the skeletal dragon wanted. Every frame
is its own mesh, shown by a clip that scales the others to nothing. Standard
library only, and the same input always gives the same file.
"""

import json
import math
import random
import struct
import zlib
from pathlib import Path

HERE = Path(__file__).parent
PIXELS_PER_UNIT = 34.0  # joints are in UO pixels; uoanim draws one unit as this many

MATERIALS = {
    "bone": (0.80, 0.72, 0.55),
    "bone_shade": (0.64, 0.56, 0.41),
    "bone_old": (0.48, 0.40, 0.28),
    "dark": (0.10, 0.08, 0.06),
    "claw": (0.24, 0.19, 0.13),
    "membrane": (0.34, 0.29, 0.23),
    "membrane_shade": (0.23, 0.20, 0.16),
    "vein": (0.17, 0.12, 0.09),
}

triangles = {name: [] for name in MATERIALS}  # lists of three (position, normal, uv)


# ---- vectors ---------------------------------------------------------------

def add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def mul(a, k): return (a[0] * k, a[1] * k, a[2] * k)
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def mix(a, b, t): return add(mul(a, 1 - t), mul(b, t))


def unit(a):
    length = math.sqrt(dot(a, a))
    return mul(a, 1 / length) if length > 1e-9 else (0.0, 1.0, 0.0)


def spline(points, steps=8):
    """Catmull-Rom through the points."""
    out = []
    for i in range(len(points) - 1):
        p0, p1 = points[max(i - 1, 0)], points[i]
        p2, p3 = points[i + 1], points[min(i + 2, len(points) - 1)]
        for s in range(steps):
            t = s / steps
            out.append(tuple(
                0.5 * (2 * p1[k] + (p2[k] - p0[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t * t
                       + (3 * p1[k] - p0[k] - 3 * p2[k] + p3[k]) * t ** 3)
                for k in range(3)))
    out.append(points[-1])
    return out


def along(path, distance):
    """The point and direction at a distance along a polyline."""
    for a, b in zip(path, path[1:]):
        step = math.dist(a, b)
        if distance <= step and step > 0:
            return mix(a, b, distance / step), unit(sub(b, a))
        distance -= step
    return path[-1], unit(sub(path[-1], path[-2]))


def length_of(path):
    return sum(math.dist(a, b) for a, b in zip(path, path[1:]))


# ---- shapes ----------------------------------------------------------------

def tube(path, radii, material="bone", sides=8):
    """A smooth tube along a polyline; radii is (start, end) or one per point."""
    if len(radii) == 2 and len(path) != 2:
        radii = [radii[0] + (radii[1] - radii[0]) * i / (len(path) - 1) for i in range(len(path))]
    rings, side = [], None
    run = 0.0
    for i, p in enumerate(path):
        run += math.dist(path[i - 1], p) if i else 0.0
        axis = unit(sub(path[min(i + 1, len(path) - 1)], path[max(i - 1, 0)]))
        if side is None:
            side = unit(cross(axis, (0.0, 1.0, 0.0) if abs(axis[1]) < 0.9 else (1.0, 0.0, 0.0)))
        side = unit(sub(side, mul(axis, dot(side, axis))))
        up = cross(axis, side)
        ring = []
        for k in range(sides + 1):  # the last repeats the first, so the texture wraps
            a = 2 * math.pi * k / sides
            n = add(mul(side, math.cos(a)), mul(up, math.sin(a)))
            ring.append((add(p, mul(n, radii[i])), n, (0.6 * k / sides, run / 40)))
        rings.append(ring)
    for r0, r1 in zip(rings, rings[1:]):
        for k in range(sides):
            a, b, c, d = r0[k], r0[k + 1], r1[k + 1], r1[k]
            triangles[material] += [(a, b, c), (a, c, d)]


def ball(centre, radii, material="bone", axis=(0.0, 0.0, 1.0), lat=8, lon=10):
    """An ellipsoid with radii (across, up, along axis)."""
    if not isinstance(radii, tuple):
        radii = (radii, radii, radii)
    w = unit(axis)
    u = unit(cross((0.0, 1.0, 0.0), w)) if abs(w[1]) < 0.95 else (1.0, 0.0, 0.0)
    v = cross(w, u)

    def point(i, j):
        t, f = math.pi * i / lat, 2 * math.pi * j / lon
        local = (math.sin(t) * math.cos(f), math.sin(t) * math.sin(f), math.cos(t))
        p = add(centre, add(add(mul(u, local[0] * radii[0]), mul(v, local[1] * radii[1])), mul(w, local[2] * radii[2])))
        n = unit(add(add(mul(u, local[0] / radii[0]), mul(v, local[1] / radii[1])), mul(w, local[2] / radii[2])))
        return p, n, (j / lon * radii[0] / 5, i / lat * radii[2] / 5)

    for i in range(lat):
        for j in range(lon):
            a, b, c, d = point(i, j), point(i + 1, j), point(i + 1, j + 1), point(i, j + 1)
            triangles[material] += [(a, b, c), (a, c, d)]


def spike(base, tip, radius, material="claw", bend=(0.0, 0.0, 0.0)):
    path = spline([base, add(mix(base, tip, 0.55), bend), tip], 4)
    tube(path, [radius * (1 - i / (len(path) - 1)) + 0.15 for i in range(len(path))], material, 6)


def bone(a, b, radius, material="bone", knob=1.18, bow=(0.0, 0.0, 0.0)):
    """A long bone: a waisted shaft with a knob at each end."""
    path = spline([a, add(mix(a, b, 0.5), bow), b], 6)
    n = len(path) - 1
    tube(path, [radius * (0.85 + 0.4 * abs(2 * i / n - 1) ** 3) for i in range(n + 1)], material)
    for end in (a, b):
        ball(end, radius * knob, "bone")


def membrane(edge_a, edge_b, rng, sag=0.16, holes=2):
    """Skin stretched between two bone paths that meet at the wrist, rotted at the far side."""
    columns, rows = 18, 12
    a_len, b_len = length_of(edge_a), length_of(edge_b)
    wrist = edge_a[0]
    grid = []
    for j in range(columns + 1):
        s = j / columns
        row = []
        for i in range(rows + 1):
            t = i / rows
            pa, _ = along(edge_a, a_len * t)
            pb, _ = along(edge_b, b_len * t)
            p = mix(pa, pb, s)
            # Scallop: the free edge falls back between the two bones, and hangs in tatters.
            pull = math.sin(math.pi * s) * sag * t ** 3
            if i == rows and 0 < j < columns:
                pull += rng.uniform(-0.04, 0.22) if j % 3 else 0.24
            row.append(mix(p, wrist, pull))
        grid.append(row)

    torn = set()
    for _ in range(holes):
        cj, ci = rng.randrange(2, columns - 2), rng.randrange(rows // 3, rows - 1)
        for dj, di in ((0, 0), (1, 0), (0, 1), (-1, 0), (1, 1), (0, -1), (-1, -1), (2, 1)):
            if rng.random() < 0.6:
                torn.add((cj + dj, ci + di))
    for _ in range(3):  # slits running in from the edge
        cj = rng.randrange(1, columns - 1)
        for di in range(rng.randrange(2, 5)):
            torn.add((cj, rows - 1 - di))

    for j in range(columns):
        for i in range(rows):
            if (j, i) in torn:
                continue
            uv = lambda dj, di: ((j + dj) / columns * 1.3, (i + di) / rows * 1.6)
            a, b = (grid[j][i], uv(0, 0)), (grid[j + 1][i], uv(1, 0))
            c, d = (grid[j + 1][i + 1], uv(1, 1)), (grid[j][i + 1], uv(0, 1))
            material = "membrane_shade" if j in (0, columns - 1) or (i == rows - 1 and j % 2) else "membrane"
            for tri in ((a, b, c), (a, c, d)):
                n = unit(cross(sub(tri[1][0], tri[0][0]), sub(tri[2][0], tri[0][0])))
                triangles[material].append(tuple((p, n, t) for p, t in tri))

    for j in (5, 11):  # veins, forking toward the edge
        path = [grid[j + (i // 4) * (1 if j < 9 else -1)][i] for i in range(0, rows - 1, 2)]
        tube(path, (1.1, 0.5), "vein", 4)


# ---- the dragon ------------------------------------------------------------

def build(j):
    rng = random.Random(104)
    side = {"l": 1.0, "r": -1.0}
    lift = lambda p, dy, dz=0.0: (p[0], p[1] + dy, p[2] + dz)

    # Backbone, from the skull to the tip of the tail, midline.
    mid = lambda p: (p[0] * 0.3, p[1], p[2])
    names = ["skull", "neck_top", "neck_mid", "neck_low", "shoulders", "back", "hips",
             "tail1", "tail2", "tail3", "tail4", "tail5", "tail_tip"]
    raise_by = [0, 0, 0, 3, 9, 10, 10, 5, 2, 1, 0, 0, 0]
    spine = spline([lift(mid(j[n]), dy) for n, dy in zip(names, raise_by)])
    total = length_of(spine)
    neck_end = length_of(spine[:4 * 8 + 1])
    hip_at = length_of(spine[:6 * 8 + 1])

    d, index = 4.0, 0
    while d < total:
        p, axis = along(spine, d)
        if d < hip_at:
            size = 4.2 if d < neck_end else 4.2
        else:
            size = max(1.6, 3.8 * (1 - (d - hip_at) / (total - hip_at)) + 1.0)
        tube([sub(p, mul(axis, size * 0.62)), add(p, mul(axis, size * 0.62))], (size * 0.9, size * 0.74), "bone")
        ball(p, (size * 1.15, size * 0.9, size * 0.55), "bone_shade" if index % 2 else "bone", axis)
        up = unit(sub((0.0, 1.0, 0.0), mul(axis, axis[1])))
        if size > 1.6:
            back = mul(axis, size * (0.9 if d > neck_end else 0.4))
            tall = 3.4 if neck_end < d < hip_at else 2.7
            spike(add(p, mul(up, size * 0.5)), add(add(p, mul(up, size * tall)), back), size * 0.58, "bone_shade")
        d += size * 1.75
        index += 1
    tube(spine, [1.2] * len(spine), "bone_shade", 6)

    # Ribs and breastbone.
    chest = spline([lift(mid(j[n]), dy) for n, dy in zip(("neck_low", "shoulders", "back", "hips"), (3, 9, 10, 10))])
    chest_len = length_of(chest)
    sternum = []
    widths = [13, 18, 21, 23, 23, 22, 20, 17, 13, 10]
    drops = [27, 35, 40, 42, 41, 37, 31, 24, 18, 14]
    for i, (width, drop) in enumerate(zip(widths, drops)):
        top, _ = along(chest, 2 + chest_len * 0.76 * i / len(widths))
        low = (top[0], top[1] - drop, top[2] - 4)
        sternum.append(low)
        for sx in side.values():
            rib = spline([top,
                          (top[0] + sx * width * 0.82, top[1] - drop * 0.10, top[2] - 1),
                          (top[0] + sx * width * 1.04, top[1] - drop * 0.48, top[2] - 5),
                          (top[0] + sx * width * 0.70, top[1] - drop * 0.88, top[2] - 7),
                          (top[0] + sx * 2.5, low[1], low[2])], 6)
            tube(rib if i < 7 else rib[:19], [2.4 - 1.0 * k / 24 for k in range(25 if i < 7 else 19)], "bone", 6)
        if 2 <= i <= 6:  # what little is left inside, to set the ribs off
            ball((top[0], top[1] - drop * 0.42, top[2] - 5), (width * 0.42, drop * 0.22, 5.0), "dark", lat=6, lon=8)
    keel = spline(sternum[:7])
    tube(keel, (3.8, 2.0), "bone_shade")
    for i in range(6):
        ball(sternum[i], (2.2, 3.0, 3.2), "bone_old")

    front = sternum[0]
    # The breast: a ridged keel from the base of the neck down, with short ribs meeting it in points.
    neck_base, _ = along(chest, 0)
    crest = [add(neck_base, (0, -5, 4)), add(mix(neck_base, front, 0.38), (0, 0, 10)),
             add(mix(neck_base, front, 0.72), (0, 0, 10)), add(front, (0, -2, 3))]
    keel_line = spline(crest, 6)
    tube(keel_line, [2.6 + 1.8 * math.sin(math.pi * k / 18) for k in range(19)], "bone")
    for k in (3, 7, 11, 15):
        node = keel_line[k]
        wide = 14 - abs(k - 9) * 0.55
        ball(add(node, (0, 0, 2.0)), (2.6, 2.8, 2.8), "bone_shade")
        for sx in side.values():
            tube(spline([add(node, (0, -1, 0)), add(node, (sx * wide * 0.55, 3.5, -2)), add(node, (sx * wide, 7, -11))], 5),
                 [2.3 - 0.08 * n for n in range(11)], "bone", 6)
    spike(add(front, (0, -1, 3)), add(front, (0, -15, 8)), 3.4, "bone_old", (0, 0, 3))
    for sx in side.values():
        s = lift(mid(j["shoulders"]), 6)
        joint = add(lift(mid(j["shoulders"]), -8, 6), (sx * 13, 0, 0))
        # shoulder blade: a long plate with a ridge, collar bone and coracoid down to the keel
        ball(add(s, (sx * 12, -6, -6)), (2.4, 7.0, 15.0), "bone_shade", (0.15 * sx, 0.5, -1.0))
        tube([add(s, (sx * 13, 0, -17)), add(s, (sx * 14, -6, -4)), joint], (1.6, 2.6, 3.4), "bone")
        bone(joint, add(front, (sx * 2, 3, 2)), 3.0, "bone", bow=(sx * 3, -2, 5))
        bone(joint, add(sternum[2], (sx * 3, 1, 0)), 2.4, "bone_shade", bow=(sx * 4, -3, 2))
        ball(joint, 5.2, "bone")

        h = lift(mid(j["hips"]), 7)
        ball(add(h, (sx * 8, -2, 4)), (3.6, 9.0, 14.0), "bone", (0.25 * sx, -0.45, 1.0))
        ball(add(h, (sx * 9, -4, 10)), (2.6, 3.4, 4.0), "dark", (0.25 * sx, -0.45, 1.0))
        bone(add(h, (sx * 9, -6, -1)), add(h, (sx * 7, -17, -13)), 2.6, "bone_shade")
        bone(add(h, (sx * 9, -6, 2)), add(h, (sx * 5, -20, 6)), 2.2, "bone_old")

    # Legs. Elbows and hocks are pushed back and knees forward, for a springier line.
    for tag, sx in side.items():
        root = add(lift(mid(j["shoulders"]), -8, 6), (sx * 13, 0, 0))
        shoulder = j[f"f_shoulder_{tag}"]
        elbow = add(j[f"f_elbow_{tag}"], (sx * 1, 0, -4))
        wrist, foot = j[f"f_wrist_{tag}"], j[f"f_foot_{tag}"]
        bone(root, shoulder, 3.0, "bone_shade")
        limb(shoulder, elbow, 3.7, bow=(sx * 2.5, 0, 2.0))
        spike(elbow, add(elbow, (sx * 1, 3, -8)), 2.4, "bone")                   # point of the elbow
        split(elbow, wrist, 2.5, 1.7, (sx * 2.4, 0, -2.2), bow=(0, 0, 2.5))
        carpals(wrist)
        paw(wrist, foot, sx)

        h = lift(mid(j["hips"]), -2)
        hip = add(h, (sx * 13, -2, 2))
        knee = add(j[f"h_knee_{tag}"], (sx * 1, -1, 4))
        ankle = add(j[f"h_ankle_{tag}"], (0, 0, -4))
        hind = j[f"h_foot_{tag}"]
        bone(h, hip, 3.2, "bone_shade")
        limb(hip, knee, 4.4, bow=(sx * 2.5, 1.5, 2.5))
        ball(add(knee, (0, 0, 4.5)), (2.2, 2.6, 2.0), "bone_old")                # kneecap
        split(knee, ankle, 2.8, 1.5, (sx * 3.0, 0, 1.0), bow=(0, -2.0, -1.5))
        spike(ankle, add(ankle, (0, 3, -9)), 2.8, "bone")                        # heel
        carpals(ankle)
        paw(ankle, hind, sx)

    # Wings.
    for tag, sx in side.items():
        root = add(lift(mid(j["shoulders"]), 7, -3), (sx * 7, 0, 0))
        elbow, wrist = j[f"w_elbow_{tag}"], j[f"w_wrist_{tag}"]
        middle, tip, web = j[f"w_mid_{tag}"], j[f"w_tip_{tag}"], j[f"w_web_{tag}"]
        bone(root, elbow, 4.6, knob=1.05)
        bone(elbow, wrist, 4.0, knob=1.1)
        tube([add(elbow, (0, 0, -4.5)), add(mix(elbow, wrist, 0.6), (0, 0, -2.0))], (1.4, 1.0), "bone_shade")
        ball(wrist, 4.2)
        spike(add(wrist, (0, 2, 0)), add(wrist, (sx * 2, 14, 5)), 2.4, "claw", (0, 0, 3))

        lead = spline([wrist, mix(add(wrist, (0, -4, -14)), middle, 0.35), middle, mix(middle, tip, 0.55), tip], 8)
        second_end = mix(tip, web, 0.52)
        second = spline([wrist, add(mix(wrist, second_end, 0.5), (sx * 3, 6, 0)), second_end], 10)
        inner = spline([wrist, add(mix(wrist, web, 0.5), (sx * 1, 3, -4)), web], 10)
        flank = add(lift(mid(j["hips"]), 12, 10), (sx * 8, 0, 0))
        trailing = spline([wrist, elbow, root, flank], 8)

        for finger, radius in ((lead, 3.4), (second, 2.3), (inner, 2.0)):
            tube(finger, (radius, 0.9), "bone")
            for t in (0.36, 0.68):
                ball(along(finger, length_of(finger) * t)[0], radius * 1.05 * (1 - t * 0.45))

        membrane(lead, second, rng, sag=0.20, holes=2)
        membrane(second, inner, rng, sag=0.24, holes=2)
        membrane(inner, trailing, rng, sag=0.10, holes=1)

    skull(j["skull"], j["snout"])


def limb(a, b, radius, bow=(0.0, 0.0, 0.0)):
    """An upper leg bone: curved, waisted, with two rounded heads at each end."""
    path = spline([a, add(mix(a, b, 0.5), bow), b], 10)
    n = len(path) - 1
    tube(path, [radius * (0.68 + 0.75 * abs(2 * i / n - 1) ** 2.5) for i in range(n + 1)], "bone")
    for end in (a, b):
        for off in (-0.65, 0.65):
            ball(add(end, (off * radius, 0, 0)), radius * 0.95, "bone")


def split(a, b, thick, thin, apart, bow=(0.0, 0.0, 0.0)):
    """The two bones of a forearm or shin, bowed apart so that light shows between them."""
    for radius, sign, material in ((thick, -1, "bone"), (thin, 1, "bone_shade")):
        off = mul(apart, 0.5 * sign)
        middle = add(add(mix(a, b, 0.5), mul(off, 2.2)), bow)
        path = spline([add(a, off), middle, add(b, mul(off, 0.6))], 10)
        n = len(path) - 1
        tube(path, [radius * (0.75 + 0.5 * abs(2 * i / n - 1) ** 3) for i in range(n + 1)], material)
        ball(path[0], radius * 1.25, "bone")
        ball(path[-1], radius * 1.2, "bone")


def carpals(at):
    """The knot of small bones at a wrist or ankle."""
    for off in ((-2.2, 0, 0), (2.2, 0, 0), (0, 1.6, 1.4), (0, -1.8, 0.8)):
        ball(add(at, off), 2.1, "bone_old")


def paw(wrist, at, sx):
    """Long fingers fanned from the wrist, each with its knuckles and a hooked claw."""
    for yaw, reach in ((-40, 15), (-6, 18), (30, 16), (150, 9)):
        a = math.radians(yaw + 9 * sx)
        forward = (math.sin(a), 0.0, math.cos(a))
        knuckle = add(at, add(mul(forward, reach * 0.34), (0, 0.5, 0)))
        joint = add(at, add(mul(forward, reach * 0.72), (0, -0.5, 0)))
        end = add(at, add(mul(forward, reach), (0, -4.0, 0)))
        tube([wrist, knuckle], (1.6, 1.3), "bone_shade", 6)
        bone(knuckle, joint, 1.35, knob=1.35, bow=(0, 1.8, 0))
        bone(joint, end, 1.1, knob=1.3)
        spike(end, add(end, add(mul(forward, 5.0), (0, -3.5, 0))), 1.7, "claw", (0, 2.2, 0))


def skull(head, snout):
    """A heavier head than the living dragon's: brows, horns, a deep jaw full of teeth."""
    forward = unit(sub(snout, head))
    up = unit(sub((0.0, 1.0, 0.0), mul(forward, forward[1])))
    right = cross(up, forward)
    size = 1.3
    at = lambda f, u, r=0.0: add(head, add(add(mul(forward, f * size), mul(up, u * size)), mul(right, r * size)))
    ball_ = lambda p, radii, material="bone": ball(p, tuple(v * size for v in radii), material, forward)
    tube_ = lambda points, radii, material="bone", sides=8: tube(points, [v * size for v in radii], material, sides)
    horn = lambda a, b, r, bend: spike(a, b, r * size, "bone_old", mul(up, bend * size))

    ball_(at(-0.5, 2.5), (9.0, 8.0, 9.5))                                                   # braincase
    tube_(spline([at(4, 3), at(12, 1.6), at(19, 0.2), at(25, 0.6)], 5),
          [6.6 - 3.4 * i / 15 + (0.9 if i >= 13 else 0) for i in range(16)])                # snout
    ball_(at(25, 0.4), (4.0, 3.2, 3.6))
    tube_([at(3, 8.4), at(14, 4.6), at(23, 3.4)], (1.6, 2.0, 1.2), "bone_shade")            # ridge of the nose
    horn(at(22, 3), at(25, 10), 2.2, 0.5)
    tube_([at(1, 1), at(8, -1.5), at(20, -2.2)], (2.2, 2.0, 1.5), "dark", 6)                # open mouth
    for sx in (-1, 1):
        ball_(at(6.5, 3.4, sx * 6.4), (3.4, 2.7, 3.2), "dark")                              # eye socket
        tube_([at(0, 9.6, sx * 6.0), at(6, 7.6, sx * 7.6), at(12, 4.4, sx * 5.2)], (2.4, 2.8, 1.6))  # heavy brow
        tube_([at(11, 2, sx * 5.4), at(6, -1, sx * 7.8), at(-1, -0.5, sx * 7.4)], (1.7, 2.0, 1.8), "bone_shade")  # cheek
        ball_(at(25.5, 2.4, sx * 2.1), (1.2, 1.0, 1.6), "dark")                             # nostril
        horn(at(-3, 7.5, sx * 5), at(-25, 15, sx * 10), 3.8, 5)                             # great horns
        horn(at(-5, 2.5, sx * 7), at(-23, 2, sx * 14), 2.9, 2.5)
        horn(at(-3, -3, sx * 7), at(-15, -9, sx * 12), 2.2, 0)
        horn(at(1, 9.5, sx * 5.5), at(-6, 16, sx * 7), 1.8, 1)
        jaw = [at(-1, -1, sx * 7.0), at(0, -8, sx * 6.8), at(9, -9.6, sx * 5.0), at(18, -9.0, sx * 3.4), at(23.5, -7.6, sx * 1.6)]
        tube_(spline(jaw, 4), [3.2 - 1.4 * i / 16 for i in range(17)], "bone_shade")
        ball_(at(0, -7.6, sx * 7.0), (1.8, 3.4, 3.4))                                       # angle of the jaw
        spike(at(2, -10, sx * 6.8), at(-6, -14, sx * 8.5), 2.0 * size, "bone_old")
        for f, long in ((9, 2.6), (12.5, 2.9), (16, 3.1), (19, 2.8), (22.5, 5.6)):
            wide = sx * (5.6 - f * 0.14)
            spike(at(f, -1.4, wide), at(f + 0.6, -1.4 - long, wide), 1.15 * size, "bone")
            spike(at(f + 1.7, -8.6, wide * 0.9), at(f + 1.9, -8.6 + long * 0.8, wide * 0.9), 1.0 * size, "bone")
    tube_([at(23.5, -7.6, -1.6), at(25, -7.4, 0), at(23.5, -7.6, 1.6)], (2.0, 2.2, 2.0), "bone_shade")


def grime(size=128):
    """A tileable grey PNG of blotches, pits and cracks, laid over every bone and membrane."""
    rng = random.Random(7)

    def noise(cells):
        grid = [[rng.random() for _ in range(cells)] for _ in range(cells)]

        def at(x, y):
            fx, fy = x * cells / size, y * cells / size
            ix, iy = int(fx), int(fy)
            tx, ty = fx - ix, fy - iy
            tx, ty = tx * tx * (3 - 2 * tx), ty * ty * (3 - 2 * ty)
            g = lambda a, b: grid[b % cells][a % cells]
            top = g(ix, iy) * (1 - tx) + g(ix + 1, iy) * tx
            low = g(ix, iy + 1) * (1 - tx) + g(ix + 1, iy + 1) * tx
            return top * (1 - ty) + low * ty
        return at

    broad, middle, fine = noise(5), noise(14), noise(48)
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            v = 0.50 * broad(x, y) + 0.32 * middle(x, y) + 0.18 * fine(x, y)
            shade = 0.52 + 0.90 * v
            if abs(middle(y, x) - 0.5) < 0.025:
                shade *= 0.68  # crack
            rows.append(max(0, min(255, int(shade * 255))))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))


# ---- glTF ------------------------------------------------------------------

def write_glb(path, clips):
    """clips: name -> list of frames, each a {material: triangles} mesh."""
    buffer = bytearray()
    views, accessors, meshes, nodes = [], [], [], []

    def accessor(values, kind="VEC3", bounds=False):
        offset = len(buffer)
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[kind]
        for v in values:
            buffer.extend(struct.pack(f"<{width}f", *v))
        views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(buffer) - offset})
        a = {"bufferView": len(views) - 1, "componentType": 5126, "count": len(values), "type": kind}
        if bounds:
            a["min"] = [min(v[i] for v in values) for i in range(width)]
            a["max"] = [max(v[i] for v in values) for i in range(width)]
        accessors.append(a)
        return len(accessors) - 1

    for clip, frames in clips.items():
        for number, mesh in enumerate(frames):
            primitives = []
            for index, name in enumerate(MATERIALS):
                tris = mesh[name]
                positions = [mul(p, 1 / PIXELS_PER_UNIT) for t in tris for p, _, _ in t]
                normals = [unit(n) for t in tris for _, n, _ in t]
                uvs = [uv for t in tris for _, _, uv in t]
                primitives.append({"attributes": {"POSITION": accessor(positions, bounds=True), "NORMAL": accessor(normals),
                                                  "TEXCOORD_0": accessor(uvs, "VEC2")},
                                   "material": index})
            meshes.append({"name": f"{clip}{number}", "primitives": primitives})
            nodes.append({"name": f"{clip}{number}", "mesh": len(meshes) - 1})
            if clip != "Stand" or number:
                nodes[-1]["scale"] = [0, 0, 0]  # only the first Stand shows without a clip

    animations = []
    first = 0
    for clip, frames in clips.items():
        count = len(frames)
        # Keys sit half a frame early, so that sampling at i / count lands inside frame i.
        times = [0.0] + [(i - 0.5) / count for i in range(1, count)] + [1.0]
        time = accessor([(t,) for t in times], "SCALAR", True)
        samplers, channels = [], []
        for node in range(len(nodes)):
            shown = node - first
            scales = [(1.0,) * 3 if k == shown else (0.0,) * 3 for k in list(range(count)) + [count - 1]]
            samplers.append({"input": time, "output": accessor(scales), "interpolation": "STEP"})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": "scale"}})
        animations.append({"name": clip, "samplers": samplers, "channels": channels})
        first += count

    png = grime()
    views.append({"buffer": 0, "byteOffset": len(buffer), "byteLength": len(png)})
    buffer.extend(png)
    buffer.extend(b"\0" * (-len(buffer) % 4))

    gltf = {
        "asset": {"version": "2.0", "generator": "uo-anim skeletal dragon"},
        "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes, "meshes": meshes, "animations": animations,
        "images": [{"bufferView": len(views) - 1, "mimeType": "image/png"}],
        "textures": [{"source": 0}],
        "materials": [{"name": n, "pbrMetallicRoughness": {"baseColorFactor": [*c, 1.0], "baseColorTexture": {"index": 0}}}
                      for n, c in MATERIALS.items()],
        "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(buffer)}],
    }
    text = json.dumps(gltf, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    with path.open("wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(buffer)))
        f.write(struct.pack("<II", len(text), 0x4E4F534A) + text)
        f.write(struct.pack("<II", len(buffer), 0x004E4942) + buffer)


def main():
    poses = json.loads((HERE / "poses.json").read_text())
    clips = {}
    for clip, frames in poses.items():
        clips[clip] = []
        for pose in frames:
            for tris in triangles.values():
                tris.clear()
            build({k: tuple(v) for k, v in pose.items()})
            clips[clip].append({name: list(tris) for name, tris in triangles.items()})
    write_glb(HERE / "skeletal_dragon.glb", clips)
    print("Wrote skeletal_dragon.glb:", ", ".join(f"{k} {len(v)}" for k, v in clips.items()))


if __name__ == "__main__":
    main()
