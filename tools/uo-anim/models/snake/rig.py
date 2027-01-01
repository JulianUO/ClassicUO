"""The snakes' skeleton: a chain along the body, from a middle node to the head and to the tail.
A pose is what the snake does (see motion.py); each segment's turn is worked out here from the
way it points at rest, so one set of movements serves any coil."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rigmath import IDENTITY, around, apply, euler, matmul

N = 13  # segments from the middle to each end
NODES = {"mid": (None, "xyz")}
for side in ("h", "t"):
    parent = "mid"
    for k in range(N + 1):
        NODES[f"{side}{k}"] = (parent, "xyz")
        parent = f"{side}{k}"


def along(side, k):
    """Where a node is on the body: 0 the tip of the tail, 1 the head."""
    return .5 + (.5 if side == "h" else -.5) * k / N


def rest_positions(joints):
    return {name: tuple(joints[name]) for name in NODES}


def smooth(x, a, b):
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def toward(a, b, t):
    return a + ((b - a + 180) % 360 - 180) * t


def bessel(a):
    """The share of its length a body waving by `a` degrees covers going forward."""
    r = math.radians(a)
    return sum(math.cos(r * math.sin(2 * math.pi * i / 64)) for i in range(64)) / 64


def slither(length):
    """The wave that makes this body cover about 110 pixels."""
    share = min(.8, max(.2, 110 / length))
    low, high = 0.0, 130.0
    for _ in range(24):
        mid = (low + high) / 2
        low, high = (mid, high) if bessel(mid) > share else (low, mid)
    return low


def segment(rest, side, k):
    """The headward direction of a segment at rest, and where on the body its middle is."""
    a, b = rest[f"{side}{k}"], rest[f"{side}{k + 1}"]
    d = tuple(b[i] - a[i] for i in range(3)) if side == "h" else tuple(a[i] - b[i] for i in range(3))
    n = math.sqrt(sum(c * c for c in d)) or 1.0
    return tuple(c / n for c in d), (along(side, k) + along(side, k + 1)) / 2


def solve(rest, pose):
    walk, phase = pose.get("walk", 0), pose.get("phase", 0)
    length = sum(math.dist(rest[f"{s}{k}"], rest[f"{s}{k + 1}"]) for s in "ht" for k in range(N))
    swing = slither(length) if walk else 0
    turn, changes = {"mid": IDENTITY}, {}
    for side in "ht":
        for k in range(N):
            d, s = segment(rest, side, k)
            flat_length = math.hypot(d[0], d[2])
            el0 = math.degrees(math.atan2(d[1], flat_length))
            az0 = math.degrees(math.atan2(d[0], d[2])) if flat_length > .2 else 0.0
            az, el = az0, el0
            raised = smooth(abs(el0), 15, 40)  # a reared neck or a lifted tail stays up as it moves
            if walk:
                az = toward(az, swing * math.sin(2 * math.pi * (s * 1.8 - phase)), walk * (1 - .8 * raised))
                el *= 1 - walk * (1 - raised)
            if "wave" in pose:
                amp, waves, at = pose["wave"]
                az += amp * math.sin(2 * math.pi * (s * waves - at)) * (1 - smooth(s, .78, .95))
            neck = smooth(s, .6, .78)
            strike = pose.get("strike", 0)
            if strike > 0:
                az = toward(az, 0, min(1.0, strike) * neck)
                el = el + (.68 * max(0.0, el0) - 4 - el) * strike * neck  # a reared one strikes from up high
            else:
                el += -28 * strike * neck
            el += pose.get("rear", 0) * neck
            az += pose.get("side", 0) * neck + pose.get("sway", 0) * smooth(s, .52, .9)
            el += pose.get("tail", 0) * (1 - smooth(s, .12, .34))
            az += pose.get("shake", 0) * (1 - smooth(s, .08, .22))
            el *= 1 - pose.get("flat", 0)
            el = max(-88.0, min(88.0, el))
            r = matmul(euler(yaw=az), matmul(euler(pitch=el0 - el), euler(yaw=-az0)))
            twist = pose.get("twist", 0)
            if twist:
                ahead = (math.cos(math.radians(el)) * math.sin(math.radians(az)), math.sin(math.radians(el)),
                         math.cos(math.radians(el)) * math.cos(math.radians(az)))
                r = matmul(around(ahead, twist * (.4 + .6 * smooth(s, .2, .9))), r)
            turn[f"{side}{k}"] = r
            changes[side, k] = ((az - az0 + 180) % 360 - 180, el - el0, az)
    # the head keeps looking ahead: it follows the neck round, but only a little up and down
    turned, lifted, az = changes["h", N - 1]
    head = matmul(euler(yaw=az), matmul(euler(pitch=pose.get("head", 0) - .2 * lifted), euler(yaw=turned - az)))
    if pose.get("flat") or pose.get("twist"):
        head = matmul(turn[f"h{N - 1}"], euler(pitch=pose.get("head", 0)))
    turn[f"h{N}"] = head
    turn[f"t{N}"] = turn[f"t{N - 1}"]
    return None, turn


def moved(rest, pose):
    """The body's travel in pixels. A slithering snake is kept centred on its tile."""
    x, y, z = pose.get("x", 0), pose.get("hop", 0), pose.get("z", 0)
    walk = pose.get("walk", 0)
    if walk:
        _, turn = solve(rest, pose)
        at = {}
        for name, (parent, _) in NODES.items():
            at[name] = rest[name] if parent is None else tuple(
                at[parent][i] + o for i, o in enumerate(apply(turn[parent], tuple(rest[name][i] - rest[parent][i] for i in range(3)))))
        x -= walk * sum(p[0] for p in at.values()) / len(at)
        z -= walk * sum(p[2] for p in at.values()) / len(at)
    return (x, y, z)
