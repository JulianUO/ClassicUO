# SPDX-License-Identifier: BSD-2-Clause
"""Read-only access to the client files that wearables and humanoids need.

Layouts follow src/ClassicUO.Assets. Only .mul files are read (anim, art, gump, tiledata).
"""
import os
import struct

import numpy as np

PEOPLE_ACTIONS = [
    "WalkUnarmed", "WalkArmed", "RunUnarmed", "RunArmed", "Stand", "Fidget1", "Fidget2",
    "StandOnehandedAttack", "StandTwohandedAttack", "AttackOnehanded", "AttackUnarmed1", "AttackUnarmed2",
    "AttackTwohandedDown", "AttackTwohandedWide", "AttackTwohandedJab", "WalkWarmode", "CastDirected",
    "CastArea", "AttackBow", "AttackCrossbow", "GetHit", "Die1", "Die2", "OnmountRideSlow", "OnmountRideFast",
    "OnmountStand", "OnmountAttack", "OnmountAttackBow", "OnmountAttackCrossbow", "OnmountSlapHorse", "Turn",
    "AttackUnarmedAndWalk", "EmoteBow", "EmoteSalute", "Fidget3",
]
DIRECTIONS = 5          # stored facings; the client mirrors three of them to make eight
_END = 0x7FFF7FFF
_LAND_BYTES = 512 * (4 + 32 * 30)   # tiledata land section (7.0.9+ layout)


def rgb(c):
    return (((c >> 10) & 31) * 255 // 31, ((c >> 5) & 31) * 255 // 31, (c & 31) * 255 // 31)


class Frame:
    """One animation frame. (left, top) is the image's corner relative to the mobile's anchor."""

    def __init__(self, img, cx, cy):
        self.img, self.cx, self.cy = img, cx, cy
        h = img.shape[0]
        self.left, self.top = -cx, -(h + cy)

    def points(self):
        ys, xs = np.nonzero(self.img[..., 3])
        return np.stack([xs + 0.5 + self.left, ys + 0.5 + self.top], 1), self.img[ys, xs, :3]


class UoFiles:
    def __init__(self, folder):
        self.folder = folder
        self._aidx = self._table("anim.idx")
        self._anim = self._map("anim.mul")
        self._gidx = self._table("Gumpidx.mul")
        self._gump = self._map("Gumpart.mul")
        self._tidx = self._table("artidx.mul")
        self._art = self._map("art.mul")
        self._tiledata = self._map("tiledata.mul")

    def path(self, name):
        for f in os.listdir(self.folder):
            if f.lower() == name.lower():
                return os.path.join(self.folder, f)
        raise FileNotFoundError(os.path.join(self.folder, name))

    def _map(self, name):
        return np.memmap(self.path(name), dtype=np.uint8, mode="r")

    def _table(self, name):
        return np.fromfile(self.path(name), dtype="<i4").reshape(-1, 3)

    # ---- animations ---------------------------------------------------------

    @staticmethod
    def first_entry(body):
        if body < 200:
            return body * 110
        if body < 400:
            return 22000 + (body - 200) * 65
        return 35000 + (body - 400) * 175

    def block(self, body, action, direction):
        off, length, _ = self._aidx[self.first_entry(body) + action * DIRECTIONS + direction]
        if off < 0 or length <= 0:
            return []
        data = bytes(self._anim[off:off + length])
        palette = np.array([rgb(c) for c in struct.unpack_from("<256H", data, 0)], np.uint8)
        count = struct.unpack_from("<i", data, 512)[0]
        frames = []
        for offset in struct.unpack_from("<%dI" % count, data, 516):
            p = 512 + offset
            cx, cy, w, h = struct.unpack_from("<4h", data, p)
            p += 8
            img = np.zeros((max(h, 0), max(w, 0), 4), np.uint8)
            while w > 0 and h > 0:
                header = struct.unpack_from("<I", data, p)[0]
                p += 4
                if header == _END:
                    break
                run, y, x = header & 0xFFF, (header >> 12) & 0x3FF, (header >> 22) & 0x3FF
                x = (x - 1024 if x >= 512 else x) + cx
                y = (y - 1024 if y >= 512 else y) + cy + h
                img[y, x:x + run, :3] = palette[np.frombuffer(data, np.uint8, run, p)]
                img[y, x:x + run, 3] = 255
                p += run
            frames.append(Frame(img, cx, cy))
        return frames

    # ---- gumps and art ------------------------------------------------------

    def gump(self, gump_id):
        off, length, extra = self._gidx[gump_id]
        if off < 0 or length <= 0:
            return None
        w, h = (extra >> 16) & 0xFFFF, extra & 0xFFFF
        data = bytes(self._gump[off:off + length])
        img = np.zeros((h, w, 4), np.uint8)
        for y, start in enumerate(struct.unpack_from("<%di" % h, data, 0)):
            x, p = 0, start * 4
            while x < w:
                color, run = struct.unpack_from("<HH", data, p)
                p += 4
                if color:
                    img[y, x:x + run, :3] = rgb(color)
                    img[y, x:x + run, 3] = 255
                x += run
        return img

    def art(self, item):
        off, length, _ = self._tidx[item + 0x4000]
        if off < 0 or length <= 0:
            return None
        data = bytes(self._art[off:off + length])
        w, h = struct.unpack_from("<HH", data, 4)
        img = np.zeros((h, w, 4), np.uint8)
        for y, start in enumerate(struct.unpack_from("<%dH" % h, data, 8)):
            x, p = 0, 8 + 2 * h + start * 2
            while True:
                skip, run = struct.unpack_from("<HH", data, p)
                p += 4
                if skip + run == 0:
                    break
                x += skip
                for color in struct.unpack_from("<%dH" % run, data, p):
                    if color:
                        img[y, x, :3] = rgb(color)
                        img[y, x, 3] = 255
                    x += 1
                p += 2 * run
        return img

    # ---- tiledata -----------------------------------------------------------

    def item(self, item):
        off = _LAND_BYTES + (item // 32) * (4 + 32 * 41) + 4 + (item % 32) * 41
        raw = bytes(self._tiledata[off:off + 41])
        flags, weight, layer, count, anim, hue, light, height = struct.unpack_from("<QBBiHHHB", raw, 0)
        return {"id": item, "flags": flags, "weight": weight, "layer": layer, "anim": anim, "height": height,
                "name": raw[21:41].split(b"\0")[0].decode("latin1")}
