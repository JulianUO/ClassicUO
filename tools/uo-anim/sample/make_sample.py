#!/usr/bin/env python3
"""Writes sample.glb: a blocky skinned figure made from scratch, to try the baker with.

Meshes: Body, Shirt (a wearable over the torso) and Sword (right hand).
Clips: walk (with root travel) and die (falls backwards).
Standard library only.
"""

import json
import math
import struct
from pathlib import Path

JOINTS = [  # name, parent, position in the bind pose (metres, y up, facing +z)
    ("hips", None, (0.0, 0.92, 0.0)),
    ("chest", 0, (0.0, 1.20, 0.0)),
    ("head", 1, (0.0, 1.55, 0.0)),
    ("arm_r", 1, (-0.27, 1.45, 0.0)),
    ("arm_l", 1, (0.27, 1.45, 0.0)),
    ("leg_r", 0, (-0.12, 0.90, 0.0)),
    ("leg_l", 0, (0.12, 0.90, 0.0)),
]

MESHES = {  # name -> list of (joint, centre, size, colour)
    "Body": [
        (0, (0, 0.95, 0), (0.36, 0.18, 0.22), "pants"),
        (1, (0, 1.25, 0), (0.40, 0.50, 0.24), "skin"),
        (2, (0, 1.66, 0), (0.26, 0.28, 0.26), "skin"),
        (2, (0, 1.68, 0.15), (0.06, 0.06, 0.06), "face"),
        (3, (-0.27, 1.13, 0), (0.12, 0.70, 0.12), "skin"),
        (4, (0.27, 1.13, 0), (0.12, 0.70, 0.12), "skin"),
        (5, (-0.12, 0.45, 0), (0.17, 0.90, 0.18), "pants"),
        (6, (0.12, 0.45, 0), (0.17, 0.90, 0.18), "pants"),
        (5, (-0.12, 0.05, 0.08), (0.18, 0.10, 0.30), "boots"),
        (6, (0.12, 0.05, 0.08), (0.18, 0.10, 0.30), "boots"),
    ],
    "Shirt": [
        (1, (0, 1.27, 0), (0.44, 0.50, 0.28), "shirt"),
        (3, (-0.27, 1.36, 0), (0.16, 0.24, 0.16), "shirt"),
        (4, (0.27, 1.36, 0), (0.16, 0.24, 0.16), "shirt"),
    ],
    "Sword": [
        (3, (-0.27, 0.76, 0.06), (0.05, 0.05, 0.14), "boots"),
        (3, (-0.27, 0.76, 0.45), (0.03, 0.08, 0.70), "steel"),
    ],
}

COLOURS = {
    "skin": (0.80, 0.55, 0.40), "face": (0.15, 0.08, 0.05), "pants": (0.16, 0.18, 0.30),
    "boots": (0.16, 0.09, 0.05), "shirt": (0.55, 0.07, 0.07), "steel": (0.65, 0.68, 0.72),
}

buffer = bytearray()
views, accessors = [], []


def accessor(values, kind, component, fmt, bounds=False):
    while len(buffer) % 4:
        buffer.append(0)
    offset = len(buffer)
    for value in values:
        buffer.extend(struct.pack("<" + fmt, *value))
    views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(buffer) - offset})
    result = {"bufferView": len(views) - 1, "componentType": component, "count": len(values), "type": kind}
    if bounds:
        result["min"] = [min(v[i] for v in values) for i in range(len(values[0]))]
        result["max"] = [max(v[i] for v in values) for i in range(len(values[0]))]
    accessors.append(result)
    return len(accessors) - 1


def box(centre, size):
    for axis in range(3):
        for sign in (-1, 1):
            u, v = [(1, 2), (2, 0), (0, 1)][axis]
            if sign < 0:
                u, v = v, u
            normal = [0, 0, 0]
            normal[axis] = sign
            corners = []
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = list(centre)
                p[axis] += sign * size[axis] / 2
                p[u] += a * size[u] / 2
                p[v] += b * size[v] / 2
                corners.append(tuple(p))
            yield corners, tuple(normal)


def mesh(name, boxes, materials):
    primitives = []
    for colour in dict.fromkeys(b[3] for b in boxes):
        positions, normals, joints, weights, indices = [], [], [], [], []
        for joint, centre, size, c in boxes:
            if c != colour:
                continue
            for corners, normal in box(centre, size):
                base = len(positions)
                positions += corners
                normals += [normal] * 4
                joints += [(joint, 0, 0, 0)] * 4
                weights += [(1.0, 0.0, 0.0, 0.0)] * 4
                indices += [(base + i,) for i in (0, 1, 2, 0, 2, 3)]
        primitives.append({
            "attributes": {
                "POSITION": accessor(positions, "VEC3", 5126, "3f", True),
                "NORMAL": accessor(normals, "VEC3", 5126, "3f"),
                "JOINTS_0": accessor(joints, "VEC4", 5123, "4H"),
                "WEIGHTS_0": accessor(weights, "VEC4", 5126, "4f"),
            },
            "indices": accessor(indices, "SCALAR", 5123, "H"),
            "material": materials.index(colour),
        })
    return {"name": name, "primitives": primitives}


def rotation_x(degrees):
    a = math.radians(degrees) / 2
    return (math.sin(a), 0.0, 0.0, math.cos(a))


def clip(name, times, tracks):
    time = accessor([(t,) for t in times], "SCALAR", 5126, "f", True)
    samplers, channels = [], []
    for joint, path, values in tracks:
        kind, fmt = ("VEC4", "4f") if path == "rotation" else ("VEC3", "3f")
        samplers.append({"input": time, "output": accessor(values, kind, 5126, fmt)})
        channels.append({"sampler": len(samplers) - 1, "target": {"node": joint, "path": path}})
    return {"name": name, "samplers": samplers, "channels": channels}


def main():
    materials = list(COLOURS)
    nodes = []
    for name, parent, position in JOINTS:
        base = JOINTS[parent][2] if parent is not None else (0, 0, 0)
        nodes.append({"name": name, "translation": [position[i] - base[i] for i in range(3)]})
    for i, (_, parent, _) in enumerate(JOINTS):
        if parent is not None:
            nodes[parent].setdefault("children", []).append(i)

    meshes = []
    for name, boxes in MESHES.items():
        meshes.append(mesh(name, boxes, materials))
        nodes.append({"name": name, "mesh": len(meshes) - 1, "skin": 0})

    inverse_bind = [(1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -p[0], -p[1], -p[2], 1) for _, _, p in JOINTS]
    skin = {"joints": list(range(len(JOINTS))), "inverseBindMatrices": accessor(inverse_bind, "MAT4", 5126, "16f")}

    times = [i / 8 for i in range(9)]
    swing = [math.sin(2 * math.pi * t) for t in times]
    walk = clip("walk", times, [
        (0, "translation", [(0, 0.92 + 0.03 * abs(s), 1.4 * t) for s, t in zip(swing, times)]),
        (5, "rotation", [rotation_x(30 * s) for s in swing]),
        (6, "rotation", [rotation_x(-30 * s) for s in swing]),
        (3, "rotation", [rotation_x(-25 * s) for s in swing]),
        (4, "rotation", [rotation_x(25 * s) for s in swing]),
    ])
    die = clip("die", times, [
        (0, "rotation", [rotation_x(-90 * t * t) for t in times]),
        (0, "translation", [(0, 0.92 - 0.80 * t * t, -0.6 * t) for t in times]),
    ])

    roots = [0] + list(range(len(JOINTS), len(nodes)))
    gltf = {
        "asset": {"version": "2.0", "generator": "uo-anim sample"},
        "scene": 0,
        "scenes": [{"nodes": roots}],
        "nodes": nodes,
        "meshes": meshes,
        "skins": [skin],
        "materials": [
            {"name": n, "pbrMetallicRoughness": {"baseColorFactor": [*COLOURS[n], 1.0]}} for n in materials
        ],
        "animations": [walk, die],
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(buffer)}],
    }

    text = json.dumps(gltf, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    buffer.extend(b"\0" * (-len(buffer) % 4))
    out = Path(__file__).with_name("sample.glb")
    with out.open("wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(buffer)))
        f.write(struct.pack("<II", len(text), 0x4E4F534A) + text)
        f.write(struct.pack("<II", len(buffer), 0x004E4942) + buffer)
    print("Wrote", out)


if __name__ == "__main__":
    main()
