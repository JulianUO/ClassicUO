"""The animation frames of a race: the human body's own frames, reshaped, with its head.

Where the head, chest, hips, hands and feet are in each frame comes from the shared human
base (tools/uo-human/base.py).
"""
import json
import os

import numpy as np
from PIL import Image

import head as H
import race
import shape
import uo

BASE = json.load(open(os.environ.get("UO_BASE", "base.json")))["actions"]
ACTIONS = [
    "WalkUnarmed", "WalkArmed", "RunUnarmed", "RunArmed", "Stand", "Fidget1", "Fidget2", "StandOnehandedAttack",
    "StandTwohandedAttack", "AttackOnehanded", "AttackUnarmed1", "AttackUnarmed2", "AttackTwohandedDown",
    "AttackTwohandedWide", "AttackTwohandedJab", "WalkWarmode", "CastDirected", "CastArea", "AttackBow",
    "AttackCrossbow", "GetHit", "Die1", "Die2", "OnmountRideSlow", "OnmountRideFast", "OnmountStand",
    "OnmountAttack", "OnmountAttackBow", "OnmountAttackCrossbow", "OnmountSlapHorse", "Turn",
    "AttackUnarmedAndWalk", "EmoteBow", "EmoteSalute", "Fidget3",
]
SIZE, ORIGIN = (200, 200), np.array([100.0, 140.0])   # working canvas and where the anchor is on it
UNIT = 0.55                                           # animation pixels of build change per paperdoll pixel


def point(frame, part, index=0):
    return np.array(frame[part]["xyz"][index], float)


def spine(frame):
    v = point(frame, "head") - point(frame, "chest")
    return v / np.linalg.norm(v)


REST = spine(BASE["Stand"][0])


def rotation(a, b):
    """The smallest rotation that takes unit vector a onto b."""
    v, c = np.cross(a, b), float(a @ b)
    if c < -0.999:
        return np.diag([1.0, -1.0, -1.0])
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1 + c)


def joints(frame, d):
    m = race.camera_matrix(d)
    out = {part: ORIGIN + m @ point(frame, part) for part in ("head", "chest", "hips")}
    for part in ("hands", "feet"):
        if part in frame:
            out[part] = [ORIGIN + m @ np.array(p, float) for p in frame[part]["xyz"]]
    return out


def remove_head(img, j):
    """Takes the human head off, whichever way the body is turned or lying."""
    head, chest = j["head"], j["chest"]
    up = (head - chest) / max(np.linalg.norm(head - chest), 1e-6)
    neck = head - up * 4.0
    yy, xx = np.mgrid[0:SIZE[1], 0:SIZE[0]]
    p = np.stack([xx + 0.5, yy + 0.5], -1)
    gone = (np.linalg.norm(p - head, axis=-1) <= 7.0) & ((p - neck) @ up > 0)
    out = img.copy()
    out[gone] = 0
    return out, gone


# fitted to the original human's head in the five facings: light from the front and above (not from one
# side), with shadows as deep as the originals'
HEAD_LIGHT = dict(light=(0.05, 0.5, 0.85), ambient=-6.0, diffuse=31.0, gain=1.08)


def sculpt_head(head, d, at, tilt, table):
    """head: the "head" of a race file. An elf only needs ears; an orc gets a whole new head."""
    cx, cy = at
    elf = head["type"] == "elf"
    gray, mat = H.render(H.elf_ears if elf else (lambda p: H.orc(p, head)), 24, 24,
                         (12 + cx - np.floor(cx), 12 + cy - np.floor(cy)), yaw=-45.0 * d, elevation=27,
                         scale=head["scale"], tilt=tilt, **HEAD_LIGHT)
    layer = race.paint(gray, mat, table, head["eyes"])
    if not elf:
        layer = race.outline(layer)
    full = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    full.alpha_composite(Image.fromarray(layer), (int(np.floor(cx)) - 12, int(np.floor(cy)) - 12))
    return full


def hands_in_front(frame, d, j):
    """Pixels of hands that are nearer the camera than the head, which the new head must not cover."""
    e = np.radians(27.0)
    yaw = np.radians(-45.0 * d)
    turn = np.array([[np.cos(yaw), 0, np.sin(yaw)], [0, 1, 0], [-np.sin(yaw), 0, np.cos(yaw)]])
    toward = np.array([0, np.sin(e), np.cos(e)]) @ turn
    yy, xx = np.mgrid[0:SIZE[1], 0:SIZE[0]]
    p = np.stack([xx + 0.5, yy + 0.5], -1)
    mask = np.zeros((SIZE[1], SIZE[0]), bool)
    for i, at in enumerate(j.get("hands", [])):
        if point(frame, "hands", i) @ toward > point(frame, "head") @ toward + 2:
            mask |= np.linalg.norm(p - at, axis=-1) <= 3.0
    return mask


def compose(spec, action, f, d, source, table=race.GREY):
    """One frame on the working canvas, skin in grey so the server's hue colours it."""
    entry = BASE[action][f]
    j = joints(entry, d)
    build, head = spec["build"], spec["head"]
    img = np.array(uo.layer(SIZE, (int(ORIGIN[0]), int(ORIGIN[1])), source, None, False))
    if build != "human":
        neck = j["head"] + (j["chest"] - j["head"]) * 0.22
        up = (j["head"] - j["chest"]) / max(np.linalg.norm(j["head"] - j["chest"]), 1e-6)
        yy, xx = np.mgrid[0:SIZE[1], 0:SIZE[0]]
        fixed = (np.stack([xx + 0.5, yy + 0.5], -1) - neck) @ up > 0      # the head and above
        fixed &= np.hypot(xx + 0.5 - j["head"][0], yy + 0.5 - j["head"][1]) <= 8
        grow = shape.bone_grow(img.shape[:2], build, j, UNIT)
        grow[fixed] = 0
        img = np.array(shape.warp(img, grow, fixed, UNIT, shape.RELIEF[build]))
    tilt = rotation(REST, spine(entry))
    at = j["head"]
    if head["type"] == "elf":
        out = sculpt_head(head, d, at, tilt, table)       # ears behind the head
        out.alpha_composite(Image.fromarray(img))
        return np.array(out)
    front = hands_in_front(entry, d, j) & (img[..., 3] > 0)
    body, gone = remove_head(img, j)
    front &= ~(np.linalg.norm(np.stack(np.mgrid[0:SIZE[1], 0:SIZE[0]][::-1], -1) + 0.5 - at, axis=-1) <= 4.0)
    out = Image.fromarray(body)
    race.over_body(out, sculpt_head(head, d, at, tilt, table), at[1] + 1)
    out = np.array(out)
    out[front] = img[front]
    return out


class Frame:
    """What the encoder wants: the picture and where the anchor is from its corner."""

    def __init__(self, canvas):
        ys, xs = np.nonzero(canvas[..., 3])
        if not len(ys):
            ys, xs = np.array([int(ORIGIN[1]) - 1]), np.array([int(ORIGIN[0])])
        left, top, right, bottom = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
        self.img = canvas[top:bottom, left:right].copy()
        self.cx = int(ORIGIN[0]) - int(left)
        self.cy = int(ORIGIN[1]) - int(top) - self.img.shape[0]


def block(spec, a, d):
    """All frames of one action seen from one facing."""
    sources = uo.anim(400, a, d)
    return [Frame(compose(spec, ACTIONS[a], f, d, source)) for f, source in enumerate(sources)]
