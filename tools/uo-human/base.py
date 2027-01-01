# SPDX-License-Identifier: BSD-2-Clause
"""The shared human base: where the body's parts are in every action, frame and facing.

Original equipment is used as markers. A helmet's frames hold only the helmet, so its pixels say where the
head is; gloves give the hands, boots the feet, a long spear the two-handed grip line. The same frame seen
from the five facings gives the 3D position.

    python3 base.py --uo "C:\\Games\\Ascension UO" --out base.json
"""
import argparse
import itertools
import json

import numpy as np

import camera
from uofiles import DIRECTIONS, PEOPLE_ACTIONS, UoFiles

BODIES = {"male": 400, "female": 401}
SINGLE = {"head": 928, "chest": 527, "hips": 529}       # close helmet, platemail chest, platemail legs
PAIRS = {"hands": 545, "feet": 477}                     # leather gloves, boots
POLE = 641                                              # long spear


def blobs(frame, limit=2):
    """Centroids of the largest connected groups of pixels."""
    mask = frame.img[..., 3] > 0
    seen = np.zeros_like(mask)
    found = []
    for y, x in zip(*np.nonzero(mask)):
        if seen[y, x]:
            continue
        stack, pixels = [(y, x)], []
        seen[y, x] = True
        while stack:
            cy, cx = stack.pop()
            pixels.append((cx, cy))
            for ny in range(max(cy - 1, 0), min(cy + 2, mask.shape[0])):
                for nx in range(max(cx - 1, 0), min(cx + 2, mask.shape[1])):
                    if mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
        found.append(pixels)
    found.sort(key=len, reverse=True)
    return [np.array(p).mean(0) + 0.5 + (frame.left, frame.top) for p in found[:limit] if len(p) >= 3]


def pole_ends(frame):
    """(tip, butt) of a straight weapon: ends of the principal axis, tip being the end with the grey head."""
    points, colors = frame.points()
    if len(points) < 10:
        return None
    centre = points.mean(0)
    axis = np.linalg.svd(points - centre, full_matrices=False)[2][0]
    along = (points - centre) @ axis
    colors = colors.astype(int)
    grey = (colors.max(1) - colors.min(1) < 30) & (colors.max(1) > 20)
    if grey.sum() < 3:
        return None
    if along[grey].mean() < along.mean():
        axis, along = -axis, -along
    return centre + axis * along.max(), centre + axis * along.min()


def single_point(views):
    seen = [(d, 0, v) for d, v in views.items()]
    if len(seen) < 2:
        return None
    xyz, residual = camera.triangulate(seen)
    return xyz[0], float(np.median(residual))


def pair_points(views):
    """Two like parts: which blob is which differs by view, so every labelling is tried."""
    both = {d: v for d, v in views.items() if len(v) == 2}
    if len(both) < 2:
        return None
    directions = sorted(both)
    best = None
    for flips in itertools.product((False, True), repeat=len(directions) - 1):
        seen = []
        for d, flip in zip(directions, (False,) + flips):
            a, b = both[d][::-1] if flip else both[d]
            seen += [(d, 0, a), (d, 1, b)]
        xyz, residual = camera.triangulate(seen, 2)
        score = float(np.median(residual))
        if best is None or score < best[1]:
            best = (xyz, score)
    return best


def frames_of(uo, body, action):
    return [uo.block(body, action, d) for d in range(DIRECTIONS)]


def build(uo):
    actions = {}
    for a, name in enumerate(PEOPLE_ACTIONS):
        bodies = {k: frames_of(uo, b, a) for k, b in BODIES.items()}
        markers = {k: frames_of(uo, b, a) for k, b in {**SINGLE, **PAIRS, "pole": POLE}.items()}
        count = len(bodies["male"][0])
        frames = []
        for f in range(count):
            def seen(part):
                return {d: markers[part][d][f] for d in range(DIRECTIONS)
                        if f < len(markers[part][d]) and markers[part][d][f].img.size}

            entry = {"body": {k: [[v[d][f].cx, v[d][f].cy, v[d][f].img.shape[1], v[d][f].img.shape[0]]
                                  if f < len(v[d]) else None for d in range(DIRECTIONS)] for k, v in bodies.items()}}
            for part in SINGLE:
                views = {d: b[0] for d, fr in seen(part).items() if (b := blobs(fr, 1))}
                solved = single_point(views)
                if solved:
                    entry[part] = record([solved[0]], solved[1], {d: [v] for d, v in views.items()})
            for part in PAIRS:
                views = {d: b for d, fr in seen(part).items() if (b := blobs(fr, 2))}
                solved = pair_points(views)
                if solved:
                    entry[part] = record(solved[0], solved[1], views)
            views = {d: e for d, fr in seen("pole").items() if (e := pole_ends(fr))}
            if len(views) >= 2:
                xyz, residual = camera.triangulate(
                    [(d, k, e[k]) for d, e in views.items() for k in (0, 1)], 2)
                entry["pole"] = record(xyz, float(np.median(residual)), views)
            frames.append(entry)
        actions[name] = frames
    return {"format": "uo-human-base/1", "elevation": 27, "bodies": BODIES,
            "coordinates": "3D: pixels, x sideways, y up, z forward, origin at the mobile's anchor. "
                           "uv: pixels from the anchor, u right, v down; 'seen' is per stored facing 0..4.",
            "actions": actions}


def record(xyz, residual, views):
    return {"xyz": np.round(np.asarray(xyz), 2).tolist(), "residual": round(residual, 2),
            "seen": {str(d): np.round(np.asarray(v), 2).tolist() for d, v in views.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--uo", required=True, help="game folder (read only)")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    base = build(UoFiles(args.uo))
    with open(args.out, "w") as out:
        json.dump(base, out, separators=(",", ":"), sort_keys=True)
    for part in list(SINGLE) + list(PAIRS) + ["pole"]:
        r = [fr[part]["residual"] for frames in base["actions"].values() for fr in frames if part in fr]
        total = sum(len(f) for f in base["actions"].values())
        print(f"{part:6s} {len(r):3d}/{total} frames, residual median {np.median(r):.2f} px, 90% {np.percentile(r, 90):.2f} px")


if __name__ == "__main__":
    main()
