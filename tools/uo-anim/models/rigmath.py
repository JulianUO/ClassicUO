"""3x3 rotations shared by the rigs of the desert creatures (X to the left, Y up, Z to the front)."""

import math

IDENTITY = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def matmul(a, b):
    return tuple(tuple(a[i][0] * b[0][k] + a[i][1] * b[1][k] + a[i][2] * b[2][k] for k in range(3)) for i in range(3))


def apply(m, v):
    return tuple(m[i][0] * v[0] + m[i][1] * v[1] + m[i][2] * v[2] for i in range(3))


def around(axis, degrees):
    """The rotation about an axis (Rodrigues)."""
    n = math.sqrt(sum(c * c for c in axis)) or 1.0
    x, y, z = (c / n for c in axis)
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    t = 1 - c
    return ((c + x * x * t, x * y * t - z * s, x * z * t + y * s),
            (y * x * t + z * s, c + y * y * t, y * z * t - x * s),
            (z * x * t - y * s, z * y * t + x * s, c + z * z * t))


def euler(pitch=0.0, yaw=0.0, roll=0.0):
    """Roll, then pitch, then yaw. + pitch lowers what points forward, + yaw turns the front left."""
    return matmul(around((0, 1, 0), yaw), matmul(around((1, 0, 0), pitch), around((0, 0, 1), roll)))
