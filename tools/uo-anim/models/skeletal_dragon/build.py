#!/usr/bin/env python3
"""Builds skeletal_dragon.glb: bones, skull and torn wings laid over the joints in joints.json.

The pose and proportions are the game's own dragon (see joints_stand.py); the look
follows a picture of the skeletal dragon wanted. Standard library only, and the
same input always gives the same file.
"""

import json
import math
import random
import struct
from pathlib import Path

HERE = Path(__file__).parent
PIXELS_PER_UNIT = 34.0  # joints are in UO pixels; uoanim draws one unit as this many

MATERIALS = {
    "bone": (0.87, 0.86, 0.78),
    "bone_shade": (0.72, 0.70, 0.62),
    "dark": (0.09, 0.08, 0.07),
    "claw": (0.52, 0.47, 0.38),
    "membrane": (0.66, 0.66, 0.61),
    "membrane_shade": (0.56, 0.56, 0.52),
}

triangles = {name: [] for name in MATERIALS}  # lists of ((p, n), (p, n), (p, n))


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
    for i, p in enumerate(path):
        axis = unit(sub(path[min(i + 1, len(path) - 1)], path[max(i - 1, 0)]))
        if side is None:
            side = unit(cross(axis, (0.0, 1.0, 0.0) if abs(axis[1]) < 0.9 else (1.0, 0.0, 0.0)))
        side = unit(sub(side, mul(axis, dot(side, axis))))
        up = cross(axis, side)
        ring = []
        for k in range(sides):
            a = 2 * math.pi * k / sides
            n = add(mul(side, math.cos(a)), mul(up, math.sin(a)))
            ring.append((add(p, mul(n, radii[i])), n))
        rings.append(ring)
    for r0, r1 in zip(rings, rings[1:]):
        for k in range(sides):
            a, b, c, d = r0[k], r0[(k + 1) % sides], r1[(k + 1) % sides], r1[k]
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
        return p, n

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
    """Skin stretched between two bone paths that meet at the wrist, ragged at the far side."""
    columns, rows = 14, 9
    a_len, b_len = length_of(edge_a), length_of(edge_b)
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
                pull += rng.uniform(0.0, 0.14)
            wrist, _ = along(edge_a, 0)
            row.append(mix(p, wrist, pull))
        grid.append(row)

    torn = set()
    for _ in range(holes):
        cj, ci = rng.randrange(2, columns - 2), rng.randrange(rows // 2, rows - 1)
        for dj, di in ((0, 0), (1, 0), (0, 1), (-1, 0), (1, 1)):
            if rng.random() < 0.7:
                torn.add((cj + dj, ci + di))

    for j in range(columns):
        for i in range(rows):
            if (j, i) in torn:
                continue
            a, b, c, d = grid[j][i], grid[j + 1][i], grid[j + 1][i + 1], grid[j][i + 1]
            material = "membrane_shade" if j % 5 == 0 else "membrane"
            for tri in ((a, b, c), (a, c, d)):
                n = unit(cross(sub(tri[1], tri[0]), sub(tri[2], tri[0])))
                triangles[material].append(tuple((p, n) for p in tri))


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
        tube([sub(p, mul(axis, size * 0.62)), add(p, mul(axis, size * 0.62))], (size * 0.95, size * 0.8), "bone")
        ball(p, (size * 1.05, size * 0.85, size * 0.6), "bone_shade" if index % 2 else "bone", axis)
        up = unit(sub((0.0, 1.0, 0.0), mul(axis, axis[1])))
        if size > 1.6:
            back = mul(axis, size * (0.9 if d > neck_end else 0.4))
            spike(add(p, mul(up, size * 0.5)), add(add(p, mul(up, size * 2.4)), back), size * 0.5, "bone_shade")
        d += size * 1.75
        index += 1
    tube(spine, [1.2] * len(spine), "bone_shade", 6)

    # Ribs and breastbone.
    chest = spline([lift(mid(j[n]), dy) for n, dy in zip(("neck_low", "shoulders", "back", "hips"), (3, 9, 10, 10))])
    chest_len = length_of(chest)
    sternum = []
    widths = [12, 16, 19, 20, 20, 19, 16, 12]
    drops = [22, 29, 33, 35, 34, 31, 25, 17]
    for i, (width, drop) in enumerate(zip(widths, drops)):
        top, _ = along(chest, 3 + chest_len * 0.72 * i / len(widths))
        low = (top[0], top[1] - drop, top[2] - 5)
        sternum.append(low)
        for sx in side.values():
            rib = spline([top,
                          (top[0] + sx * width * 0.8, top[1] - drop * 0.12, top[2] - 2),
                          (top[0] + sx * width, top[1] - drop * 0.52, top[2] - 5),
                          (top[0] + sx * width * 0.62, top[1] - drop * 0.9, top[2] - 6),
                          (top[0] + sx * 2.5, low[1], low[2])], 6)
            tube(rib if i < 6 else rib[:19], (2.1, 1.25), "bone", 6)
    tube(spline(sternum[:6]), (2.6, 1.6), "bone_shade")

    # Shoulder blades and pelvis.
    for sx in side.values():
        s = lift(mid(j["shoulders"]), 6)
        ball(add(s, (sx * 9, -3, -2)), (3.0, 10.0, 7.0), "bone_shade", (0.25 * sx, 0.3, 1.0))
        h = lift(mid(j["hips"]), 7)
        ball(add(h, (sx * 8, -3, 2)), (3.5, 8.0, 13.0), "bone", (0.25 * sx, -0.45, 1.0))
        ball(add(h, (sx * 9, -8, -7)), (2.6, 4.0, 9.0), "bone_shade", (0.2 * sx, -0.7, -0.6))

    # Legs.
    for tag, sx in side.items():
        root = add(lift(mid(j["shoulders"]), -6, 4), (sx * 9, 0, 0))
        shoulder = j["f_shoulder_l"] if tag == "l" else (-j["f_shoulder_l"][0], j["f_shoulder_l"][1], j["f_shoulder_l"][2])
        elbow, wrist, foot = j[f"f_elbow_{tag}"], j[f"f_wrist_{tag}"], j[f"f_foot_{tag}"]
        bone(root, shoulder, 2.6, "bone_shade")
        bone(shoulder, elbow, 4.0)
        for off in (-1.9, 1.9):
            bone(add(elbow, (off, 0, 0)), add(wrist, (off, 0, 0)), 2.2, knob=1.15)
        bone(wrist, foot, 3.0, knob=1.15)
        paw(foot, sx)

        h = lift(mid(j["hips"]), -2)
        hip = add(h, (sx * 12, -2, 2))
        knee = j["h_knee_l"] if tag == "l" else (-j["h_knee_l"][0] - 4, j["h_knee_l"][1] - 3, j["h_knee_l"][2] + 6)
        ankle, hind = j[f"h_ankle_{tag}"], j[f"h_foot_{tag}"]
        bone(h, hip, 3.0, "bone_shade")
        bone(hip, knee, 4.5, bow=(sx * 1.5, 0, 1.5))
        for off in (-2.0, 2.0):
            bone(add(knee, (off, 0, 0)), add(ankle, (off * 0.7, 0, 0)), 2.3, knob=1.15)
        bone(ankle, hind, 3.0, knob=1.15)
        paw(hind, sx)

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


def paw(at, sx):
    for yaw, reach in ((-38, 13), (0, 15), (38, 13), (180, 7)):
        a = math.radians(yaw + 10 * sx)
        forward = (math.sin(a), 0.0, math.cos(a))
        knuckle = add(at, add(mul(forward, reach * 0.55), (0, -1.5, 0)))
        end = add(at, add(mul(forward, reach), (0, -4.5, 0)))
        bone(at, knuckle, 1.9, knob=1.1)
        bone(knuckle, end, 1.5, knob=1.15)
        spike(end, add(end, add(mul(forward, 4.5), (0, -2.5, 0))), 1.5, "claw", (0, 1.2, 0))


def skull(head, snout):
    forward = unit(sub(snout, head))
    up = unit(sub((0.0, 1.0, 0.0), mul(forward, forward[1])))
    right = cross(up, forward)
    at = lambda f, u, r=0.0: add(head, add(add(mul(forward, f * 1.08), mul(up, u * 1.12)), mul(right, r * 1.12)))

    ball(at(0, 2), (9.5, 8.2, 10.0), "bone", forward)
    tube([at(4, 2), at(14, 0.5), at(24, 0)], [6.0, 4.4, 3.2], "bone")
    ball(at(24.5, 0), (3.8, 3.0, 3.6), "bone", forward)
    for sx in (-1, 1):
        ball(at(6.5, 3.2, sx * 6.0), 3.0, "dark")                     # eye socket
        tube([at(3, 6.5, sx * 6.2), at(10, 5.5, sx * 5.0)], (2.0, 1.4), "bone")  # brow
        ball(at(26, 1.6, sx * 1.9), 1.2, "dark")                      # nostril
        spike(at(-4, 5, sx * 5.5), at(-20, 11, sx * 10), 2.8, "bone_shade", mul(up, 3))
        spike(at(-6, 0, sx * 6.5), at(-19, -1, sx * 12), 2.0, "bone_shade")
        tube([at(-2, -4, sx * 6.0), at(9, -8, sx * 4.2), at(22, -6.5, sx * 2.0)], (2.4, 1.5), "bone_shade")  # jaw
        for f in (10, 14, 18, 22):
            spike(at(f, -1.8, sx * (5.0 - f * 0.12)), at(f, -5.2, sx * (5.0 - f * 0.12)), 0.9, "bone")
    tube([at(22, -6.5, -2.0), at(23.5, -6.5, 0), at(22, -6.5, 2.0)], (1.5, 1.5), "bone_shade")


# ---- glTF ------------------------------------------------------------------

def write_glb(path):
    buffer = bytearray()
    views, accessors, primitives = [], [], []

    def accessor(values, bounds):
        offset = len(buffer)
        for v in values:
            buffer.extend(struct.pack("<3f", *v))
        views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(buffer) - offset})
        a = {"bufferView": len(views) - 1, "componentType": 5126, "count": len(values), "type": "VEC3"}
        if bounds:
            a["min"] = [min(v[i] for v in values) for i in range(3)]
            a["max"] = [max(v[i] for v in values) for i in range(3)]
        accessors.append(a)
        return len(accessors) - 1

    for index, (name, tris) in enumerate(triangles.items()):
        positions = [mul(p, 1 / PIXELS_PER_UNIT) for t in tris for p, _ in t]
        normals = [unit(n) for t in tris for _, n in t]
        primitives.append({"attributes": {"POSITION": accessor(positions, True), "NORMAL": accessor(normals, False)},
                           "material": index})

    gltf = {
        "asset": {"version": "2.0", "generator": "uo-anim skeletal dragon"},
        "scene": 0, "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "SkeletalDragon", "mesh": 0}],
        "meshes": [{"name": "SkeletalDragon", "primitives": primitives}],
        "materials": [{"name": n, "pbrMetallicRoughness": {"baseColorFactor": [*c, 1.0]}} for n, c in MATERIALS.items()],
        "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(buffer)}],
    }
    text = json.dumps(gltf, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    with path.open("wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(buffer)))
        f.write(struct.pack("<II", len(text), 0x4E4F534A) + text)
        f.write(struct.pack("<II", len(buffer), 0x004E4942) + buffer)


def main():
    build({k: tuple(v) for k, v in json.loads((HERE / "joints.json").read_text()).items()})
    write_glb(HERE / "skeletal_dragon.glb")
    print("Wrote skeletal_dragon.glb,", sum(len(t) for t in triangles.values()), "triangles")


if __name__ == "__main__":
    main()
