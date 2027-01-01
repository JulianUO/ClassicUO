"""Writes motion.json, what the snakes do: the 13 actions of the game's giant serpent (body 21),
with its frame counts.   python3 motion.py"""

import json
from pathlib import Path


def f(**pose):
    return pose


def recoil(k):
    return f(strike=round(-.9 * k, 2), side=round(18 * k, 2), head=round(-14 * k, 2), z=round(-3 * k, 2),
             wave=[round(9 * k, 2), 2.0, 0.2])


MOTION = {
    "Walk": [f(walk=1, phase=i / 10) for i in range(10)],
    "Stand": [f()],
    "Die1": [f(rear=18, head=-16), f(flat=.5, twist=55, wave=[10, 1.6, .1]), f(flat=.9, twist=125, wave=[14, 1.6, .25]),
             f(flat=1, twist=168, wave=[10, 1.6, .35])],
    "Die2": [f(rear=35, side=20, head=-20), f(flat=.4, side=45, head=15, wave=[12, 1.4, .3]),
             f(flat=.82, side=62, twist=35, head=28), f(flat=1, side=70, twist=60, head=34)],
    "Attack1": [f(strike=-.8, head=-8), f(strike=.5, z=3), f(strike=1.0, head=8, z=8), f(strike=.3, z=2)],
    "Attack2": [f(strike=-.5, side=-34), f(strike=.7, side=12, z=5), f(strike=.85, side=34, z=6), f(strike=.2, side=8, z=1)],
    "Attack3": [f(rear=26, head=-18), f(rear=42, head=-26, strike=-.4), f(strike=1.1, head=14, z=8), f(strike=.4, z=3)],
    "Stumble": [recoil(.4), recoil(1.0), recoil(.8), recoil(.3)],
    "SlapGround": [f(tail=35, strike=-.3), f(tail=70, strike=-.4), f(tail=-8, rear=10), f(tail=12), f()],
    "GetHit2": [recoil(.6), recoil(1.0), recoil(.35)],
    "GetHit3": [recoil(.5), recoil(.85), recoil(.3)],
    "Fidget1": [f(sway=a, head=b) for a, b in ((-22, -4), (-34, -8), (12, -6), (30, -2), (6, 0))],
    "Fidget2": [f(shake=a, tail=t) for a, t in ((16, 14), (-16, 24), (16, 30), (-14, 22), (6, 8))],
}

if __name__ == "__main__":
    text = ",\n".join(f' "{name}": [\n' + ",\n".join("  " + json.dumps(p, separators=(",", ":")) for p in frames) + "\n ]"
                      for name, frames in MOTION.items())
    (Path(__file__).parent / "motion.json").write_text("{\n" + text + "\n}\n")
