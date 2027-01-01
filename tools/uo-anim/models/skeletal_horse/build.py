#!/usr/bin/env python3
"""Models the skeletal horse: a horse skeleton hung on the joints of rig.py.

The bones, skull, mane and tail are modelled on the Stand pose, over the game's
horse, so that the silhouette, the size and the saddle are the ones a rider
expects. fitted.json has the joints, and motion.json the angles in every frame of
every action (both written by fit.py); pipeline/families/horse.json hands them to
the pipeline. Standard library only, and the same input always gives the same file.
"""

import json
import math
import random
import struct
import zlib
from contextlib import contextmanager
from pathlib import Path

import rig

HERE = Path(__file__).parent
PIXELS_PER_UNIT = 34.0  # joints are in UO pixels; uoanim draws one unit as this many

MATERIALS = {
    "bone": (0.90, 0.89, 0.82),
    "bone_shade": (0.66, 0.66, 0.60),
    "bone_old": (0.47, 0.47, 0.43),
    "dark": (0.105, 0.10, 0.09),
    "inner": (0.27, 0.27, 0.245),
    "hair": (0.13, 0.125, 0.13),
    "hair_light": (0.235, 0.23, 0.23),
    "tail": (0.30, 0.29, 0.28),
}

triangles = {name: [] for name in MATERIALS}  # lists of three (position, normal, uv, ((node, weight), ...))
NODES = list(rig.NODES)
bone_now = ["hips"]  # the node that what is being modelled hangs from


@contextmanager
def on(node):
    bone_now.append(node)
    yield
    bone_now.pop()


def hang(node):
    """The weights of a part: a node's name, or ((name, weight), ...) already."""
    return node if isinstance(node, tuple) else ((node, 1.0),)


def neck_weights(p):
    """What a point of the neck hangs from: the joint of the fitted chain it is beside, blended
    where two meet, so that the neck and its mane bend together without opening."""
    joints = json.loads((HERE / "fitted.json").read_text())["joints"]
    chain = [joints[n] for n in ("neck0", "neck1", "neck2", "skull")]
    best, done = None, 0.0
    for a, b in zip(chain, chain[1:]):
        ay, az, by, bz = a[1], a[2], b[1], b[2]
        length = math.hypot(by - ay, bz - az)
        t = max(0.0, min(1.0, ((p[1] - ay) * (by - ay) + (p[2] - az) * (bz - az)) / length ** 2))
        away = math.hypot(p[1] - ay - t * (by - ay), p[2] - az - t * (bz - az))
        if best is None or away < best[0]:
            best = (away, done + t * length)
        done += length
    s, ends, reach = best[1], [], 0.0
    for a, b in zip(chain, chain[1:]):
        reach += math.hypot(b[1] - a[1], b[2] - a[2])
        ends.append(reach)
    ease = lambda at: max(0.0, min(1.0, (s - at + 4.0) / 8.0))
    first, second = ease(ends[0]), ease(ends[1])
    chest = max(0.0, min(1.0, (21.0 - p[2]) / 5.0))  # the foot of the neck stays with the chest
    weights = (("chest", chest), ("neck0", (1 - chest) * (1 - first)),
               ("neck1", (1 - chest) * first * (1 - second)), ("neck2", (1 - chest) * first * second))
    return tuple((n, w) for n, w in weights if w > 0.001)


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
        hung = hang(nodes[i] if nodes else bone_now[-1])
        for k in range(sides + 1):  # the last repeats the first, so the texture wraps
            a = 2 * math.pi * k / sides
            n = add(mul(side, math.cos(a)), mul(up, math.sin(a)))
            ring.append((add(p, mul(n, radii[i])), n, (0.6 * k / sides, run / 30), hung))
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
    hung = hang(bone_now[-1])

    def point(i, j):
        t, f = math.pi * i / lat, 2 * math.pi * j / lon
        local = (math.sin(t) * math.cos(f), math.sin(t) * math.sin(f), math.cos(t))
        p = add(centre, add(add(mul(u, local[0] * radii[0]), mul(v, local[1] * radii[1])), mul(w, local[2] * radii[2])))
        n = unit(add(add(mul(u, local[0] / radii[0]), mul(v, local[1] / radii[1])), mul(w, local[2] / radii[2])))
        return p, n, (j / lon * radii[0] / 4, i / lat * radii[2] / 4), hung

    for i in range(lat):
        for j in range(lon):
            a, b, c, d = point(i, j), point(i + 1, j), point(i + 1, j + 1), point(i, j + 1)
            triangles[material] += [(a, b, c), (a, c, d)]


def spike(base, tip, radius, material="bone_shade", bend=(0.0, 0.0, 0.0)):
    path = spline([base, add(mix(base, tip, 0.55), bend), tip], 4)
    tube(path, [radius * (1 - i / (len(path) - 1)) + 0.15 for i in range(len(path))], material, 6)


def bone(a, b, radius, material="bone", knob=1.35, bow=(0.0, 0.0, 0.0), ends=(True, True)):
    """A long bone: a waisted shaft with a knob at each end."""
    path = spline([a, add(mix(a, b, 0.5), bow), b], 6)
    n = len(path) - 1
    tube(path, [radius * (0.85 + 0.35 * abs(2 * i / n - 1) ** 3) for i in range(n + 1)], material)
    for end, wanted in zip((a, b), ends):
        if wanted:
            ball(end, radius * knob, material)


# ---- the horse --------------------------------------------------------------
# A horse's skeleton, bone by bone, placed in UO pixels over the reference picture
# (which shows it at game size, facing down and left). Where a point comes from the
# picture, its height and depth were worked out for the side of the body it is on.

RIB_Z = (23.0, 18.5, 14.0, 9.5, 5.0, 0.5, -4.0)  # where each pair of ribs leaves the spine
RIB_TOP = (48.0, 50.0, 50.5, 49.8, 49.5, 50.0, 50.8)
RIB_WIDTH = (6.0, 8.5, 10.0, 10.8, 10.8, 10.0, 8.6)  # how far each bulges to the side
RIB_LOW = (33.0, 29.0, 27.0, 27.5, 29.5, 32.0, 36.0)  # the height of its lower end


def joint(p, r, material="bone"):
    ball(p, r, material)


def shaft(points, radius, material="bone", nodes=None):
    """A thin bone through the points."""
    path = spline(points, 6)
    tube(path, [radius] * len(path), material, 6,
         None if nodes is None else [nodes(p) for p in path])


def walk_spine(points, nodes, step, each):
    """Calls each(position, direction, node, fraction) every `step` along the polyline."""
    total = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
    done, at = 0.0, step / 2
    for i, (a, b) in enumerate(zip(points, points[1:])):
        length = math.dist(a, b)
        while at <= done + length:
            t = (at - done) / length
            each(mix(a, b, t), unit(sub(b, a)), nodes[i + (t > 0.5)], at / total)
            at += step
        done += length


def at_node(node, shape, *args):
    with on(node):
        shape(*args)


def backbone():
    neck = spline([(0, 70, 35), (0, 63, 30), (0, 55.5, 26), (0, 48, 25.5), (0, 47, 21)], 8)
    shaft(neck, 2.0, "bone_old", neck_weights)
    # seven big blocks, each apart from the next
    for i, (p, size) in enumerate((((0, 68.5, 34), 2.0), ((0, 64, 30.5), 2.3), ((0, 59.5, 28), 2.5),
                                   ((0, 55, 26), 2.6), ((0, 50.5, 25.5), 2.6), ((0, 46.5, 23.5), 2.5))):
        axis = unit(sub((0, 63, 30), (0, 70, 35)) if i < 2 else (0, -1.0, -0.15 if i < 5 else -0.9))
        with on(neck_weights(p)):
            ball(p, (size * 1.5, size * 1.35, size * 1.05), "bone" if i % 2 == 0 else "bone_shade", axis)
            ball(add(p, (0, -size * 1.0, size * 1.6)), size * 0.85, "bone_shade")
            for sx in (-1, 1):  # the side processes
                spike(p, add(p, (sx * size * 1.5, -1.4, 0.6)), 1.2, "bone_shade")

    node_of = lambda p: "chest" if p[2] > 9 else "back" if p[2] > -7 else "hips"
    back = spline([(0, 47, 21), (0, 50, 14), (0, 50, 8), (0, 49.5, 3), (0, 50.5, -4), (0, 51.5, -10), (0, 52.5, -16), (0, 51, -22), (0, 48, -26)], 8)
    shaft(back, 1.8, "bone", node_of)
    for z, y, tall in ((18, 49, 2.5), (14.5, 50, 4.6), (11, 50.5, 4.2), (7.5, 50, 2.6), (4, 49.6, 1.8),
                       (0.5, 50, 1.6), (-3, 50.4, 1.6), (-6.5, 51, 1.6), (-10, 51.5, 1.4)):
        with on(node_of((0, y, z))):
            spike((0, y, z), (0, y + tall, z - 1.2), 1.6, "bone")
            ball((0, y - 0.4, z), (1.7, 1.3, 1.1), "bone_shade")
    with on("hips"):  # the side processes of the loin, between the last rib and the hip
        for z, y, reach in ((-7.5, 50.5, 7.0), (-11.0, 51, 5.5)):
            for sx in (-1, 1):
                shaft([(sx * 1.5, y, z), (sx * reach, y - 2.2, z - 0.8)], 0.9, "bone_shade")


def rib_path(i, sx, slant=5.0):
    z, top, width, low = RIB_Z[i], RIB_TOP[i], RIB_WIDTH[i], RIB_LOW[i]
    height = top - low
    return spline([(sx * 1.0, top - 0.5, z), (sx * width * 0.74, top - height * 0.14, z - slant * 0.2),
                   (sx * width, top - height * 0.46, z - slant * 0.5), (sx * width * 0.82, top - height * 0.80, z - slant * 0.85),
                   (sx * width * 0.30, low, z - slant)], 8)


def sheet(curves, nodes, material):
    """A surface lofted through curves of equal length, seen from either side."""
    for (a, na), (b, nb) in zip(zip(curves, nodes), zip(curves[1:], nodes[1:])):
        for k in range(len(a) - 1):
            quad = [(a[k], na), (a[k + 1], na), (b[k + 1], nb), (b[k], nb)]
            normal = unit(cross(sub(b[k], a[k]), sub(a[k + 1], a[k])))
            if normal[0] * a[k][0] < 0:
                normal = mul(normal, -1)
            v = [(p, normal, (k / 30, p[2] / 30), ((node, 1.0),)) for p, node in quad]
            triangles[material] += [(v[0], v[1], v[2]), (v[0], v[2], v[3])]


def ribs():
    node_of = ["chest" if z > 9 else "back" if z > -2 else "hips" for z in RIB_Z]
    for sx in (-1, 1):
        paths = [rib_path(i, sx) for i in range(len(RIB_Z))]
        for i, path in enumerate(paths):
            with on(node_of[i]):
                tube(path, [1.15 - 0.3 * k / (len(path) - 1) for k in range(len(path))],
                     "bone" if sx > 0 else "bone_shade", 8)
        # the shade inside the chest, just under the ribs, which is what they stand out against
        inside = [[(p[0] * 0.86, p[1], p[2]) for p in path] for path in paths]
        front = [add(p, (0, 0, 2.0)) for p in inside[0]]
        back = [add(p, (0, 0, -1.5)) for p in inside[-1]]
        sheet([front] + inside + [back], [node_of[0]] + node_of + [node_of[-1]], "inner")
    with on("chest"):  # closes the front of the chest, between the shoulders
        ball((0, 39.5, 24.5), (4.4, 8.8, 5.6), "inner", (0, -0.25, 1.0), 10, 12)
    # breastbone and the arch where the last ribs meet it
    keel = [(0, 47, 27.5), (0, 39, 30.0), (0, 32, 26), (0, 28.5, 15), (0, 29, 10)]
    shaft(keel, 1.6, "bone", lambda p: "chest" if p[2] > 9 else "back")
    with on("back"):  # the arch the last ribs hang from, rising to the flank
        for sx in (-1, 1):
            shaft([(sx * 2, 28, 10), (sx * 5, 28.5, 4), (sx * 7, 30.5, -2), (sx * 7, 34, -7.5)], 0.9, "bone_shade")


def skull():
    with on("skull"):
        poll, muzzle = (0, 73.5, 37.5), (0, 63, 55.5)
        forward = unit(sub(muzzle, poll))
        up = unit(sub((0.0, 1.0, 0.0), mul(forward, forward[1])))
        at = lambda f, u, r=0.0: add(poll, add(add(mul(forward, f), mul(up, u)), (r, 0, 0)))
        ball(at(3.2, -0.4), (3.9, 3.7, 4.4), "bone", forward)                      # braincase and forehead
        face = spline([at(4.5, 0.4), at(9, -0.3), at(14, -0.6), at(19, -0.6)], 5)
        tube(face, [3.5 - 1.9 * i / 15 for i in range(16)], "bone", 10)            # the long face
        ball(at(20, -0.9), (2.0, 1.6, 1.8), "bone", forward)                       # the tip, over the teeth
        for sx in (-1, 1):
            # the orbit: a dark hole ringed by bone, high and far back
            ball(at(6.4, 1.4, sx * 3.2), (1.6, 1.7, 1.8), "dark", forward)
            shaft([at(3.8, 2.2, sx * 3.0), at(6.4, 3.0, sx * 3.9), at(8.8, 1.6, sx * 3.0)], 0.85, "bone")
            shaft([at(3.8, -1.0, sx * 3.4), at(6.6, -1.9, sx * 4.1), at(10, -1.0, sx * 2.6)], 0.8, "bone")
            ball(at(17.6, 0.3, sx * 1.4), (0.7, 0.7, 1.7), "dark", forward)        # the nasal opening
            spike(at(1.0, 2.4, sx * 2.6), at(-0.4, 9.2, sx * 4.2), 1.5, "bone")  # ear
            shaft([at(8, -2.4, sx * 2.6), at(13, -2.3, sx * 1.8), at(18, -2.3, sx * 1.2)], 0.65, "bone_old")  # teeth
    with on("jaw"):
        for sx in (-1, 1):
            # the lower jaw: a deep round angle under the eye, thin toward the chin
            shaft([at(3.0, -2.6, sx * 3.4), at(2.4, -6.4, sx * 3.4), at(6, -7.6, sx * 2.8), at(11, -5.8, sx * 1.8),
                   at(18.6, -4.4, sx * 1.0)], 1.25, "bone_shade")
            ball(at(4.2, -5.8, sx * 3.1), (0.8, 2.2, 2.4), "bone_shade", forward)
        ball(at(18.8, -4.2), (1.3, 0.9, 1.4), "bone_shade", forward)
    with on("skull"):
        shaft([at(6, -3.8), at(12, -3.6), at(17, -3.2)], 1.0, "dark")


def hair():
    rng = random.Random(200)
    mane = spline([(0, 76, 35), (0, 74, 29), (0, 70, 24), (0, 65, 20), (0, 60, 17.5), (0, 55.5, 15), (0, 53, 11)], 8)
    neck = spline([(0, 71, 34), (0, 66, 29), (0, 61, 25.5), (0, 56, 23), (0, 51, 20), (0, 50, 15)], 8)
    under = [neck[round(i * (len(neck) - 1) / (len(mane) - 1))] for i in range(len(mane))]
    held = [neck_weights(p) for p in under]
    for i, (a, b) in enumerate(zip(mane, mane[1:])):
        tube([a, b], (1.5, 1.5), "hair", 6, [held[i], held[i + 1]])
    low = [mix(p, q, 0.75) for p, q in zip(mane, under)]
    for i, ((a, b), (c, d)) in enumerate(zip(zip(mane, mane[1:]), zip(low, low[1:]))):
        corners = {a: held[i], b: held[i + 1], c: held[i], d: held[i + 1]}
        for tri in ((a, b, d), (a, d, c)):
            for side in ((1.0, 0.2, 0.0), (-1.0, 0.2, 0.0)):
                triangles["hair"].append(tuple((p, unit(side), (k / 3, i / 8), corners[p]) for k, p in enumerate(tri)))
    for i in range(1, len(mane), 2):
        p = mane[i]
        sx = 1 if (i // 2) % 2 else -1
        reach = rng.uniform(5.0, 10.0) * (1.0 - 0.4 * i / len(mane))
        path = spline([p, add(p, (sx * 1.2, -reach * 0.5, -rng.uniform(0.4, 1.4))),
                       add(p, (sx * 1.8, -reach, -rng.uniform(1.0, 2.6)))], 4)
        with on(held[i]):
            tube(path, [1.0 - 0.6 * n / (len(path) - 1) for n in range(len(path))],
                 "hair_light" if i % 6 == 1 else "hair", 5)
    with on("skull"):  # forelock
        shaft([(0, 76, 37), (0.6, 76.5, 40), (1.4, 74.5, 43)], 0.6, "hair")


def tail():
    dock = spline([(0, 50, -23), (0, 50.5, -27.5), (0, 47, -30.5), (0, 41, -32), (0, 33, -33)], 6)
    nodes_of = lambda p: "tail0" if p[1] > 46 else "tail1" if p[1] > 36 else "tail2"
    # the round body of the hair, as full as the original's
    body = spline([(0, 49.5, -24), (0, 48.5, -28), (0, 43, -30), (0, 35, -30.5), (0, 26, -30.5), (0, 17, -30)], 6)
    thick = lambda f: 2.2 + 2.2 * math.sin(math.pi * min(1.0, f * 1.25)) ** 0.8 if f < 0.4 else 4.4 - 2.9 * (f - 0.4) / 0.6
    tube(body, [thick(i / (len(body) - 1)) for i in range(len(body))], "tail", 10, [nodes_of(p) for p in body])
    rng = random.Random(201)
    for n in range(11):  # locks over it, so that it is hair and not a sausage
        start = 2 + (n * 5) % 12
        a = 2 * math.pi * ((n * 4) % 11) / 11
        strand, hung = [], []
        for i in range(start, min(len(body), start + 16 + n % 3 * 3), 3):
            f = i / (len(body) - 1)
            strand.append(add(body[i], (math.cos(a) * thick(f) * 0.9, rng.uniform(-0.6, 0.6), math.sin(a) * thick(f) * 0.9)))
            hung.append(nodes_of(body[i]))
        strand.append(add(strand[-1], (0, -rng.uniform(3.0, 7.0), rng.uniform(-1.0, 1.0))))
        hung.append(hung[-1])
        tube(strand, [1.0 - 0.55 * i / (len(strand) - 1) for i in range(len(strand))],
             "hair_light" if n % 3 == 1 else "hair", 5, hung)
    walk_spine(dock[:8], [nodes_of(p) for p in dock[:8]], 2.6,
               lambda p, d, node, f: at_node(node, ball, p, (1.5 - 0.6 * f, 1.5 - 0.6 * f, 1.0), "bone", d))


def limbs(j):
    with on("hips"):  # the shade inside the hips, which the pelvis and thigh bones stand out against
        ball((0, 45.0, -18.0), (3.6, 6.0, 9.0), "inner", (0, -0.15, 1.0), 10, 12)
    for s, sx in rig.SIDES:
        shoulder, elbow = j[f"f_shoulder_{s}"], j[f"f_elbow_{s}"]
        knee, fetlock, hoof = j[f"f_knee_{s}"], j[f"f_fetlock_{s}"], j[f"f_hoof_{s}"]
        with on("chest"):  # shoulder blade: a narrow triangle with a ridge, not a plate
            front, rear, point = (sx * 3.6, 54.0, 21.5), (sx * 4.2, 53.0, 16.0), add(shoulder, (0, 1.0, -1.0))
            shaft([point, mix(point, front, 0.5), front], 1.3, "bone")
            shaft([point, add(mix(point, rear, 0.5), (sx * 1.0, 0, 0)), rear], 1.2, "bone_shade")
            shaft([front, add(mix(front, rear, 0.5), (0, 1.0, 0)), rear], 1.1, "bone_shade")
            shaft([point, mix(mix(front, rear, 0.5), point, 0.45), mix(front, rear, 0.5)], 1.3, "bone")
            ball(mix(mix(front, rear, 0.5), point, 0.3), (0.9, 2.4, 2.4), "bone_old")
        with on(f"f_shoulder_{s}"):
            ball(shoulder, 2.6, "bone")
            bone(shoulder, elbow, 2.4, "bone", 1.25)
        with on(f"f_elbow_{s}"):
            spike(elbow, add(elbow, (0, 3.2, -4.2)), 1.8, "bone")                # point of the elbow
            bone(elbow, knee, 2.25, "bone", 1.3, ends=(True, False))
            bone(add(elbow, (0, -1.0, -1.6)), mix(elbow, knee, 0.55), 1.2, "bone_old", ends=(False, False))
        with on(f"f_knee_{s}"):
            ball(add(knee, (0, 0.6, 0.4)), (2.9, 3.0, 3.0), "bone")               # the knee
            ball(add(knee, (0, -1.6, -0.6)), 2.0, "bone_shade")
            bone(knee, fetlock, 1.85, "bone", 1.3, ends=(False, False))
        with on(f"f_fetlock_{s}"):
            ball(fetlock, 2.7, "bone_shade")
            bone(fetlock, add(hoof, (0, 0.8, -0.6)), 1.85, "bone", ends=(False, False))
        with on(f"f_hoof_{s}"):
            ball(add(hoof, (0, -0.5, 0.4)), (3.1, 2.3, 3.5), "bone")

        hip, stifle = j[f"h_hip_{s}"], j[f"h_stifle_{s}"]
        hock, fetlock, hoof = j[f"h_hock_{s}"], j[f"h_fetlock_{s}"], j[f"h_hoof_{s}"]
        with on("hips"):  # pelvis: the three points of the hip bone, open in between
            sacrum, point, seat = (sx * 1.2, 52.0, -13.0), (sx * 7.6, 47.5, -10.5), (sx * 4.6, 43.5, -26.0)
            shaft([sacrum, (sx * 4.8, 50.2, -10.5), point], 1.9, "bone")
            shaft([point, (sx * 6.8, 45.0, -14.0), hip], 2.1, "bone")
            shaft([hip, (sx * 5.6, 42.0, -23.0), seat], 2.2, "bone_shade")
            shaft([seat, (sx * 6.0, 50.0, -21.0), sacrum], 1.4, "bone_shade")
            ball(point, 2.0, "bone")
            wing = mix(mix(sacrum, point, 0.55), hip, 0.3)                      # the broad wing of the hip bone
            ball(wing, (1.0, 1.8, 2.0), "bone_shade", unit(sub(point, sacrum)))
            ball(hip, 2.6, "bone")
            ball(seat, 2.3, "bone")
        with on(f"h_hip_{s}"):
            bone(hip, stifle, 3.0, "bone", 1.25)
        with on(f"h_stifle_{s}"):
            ball(add(stifle, (0, 0, 1.8)), 2.2, "bone")                            # kneecap
            bone(stifle, hock, 2.3, "bone", 1.3)
            # the fibula and the great tendon behind it, which give the leg its body
            shaft([add(stifle, (sx * 0.6, -1.0, -5.0)), add(mix(stifle, hock, 0.45), (sx * 0.6, 0, -5.4)),
                   add(hock, (0, 4.4, -3.4))], 1.15, "bone_old")
        with on(f"h_hock_{s}"):
            spike(hock, add(hock, (0, 4.4, -3.4)), 2.4, "bone")                  # point of the hock
            ball(add(hock, (0, -1.3, 0.3)), 2.3, "bone_shade")
            bone(hock, fetlock, 1.9, "bone", ends=(False, False))
        with on(f"h_fetlock_{s}"):
            ball(fetlock, 2.7, "bone_shade")
            bone(fetlock, add(hoof, (0, 0.8, -0.6)), 1.85, "bone", ends=(False, False))
        with on(f"h_hoof_{s}"):
            ball(add(hoof, (0, -0.5, 0.4)), (3.1, 2.3, 3.5), "bone")


def grime(size=128):
    """A tileable PNG of blotches, pits and cracks, laid over every bone: the game's
    creatures are painted, so the colour changes from pixel to pixel more than the light."""
    rng = random.Random(11)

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

    broad, middle, speck = noise(5), noise(16), noise(40)
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            v = 0.34 * broad(x, y) + 0.30 * middle(x, y) + 0.36 * speck(x, y)
            shade = 0.62 + 0.80 * v
            if abs(middle(y, x) - 0.5) < 0.02:
                shade *= 0.80  # crack
            rows.extend(max(0, min(255, int(shade * k * 255))) for k in (1.0, 0.995, 0.975))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))


def quaternion(angles):
    """The same turn as rig.rotation: roll, then pitch, then yaw."""
    p, y, r = (math.radians(a) / 2 for a in angles)

    def times(a, b):
        ax, ay, az, aw = a
        bx, by, bz, bw = b
        return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)

    return times((0, math.sin(y), 0, math.cos(y)), times((math.sin(p), 0, 0, math.cos(p)), (0, 0, math.sin(r), math.cos(r))))


# The game's horses are darker toward the ground; the renderer's own shadow does most of it.
SHADES = ()  # below this height, the colour is this much


def shaded(body):
    """{(material, how dark): triangles}, by the height of each triangle in the standing horse."""
    parts = {}
    for name, tris in body.items():
        for t in tris:
            height = sum(v[0][1] for v in t) / 3
            factor = 1.0 if name in ("hair", "hair_light", "tail", "dark") else next((f for top, f in SHADES if height < top), 1.0)
            parts.setdefault((name, factor), []).append(t)
    return parts


def write_glb(path, rest, body):
    """The model standing, with its skeleton and no movements: pipeline/run.py gives it those. body: {material: triangles}."""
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

    def primitive(name, tris):
        vertices = [v for t in tris for v in t]
        attributes = {"POSITION": accessor([scaled(v[0]) for v in vertices], bounds=True),
                      "NORMAL": accessor([unit(v[1]) for v in vertices]),
                      "TEXCOORD_0": accessor([v[2] for v in vertices], "VEC2")}
        four = [(list(v[3]) + [(NODES[0], 0.0)] * 4)[:4] for v in vertices]
        attributes["JOINTS_0"] = accessor([[NODES.index(n) if w else 0 for n, w in f] for f in four], "VEC4", component=5121)
        attributes["WEIGHTS_0"] = accessor([[w for _, w in f] for f in four], "VEC4")
        return {"attributes": attributes, "material": names.index(name)}

    nodes = []
    for name, (parent, _) in rig.NODES.items():
        offset = rest[name] if parent is None else sub(rest[name], rest[parent])
        nodes.append({"name": name, "translation": list(scaled(offset))})
    for index, (name, (parent, _)) in enumerate(rig.NODES.items()):
        if parent is not None:
            nodes[NODES.index(parent)].setdefault("children", []).append(index)
    inverse = [(1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, *scaled(mul(rest[n], -1)), 1) for n in NODES]

    parts = shaded(body)
    names = list(parts)
    meshes = [{"name": "horse", "primitives": [primitive(n, t) for n, t in parts.items()]}]
    nodes.append({"name": "horse", "mesh": 0, "skin": 0})

    skin = {"joints": list(range(len(NODES))), "inverseBindMatrices": accessor(inverse, "MAT4")}
    png = grime()
    views.append({"buffer": 0, "byteOffset": len(buffer), "byteLength": len(png)})
    buffer.extend(png)
    buffer.extend(b"\0" * (-len(buffer) % 4))

    gltf = {
        "asset": {"version": "2.0", "generator": "uo-anim skeletal horse"},
        "scene": 0, "scenes": [{"nodes": [0, len(NODES)]}],
        "nodes": nodes, "meshes": meshes, "skins": [skin],
        "images": [{"bufferView": len(views) - 1, "mimeType": "image/png"}],
        "textures": [{"source": 0}],
        "materials": [{"name": f"{n}{round(f * 100)}", "pbrMetallicRoughness": {
            "baseColorFactor": [*(c * f for c in MATERIALS[n]), 1.0], "metallicFactor": 0.0,
            "baseColorTexture": {"index": 0}}} for n, f in names],
        "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(buffer)}],
    }
    text = json.dumps(gltf, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    with path.open("wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(buffer)))
        f.write(struct.pack("<II", len(text), 0x4E4F534A) + text)
        f.write(struct.pack("<II", len(buffer), 0x004E4942) + buffer)


def model(folder):
    """Writes model.glb and marks.json, which is what pipeline/run.py takes from a creature."""
    joints = json.loads((HERE / "fitted.json").read_text())["joints"]
    rest = rig.rest_positions(joints)
    backbone()
    ribs()
    skull()
    hair()
    tail()
    limbs(rest)
    write_glb(folder / "model.glb", rest, triangles)
    (folder / "marks.json").write_text(json.dumps(joints) + "\n")
