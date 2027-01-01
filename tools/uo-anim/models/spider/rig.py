"""The spiders' skeleton. A pose is not a list of angles per joint but what the spider does
(see motion.py); the angles are worked out here from where each leg points."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rigmath import IDENTITY, around, apply, euler, matmul

SIDES = (("l", 1.0), ("r", -1.0))

NODES = {"body": (None, "xyz"), "abdomen": ("body", "xyz")}
for s, _ in SIDES:
    NODES.update({f"jaw_{s}": ("body", "xy"), f"fang_{s}": (f"jaw_{s}", "x"),
                  f"palpa_{s}": ("body", "xy"), f"palpb_{s}": (f"palpa_{s}", "x")})
    for n in range(1, 5):
        NODES.update({f"leg{n}a_{s}": ("body", "yz"), f"leg{n}b_{s}": (f"leg{n}a_{s}", "z"),
                      f"leg{n}c_{s}": (f"leg{n}b_{s}", "z")})


def rest_positions(joints):
    return {name: tuple(joints[name]) for name in NODES}


def solve(rest, pose):
    turn = {}
    body = euler(pose.get("pitch", 0), pose.get("yaw", 0), pose.get("roll", 0))
    turn["body"] = body
    turn["abdomen"] = matmul(body, euler(pose.get("abdomen", 0)))
    legs = pose.get("legs", {})
    for s, sx in SIDES:
        jaw, fang, palp = pose.get("jaw", (0, 0)), pose.get("fang", 0), pose.get("palp", (0, 0))
        turn[f"jaw_{s}"] = matmul(body, euler(-jaw[0], sx * jaw[1]))
        turn[f"fang_{s}"] = matmul(turn[f"jaw_{s}"], euler(fang))
        turn[f"palpa_{s}"] = matmul(body, euler(-palp[0], sx * palp[1]))
        turn[f"palpb_{s}"] = matmul(turn[f"palpa_{s}"], euler(-palp[0] * .5))
        for n in range(1, 5):
            lift, swing, curl = legs.get(f"{n}{s}", (0, 0, 0))
            hip, ankle = rest[f"leg{n}a_{s}"], rest[f"leg{n}c_{s}"]
            out = (ankle[0] - hip[0], 0.0, ankle[2] - hip[2])
            axis = (-out[2], 0.0, out[0])  # turning about it by a positive angle raises the foot
            a = matmul(body, matmul(euler(yaw=-sx * swing), around(axis, lift)))
            b = matmul(a, around(axis, -curl))
            turn[f"leg{n}a_{s}"], turn[f"leg{n}b_{s}"], turn[f"leg{n}c_{s}"] = a, b, matmul(b, around(axis, -curl * .8))
    return None, turn


def moved(rest, pose):
    """How far the body goes, in pixels: sink is a share of its own height."""
    return (pose.get("x", 0), pose.get("hop", 0) - pose.get("sink", 0) * rest["body"][1], pose.get("z", 0))
