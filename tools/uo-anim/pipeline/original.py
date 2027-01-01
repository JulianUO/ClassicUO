"""The game's own creature that a new one is held against: how bright it is, and a picture
of the two standing side by side. Standard library only."""

import struct
import zlib

KINDS = {0: 22, 1: 13, 2: 35}  # actions of a monster, an animal and a human
GROUND = (105, 100, 82)
OUTLINE = (0, 220, 255)


def read_vd(path):
    """The 5-facing blocks of a .vd: a list of frames, each {(x, y) from the anchor: RGB555}."""
    data = path.read_bytes()
    _, kind = struct.unpack_from("<hh", data, 0)
    blocks = []
    for slot in range(KINDS[kind] * 5):
        offset, length, _ = struct.unpack_from("<iii", data, 4 + 12 * slot)
        if offset < 0 or length <= 0:
            blocks.append([])
            continue
        block = data[offset:offset + length]
        palette = struct.unpack_from("<256H", block, 0)
        count = struct.unpack_from("<i", block, 512)[0]
        frames = []
        for at in struct.unpack_from(f"<{count}I", block, 516):
            p = 512 + at
            _, _, width, height = struct.unpack_from("<hhhh", block, p)
            p += 8
            pixels = {}
            while width > 0 and height > 0:
                run = struct.unpack_from("<I", block, p)[0]
                p += 4
                if run == 0x7FFF7FFF:
                    break
                size, y, x = run & 0xFFF, (run >> 12) & 0x3FF, (run >> 22) & 0x3FF
                x -= 1024 if x >= 512 else 0
                y -= 1024 if y >= 512 else 0
                for k in range(size):
                    pixels[(x + k, y)] = palette[block[p]]
                    p += 1
            frames.append(pixels)
        blocks.append(frames)
    return blocks


def rgb(colour):
    return tuple(((colour >> shift) & 31) * 255 // 31 for shift in (10, 5, 0))


def around(x, y):
    return (x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)


def levels(path, stand):
    """Brightness of the darkest 5%, the middle and the lightest 5% of the creature standing,
    away from its outline: what "levels" in a spec takes."""
    blocks = read_vd(path)
    light = []
    for facing in range(5):
        pixels = blocks[stand * 5 + facing][0]
        for (x, y), colour in pixels.items():
            if all(q in pixels for q in around(x, y)):
                r, g, b = rgb(colour)
                light.append(0.299 * r + 0.587 * g + 0.114 * b)
    light.sort()
    if not light:
        raise SystemExit(f"{path.name} has no standing frames to measure")
    return [round(light[int(share * (len(light) - 1))]) for share in (0.05, 0.5, 0.95)]


def write_png(path, width, height, pixels):
    rows = b"".join(b"\0" + bytes(pixels[y * width * 3:(y + 1) * width * 3]) for y in range(height))

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def compare(new, stand, out, original=None, scale=2):
    """One row per stored facing, standing. With an original the columns are: the original,
    the new one, and the new one under the original's outline."""
    ours = read_vd(new)
    theirs = read_vd(original) if original else None
    columns = 3 if theirs else 1
    rows = []
    for facing in range(5):
        mine = ours[stand * 5 + facing][0]
        game = theirs[stand * 5 + facing][0] if theirs else {}
        xs = [x for x, _ in [*mine, *game]]
        ys = [y for _, y in [*mine, *game]]
        rows.append((mine, game, min(xs) - 4, min(ys) - 4, max(xs) + 5, max(ys) + 5))
    cell = max(right - left for _, _, left, _, right, _ in rows)
    width = cell * columns + 2 * (columns - 1)
    height = sum(bottom - top + 2 for _, _, _, top, _, bottom in rows)
    image = [(30, 30, 30)] * (width * height)
    line = 0
    for mine, game, left, top, right, bottom in rows:
        tall = bottom - top
        outline = [p for p in game if any(q not in game for q in around(*p))]
        shown = [(game, []), (mine, []), (mine, outline)] if theirs else [(mine, [])]
        for column, (pixels, over) in enumerate(shown):
            x0 = column * (cell + 2) + (cell - (right - left)) // 2
            for y in range(tall):
                start = (line + y) * width + column * (cell + 2)
                image[start:start + cell] = [GROUND] * cell
            for (x, y), colour in pixels.items():
                image[(line + y - top) * width + x0 + x - left] = rgb(colour)
            for x, y in over:
                image[(line + y - top) * width + x0 + x - left] = OUTLINE
        line += tall + 2
    big = bytearray()
    for y in range(height):
        row = bytes(c for pixel in image[y * width:(y + 1) * width] for c in pixel * scale)
        big += row * scale
    write_png(out, width * scale, height * scale, big)
