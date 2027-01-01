#!/usr/bin/env python3
"""The dragon's pose in every frame that has been animated. Writes poses.json.

Stand is joints.json. Walk is read off the profile view (facing 2) of body 12:
for each frame, the three lower joints of the two legs nearest the camera, in
pixels from the anchor. The far legs do the same half a cycle later. Body sway,
head and tail follow the silhouette's top, front and back ends.
"""

import json
import math
from pathlib import Path

HERE = Path(__file__).parent
ELEVATION = math.radians(27)

#        front elbow,  wrist,      paw,           hind knee,   hock,       paw
WALK = [((-1.4, -37), (5, -7),    (-0.7, 0),     (21, -44),   (29, -22),  (21, -7)),
        ((-1.1, -37), (1, -11),   (-9, -1),      (25, -43),   (29, -15),  (16, -3)),
        ((-3, -40),   (-6, -13),  (-15, -4),     (24, -38),   (44, -14),  (29, -3)),
        ((-3, -44),   (-17, -14), (-21, -7),     (26, -35),   (50, -14),  (40, -4)),
        ((-7, -46),   (-21, -19), (-28, -11),    (37, -31),   (56, -17),  (51, -6)),
        ((-13, -39),  (-31, -12), (-40, -3),     (50, -29),   (73, -14),  (66, -3)),
        ((-25, -40),  (-37, -11), (-49, -0.5),   (55, -26),   (83, -16),  (77, -3)),
        ((-20, -40),  (-27, -9),  (-37, 0),      (50, -27),   (74, -20),  (67, -6)),
        ((-9, -37),   (-14, -9),  (-23, 3),      (47, -28),   (62, -31),  (55, -11)),
        ((-3, -34),   (-4, -7),   (-15, 2),      (33, -40),   (43, -26),  (35, -9))]

FRONT = ("f_elbow", "f_wrist", "f_foot")
HIND = ("h_knee", "h_ankle", "h_foot")

# Per frame: top of the wing (x, y), tip of the snout (x, y), tip of the tail (x, y).
ENDS_STAND = ((-10.8, -169), (-67, -112.0), (172, -24.7))
ENDS_WALK = [((-9.9, -171), (-73, -109.9), (165, -29.7)), ((-9.2, -171), (-69, -109.4), (166, -24.2)),
             ((-7.9, -169), (-67, -108.7), (168, -20.7)), ((-7.2, -168), (-71, -107.1), (172, -22.5)),
             ((-6.0, -167), (-78, -104.4), (173, -19.9)), ((-4.0, -168), (-77, -106.5), (173, -12.8)),
             ((-2.8, -169), (-77, -109.2), (174, -14.0)), ((-2.5, -170), (-78, -109.9), (164, -17.4)),
             ((-3.9, -171), (-78, -110.2), (166, -18.8)), ((-5.9, -171), (-75, -110.0), (169, -23.9))]


def main():
    stand = json.loads((HERE / "joints.json").read_text())
    # Give the Stand pose both sides of every leg joint, so that all poses have the same names.
    mirrored = lambda p: [-p[0], p[1], p[2]]
    stand["f_shoulder_r"] = mirrored(stand["f_shoulder_l"])
    knee = stand["h_knee_l"]
    stand["h_knee_r"] = [-knee[0] - 4, knee[1] - 3, knee[2] + 6]

    ce, se = math.cos(ELEVATION), math.sin(ELEVATION)
    walk = []
    for frame in range(len(WALK)):
        pose = {name: list(p) for name, p in stand.items()}

        def moved(which):
            """How far an end of the silhouette is from where it is standing, as (dy, dz)."""
            x, y = ENDS_WALK[frame][which]
            x0, y0 = ENDS_STAND[which]
            return -(y - y0) / ce, -(x - x0)

        body, head, tail = moved(0), moved(1), moved(2)
        for name, p in pose.items():
            if name.startswith(("f_foot", "f_wrist", "f_elbow", "h_")):
                continue
            if name.startswith("tail"):
                k = 1.0 if name == "tail_tip" else int(name[4:]) / 6
                dy, dz = body[0] * (1 - k) + tail[0] * k, body[1] * (1 - k) + tail[1] * k
            elif name in ("snout", "skull"):
                dy, dz = head
            elif name.startswith("neck"):
                k = {"neck_top": 0.8, "neck_mid": 0.5, "neck_low": 0.2}[name]
                dy, dz = body[0] * (1 - k) + head[0] * k, body[1] * (1 - k) + head[1] * k
            else:
                dy, dz = body
            p[1] += dy
            p[2] += dz

        for side, shift, sign in (("l", 0, 1), ("r", len(WALK) // 2, -1)):
            marks = WALK[(frame + shift) % len(WALK)]
            for joints, points in ((FRONT, marks[:3]), (HIND, marks[3:])):
                for joint, (x, y) in zip(joints, points):
                    across = stand[f"{joint}_l"][0]  # the legs keep their width
                    pose[f"{joint}_{side}"] = [sign * across, (across * se - y) / ce, -x]
        walk.append(pose)

    poses = {"Stand": [stand], "Walk": walk}
    (HERE / "poses.json").write_text(json.dumps(poses) + "\n")
    print("Wrote poses.json:", ", ".join(f"{k} {len(v)}" for k, v in poses.items()))


if __name__ == "__main__":
    main()
