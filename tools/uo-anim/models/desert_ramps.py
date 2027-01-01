"""Colour ramps for the desert creatures, measured on the game's own sprites (scorpion 48, giant
spider 28, giant serpent 21), standing, all 5 facings. Only the code is in the repository: the
ramps come from your game files.   python3 ramps.py <folder with original-anim-<body>.vd> <out.json>"""

import colorsys
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))

import original

STEPS = 64
STAND = 1  # of a monster's actions


def warm(h, lo, hi):
    return lo <= h < hi if lo <= hi else (h >= lo or h < hi)


# ramp: (body, which of its pixels by hue, saturation, value)
RULES = {
    "rosa": (48, lambda h, s, v: warm(h, 340, 18) and s > .25),
    "oliva": (48, lambda h, s, v: 30 <= h < 160 and s < .75),
    "pardo": (48, lambda h, s, v: 15 <= h < 38),
    "gris": (28, lambda h, s, v: s < .22),
    "ocre": (28, lambda h, s, v: 28 <= h < 60 and s > .5),
    "marron": (28, lambda h, s, v: warm(h, 345, 28) and s > .25),
    "naranja": (21, lambda h, s, v: 12 <= h < 32 and s > .5),
    "arena": (21, lambda h, s, v: 22 <= h < 52 and .25 < s <= .62),
    "vientre": (21, lambda h, s, v: s <= .28),
    "rojo": (21, lambda h, s, v: warm(h, 345, 14) and s > .5),
}
BODIES = sorted({body for body, _ in RULES.values()})


def pixels(path):
    """The standing pixels away from the outline, as (r, g, b, hue, saturation, value)."""
    blocks = original.read_vd(path)
    found = []
    for facing in range(5):
        frame = blocks[STAND * 5 + facing][0]
        for (x, y), colour in sorted(frame.items(), key=lambda e: (e[0][1], e[0][0])):
            if all(q in frame for q in original.around(x, y)):
                r, g, b = original.rgb(colour)
                h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
                if v > .05:
                    found.append((r, g, b, h * 360, s, v))
    return found


def build(folder):
    seen = {body: pixels(folder / f"original-anim-{body}.vd") for body in BODIES}
    ramps = {}
    for name, (body, rule) in RULES.items():
        chosen = sorted((p for p in seen[body] if rule(*p[3:])), key=lambda p: .299 * p[0] + .587 * p[1] + .114 * p[2])
        ramps[name] = ["%02x%02x%02x" % chosen[int(i * (len(chosen) - 1) / (STEPS - 1))][:3] for i in range(STEPS)]

    def tinted(name, r, g, b):
        return ["%02x%02x%02x" % tuple(min(255, int(int(c[i:i + 2], 16) * k)) for i, k in zip((0, 2, 4), (r, g, b)))
                for c in ramps[name]]

    ramps["negro"] = tinted("oliva", .72, .72, .72)
    ramps["morado"] = tinted("rosa", .72, .90, .72)
    ramps["ocre_claro"] = tinted("ocre", 1.45, 1.45, 1.45)
    ramps["carmin"] = tinted("rojo", 1.35, .55, .55)
    return ramps


if __name__ == "__main__":
    Path(sys.argv[2]).write_text(json.dumps(build(Path(sys.argv[1]))) + "\n")
