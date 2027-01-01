"""The scorpion's skeleton: which joint hangs from which, and where they end up for a set of
angles. Same conventions as the dragon's rig: {"root": [x, y, z], node: [pitch, yaw, roll]},
degrees about the parent's axes (X to its left, Y up, Z to its front), pixels for the root."""

import math

SIDES = (("l", 1.0), ("r", -1.0))
TAIL = 6  # segments before the sting

# node: (parent, which of pitch / yaw / roll it may turn)
NODES = {"body": (None, "xyz")}
for s, _ in SIDES:
    NODES.update({f"arm_{s}": ("body", "xyz"), f"fore_{s}": (f"arm_{s}", "xyz"),
                  f"hand_{s}": (f"fore_{s}", "xyz"), f"finger_{s}": (f"hand_{s}", "y")})
    for n in range(1, 5):
        NODES.update({f"leg{n}a_{s}": ("body", "yz"), f"leg{n}b_{s}": (f"leg{n}a_{s}", "z"),
                      f"leg{n}c_{s}": (f"leg{n}b_{s}", "z")})
# one tail in the middle, and a pair for the two-tailed one; a model uses one or the other
for side in ("", "_l", "_r"):
    parent = "body"
    for k in range(1, TAIL + 1):
        NODES[f"tail{k}{side}"] = (parent, "xy")
        parent = f"tail{k}{side}"
    NODES[f"sting{side}"] = (parent, "xy")


def rest_positions(joints):
    return {name: tuple(joints[name]) for name in NODES}


IDENTITY = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def matmul(a, b):
    return tuple(tuple(a[i][0] * b[0][k] + a[i][1] * b[1][k] + a[i][2] * b[2][k] for k in range(3)) for i in range(3))


def apply(m, v):
    return tuple(m[i][0] * v[0] + m[i][1] * v[1] + m[i][2] * v[2] for i in range(3))


def rotation(angles):
    """Roll, then pitch, then yaw."""
    p, y, r = (math.radians(a) for a in angles)
    rx = ((1, 0, 0), (0, math.cos(p), -math.sin(p)), (0, math.sin(p), math.cos(p)))
    ry = ((math.cos(y), 0, math.sin(y)), (0, 1, 0), (-math.sin(y), 0, math.cos(y)))
    rz = ((math.cos(r), -math.sin(r), 0), (math.sin(r), math.cos(r), 0), (0, 0, 1))
    return matmul(ry, matmul(rx, rz))


def solve(rest, pose):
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
