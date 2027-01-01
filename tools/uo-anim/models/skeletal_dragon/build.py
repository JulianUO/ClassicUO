#!/usr/bin/env python3
"""Builds skeletal_dragon.glb: a rigged skeletal dragon with its animations.

The bones, skull and torn wings are modelled once, on the Stand pose (poses.py:
the game's dragon, moved to match a picture of the skeletal dragon wanted), and
hung on the skeleton of rig.py. motion.json gives the angles of that skeleton in
every frame of every action; each action becomes a glTF clip with one key per
frame, at whole seconds. Standard library only, and the same input always gives
the same file.
"""

import json
import math
import random
import struct
import zlib
from contextlib import contextmanager
from pathlib import Path

import poses
import rig

HERE = Path(__file__).parent
PIXELS_PER_UNIT = 34.0  # joints are in UO pixels; uoanim draws one unit as this many

MATERIALS = {
    "bone": (0.92, 0.89, 0.78),
    "bone_shade": (0.79, 0.75, 0.64),
    "bone_old": (0.58, 0.53, 0.43),
    "dark": (0.10, 0.08, 0.06),
    "claw": (0.22, 0.19, 0.15),
    "membrane": (0.43, 0.40, 0.34),
    "membrane_shade": (0.31, 0.29, 0.24),
    "vein": (0.22, 0.19, 0.15),
}

triangles = {name: [] for name in MATERIALS}  # lists of three (position, normal, uv, ((node, weight), ...))
NODES = list(rig.NODES)
bone_now = ["hips"]  # the node that what is being modelled hangs from


@contextmanager
def on(node):
    bone_now.append(node)
    yield
    bone_now.pop()


def hung(node=None):
    return ((node or bone_now[-1], 1.0),)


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

def tube(path, radii, material="bone", sides=8, nodes=None):
    """A smooth tube along a polyline; radii is (start, end) or one per point, and
    nodes, if given, the node each point hangs from."""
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
            ring.append((add(p, mul(n, radii[i])), n, (0.6 * k / sides, run / 40), hung(nodes[i] if nodes else None)))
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
        return p, n, (j / lon * radii[0] / 5, i / lat * radii[2] / 5), hung()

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


def membrane(edge_a, edge_b, rng, nodes_a, nodes_b, sag=0.16, holes=2):
    """Skin stretched between two bone paths that meet at the wrist, rotted at the far
    side. nodes_a and nodes_b give the node that moves a path at a fraction of its length."""
    columns, rows = 18, 12
    a_len, b_len = length_of(edge_a), length_of(edge_b)
    wrist = edge_a[0]
    grid, follow = [], {}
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
            weights = {}
            for node, w in ((nodes_a(t), 1 - s), (nodes_b(t), s)):
                weights[node] = weights.get(node, 0.0) + w
            follow[row[-1]] = tuple((node, w) for node, w in weights.items() if w > 0)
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
                triangles[material].append(tuple((p, n, t, follow[p]) for p, t in tri))

    for j in (5, 11):  # veins, forking toward the edge
        cells = [(j + (i // 4) * (1 if j < 9 else -1), i) for i in range(0, rows - 1, 2)]
        tube([grid[c][i] for c, i in cells], (1.1, 0.5), "vein", 4,
             [(nodes_a if c < columns / 2 else nodes_b)(i / rows) for c, i in cells])


# ---- the dragon ------------------------------------------------------------

def build(j, at_rest):
    rng = random.Random(104)
    side = {"l": 1.0, "r": -1.0}
    lift = lambda p, dy, dz=0.0: (p[0], p[1] + dy, p[2] + dz)

    # Backbone, from the skull to the tip of the tail, midline.
    names = ["skull", "neck_top", "neck_mid", "neck_low", "shoulders", "back", "hips",
             "tail1", "tail2", "tail3", "tail4", "tail5", "tail_tip"]
    raise_by = [0, 0, 0, 3, 9, 10, 10, 5, 2, 1, 0, 0, 0]
    spine = spline([lift(j[n], dy) for n, dy in zip(names, raise_by)])
    # the node that turns each stretch of the spine, head first
    turns = ["neck_top", "neck_mid", "neck_low", "shoulders", "back", "hips",
             "tail0", "tail1", "tail2", "tail3", "tail4", "tail5"]
    total = length_of(spine)
    neck_end = length_of(spine[:4 * 8 + 1])
    hip_at = length_of(spine[:6 * 8 + 1])

    d, index = 4.0, 0
    while d < total:
        p, axis = along(spine, d)
        if d < hip_at:
            size = 4.9 if d < neck_end else 3.9
        else:
            size = max(1.3, 2.9 * (1 - (d - hip_at) / (total - hip_at)) + 0.8)
        travelled, stretch = 0.0, 0
        while stretch < len(turns) - 1 and travelled + length_of(spine[stretch * 8:stretch * 8 + 9]) < d:
            travelled += length_of(spine[stretch * 8:stretch * 8 + 9])
            stretch += 1
        bone_now[-1] = turns[stretch]
        tube([sub(p, mul(axis, size * 0.62)), add(p, mul(axis, size * 0.62))], (size * 0.9, size * 0.74), "bone")
        ball(p, (size * 1.15, size * 0.9, size * 0.55), "bone_shade" if index % 2 else "bone", axis)
        up = unit(sub((0.0, 1.0, 0.0), mul(axis, axis[1])))
        if size > 1.3:
            back = mul(axis, size * (0.9 if d > neck_end else 0.4))
            tall = 2.6 if neck_end < d < hip_at else 2.3
            spike(add(p, mul(up, size * 0.5)), add(add(p, mul(up, size * tall)), back), size * 0.45, "bone_shade")
        d += size * 1.75
        index += 1
    bone_now[-1] = "hips"
    tube(spine, [1.2] * len(spine), "bone_shade", 6, [turns[min(i // 8, len(turns) - 1)] for i in range(len(spine))])

    # Ribs and breastbone.
    chest = spline([lift(j[n], dy) for n, dy in zip(("neck_low", "shoulders", "back", "hips"), (3, 9, 10, 10))])
    chest_len = length_of(chest)
    sternum = []
    widths = [11, 15, 17, 18, 18, 16, 14, 11, 8]
    drops = [25, 32, 36, 37, 35, 31, 25, 19, 14]
    for i, (width, drop) in enumerate(zip(widths, drops)):
        top, _ = along(chest, 2 + chest_len * 0.76 * i / len(widths))
        low = (top[0], top[1] - drop, top[2] - 4)
        sternum.append(low)
        grows = 2 + chest_len * 0.76 * i / len(widths)
        bone_now[-1] = ("shoulders" if grows < length_of(chest[:17]) else "hips")
        for sx in side.values():
            rib = spline([top,
                          (top[0] + sx * width * 0.82, top[1] - drop * 0.10, top[2] - 1),
                          (top[0] + sx * width * 1.04, top[1] - drop * 0.48, top[2] - 5),
                          (top[0] + sx * width * 0.70, top[1] - drop * 0.88, top[2] - 7),
                          (top[0] + sx * 2.5, low[1], low[2])], 6)
            tube(rib if i < 7 else rib[:19], [1.7 - 0.6 * k / 24 for k in range(25 if i < 7 else 19)], "bone", 6)
        if 2 <= i <= 7:  # what little is left inside, to set the ribs off
            ball((top[0], top[1] - drop * 0.40, top[2] - 5), (width * 0.55, drop * 0.25, 4.5), "dark", lat=8, lon=10)
    bone_now[-1] = "shoulders"
    keel = spline(sternum[:7])
    tube(keel, (2.4, 1.3), "bone_shade")
    for i in range(6):
        ball(sternum[i], (1.5, 2.0, 2.2), "bone_old")

    front = sternum[0]
    # The breast: a ridged keel from the base of the neck down.
    neck_base, _ = along(chest, 0)
    crest = [add(neck_base, (0, -5, 4)), add(mix(neck_base, front, 0.38), (0, 0, 10)),
             add(mix(neck_base, front, 0.72), (0, 0, 10)), add(front, (0, -2, 3))]
    keel_line = spline(crest, 6)
    tube(keel_line, [1.6 + 1.1 * math.sin(math.pi * k / 18) for k in range(19)], "bone")
    for k in (4, 10, 16):
        ball(add(keel_line[k], (0, 0, 1.0)), (1.5, 2.2, 1.6), "bone_shade")
    spike(add(front, (0, -1, 3)), add(front, (0, -8, 5)), 2.0, "bone_old", (0, 0, 2))
    for tag, sx in side.items():
        bone_now[-1] = "shoulders"
        s = lift(j["shoulders"], 6)
        joint = add(lift(j["shoulders"], -8, 6), (sx * 10, 0, 0))
        # shoulder blade: a long plate with a ridge, collar bone and coracoid down to the keel
        ball(add(s, (sx * 9, -5, -5)), (1.9, 5.0, 11.0), "bone_shade", (0.15 * sx, 0.5, -1.0))
        tube([add(s, (sx * 10, 0, -13)), add(s, (sx * 11, -5, -3)), joint], (1.2, 1.9, 2.5), "bone")
        bone(joint, add(front, (sx * 2, 3, 2)), 1.9, "bone", bow=(sx * 2, -2, 4))
        bone(joint, add(sternum[2], (sx * 3, 1, 0)), 1.6, "bone_shade", bow=(sx * 3, -3, 2))
        ball(joint, 3.6, "bone")

        bone_now[-1] = "hips"
        h = lift(j["hips"], 7)
        ball(add(h, (sx * 6, -2, 3)), (2.6, 6.0, 10.0), "bone", (0.25 * sx, -0.45, 1.0))
        ball(add(h, (sx * 7, -3, 7)), (1.8, 2.3, 2.8), "dark", (0.25 * sx, -0.45, 1.0))
        bone(add(h, (sx * 7, -5, -1)), add(h, (sx * 5, -13, -10)), 1.7, "bone_shade")
        bone(add(h, (sx * 7, -5, 2)), add(h, (sx * 4, -15, 5)), 1.5, "bone_old")

    # Legs. Elbows and hocks are pushed back and knees forward, for a springier line.
    for tag, sx in side.items():
        root = add(lift(j["shoulders"], -8, 6), (sx * 10, 0, 0))
        shoulder = j[f"f_shoulder_{tag}"]
        elbow = j[f"f_elbow_{tag}"]
        wrist, foot = j[f"f_wrist_{tag}"], j[f"f_foot_{tag}"]
        with on("shoulders"):
            bone(root, shoulder, 2.8, "bone_shade")
        with on(f"f_shoulder_{tag}"):
            limb(shoulder, elbow, 3.2, bow=(sx * 1.5, 0, 1.0))
        with on(f"f_elbow_{tag}"):
            spike(elbow, add(elbow, (sx * 1, 2, -6)), 1.8, "bone")               # point of the elbow
            split(elbow, wrist, 2.3, 1.45, (sx * 2.2, 0, -2.0), bow=(0, 0, 1.2))
        with on(f"f_wrist_{tag}"):
            carpals(wrist)
            paw(wrist, foot, sx)

        h = lift(j["hips"], -2)
        hip = add(h, (sx * 10, -2, 2))
        knee = j[f"h_knee_{tag}"]
        ankle = j[f"h_ankle_{tag}"]
        hind = j[f"h_foot_{tag}"]
        with on("hips"):
            bone(h, hip, 2.8, "bone_shade")
        with on(f"h_hip_{tag}"):
            limb(hip, knee, 3.5, bow=(sx * 1.5, 1.0, 1.5))
        with on(f"h_knee_{tag}"):
            ball(add(knee, (0, 0, 3.0)), (1.5, 1.8, 1.4), "bone_old")            # kneecap
            split(knee, ankle, 2.4, 1.35, (sx * 2.6, 0, 0.9), bow=(0, -1.0, -1.0))
        with on(f"h_ankle_{tag}"):
            spike(ankle, add(ankle, (0, 2, -6)), 1.7, "bone")                    # heel
            carpals(ankle)
            paw(ankle, hind, sx)

    # Wings.
    for tag, sx in side.items():
        root = at_rest[f"wing_{tag}"]
        elbow, wrist = j[f"w_elbow_{tag}"], j[f"w_wrist_{tag}"]
        middle, tip, web = j[f"w_mid_{tag}"], j[f"w_tip_{tag}"], j[f"w_web_{tag}"]
        with on(f"wing_{tag}"):
            bone(root, elbow, 4.1, knob=1.05)
        with on(f"w_elbow_{tag}"):
            bone(elbow, wrist, 3.6, knob=1.15)
            tube([add(elbow, (0, 0, -3.5)), add(mix(elbow, wrist, 0.6), (0, 0, -1.6))], (1.1, 0.8), "bone_shade")
        with on(f"w_wrist_{tag}"):
            ball(wrist, 3.4)
            spike(add(wrist, (0, 2, 0)), add(wrist, (sx * 1.5, 8, 3)), 1.8, "claw", (0, 0, 2))

        # the fingers go through the joints that bend them
        lead = (spline([wrist, mix(add(wrist, (0, -4, -14)), middle, 0.5), middle], 8)
                + spline([middle, mix(middle, tip, 0.55), tip], 8)[1:])
        second_end = at_rest[f"w_second_end_{tag}"]
        second = spline([wrist, add(mix(wrist, second_end, 0.5), (sx * 3, 6, 0)), second_end], 10)
        inner = spline([wrist, add(mix(wrist, web, 0.5), (sx * 1, 3, -4)), web], 10)
        flank = at_rest[f"flank_{tag}"]
        trailing = spline([wrist, elbow, root, flank], 8)

        bend = length_of(lead[:17]) / length_of(lead)  # the fraction of the lead finger before its joint
        lead_by = lambda t, tag=tag, bend=bend: f"w_wrist_{tag}" if t <= bend else f"w_mid_{tag}"
        second_by = lambda t, tag=tag: f"w_second_{tag}"
        inner_by = lambda t, tag=tag: f"w_inner_{tag}"
        third = length_of(trailing[:9]) / length_of(trailing)
        trailing_by = lambda t, tag=tag, third=third: (
            f"w_elbow_{tag}" if t <= third else f"wing_{tag}" if t <= 0.72 else f"flank_{tag}")

        for finger, radius, by in ((lead, 2.4, lead_by), (second, 1.6, second_by), (inner, 1.4, inner_by)):
            nodes = [by(length_of(finger[:i + 1]) / length_of(finger)) for i in range(len(finger))]
            tube(finger, [radius - (radius - 0.8) * i / (len(finger) - 1) for i in range(len(finger))], "bone", 8, nodes)
            for t in (0.36, 0.68):
                with on(by(t)):
                    ball(along(finger, length_of(finger) * t)[0], radius * 1.05 * (1 - t * 0.45))

        membrane(lead, second, rng, lead_by, second_by, sag=0.20, holes=2)
        membrane(second, inner, rng, second_by, inner_by, sag=0.24, holes=2)
        membrane(inner, trailing, rng, inner_by, trailing_by, sag=0.10, holes=1)

    bone_now[-1] = "skull"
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
    for off in ((-1.6, 0, 0), (1.6, 0, 0), (0, 1.2, 1.0), (0, -1.3, 0.6)):
        ball(add(at, off), 1.5, "bone_old")


def paw(wrist, at, sx):
    """Long fingers fanned from the wrist, each with its knuckles and a hooked claw."""
    for yaw, reach in ((-38, 11), (-6, 13), (28, 12), (150, 7)):
        a = math.radians(yaw + 9 * sx)
        forward = (math.sin(a), 0.0, math.cos(a))
        knuckle = add(at, add(mul(forward, reach * 0.34), (0, 0.5, 0)))
        joint = add(at, add(mul(forward, reach * 0.72), (0, -0.5, 0)))
        end = add(at, add(mul(forward, reach), (0, -2.5, 0)))
        tube([wrist, knuckle], (1.5, 1.25), "bone_shade", 6)
        bone(knuckle, joint, 1.3, knob=1.2, bow=(0, 1.2, 0))
        bone(joint, end, 1.1, knob=1.15)
        spike(end, add(end, add(mul(forward, 3.2), (0, -2.4, 0))), 1.25, "claw", (0, 1.4, 0))


def skull(head, snout):
    """A lean head with heavy brows, swept horns and a jaw full of teeth."""
    forward = unit(sub(snout, head))
    up = unit(sub((0.0, 1.0, 0.0), mul(forward, forward[1])))
    right = cross(up, forward)
    size = math.dist(head, snout) / 22.0
    at = lambda f, u, r=0.0: add(head, add(add(mul(forward, f * size), mul(up, u * size)), mul(right, r * size)))
    ball_ = lambda p, radii, material="bone": ball(p, tuple(v * size for v in radii), material, forward)
    tube_ = lambda points, radii, material="bone", sides=8: tube(points, [v * size for v in radii], material, sides)
    horn = lambda a, b, r, bend: spike(a, b, r * size, "bone_old", mul(up, bend * size))

    ball_(at(-0.5, 1.8), (6.2, 5.6, 7.0))                                                   # braincase
    tube_(spline([at(3, 2), at(11, 1.0), at(18, 0.0), at(23, 0.3)], 5),
          [4.6 - 2.4 * i / 15 + (0.6 if i >= 13 else 0) for i in range(16)])                # snout
    ball_(at(23, 0.2), (2.8, 2.3, 2.6))
    tube_([at(3, 5.8), at(13, 3.2), at(21, 2.4)], (1.1, 1.4, 0.9), "bone_shade")            # ridge of the nose
    horn(at(20, 2), at(22, 6.2), 1.4, 0.4)
    tube_([at(1, 0.6), at(8, -1.3), at(19, -1.9)], (1.6, 1.4, 1.0), "dark", 6)              # open mouth
    for sx in (-1, 1):
        ball_(at(6, 2.6, sx * 4.4), (2.5, 2.0, 2.4), "dark")                                # eye socket
        tube_([at(0, 6.6, sx * 4.2), at(6, 5.4, sx * 5.2), at(11, 3.0, sx * 3.6)], (1.5, 1.9, 1.1))  # heavy brow
        tube_([at(10, 1.2, sx * 3.8), at(5, -1, sx * 5.4), at(-1, -0.5, sx * 5.0)], (1.1, 1.4, 1.3), "bone_shade")
        ball_(at(23.5, 1.6, sx * 1.5), (0.8, 0.7, 1.1), "dark")                             # nostril
        horn(at(-2, 5, sx * 3.6), at(-15, 10, sx * 6.5), 2.3, 3)                            # great horns
        horn(at(-4, 1.5, sx * 4.6), at(-13, 1.5, sx * 8.5), 1.7, 1.5)
        horn(at(1, 6.5, sx * 3.8), at(-3, 11, sx * 5), 1.2, 0.8)
        bone_now[-1] = "jaw"
        jaw = [at(-1, -1, sx * 5.0), at(0, -5.8, sx * 4.8), at(8, -6.8, sx * 3.5), at(16, -6.4, sx * 2.4), at(22, -5.4, sx * 1.1)]
        tube_(spline(jaw, 4), [2.1 - 1.0 * i / 16 for i in range(17)], "bone_shade")
        ball_(at(0, -5.4, sx * 4.9), (1.2, 2.3, 2.3))                                       # angle of the jaw
        spike(at(1, -7, sx * 4.8), at(-4, -10, sx * 6), 1.2 * size, "bone_old")
        for f, long in ((9, 1.8), (12, 2.0), (15, 2.1), (18, 2.0), (21, 3.6)):
            wide = sx * (3.9 - f * 0.11)
            spike(at(f + 1.5, -6.0, wide * 0.9), at(f + 1.6, -6.0 + long * 0.75, wide * 0.9), 0.65 * size, "bone")
        bone_now[-1] = "skull"
        for f, long in ((9, 1.8), (12, 2.0), (15, 2.1), (18, 2.0), (21, 3.6)):
            wide = sx * (3.9 - f * 0.11)
            spike(at(f, -1.1, wide), at(f + 0.5, -1.1 - long, wide), 0.75 * size, "bone")
    with on("jaw"):
        tube_([at(22, -5.4, -1.1), at(23.5, -5.2, 0), at(22, -5.4, 1.1)], (1.3, 1.5, 1.3), "bone_shade")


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
            shade = 0.66 + 0.68 * v
            if abs(middle(y, x) - 0.5) < 0.025:
                shade *= 0.75  # crack
            rows.append(max(0, min(255, int(shade * 255))))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))


# ---- the fire of Cast -------------------------------------------------------

def fire(snout, skull_at):
    """Tongues of flame from the mouth, forward and down."""
    rng = random.Random(3)
    forward = unit(add(unit(sub(snout, skull_at)), (0.0, -0.22, 0.0)))
    right = unit(cross((0.0, 1.0, 0.0), forward))
    up = cross(forward, right)
    mouth = add(snout, mul(forward, -2.0))
    with on("skull"):
        for i in range(40):
            reach = rng.uniform(14, 52)
            wide, high = rng.uniform(-1, 1), rng.uniform(-1, 1)
            end = add(mouth, add(mul(forward, reach), add(mul(right, wide * reach * 0.17), mul(up, high * reach * 0.15))))
            start = add(mouth, mul(forward, reach * rng.uniform(0.0, 0.35)))
            material = "fire_core" if reach < 30 else "fire" if i % 3 else "fire_edge"
            path = spline([start, add(mix(start, end, 0.55), mul(up, rng.uniform(-3, 4))), end], 5)
            thick = rng.uniform(2.4, 4.6) + reach / 17
            tube(path, [thick * math.sin(math.pi * (0.12 + 0.82 * k / (len(path) - 1))) for k in range(len(path))], material, 7)


HIDDEN = 0.001  # a scale of nothing makes a matrix the reader cannot invert
FIRE = {"fire_core": (1.0, 0.97, 0.62), "fire": (1.0, 0.72, 0.08), "fire_edge": (0.93, 0.36, 0.03)}
# how big the fire is in each frame of Cast, as in the game's dragon
FIRE_SIZE = [0, 0, 0, 0, 0, 0.2, 0.35, 0.6, 1.0, 1.0, 1.0, 0.95, 1.0, 0.45, 0.2]
# how far the mouth opens, in degrees, frame by frame
JAW = {"Stand": [4], "Walk": [4], "Die1": [10, 22, 30, 24], "Die2": [12, 18, 22, 20], "Attack1": [8, 24, 32, 14],
       "Attack2": [6, 14, 18, 12], "Attack3": [10, 20, 26, 22], "Stumble": [10, 22, 28, 16],
       "SlapGround": [14, 22, 26, 18, 8], "Cast": [4, 4, 6, 8, 12, 20, 26, 32, 36, 36, 36, 36, 34, 22, 10],
       "GetHit2": [10, 24, 10], "GetHit3": [10, 24, 10], "Fidget1": [4, 8, 14, 8, 4], "Fidget2": [4, 10, 18, 12, 4],
       "Fly": [10], "Land": [10], "DieInFlight": [14, 22, 28, 28, 24, 20, 14]}


# ---- glTF -------------------------------------------------------------------

def quaternion(angles):
    """The same turn as rig.rotation: roll, then pitch, then yaw."""
    p, y, r = (math.radians(a) / 2 for a in angles)

    def times(a, b):
        ax, ay, az, aw = a
        bx, by, bz, bw = b
        return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)

    return times((0, math.sin(y), 0, math.cos(y)), times((math.sin(p), 0, 0, math.cos(p)), (0, 0, math.sin(r), math.cos(r))))


def write_glb(path, rest, body, flames, motion):
    """body and flames: {material: triangles}; motion: action -> list of rig poses."""
    buffer = bytearray()
    views, accessors = [], []
    formats = {5126: "f", 5121: "B"}
    widths = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}

    def accessor(values, kind="VEC3", bounds=False, component=5126):
        offset = len(buffer)
        width = widths[kind]
        for v in values:
            buffer.extend(struct.pack(f"<{width}{formats[component]}", *v))
        buffer.extend(b"\0" * (-len(buffer) % 4))
        views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(buffer) - offset})
        a = {"bufferView": len(views) - 1, "componentType": component, "count": len(values), "type": kind}
        if bounds:
            a["min"] = [min(v[i] for v in values) for i in range(width)]
            a["max"] = [max(v[i] for v in values) for i in range(width)]
        accessors.append(a)
        return len(accessors) - 1

    scaled = lambda p: mul(p, 1 / PIXELS_PER_UNIT)
    materials = {**MATERIALS, **FIRE}

    def primitive(name, tris, skinned, origin=(0.0, 0.0, 0.0)):
        vertices = [v for t in tris for v in t]
        attributes = {"POSITION": accessor([scaled(sub(v[0], origin)) for v in vertices], bounds=True),
                      "NORMAL": accessor([unit(v[1]) for v in vertices]),
                      "TEXCOORD_0": accessor([v[2] for v in vertices], "VEC2")}
        if skinned:
            four = [(list(v[3]) + [(NODES[0], 0.0)] * 4)[:4] for v in vertices]
            attributes["JOINTS_0"] = accessor([[NODES.index(n) if w else 0 for n, w in f] for f in four], "VEC4", component=5121)
            attributes["WEIGHTS_0"] = accessor([[w for _, w in f] for f in four], "VEC4")
        return {"attributes": attributes, "material": list(materials).index(name)}

    # one node per joint of the rig, each at its offset from its parent; then the mesh and the fire
    nodes = []
    for name, (parent, _) in rig.NODES.items():
        offset = rest[name] if parent is None else sub(rest[name], rest[parent])
        nodes.append({"name": name, "translation": list(scaled(offset))})
    for index, (name, (parent, _)) in enumerate(rig.NODES.items()):
        if parent is not None:
            nodes[NODES.index(parent)].setdefault("children", []).append(index)
    inverse = [(1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, *scaled(mul(rest[n], -1)), 1) for n in NODES]

    meshes = [{"name": "dragon", "primitives": [primitive(n, t, True) for n, t in body.items() if t]},
              {"name": "fire", "primitives": [primitive(n, t, False, rest["skull"]) for n, t in flames.items() if t]}]
    nodes.append({"name": "dragon", "mesh": 0, "skin": 0})
    nodes.append({"name": "fire", "mesh": 1, "scale": [HIDDEN] * 3})
    fire_node = len(nodes) - 1
    nodes[NODES.index("skull")].setdefault("children", []).append(fire_node)

    animations = []
    for action, frames in motion.items():
        frames = [dict(pose) for pose in frames]
        jaw = JAW[action]
        for number, pose in enumerate(frames):
            pose["jaw"] = [jaw[number % len(jaw)], 0, 0]
        time = accessor([(float(t),) for t in range(len(frames))], "SCALAR", True)
        samplers, channels = [], []

        def track(node, path_, values, kind="VEC3"):
            samplers.append({"input": time, "output": accessor(values, kind), "interpolation": "LINEAR"})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": path_}})

        for index, name in enumerate(NODES):
            if any(name in pose for pose in frames):
                track(index, "rotation", [quaternion(pose.get(name, (0, 0, 0))) for pose in frames], "VEC4")
        track(0, "translation", [scaled(add(rest["hips"], pose.get("root", (0, 0, 0)))) for pose in frames])
        grown = FIRE_SIZE if action == "Cast" else [0]
        track(fire_node, "scale", [(max(grown[k % len(grown)], HIDDEN),) * 3 for k in range(len(frames))])
        animations.append({"name": action, "samplers": samplers, "channels": channels})

    skin = {"joints": list(range(len(NODES))), "inverseBindMatrices": accessor(inverse, "MAT4")}
    png = grime()
    views.append({"buffer": 0, "byteOffset": len(buffer), "byteLength": len(png)})
    buffer.extend(png)
    buffer.extend(b"\0" * (-len(buffer) % 4))

    gltf = {
        "asset": {"version": "2.0", "generator": "uo-anim skeletal dragon"},
        "scene": 0, "scenes": [{"nodes": [0, len(NODES)]}],
        "nodes": nodes, "meshes": meshes, "skins": [skin], "animations": animations,
        "images": [{"bufferView": len(views) - 1, "mimeType": "image/png"}],
        "textures": [{"source": 0}],
        "materials": [{"name": n, "pbrMetallicRoughness": {"baseColorFactor": [*c, 1.0], "metallicFactor": 0.0,
                                                           **({"baseColorTexture": {"index": 0}} if n in MATERIALS else {})}}
                      for n, c in materials.items()],
        "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(buffer)}],
    }
    text = json.dumps(gltf, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    with path.open("wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(buffer)))
        f.write(struct.pack("<II", len(text), 0x4E4F534A) + text)
        f.write(struct.pack("<II", len(buffer), 0x004E4942) + buffer)


def main():
    _, stand = poses.stands()
    rest = rig.rest_positions(stand)
    triangles.update({name: [] for name in FIRE})
    build({k: tuple(v) for k, v in stand.items()}, rest)
    body = {name: list(triangles[name]) for name in MATERIALS}
    fire(tuple(stand["snout"]), tuple(stand["skull"]))
    flames = {name: triangles[name] for name in FIRE}
    motion = json.loads((HERE / "motion.json").read_text())
    write_glb(HERE / "skeletal_dragon.glb", rest, body, flames, motion)
    print("Wrote skeletal_dragon.glb:", ", ".join(f"{k} {len(v)}" for k, v in motion.items()))


if __name__ == "__main__":
    main()
