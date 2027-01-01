# SPDX-License-Identifier: BSD-2-Clause
"""Writes the client's own encodings: animation blocks, gumps and static art."""
import struct

import numpy as np


def color16(rgb):
    """8-bit channels to the client's 15 bits. 0 means transparent, so black becomes 1."""
    c = (np.asarray(rgb, np.uint32) * 31 + 127) // 255
    v = (c[..., 0] << 10) | (c[..., 1] << 5) | c[..., 2]
    return np.maximum(v, 1).astype(np.uint16)


def runs(mask_row):
    """(start, length) of each stretch of opaque pixels."""
    edges = np.flatnonzero(np.diff(np.concatenate(([0], mask_row.astype(np.int8), [0]))))
    return [(int(a), int(b - a)) for a, b in zip(edges[::2], edges[1::2])]


def anim_block(frames):
    """One (action, facing): a 256-colour palette shared by its frames, then the frames."""
    colors = [color16(f.img[..., :3]) for f in frames]
    used = [c[f.img[..., 3] > 0] for c, f in zip(colors, frames)]
    palette = np.unique(np.concatenate(used)) if used else np.zeros(0, np.uint16)
    if len(palette) > 256:
        raise ValueError("more than 256 colours in one block")
    table = np.zeros(256, np.uint16)
    table[:len(palette)] = palette
    body = bytearray(struct.pack("<i", len(frames))) + bytearray(4 * len(frames))
    for n, (frame, color) in enumerate(zip(frames, colors)):
        struct.pack_into("<I", body, 4 + 4 * n, len(body))
        h, w = frame.img.shape[:2]
        body += struct.pack("<4h", frame.cx, frame.cy, w, h)
        for y in range(h):
            for start, length in runs(frame.img[y, :, 3] > 0):
                x_rel, y_rel = start - frame.cx, y - frame.cy - h
                if not (-512 <= x_rel <= 511 and -512 <= y_rel <= 511):
                    raise ValueError("frame too far from its anchor")
                body += struct.pack("<I", length | (y_rel & 0x3FF) << 12 | (x_rel & 0x3FF) << 22)
                body += np.searchsorted(palette, color[y, start:start + length]).astype(np.uint8).tobytes()
        body += struct.pack("<I", 0x7FFF7FFF)
    return table.tobytes() + bytes(body)


def vd(blocks):
    """The .vd container UOFiddler imports: 175 (offset, length, extra) entries, then the blocks."""
    head = bytearray(struct.pack("<2h", 6, 2))
    offset = 4 + 12 * len(blocks)
    for block in blocks:
        head += struct.pack("<3i", offset, len(block), 0) if block else struct.pack("<3i", -1, -1, -1)
        offset += len(block or b"")
    return bytes(head) + b"".join(b or b"" for b in blocks)


def gump(img):
    """A loose Gumps/<id>.gump: width, height, then the rows as the archive stores them."""
    h, w = img.shape[:2]
    color = np.where(img[..., 3] > 0, color16(img[..., :3]), 0)
    lookup, rows = [], bytearray()
    for y in range(h):
        lookup.append(h + len(rows) // 4)
        x = 0
        while x < w:
            end = x + 1
            while end < w and color[y, end] == color[y, x]:
                end += 1
            rows += struct.pack("<2H", int(color[y, x]), end - x)
            x = end
    return struct.pack("<2I", w, h) + struct.pack("<%dI" % h, *lookup) + bytes(rows)


def art(img):
    """A loose Art/Statics/<item>.art: the same bytes as an art.mul entry."""
    h, w = img.shape[:2]
    color = color16(img[..., :3])
    lookup, rows = [], bytearray()
    for y in range(h):
        lookup.append(len(rows) // 2)
        x = 0
        for start, length in runs(img[y, :, 3] > 0):
            rows += struct.pack("<2H", start - x, length) + color[y, start:start + length].tobytes()
            x = start + length
        rows += struct.pack("<2H", 0, 0)
    return struct.pack("<I2H", 0, w, h) + struct.pack("<%dH" % h, *lookup) + bytes(rows)
