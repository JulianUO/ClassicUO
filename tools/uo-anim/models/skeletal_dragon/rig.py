"""The dragon's skeleton: which joint hangs from which, which of them bend, and where
they end up for a set of angles. Standard library only.

A pose is {"root": [x, y, z], node: [pitch, yaw, roll], ...}: degrees about the
parent's axes (X to the dragon's left, Y up, Z to its front) and the distance the
hips have moved, in UO pixels. An empty pose is the pose the joints were given in.
"""

import math

SIDES = (("l", 1.0), ("r", -1.0))

# node: (parent, which of pitch / yaw / roll it may turn)
NODES = {
    "hips": (None, "xyz"),
    "back": ("hips", "xy"),
    "shoulders": ("back", "xy"),
    "neck_low": ("shoulders", "xy"),
    "neck_mid": ("neck_low", "xy"),
    "neck_top": ("neck_mid", "xy"),
    "skull": ("neck_top", "xyz"),
    "snout": ("skull", ""),
    "jaw": ("skull", ""),
    "tail0": ("hips", "xy"),
    "tail1": ("tail0", "xy"),
    "tail2": ("tail1", "xy"),
    "tail3": ("tail2", "xy"),
    "tail4": ("tail3", "xy"),
    "tail5": ("tail4", "xy"),
    "tail_tip": ("tail5", ""),
}
for s, _ in SIDES:
    NODES.update({
        f"f_shoulder_{s}": ("shoulders", "xz"),
        f"f_elbow_{s}": (f"f_shoulder_{s}", "x"),
        f"f_wrist_{s}": (f"f_elbow_{s}", "x"),
        f"f_foot_{s}": (f"f_wrist_{s}", ""),
        f"h_hip_{s}": ("hips", "xz"),
        f"h_knee_{s}": (f"h_hip_{s}", "x"),
        f"h_ankle_{s}": (f"h_knee_{s}", "x"),
        f"h_foot_{s}": (f"h_ankle_{s}", ""),
        f"wing_{s}": ("shoulders", "xyz"),
        f"w_elbow_{s}": (f"wing_{s}", "xyz"),
        f"w_wrist_{s}": (f"w_elbow_{s}", "xyz"),
        f"w_mid_{s}": (f"w_wrist_{s}", "xy"),
        f"w_tip_{s}": (f"w_mid_{s}", ""),
        f"w_second_{s}": (f"w_wrist_{s}", "xy"),
        f"w_second_end_{s}": (f"w_second_{s}", ""),
        f"w_inner_{s}": (f"w_wrist_{s}", "xy"),
        f"w_web_{s}": (f"w_inner_{s}", ""),
        f"flank_{s}": ("hips", ""),
    })


def mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def rest_positions(j):
    """Where every node is in the pose `j`, a dict of joints as in joints.json."""
    at = {name: tuple(j[name]) for name in NODES if name in j}
    at["jaw"] = tuple(j["skull"])
    at["tail0"] = tuple(j["hips"])
    sh, hips = j["shoulders"], j["hips"]
    for s, sx in SIDES:
        at[f"h_hip_{s}"] = (hips[0] + sx * 10, hips[1] - 4, hips[2] + 2)
        at[f"wing_{s}"] = (sh[0] + sx * 7, sh[1] + 7, sh[2] - 3)
        at[f"w_second_{s}"] = at[f"w_inner_{s}"] = tuple(j[f"w_wrist_{s}"])
        at[f"w_second_end_{s}"] = mix(j[f"w_tip_{s}"], j[f"w_web_{s}"], 0.52)
        at[f"flank_{s}"] = (hips[0] + sx * 8, hips[1] + 12, hips[2] + 10)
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
