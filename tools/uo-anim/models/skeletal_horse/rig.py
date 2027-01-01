"""The horse's skeleton: which joint hangs from which, which of them bend, and where
they end up for a set of angles. Standard library only.

A pose is {"root": [x, y, z], node: [pitch, yaw, roll], ...}: degrees about the
parent's axes (X to the horse's left, Y up, Z to its front) and the distance the
hips have moved, in UO pixels. An empty pose is the pose the joints were given in.
"""

import math

SIDES = (("l", 1.0), ("r", -1.0))

# node: (parent, which of pitch / yaw / roll it may turn)
NODES = {
    "hips": (None, "xyz"),
    "back": ("hips", "xy"),
    "chest": ("back", "xy"),
    "neck0": ("chest", "xy"),
    "neck1": ("neck0", "xy"),
    "neck2": ("neck1", "x"),
    "skull": ("neck2", "xyz"),
    "muzzle": ("skull", ""),
    "jaw": ("skull", ""),
    "tail0": ("hips", "xy"),
    "tail1": ("tail0", "xy"),
    "tail2": ("tail1", "xy"),
    "tail_tip": ("tail2", ""),
}
for s, _ in SIDES:
    NODES.update({
        f"f_shoulder_{s}": ("chest", "xz"),
        f"f_elbow_{s}": (f"f_shoulder_{s}", "x"),
        f"f_knee_{s}": (f"f_elbow_{s}", "x"),
        f"f_fetlock_{s}": (f"f_knee_{s}", "x"),
        f"f_hoof_{s}": (f"f_fetlock_{s}", ""),
        f"h_hip_{s}": ("hips", "xz"),
        f"h_stifle_{s}": (f"h_hip_{s}", "x"),
        f"h_hock_{s}": (f"h_stifle_{s}", "x"),
        f"h_fetlock_{s}": (f"h_hock_{s}", "x"),
        f"h_hoof_{s}": (f"h_fetlock_{s}", ""),
    })

# How far each joint bends, in degrees of pitch. A positive pitch swings a hanging limb backwards.
LIMITS = {
    "f_shoulder": (-75, 70), "f_elbow": (-100, 30), "f_knee": (-6, 145), "f_fetlock": (-55, 105),
    "h_hip": (-85, 75), "h_stifle": (-40, 115), "h_hock": (-140, 20), "h_fetlock": (-55, 105),
}


def rest_positions(j):
    """Where every node is in the pose `j`, a dict of joints as in joints.json (left side and midline)."""
    at = {}
    for name in NODES:
        if name in j:
            at[name] = tuple(j[name])
        elif name.endswith("_r"):
            x, y, z = j[name[:-2] + "_l"]
            at[name] = (-x, y, z)
    at["jaw"] = tuple(j["skull"])
    return at


IDENTITY = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def matmul(a, b):
    return tuple(tuple(a[i][0] * b[0][k] + a[i][1] * b[1][k] + a[i][2] * b[2][k] for k in range(3)) for i in range(3))


def apply(m, v):
    return (m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
            m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
            m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2])


def rotation(angles):
    """Roll, then pitch, then yaw."""
    p, y, r = (math.radians(a) for a in angles)
    rx = ((1, 0, 0), (0, math.cos(p), -math.sin(p)), (0, math.sin(p), math.cos(p)))
    ry = ((math.cos(y), 0, math.sin(y)), (0, 1, 0), (-math.sin(y), 0, math.cos(y)))
    rz = ((math.cos(r), -math.sin(r), 0), (math.sin(r), math.cos(r), 0), (0, 0, 1))
    return matmul(ry, matmul(rx, rz))


def solve(rest, pose):
    """Position and turn of every node: ({name: position}, {name: matrix})."""
    at, turn = {}, {}
    for name, (parent, _) in NODES.items():
        local = rotation(pose[name]) if name in pose else IDENTITY
        if parent is None:
            move = pose.get("root", (0, 0, 0))
            at[name] = tuple(rest[name][i] + move[i] for i in range(3))
            turn[name] = local
        else:
            offset = apply(turn[parent], tuple(rest[name][i] - rest[parent][i] for i in range(3)))
            at[name] = tuple(at[parent][i] + offset[i] for i in range(3))
            turn[name] = matmul(turn[parent], local)
    return at, turn
