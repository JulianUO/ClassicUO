"""Writes motion.json, what the spiders do: the 13 actions of the game's giant spider (body 28),
with its frame counts.   python3 motion.py

A frame: pitch/yaw/roll of the body, x/hop/z in pixels, sink (share of the body's height),
abdomen, jaw (raised, open), fang, palp (raised, open) and per leg (raised, forward, curled)."""

import json
import math
from pathlib import Path

LEGS = [f"{n}{s}" for n in range(1, 5) for s in "lr"]
GROUP = {"1l", "3l", "2r", "4r"}  # the legs that step together


def frame(legs=None, **rest):
    pose = {k: v for k, v in rest.items()}
    if legs:
        pose["legs"] = {k: [round(float(x), 2) for x in v] for k, v in legs.items()}
    return pose


def every(lift=0, swing=0, curl=0):
    return {leg: (lift, swing, curl) for leg in LEGS}


def but(base, **changed):
    legs = dict(base)
    for key, value in changed.items():
        legs[key[1:]] = value
    return legs


def walk():
    frames = []
    for f in range(10):
        legs = {}
        for leg in LEGS:
            t = (f / 10 + (0 if leg in GROUP else .5)) % 1
            up = max(0.0, math.sin(2 * math.pi * t))
            legs[leg] = (up * 20, -math.cos(2 * math.pi * t) * 14, -up * 6)
        wave = math.sin(2 * math.pi * f / 10)
        frames.append(frame(legs, hop=round(.7 * math.cos(4 * math.pi * f / 10), 2), yaw=round(1.5 * wave, 2),
                            abdomen=round(2 * math.sin(4 * math.pi * f / 10), 2), palp=[round(6 * wave, 2), 0]))
    return frames


def rear(k, legs=None, **more):
    """Up on the hind legs with the front pair raised, jaws open."""
    base = every(0, 0, 0)
    for s in "lr":
        base[f"1{s}"] = (52 * k, 8 * k, -10 * k)
        base[f"2{s}"] = (22 * k, 6 * k, -4 * k)
        base[f"3{s}"] = (-6 * k, 0, 0)
        base[f"4{s}"] = (-12 * k, -4 * k, 0)
    base.update(legs or {})
    return frame(base, pitch=-26 * k, hop=5 * k, z=-2 * k, jaw=[24 * k, 18 * k], fang=-20 * k, palp=[34 * k, 10 * k], **more)


def strike(k=1.0):
    base = every(0, 0, 0)
    for s in "lr":
        base[f"1{s}"] = (-4 * k, 12 * k, -6 * k)
        base[f"4{s}"] = (0, -12 * k, 0)
    return frame(base, pitch=10 * k, z=7 * k, hop=-1 * k, jaw=[-8 * k, -6 * k], fang=26 * k, palp=[-8 * k, -6 * k])


def hurt(k):
    return frame(every(10 * k, 0, 14 * k), pitch=-9 * k, z=-3.5 * k, sink=round(.18 * k, 3), abdomen=8 * k,
                 jaw=[10 * k, 14 * k], palp=[20 * k, -8 * k])


def curled(k, side=1):
    """Gives way: the legs fold in under it."""
    return frame(every(30 * k, 0, 62 * k), sink=round(.68 * k, 3), roll=side * 9 * k, pitch=3 * k, abdomen=10 * k,
                 jaw=[-6 * k, -8 * k], palp=[-14 * k, -10 * k])


def over(k):
    """Rolls onto its back with the legs drawn up."""
    return frame(every(16 * math.sin(math.pi * k) + 4 * k, 0, 66 * k), roll=178 * k, hop=round(12 * math.sin(math.pi * k), 2),
                 sink=round(.34 * k, 3), x=-3 * k, fang=20 * k, palp=[-10 * k, -8 * k])


def slash(side, k, **more):
    return frame(but(every(0, 0, 0), **{f"_1{side}": (64 * k, 16 * k, -14 * k), f"_2{side}": (24 * k, 10 * k, 0)}),
                 yaw=(-7 if side == "l" else 7) * k, pitch=-8 * k, **more)


def motion():
    front = lambda lift, curl=0: {f"{n}{s}": (lift if n == 1 else lift * .6, 6, curl) for n in (1, 2) for s in "lr"}
    return {
        "Walk": walk(),
        "Stand": [frame()],
        "Die1": [curled(.2), curled(.55), curled(.85), curled(1.0)],
        "Die2": [over(.2), over(.52), over(.84), over(1.0)],
        "Attack1": [rear(.6), rear(1.0), strike(1.0), strike(.35)],
        "Attack2": [frame(jaw=[14, 22], fang=-26, palp=[30, 20], z=-3, pitch=-6), strike(.7), strike(1.1),
                    frame(jaw=[4, 6], fang=8, z=1)],
        "Attack3": [slash("l", 1.0), slash("l", .15, z=4, jaw=[6, 10]), slash("r", 1.0), slash("r", .15, z=4)],
        "Stumble": [hurt(.4), hurt(.95), hurt(1.0), hurt(.4)],
        "SlapGround": [rear(.5), rear(1.05), frame(front(-8), pitch=9, z=4, hop=-1),
                       frame(front(-4), pitch=5, z=2), frame()],
        "GetHit2": [hurt(.6), hurt(1.0), hurt(.35)],
        "GetHit3": [hurt(.5), hurt(.85), hurt(.3)],
        "Fidget1": [frame(jaw=[j, o], fang=f, palp=[p, q]) for j, o, f, p, q in
                    ((6, 8, -8, 14, 4), (10, 16, -18, 30, 12), (2, 2, 6, 4, -6), (10, 14, -14, 24, 8), (0, 0, 0, 0, 0))],
        "Fidget2": [frame({"1l": (a, b, c)}, abdomen=d, yaw=e) for a, b, c, d, e in
                    ((18, 4, 0, 3, -2), (44, 14, -12, 8, -4), (36, -6, 10, -4, -3), (42, 10, -10, 5, -4), (8, 0, 0, 0, -1))],
    }


if __name__ == "__main__":
    text = ",\n".join(f' "{name}": [\n' + ",\n".join("  " + json.dumps(p, separators=(",", ":")) for p in frames) + "\n ]"
                      for name, frames in motion().items())
    (Path(__file__).parent / "motion.json").write_text("{\n" + text + "\n}\n")
