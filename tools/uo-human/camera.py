# SPDX-License-Identifier: BSD-2-Clause
"""The client's camera, and 3D points recovered from the five stored facings.

Orthographic, looking down 27 degrees. Facing d is the character turned d * -45 degrees
from facing the camera. Body coordinates are pixels: x sideways, y up, z forward.
Screen coordinates are pixels from the mobile's anchor: u right, v down.
"""
import numpy as np

ELEVATION = np.radians(27.0)


def matrix(direction):
    yaw = np.radians(-45.0 * direction)
    turn = np.array([[np.cos(yaw), 0, np.sin(yaw)], [0, 1, 0], [-np.sin(yaw), 0, np.cos(yaw)]])
    project = np.array([[1, 0, 0], [0, -np.cos(ELEVATION), np.sin(ELEVATION)]])
    return project @ turn


def triangulate(observations, points=1):
    """observations: [(direction, point_index, (u, v))]. Returns (xyz[points, 3], residual per observation).

    Reweighted least squares, so a view where the part is partly hidden counts for less.
    """
    rows = np.zeros((len(observations), 2, 3 * points))
    target = np.zeros((len(observations), 2))
    for i, (direction, index, uv) in enumerate(observations):
        rows[i, :, 3 * index:3 * index + 3] = matrix(direction)
        target[i] = uv
    weight = np.ones(len(observations))
    for _ in range(8):
        a = (rows * weight[:, None, None]).reshape(-1, 3 * points)
        b = (target * weight[:, None]).reshape(-1)
        xyz = np.linalg.lstsq(a, b, rcond=None)[0]
        residual = np.linalg.norm(rows @ xyz - target, axis=1)
        weight = np.where(residual < 1.5, 1.0, 1.5 / np.maximum(residual, 1e-9))
    return xyz.reshape(points, 3), residual
