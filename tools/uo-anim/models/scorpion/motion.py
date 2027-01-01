"""Writes motion.json, the scorpion's movements: the 13 actions of the game's scorpion (body 48),
with its frame counts. Angles are degrees from the standing pose (see rig.py).

    python3 motion.py"""

import json
import math
from pathlib import Path

import rig

# Which way each angle goes. Yaw: + turns the front to its left. Pitch: + lowers what points
# forward, and curls an upright tail forward. Roll: + raises what points to its left.
LEGS = range(1, 5)
GROUP = {(1, "l"), (3, "l"), (2, "r"), (4, "r")}  # the legs that step together


class Pose(dict):
    def add(self, node, pitch=0.0, yaw=0.0, roll=0.0):
        a = self.get(node, [0.0, 0.0, 0.0])
        self[node] = [a[0] + pitch, a[1] + yaw, a[2] + roll]

    def move(self, x=0.0, y=0.0, z=0.0):
        a = self.get("root", [0.0, 0.0, 0.0])
        self["root"] = [a[0] + x, a[1] + y, a[2] + z]

    def tail(self, pitch, yaw=()):
        """One angle per segment, from the base; the last one is the sting's."""
        for side in ("", "_l", "_r"):
            for i, value in enumerate(pitch):
                self.add(f"tail{i + 1}{side}" if i < rig.TAIL else f"sting{side}", pitch=value)
            for i, value in enumerate(yaw):
                self.add(f"tail{i + 1}{side}" if i < rig.TAIL else f"sting{side}", yaw=value)

    def claws(self, out=0.0, lift=0.0, bend=0.0, snap=0.0, sides=("l", "r")):
        """out: arms away from the middle; lift: raised; bend: forearms inwards; snap: fingers open."""
        for s, sx in rig.SIDES:
            if s not in sides:
                continue
            self.add(f"arm_{s}", pitch=-lift, yaw=sx * out)
            self.add(f"fore_{s}", pitch=-lift * .4, yaw=-sx * bend)
            self.add(f"finger_{s}", yaw=-sx * snap)

    def legs(self, lift=0.0, forward=0.0, curl=0.0):
        """lift: knees up (negative spreads them flat); forward: feet to the front; curl: tips under."""
        for n in LEGS:
            for s, sx in rig.SIDES:
                self.add(f"leg{n}a_{s}", yaw=-sx * forward, roll=sx * lift)
                self.add(f"leg{n}b_{s}", roll=-sx * curl)
                self.add(f"leg{n}c_{s}", roll=-sx * curl * .7)


def walk():
    frames = []
    for f in range(10):
        p = Pose()
        for n in LEGS:
            for s, sx in rig.SIDES:
                t = (f / 10 + (0 if (n, s) in GROUP else .5)) % 1
                ahead, up = -math.cos(2 * math.pi * t), max(0.0, math.sin(2 * math.pi * t))
                p.add(f"leg{n}a_{s}", yaw=-sx * ahead * 15, roll=sx * up * 17)
                p.add(f"leg{n}b_{s}", roll=-sx * up * 7)
        wave = math.sin(2 * math.pi * f / 10)
        p.move(y=.6 * math.cos(4 * math.pi * f / 10))
        p.add("body", yaw=1.5 * wave)
        p.tail([1.2 * wave, 1.5 * math.sin(2 * math.pi * f / 10 - .6), 0, 0, 0, 0, 0], [0, 1.5 * wave, 1.5 * wave])
        p.claws(out=3 * wave, sides=("l",))
        p.claws(out=-3 * wave, sides=("r",))
        frames.append(p)
    return frames


def still(*steps):
    """Each step is a function that fills one frame."""
    frames = []
    for step in steps:
        p = Pose()
        step(p)
        frames.append(p)
    return frames


# the tail's angles when the sting lands, and when it is drawn back
HIT = (32, 20, 5, -5, -7, -6, 0)
BACK = (-6, -10, -10, -8, -5, -2, 10)


def strike(k, reach=1.0):
    """The sting over the head: k < 0 draws the tail back, 1 is the hit."""
    def fill(p):
        p.tail([(HIT if k > 0 else BACK)[i] * abs(k) * reach for i in range(7)])
        p.add("body", pitch=8 * k)
        p.move(z=7 * max(0, k) - 1, y=-1.5 * max(0, k))
        p.claws(out=12 * max(0, k), lift=5 * abs(k))
        p.legs(forward=-5 * max(0, k))
    return fill


def pincers(out, lift, bend, snap, z=0.0, pitch=0.0):
    def fill(p):
        p.claws(out=out, lift=lift, bend=bend, snap=snap)
        p.move(z=z)
        p.add("body", pitch=pitch)
        p.tail([-2, -3, -2, 0, 0, 0, 0])
    return fill


def flinch(k):
    def fill(p):
        p.move(z=-3.5 * k)
        p.add("body", pitch=-5 * k)
        p.claws(out=-6 * k, lift=16 * k, bend=10 * k, snap=16 * k)
        p.tail([-9 * k, -6 * k, 5 * k, 8 * k, 6 * k, 0, 0])
        p.legs(curl=5 * k)
    return fill


def die_flat(k, side):
    """Falls on its belly: legs give way and spread, the tail unrolls behind."""
    def fill(p):
        rear = math.sin(math.pi * min(1.0, k * 1.5)) if k < .67 else 0.0
        p.move(y=-8.6 * k * k + 2 * rear, z=-2 * k)
        p.add("body", pitch=-9 * rear, roll=side * 7 * k)
        p.legs(lift=27 * k, forward=-6 * k, curl=8 * k)
        p.claws(out=20 * k, lift=14 * rear - 3 * k, bend=-12 * k, snap=14 * k)
        p.tail([-16 * k, -26 * k, -34 * k, -34 * k, -24 * k, -14 * k, 0], [0, 4 * k * side, 6 * k * side, 5 * k * side])
    return fill


def die_over(k):
    """Rolls onto its back and curls up."""
    def fill(p):
        p.add("body", roll=172 * k, pitch=-4 * math.sin(math.pi * k))
        p.move(y=10 * math.sin(math.pi * k) - 3.5 * k, x=-3 * k)
        p.legs(lift=22 * k, curl=34 * k)
        p.claws(out=-8 * k, bend=34 * k, snap=10 * k)
        p.tail([14 * k, 14 * k, 12 * k, 10 * k, 8 * k, 6 * k, 0])
    return fill


def motion():
    return {
        "Walk": walk(),
        "Stand": [Pose()],
        "Die1": still(die_flat(.2, 1), die_flat(.5, 1), die_flat(.8, 1), die_flat(1.0, 1)),
        "Die2": still(die_over(.2), die_over(.52), die_over(.84), die_over(1.0)),
        "Attack1": still(strike(-.8), strike(.45), strike(1.0), strike(.4)),
        "Attack2": still(pincers(24, 12, -8, 32, -2), pincers(8, 6, -20, 36, 4, 3), pincers(-14, 3, 6, -2, 5, 4), pincers(0, 2, 0, 6, 1)),
        "Attack3": still(pincers(12, 34, 8, 30, -3, -8), strike(-.5), strike(.9, 1.1), strike(.2)),
        "Stumble": still(flinch(.4), flinch(.9), flinch(1.0), flinch(.4)),
        "SlapGround": still(pincers(4, 22, 0, 24, -1, -4), pincers(2, 40, 4, 30, -2, -9), pincers(8, 8, -6, 10, 3, 5),
                            pincers(6, -6, -4, 0, 2, 4), pincers(0, 0, 0, 0)),
        "GetHit2": still(flinch(.6), flinch(1.0), flinch(.35)),
        "GetHit3": still(flinch(.5), flinch(.85), flinch(.3)),
        "Fidget1": still(*[pincers(o, l, 0, n) for o, l, n in ((3, 3, 14), (7, 7, 30), (7, 8, -2), (4, 5, 26), (0, 0, 0))]),
        "Fidget2": still(*[(lambda a, b: lambda p: p.tail([a * -5, a * -6, a * -2, a * 4, a * 6, a * 4, a * 6],
                                                        [b * 4, b * 5, b * 6, b * 5]))(a, b)
                           for a, b in ((.4, .4), (1.0, 1.0), (.8, 0), (.5, -1.0), (.1, -.3))]),
    }


if __name__ == "__main__":
    text = ",\n".join(f' "{name}": [\n' + ",\n".join("  " + json.dumps({k: [round(x, 2) + 0.0 for x in v] for k, v in p.items()},
                                                                   separators=(",", ":")) for p in frames) + "\n ]"
                      for name, frames in motion().items())
    (Path(__file__).parent / "motion.json").write_text("{\n" + text + "\n}\n")
