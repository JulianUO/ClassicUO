#!/usr/bin/env python3
"""Lifts the fire of Cast off the game's dragon, to lay it over the skeletal one.

The flame is the original's own pixels (hot core, orange, ragged dark smoke), so
it looks like the rest of the game. In the three facings towards the camera the
original flame of each facing is moved to the skeleton's mouth (fire_over.vd).
Facing away, the original's is cut to the shape of its head and wings, so the
side view's flame is turned and foreshortened instead, and laid behind the
skeleton (fire_under.vd). Standard library only:

    uoanim extract --uo "<UO folder>" --body 12 -o d12.vd
    python3 fire.py d12.vd
    uoanim bake dragon.json -o dragon.vd --overlay fire_over.vd --underlay fire_under.vd

The two files hold the game's art, so they are not in the repository.
"""

import json
import math
import struct
import sys
from pathlib import Path

import poses
import rig

HERE = Path(__file__).parent
CAST = 12
SLOTS = 22 * 5
END = 0x7FFF7FFF


def read_cast(path):
    """[facing: [frame: {(x, y) from the anchor: RGB555}]] of the Cast action."""
    data = Path(path).read_bytes()
    facings = []
    for d in range(5):
        offset, length, _ = struct.unpack_from("<iii", data, 4 + (CAST * 5 + d) * 12)
        if offset <= 0 or length <= 0:
            raise SystemExit(f"{path} has no Cast animation")
        block = data[offset:offset + length]
        palette = struct.unpack_from("<256H", block, 0)
        count = struct.unpack_from("<i", block, 512)[0]
        frames = []
        for start in struct.unpack_from(f"<{count}i", block, 516):
            at = 512 + start + 8
            pixels = {}
            while (header := struct.unpack_from("<I", block, at)[0]) != END:
                at += 4
                run, y, x = header & 0xFFF, (header >> 12) & 0x3FF, (header >> 22) & 0x3FF
                x -= 1024 if x & 0x200 else 0
                y -= 1024 if y & 0x200 else 0
                for i in range(run):
                    pixels[x + i, y] = palette[block[at + i]] & 0x7FFF
                at += run
            frames.append(pixels)
        facings.append(frames)
    return facings


def rgb(c):
    return (c >> 10 & 31) * 255 // 31, (c >> 5 & 31) * 255 // 31, (c & 31) * 255 // 31


def hot(c):
    r, g, b = rgb(c)
    return r > 180 and g > 100 and b < 100


def warm(c):
    r, g, b = rgb(c)
    return r >= 90 and b <= 0.45 * r and g >= 0.47 * r


def dim(c):
    r, g, b = rgb(c)
    return (r + g + b < 50) or (r < 110 and b <= 0.4 * r)


def skin(c):
    return sum(rgb(c)) >= 100 and not warm(c) and not dim(c)


def around(k):
    return ((k[0] + i, k[1] + j) for i in (-1, 0, 1) for j in (-1, 0, 1) if i or j)


def largest(points):
    """The biggest group of touching pixels."""
    left, best = set(points), set()
    while left:
        group = {left.pop()}
        todo = list(group)
        while todo:
            for k in around(todo.pop()):
                if k in left:
                    left.remove(k)
                    group.add(k)
                    todo.append(k)
        if len(group) > len(best):
            best = group
    return best


def flame(pixels):
    """The pixels of the flame and of the smoke that frays off it."""
    found = largest({k for k, c in pixels.items() if hot(c)})  # not the claws and other glints
    if len(found) < 4:
        return {}
    todo = list(found)
    while todo:
        for k in around(todo.pop()):
            if k not in found and k in pixels and warm(pixels[k]):
                found.add(k)
                todo.append(k)
    # smoke: dark pixels joined to the flame, reaching no further than its wisps do
    todo = [(k, 0) for k in found]
    while todo:
        at, far = todo.pop(0)
        if far >= 14:
            continue
        for k in around(at):
            if k not in found and k in pixels and dim(pixels[k]) and not any(n in pixels and skin(pixels[n]) for n in around(k)):
                found.add(k)
                todo.append((k, far + 1))
    result = {k: pixels[k] for k in found}
    # the notches where the original's teeth and nose stood in front of the flame
    for _ in range(3):
        gaps = {n for k in result for n in around(k) if n not in result}
        filled = {}
        for gap in gaps:
            near = [result[n] for n in around(gap) if n in result]
            if len(near) >= 5:
                filled[gap] = sorted(near, key=lambda c: (sum(rgb(c)), c))[len(near) // 2]
        result.update(filled)
    return result


# ---- where the mouths are ----------------------------------------------------

ELEVATION = math.radians(27)


def screen(p, facing):
    yaw = -math.pi / 4 * facing
    x = p[0] * math.cos(yaw) + p[2] * math.sin(yaw)
    depth = -p[0] * math.sin(yaw) + p[2] * math.cos(yaw)
    return x, -(p[1] * math.cos(ELEVATION) - depth * math.sin(ELEVATION))


def mouth(rest, at, turn, scale):
    """The creature's mouth and the way it breathes, in 3D."""
    ahead = [rest["snout"][i] - rest["skull"][i] for i in range(3)]
    point = rig.apply(turn["skull"], (ahead[0] * 0.75, ahead[1] * 0.75 - 7 * scale, ahead[2] * 0.75))
    return tuple(at["skull"][i] + point[i] for i in range(3)), rig.apply(turn["skull"], ahead)


def unit(x, y):
    length = math.hypot(x, y) or 1.0
    return x / length, y / length


def near_end(pixels, axis):
    """Where the flame comes out: the end of its core that `axis` points away from."""
    core = [k for k, c in pixels.items() if hot(c)]
    ranked = sorted(core, key=lambda k: (k[0] * axis[0] + k[1] * axis[1], k))
    tip = ranked[:max(1, len(ranked) // 12)]
    return sum(k[0] for k in tip) / len(tip), sum(k[1] for k in tip) / len(tip)


def place(flames, facing, mouth_at, ahead):
    """The flame of `facing`, coming out of the skeleton's mouth."""
    to = screen(mouth_at, facing)
    source = facing if facing < 3 else 2
    pixels = flames[source]
    if not pixels:
        return {}
    axis = unit(*screen(ahead, source))
    start = near_end(pixels, axis)
    if source == facing:
        dx, dy = round(to[0] - start[0]), round(to[1] - start[1])
        return {(x + dx, y + dy): c for (x, y), c in pixels.items()}

    # turned to the way this facing breathes, and shortened as much as it leans away
    there = screen(ahead, facing)
    turned = unit(*there)
    stretch = max(0.55, math.hypot(*there) / (math.hypot(*screen(ahead, source)) or 1.0))
    reach = int(max(math.hypot(x - start[0], y - start[1]) for x, y in pixels)) + 1
    result = {}
    for y in range(round(to[1]) - reach, round(to[1]) + reach + 1):
        for x in range(round(to[0]) - reach, round(to[0]) + reach + 1):
            dx, dy = x - to[0], y - to[1]
            along = (dx * turned[0] + dy * turned[1]) / stretch
            across = -dx * turned[1] + dy * turned[0]
            from_ = (round(start[0] + along * axis[0] - across * axis[1]),
                     round(start[1] + along * axis[1] + across * axis[0]))
            if from_ in pixels:
                result[x, y] = pixels[from_]
    return result


# ---- writing -----------------------------------------------------------------

def encode(frames):
    """A block of the .vd: palette, frame table, frames of runs."""
    colours = sorted({c for f in frames for c in f.values()})
    if len(colours) > 256:
        raise SystemExit("The flame has more than 256 colours")
    index = {c: i for i, c in enumerate(colours)}
    bodies = []
    for pixels in frames:
        if not pixels:
            bodies.append(struct.pack("<hhhhI", 0, 0, 0, 0, END))
            continue
        left, right = min(x for x, _ in pixels), max(x for x, _ in pixels)
        top, bottom = min(y for _, y in pixels), max(y for _, y in pixels)
        width, height = right - left + 1, bottom - top + 1
        body = bytearray(struct.pack("<hhhh", -left, -top - height, width, height))
        for y in range(top, bottom + 1):
            x = left
            while x <= right:
                if (x, y) not in pixels:
                    x += 1
                    continue
                start = x
                while (x, y) in pixels:
                    x += 1
                body += struct.pack("<I", (x - start) | (y & 0x3FF) << 12 | (start & 0x3FF) << 22)
                body += bytes(index[pixels[i, y]] for i in range(start, x))
        body += struct.pack("<I", END)
        bodies.append(bytes(body))
    table, at = [], 4 + 4 * len(bodies)
    for body in bodies:
        table.append(at)
        at += len(body)
    head = struct.pack("<256H", *(colours + [0] * (256 - len(colours))))
    return head + struct.pack(f"<i{len(bodies)}i", len(bodies), *table) + b"".join(bodies)


def write_vd(path, blocks):
    """blocks: {slot: bytes}; a monster with every other slot empty."""
    offset = 4 + 12 * SLOTS
    index, data = bytearray(struct.pack("<hh", 6, 0)), bytearray()
    for slot in range(SLOTS):
        block = blocks.get(slot)
        index += struct.pack("<iii", offset + len(data), len(block), 0) if block else struct.pack("<iii", -1, -1, -1)
        data += block or b""
    path.write_bytes(index + data)


def write_fire(art_path, rest, frames, folder, scale=1.0):
    """fire_over.vd and fire_under.vd in `folder`, for a creature whose Cast is `frames`:
    (positions, turns) of its rig in each frame."""
    art = read_cast(art_path)
    over = [[{} for _ in frames] for _ in range(5)]
    under = [[{} for _ in frames] for _ in range(5)]
    for n, (at, turn) in enumerate(frames):
        flames = [flame(art[d][n % len(art[d])]) for d in range(3)]
        mouth_at, ahead = mouth(rest, at, turn, scale)
        for d in range(5):
            (over if d < 3 else under)[d][n] = place(flames, d, mouth_at, ahead)

    write_vd(folder / "fire_over.vd", {CAST * 5 + d: encode(over[d]) for d in range(3)})
    write_vd(folder / "fire_under.vd", {CAST * 5 + d: encode(under[d]) for d in (3, 4)})


def main():
    _, stand = poses.stands()
    rest = rig.rest_positions(stand)
    cast = json.loads((HERE / "motion.json").read_text())["Cast"]
    write_fire(sys.argv[1], rest, [rig.solve(rest, pose) for pose in cast], HERE)
    print("Wrote fire_over.vd and fire_under.vd")


if __name__ == "__main__":
    main()
