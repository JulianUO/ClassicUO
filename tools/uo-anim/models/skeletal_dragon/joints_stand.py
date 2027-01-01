#!/usr/bin/env python3
"""Where the dragon's joints are in its Stand pose, recovered from its own five views.

The marks below were read by hand off body 12 (the dragon) in anim.mul, on views
magnified 7 times. With the camera known (27 degrees of elevation, 45 degrees
between facings) two or more views give each joint's position in 3D.
Writes joints.json: pixels of UO art, x right, y up, z to the dragon's front.
"""

import json
import math
from pathlib import Path

ZOOM = 7
ORIGIN = {0: (-60, -150), 1: (-80, -170), 2: (-70, -170), 4: (-40, -160)}  # of each magnified view
ELEVATION = math.radians(27)

# joint: {facing: (x, y) on the magnified view}. "_l" is the dragon's left.
MARKS = {
    "snout":      {2: (45, 408), 1: (235, 545), 0: (420, 455)},
    "skull":      {2: (235, 395), 1: (385, 495), 4: (285, 175), 0: (420, 385)},
    "neck_top":   {2: (215, 470), 1: (378, 570), 4: (278, 270)},
    "neck_mid":   {2: (200, 590), 1: (375, 660), 4: (275, 395)},
    "neck_low":   {2: (270, 700), 1: (405, 745), 4: (290, 490)},
    "shoulders":  {2: (390, 735), 1: (545, 735), 4: (300, 590)},
    "back":       {2: (560, 745), 1: (680, 720), 4: (315, 690)},
    "hips":       {2: (760, 740), 1: (815, 690), 4: (330, 820)},
    "tail1":      {2: (900, 810), 1: (900, 760), 4: (370, 960)},
    "tail2":      {2: (1080, 945), 1: (1010, 815), 4: (395, 1100)},
    "tail3":      {2: (1260, 1080), 1: (1130, 840), 4: (370, 1260)},
    "tail4":      {2: (1450, 1135), 1: (1240, 815), 4: (318, 1390)},
    "tail5":      {2: (1600, 1095), 1: (1305, 740), 4: (295, 1500)},
    "tail_tip":   {2: (1695, 1012), 1: (1332, 645), 4: (385, 1553)},

    "f_shoulder_l": {2: (370, 830), 1: (555, 850), 0: (545, 700)},
    "f_elbow_l":    {2: (470, 950), 1: (668, 955), 0: (615, 800)},
    "f_wrist_l":    {2: (425, 1140), 1: (655, 1150), 0: (625, 985)},
    "f_foot_l":     {2: (360, 1195), 1: (600, 1215), 0: (610, 1050)},
    "f_elbow_r":    {2: (285, 870), 1: (290, 900), 0: (200, 870)},
    "f_wrist_r":    {2: (225, 950), 1: (190, 1065), 0: (170, 1045)},
    "f_foot_r":     {2: (170, 985), 1: (130, 1130), 0: (135, 1125)},

    "h_knee_l":     {2: (745, 885), 1: (835, 860)},
    "h_ankle_l":    {2: (740, 1060), 1: (815, 975), 4: (185, 1040)},
    "h_foot_l":     {2: (665, 1170), 1: (755, 1085), 4: (170, 1125)},
    "h_ankle_r":    {2: (700, 985), 4: (465, 1045)},
    "h_foot_r":     {2: (620, 1045), 4: (500, 1110)},

    "w_elbow_l":  {2: (445, 520), 1: (650, 500), 0: (545, 320)},
    "w_wrist_l":  {2: (477, 242), 1: (712, 228), 0: (650, 18), 4: (68, 80)},
    "w_mid_l":    {2: (1000, 680), 1: (1090, 420), 4: (32, 620)},
    "w_tip_l":    {2: (1418, 940), 1: (1343, 636), 4: (90, 1200)},
    "w_web_l":    {2: (805, 610), 1: (900, 500), 4: (95, 660)},
    "w_elbow_r":  {2: (405, 420), 1: (375, 350), 0: (270, 320)},
    "w_wrist_r":  {2: (422, 30), 1: (345, 80), 0: (188, 18), 4: (522, 35)},
    "w_mid_r":    {2: (960, 320), 4: (625, 500)},
    "w_tip_r":    {2: (1303, 708), 4: (668, 1172)},
    "w_web_r":    {2: (800, 420), 4: (545, 640)},
}


def solve3(rows, values):
    """Least squares for three unknowns by the normal equations."""
    a = [[sum(r[i] * r[j] for r in rows) for j in range(3)] for i in range(3)]
    b = [sum(r[i] * v for r, v in zip(rows, values)) for i in range(3)]
    for c in range(3):
        pivot = max(range(c, 3), key=lambda k: abs(a[k][c]))
        a[c], a[pivot], b[c], b[pivot] = a[pivot], a[c], b[pivot], b[c]
        for k in range(c + 1, 3):
            f = a[k][c] / a[c][c]
            a[k] = [x - f * y for x, y in zip(a[k], a[c])]
            b[k] -= f * b[c]
    out = [0.0] * 3
    for c in (2, 1, 0):
        out[c] = (b[c] - sum(a[c][k] * out[k] for k in range(c + 1, 3))) / a[c][c]
    return out


def rows_for(facing):
    """How x, y, z move a point on screen (right, down) in a stored facing."""
    yaw = math.radians(-45 * facing)
    c, s = math.cos(yaw), math.sin(yaw)
    ce, se = math.cos(ELEVATION), math.sin(ELEVATION)
    return (c, 0.0, s), (-s * se, -ce, c * se)


def main():
    joints, errors = {}, []
    for name, marks in MARKS.items():
        rows, values = [], []
        for facing, (px, py) in marks.items():
            ox, oy = ORIGIN[facing]
            right, down = rows_for(facing)
            rows += [right, down]
            values += [px / ZOOM + ox, py / ZOOM + oy]
        point = solve3(rows, values)
        error = math.sqrt(sum((sum(r[i] * point[i] for i in range(3)) - v) ** 2 for r, v in zip(rows, values)) / len(marks))
        joints[name] = [round(v, 2) for v in point]
        errors.append((error, name))

    Path(__file__).with_name("joints.json").write_text(json.dumps(joints, indent=1) + "\n")
    for name, p in joints.items():
        e = dict((n, v) for v, n in errors)[name]
        print(f"{name:14} x={p[0]:7.1f} y={p[1]:7.1f} z={p[2]:7.1f}   error={e:4.1f} px")


if __name__ == "__main__":
    main()
