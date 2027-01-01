#!/usr/bin/env python3
"""Reads the dragon's movements off the game's art. Writes motion.json.

For every frame of every action of body 12, looks for the angles of the skeleton
that make a fleshed-out version of it cover the same pixels in all five stored
facings, starting from the frame before. What changed since the Stand pose is
then given to the skeleton of the wanted dragon. Walk is not searched: it is the
walk of poses.py expressed as angles.

Needs numpy, a C compiler (fit.c does the drawing) and the dragon's animation, which is the game's and is not in the
repository:
    uoanim extract --uo "<UO folder>" --body 12 -o d12.vd
    python3 fit.py d12.vd [Action ...]
"""

import ctypes
import json
import math
import struct
import subprocess
import sys
import tempfile
from multiprocessing import Pool
from pathlib import Path

import numpy as np

import poses
import rig

HERE = Path(__file__).parent
ACTIONS = ["Walk", "Stand", "Die1", "Die2", "Attack1", "Attack2", "Attack3", "Misc1", "Misc2", "Misc3", "Stumble",
           "SlapGround", "Cast", "GetHit1", "Misc4", "GetHit2", "GetHit3", "Fidget1", "Fidget2", "Fly", "Land",
           "DieInFlight"]
AIRBORNE = ("Fly", "Land", "DieInFlight")

# ---- the art -----------------------------------------------------------------

SCALE = 0.5  # the search works on half-size pictures
LEFT, TOP, WIDTH, HEIGHT = -260, -290, 260, 225  # origin in sprite pixels, size in half pixels
FAR = 8.0


def read_vd(path):
    """{action: [facing: [frame: (n, 2) pixels from the anchor]]}"""
    data = Path(path).read_bytes()
    out = {}
    for a, name in enumerate(ACTIONS):
        facings = []
        for d in range(5):
            offset, length, _ = struct.unpack_from("<iii", data, 4 + (a * 5 + d) * 12)
            if offset <= 0 or length <= 0:
                break
            block = data[offset:offset + length]
            count = struct.unpack_from("<i", block, 512)[0]
            starts = struct.unpack_from(f"<{count}i", block, 516)
            frames = []
            for start in starts:
                at = 512 + start
                at += 8  # centre and size; the runs are already relative to the anchor
                pixels = []
                while True:
                    header = struct.unpack_from("<I", block, at)[0]
                    at += 4
                    if header == 0x7FFF7FFF:
                        break
                    run = header & 0xFFF
                    y = (header >> 12) & 0x3FF
                    x = (header >> 22) & 0x3FF
                    x -= 1024 if x & 0x200 else 0
                    y -= 1024 if y & 0x200 else 0
                    pixels += [(x + i, y) for i in range(run)]
                    at += run
                frames.append(np.array(pixels))
            facings.append(frames)
        if len(facings) == 5:
            out[name] = facings
    return out


def grow(mask):
    wide = mask.copy()
    wide[1:] |= mask[:-1]
    wide[:-1] |= mask[1:]
    wide[:, 1:] |= wide[:, :-1]
    wide[:, :-1] |= wide[:, 1:]
    return wide


class Target:
    """One frame in one facing: where it is, and how far every other pixel is from it."""

    def __init__(self, pixels):
        self.mask = np.zeros((HEIGHT, WIDTH), bool)
        x = ((pixels[:, 0] - LEFT) * SCALE).astype(int)
        y = ((pixels[:, 1] - TOP) * SCALE).astype(int)
        self.mask[y, x] = True
        self.area = self.mask.sum()
        self.away = np.where(self.mask, 0.0, FAR)
        reached = self.mask
        for k in range(1, int(FAR)):
            wider = grow(reached)
            self.away[wider & ~reached] = k
            reached = wider
        self.centre = np.array([x.mean(), y.mean()])
        self.bytes = np.ascontiguousarray(self.mask, np.uint8)
        self.far = np.ascontiguousarray(self.away, np.float32)


# ---- the fleshed-out skeleton ------------------------------------------------

BODY = [("back", "hips", 12, 13), ("shoulders", "back", 14, 12), ("neck_low", "shoulders", 9, 14),
        ("neck_mid", "neck_low", 7, 8), ("neck_top", "neck_mid", 6, 7), ("skull", "neck_top", 7, 6),
        ("skull", "snout", 9, 4), ("hips", "tail1", 11, 8), ("tail1", "tail2", 8, 6), ("tail2", "tail3", 6, 5),
        ("tail3", "tail4", 5, 4), ("tail4", "tail5", 4, 3), ("tail5", "tail_tip", 3, 1)]
SKIN = []  # triangles of wing
for s, _ in rig.SIDES:
    BODY += [("shoulders", f"f_shoulder_{s}", 9, 8), (f"f_shoulder_{s}", f"f_elbow_{s}", 8, 6),
             (f"f_elbow_{s}", f"f_wrist_{s}", 5, 4), (f"f_wrist_{s}", f"f_foot_{s}", 5, 6),
             ("hips", f"h_hip_{s}", 11, 10), (f"h_hip_{s}", f"h_knee_{s}", 9, 7),
             (f"h_knee_{s}", f"h_ankle_{s}", 5, 4), (f"h_ankle_{s}", f"h_foot_{s}", 4, 6),
             (f"wing_{s}", f"w_elbow_{s}", 6, 5), (f"w_elbow_{s}", f"w_wrist_{s}", 5, 4),
             (f"w_wrist_{s}", f"w_mid_{s}", 3, 2), (f"w_mid_{s}", f"w_tip_{s}", 2, 1),
             (f"w_wrist_{s}", f"w_second_end_{s}", 2, 1), (f"w_wrist_{s}", f"w_web_{s}", 2, 1)]
    SKIN += [(f"wing_{s}", f"w_elbow_{s}", f"w_wrist_{s}"), (f"w_wrist_{s}", f"w_mid_{s}", f"w_tip_{s}"),
             (f"w_wrist_{s}", f"w_tip_{s}", f"w_second_end_{s}"), (f"w_wrist_{s}", f"w_second_end_{s}", f"w_web_{s}"),
             (f"w_wrist_{s}", f"w_web_{s}", f"w_elbow_{s}"), (f"w_elbow_{s}", f"w_web_{s}", f"flank_{s}"),
             (f"w_elbow_{s}", f"flank_{s}", f"wing_{s}")]

NAMES = list(rig.NODES)
INDEX = {n: i for i, n in enumerate(NAMES)}
A = [INDEX[a] for a, _, _, _ in BODY]
B = [INDEX[b] for _, b, _, _ in BODY]
T = np.array([[INDEX[n] for n in tri] for tri in SKIN], np.int32)
AB = np.array([A, B], np.int32).T.copy(order="C")

ELEVATION = math.radians(27)
VIEWS = []
for d in range(5):
    yaw = -math.pi / 4 * d
    c, s, ce, se = math.cos(yaw), math.sin(yaw), math.cos(ELEVATION), math.sin(ELEVATION)
    # to half pixels: x = X c + Z s, y = -(Y ce - (-X s + Z c) se)
    VIEWS.append(np.array([[c, 0, s], [-s * se, -ce, c * se]]) * SCALE)
ORIGIN = np.array([-LEFT * SCALE, -TOP * SCALE])

def compiled():
    library = Path(tempfile.gettempdir()) / "uo_dragon_fit.so"
    subprocess.run(["gcc", "-O3", "-ffast-math", "-shared", "-fPIC", str(HERE / "fit.c"), "-o", str(library), "-lm"], check=True)
    miss = ctypes.CDLL(str(library)).miss
    array = lambda kind: np.ctypeslib.ndpointer(kind, flags="C_CONTIGUOUS")
    miss.restype = ctypes.c_double
    miss.argtypes = [array(np.float64), array(np.int32), ctypes.c_int, array(np.int32), array(np.float64), ctypes.c_int,
                     array(np.uint8), array(np.float32), ctypes.c_int, ctypes.c_int, array(np.float32)]
    return miss


MISS = compiled()
FIELD = np.empty((HEIGHT, WIDTH), np.float32)


def draw(points, radii, target):
    """How badly the dragon drawn at `points` misses the art; leaves its distances in FIELD."""
    return MISS(np.ascontiguousarray(points), T, len(T), AB, radii, len(AB), target.bytes, target.far, WIDTH, HEIGHT, FIELD)


# ---- the search --------------------------------------------------------------

PARAMS = [("root", i) for i in range(3)]
for node, (_, axes) in rig.NODES.items():
    PARAMS += [(node, "xyz".index(a)) for a in axes]
IS_ROOT = np.array([p[0] == "root" for p in PARAMS])
SPREAD = np.array([12.0 if p[0] == "root" else 25.0 if p[0].startswith(("tail", "neck", "back", "should", "skull"))
                   else 20.0 if p[0] == "hips" else 45.0 for p in PARAMS])
# pairs that a symmetrical pose keeps as mirror images
MIRROR = []
for i, (node, axis) in enumerate(PARAMS):
    if node.endswith("_l"):
        MIRROR.append((i, PARAMS.index((node[:-2] + "_r", axis)), 1.0 if axis == 0 else -1.0))
M_L, M_R, M_SIGN = (np.array(v) for v in zip(*MIRROR))
M_L, M_R = M_L.astype(int), M_R.astype(int)


def to_pose(v):
    pose = {"root": [float(v[0]), float(v[1]), float(v[2])]}
    for value, (node, axis) in zip(v[3:], PARAMS[3:]):
        pose.setdefault(node, [0.0, 0.0, 0.0])[axis] = float(value)
    return pose


def positions(rest, pose):
    at, _ = rig.solve(rest, pose)
    return np.array([at[n] for n in NAMES])


# In these actions the dragon moves the same on both sides, which halves what there is to find.
SYMMETRIC = ("Die2", "Attack1", "Attack3", "Stumble", "SlapGround", "Cast", "Fly", "Land")
RIGHT = set(M_R.tolist())
# turning to one side or leaning, which a symmetrical dragon does not do (its tail may)
SIDEWAYS = [i for i, (node, axis) in enumerate(PARAMS)
            if axis != 0 and not node.endswith(("_l", "_r")) and not node.startswith(("tail", "root"))]


class Problem:
    def __init__(self, rest, targets, radii, before, mirror_of=None):
        self.rest, self.targets, self.radii, self.before = rest, targets, np.ascontiguousarray(radii * SCALE), before
        self.mirror_of = mirror_of  # the Stand pose, if the right side is to copy the left one's movement

    def tied(self, v):
        if self.mirror_of is None:
            return v
        v = v.copy()
        v[M_R] = self.mirror_of[M_R] + M_SIGN * (v[M_L] - self.mirror_of[M_L])
        v[SIDEWAYS] = self.mirror_of[SIDEWAYS]
        v[0] = self.mirror_of[0]
        return v

    def loss(self, v):
        v = self.tied(v)
        at = positions(self.rest, to_pose(v))
        total = 0.0
        for view, target in zip(VIEWS, self.targets):
            total += draw(at @ view.T + ORIGIN, self.radii, target) / target.area
        # stay near the frame before, and symmetrical unless the art says otherwise
        change = ((v - self.before) / SPREAD) ** 2
        odd = ((v[M_L] - v[M_R] * M_SIGN) / 40.0) ** 2
        return total / 5 + 0.0012 * change.sum() + (0.0015 * odd.sum() if self.mirror_of is None else 0.0)

    def descend(self, v, steps=(16.0, 10.0, 6.0, 4.0, 2.5, 1.5)):
        best = self.loss(v)
        for step in steps:
            for _ in range(3):
                better = False
                for i in range(len(v)):
                    if self.mirror_of is not None and (i in RIGHT or i in SIDEWAYS or i == 0):
                        continue
                    size = step * (0.6 if IS_ROOT[i] else 1.0)
                    for delta in (size, -size):
                        trial = v.copy()
                        trial[i] += delta
                        value = self.loss(trial)
                        if value < best - 1e-5:
                            best, v, better = value, trial, True
                            break
                # both wings together, which one at a time would not find
                for i, j, sign in zip(M_L, M_R, M_SIGN):
                    if self.mirror_of is not None or not PARAMS[i][0].startswith("w"):
                        continue
                    for delta in (step, -step):
                        trial = v.copy()
                        trial[i] += delta
                        trial[j] += delta * sign
                        value = self.loss(trial)
                        if value < best - 1e-5:
                            best, v, better = value, trial, True
                            break
                if not better:
                    break
        return self.tied(v), best

    def centred(self, v):
        """The same pose moved so that its middle falls on the middle of the art."""
        for _ in range(2):
            at = positions(self.rest, to_pose(v))
            rows, gaps = [], []
            for view, target in zip(VIEWS, self.targets):
                draw(at @ view.T + ORIGIN, self.radii, target)
                ys, xs = np.nonzero(FIELD < 0)
                rows.append(view)
                gaps.append(target.centre - (xs.mean(), ys.mean()))
            move = np.linalg.lstsq(np.vstack(rows), np.concatenate(gaps), rcond=None)[0]
            v = v.copy()
            v[:3] += move
        return v


def guesses(v, seed, count=1500):
    """The pose with wings, body and legs thrown into random places, the same ones on every run."""
    at = {p: i for i, p in enumerate(PARAMS)}
    rng = np.random.default_rng(seed)
    for _ in range(count):
        guess = v.copy()
        roll, yaw, pitch = rng.uniform(-130, 60), rng.uniform(-60, 60), rng.uniform(-50, 50)
        bend = rng.uniform(-60, 60, 3)
        front, hind = rng.uniform(-50, 50, 2)
        for s, sign in rig.SIDES:
            guess[at["wing_" + s, 0]] = pitch
            guess[at["wing_" + s, 1]] = yaw * sign
            guess[at["wing_" + s, 2]] = roll * sign
            guess[at["w_elbow_" + s, 2]] = bend[0] * sign
            guess[at["w_elbow_" + s, 1]] = bend[1] * sign
            guess[at["w_wrist_" + s, 2]] = bend[2] * sign
            guess[at["f_shoulder_" + s, 0]] += front
            guess[at["h_hip_" + s, 0]] += hind
        guess[at["hips", 0]] += rng.uniform(-30, 30)
        yield guess


EASY = 0.4  # a loss this low means the pose is found
RADII = np.array([[ra, rb] for _, _, ra, rb in BODY], float)


def calibrate(rest, targets):
    """Radii of the flesh, and the small corrections to the Stand pose, that best fit it."""
    radii = RADII.copy()
    v = np.zeros(len(PARAMS))
    for _ in range(2):
        v, loss = Problem(rest, targets, radii, v).descend(v, (6.0, 3.0, 1.5))
        problem = Problem(rest, targets, radii, v)
        best = problem.loss(v)
        for i in range(len(BODY)):
            for factor in (1.25, 0.8):
                trial = radii.copy()
                trial[i] *= factor
                problem.radii = np.ascontiguousarray(trial * SCALE)
                value = problem.loss(v)
                if value < best - 1e-5:
                    best, radii = value, trial
                    break
        print(f"calibration loss {best:.3f}", flush=True)
    return radii, v


def fit_action(job):
    name, frames, radii, stand = job
    game, _ = poses.stands()
    rest = rig.rest_positions(game)
    found, before = [], stand
    for n, targets in enumerate(frames):
        problem = Problem(rest, targets, radii, before, stand if name in SYMMETRIC else None)
        v, loss = problem.descend(before)
        if loss > EASY:  # too far from the frame before to walk there: look around
            places = sorted(guesses(problem.centred(stand), n), key=problem.loss)[:12]
            places += [before, problem.centred(before)]
            if name.startswith("Die"):
                for roll in (-70, 70):
                    guess = before.copy()
                    guess[PARAMS.index(("hips", 2))] += roll
                    places.append(guess)
            results = sorted((problem.descend(problem.centred(p), (20.0, 12.0, 7.0)) for p in places), key=lambda r: r[1])
            for start, _ in results[:2]:
                other, value = problem.descend(start, (24.0, 12.0, 6.0, 3.0, 1.5))
                if value < loss:
                    v, loss = other, value
        v, loss = problem.descend(v, (10.0, 5.0, 2.5, 1.5))
        print(f"{name} {n}: {loss:.3f}", flush=True)
        found.append(v)
        before = v
    return name, found


def angles_of(rest, target):
    """The angles that put the joints of the skeleton where `target` has them."""
    names = [n for n in target if n in rig.NODES]
    want = dict(target)
    for s, sx in rig.SIDES:
        h = target["hips"]
        want[f"h_hip_{s}"] = (h[0] + sx * 10, h[1] - 4, h[2] + 2)
        names.append(f"h_hip_{s}")

    def error(v):
        at, _ = rig.solve(rest, to_pose(v))
        # the paws matter most; the elbows and knees may give, the bones keep their length
        weigh = lambda n: 3.0 if "foot" in n or "wrist" in n else 0.4 if "elbow" in n or "knee" in n else 1.0
        off = sum(weigh(n) * (at[n][i] - want[n][i]) ** 2 for n in names for i in range(3))
        return off + 0.02 * float(((v[3:]) ** 2).sum())

    v = np.zeros(len(PARAMS))
    best = error(v)
    for step in (16.0, 8.0, 4.0, 2.0, 1.0, 0.5):
        better = True
        while better:
            better = False
            for i in range(len(v)):
                for delta in (step, -step):
                    trial = v.copy()
                    trial[i] += delta
                    value = error(trial)
                    if value < best - 0.5:
                        best, v, better = value, trial, True
                        break
    return v


# how far the snout points below level in each frame, in degrees, as the art shows it
HEAD = {"Die1": [-20, -30, 0, 15], "Die2": [-5, 5, 10, 10], "Attack1": [-5, 8, 10, 12], "Attack2": [0, -5, 5, 15],
        "Attack3": [-15, -15, 0, 5], "Stumble": [-10, -30, -45, -25], "SlapGround": [12, 15, 12, 8, 5],
        "Cast": [0, 0, 0, 0, 0, -5, 0, 5, 10, 12, 12, 12, 10, 6, 0], "GetHit2": [-5, -10, -5], "GetHit3": [0, -5, 0],
        "Fidget1": [0, -8, -10, 0, 0], "Fidget2": [0, 0, -5, 0, 0], "Fly": [5], "Land": [0, -5, -5],
        "DieInFlight": [5, 0, -15, -30, -35, 0, 25]}


def with_head(rest, name, n, pose):
    """The pose with the head turned as in HEAD, keeping it within reach of the neck's heading."""
    _, turn = rig.solve(rest, pose)
    heading = lambda m: math.degrees(math.atan2(m[0][2], m[2][2]))
    body, neck = heading(turn["hips"]), heading(turn["neck_top"])
    aim = body + max(-35.0, min(35.0, (neck - body + 180) % 360 - 180))
    pitch = HEAD[name][n % len(HEAD[name])]
    wanted = rig.rotation((pitch, aim, 0))
    back = tuple(zip(*turn["neck_top"]))  # the inverse of a turn is its transpose
    m = rig.matmul(back, wanted)
    local = (math.degrees(math.asin(max(-1.0, min(1.0, -m[1][2])))), math.degrees(math.atan2(m[0][2], m[2][2])),
             math.degrees(math.atan2(m[1][0], m[1][1])))
    return {**pose, "skull": [round(a, 1) for a in local]}


def lowest_foot(rest, v):
    at, _ = rig.solve(rest, to_pose(v))
    return min(at[f"{leg}_{s}"][1] for leg in ("f_foot", "h_foot") for s in "lr")


def main():
    art = read_vd(sys.argv[1])
    wanted_actions = sys.argv[2:] or [a for a in ACTIONS if a in art]
    game, wanted = poses.stands()
    # the wings' other nodes come from the joints
    rest, new_rest = rig.rest_positions(game), rig.rest_positions(wanted)
    targets = {a: [[Target(art[a][d][n]) for d in range(5)] for n in range(len(art[a][0]))] for a in art}

    radii, stand = calibrate(rest, targets["Stand"][0])
    path = HERE / "motion.json"
    motion = json.loads(path.read_text()) if path.exists() else {}
    walk = json.loads((HERE / "poses.json").read_text())["Walk"]
    motion["Walk"] = [angles_of(new_rest, pose) for pose in walk]
    motion["Stand"] = [np.zeros(len(PARAMS))]

    def save():
        lines = []
        for name in ACTIONS:
            if name in motion:
                frames = [m if isinstance(m, dict) else {k: [round(x, 1) for x in p] for k, p in to_pose(m).items()
                                                          if any(abs(x) >= 0.05 for x in p)} for m in motion[name]]
                for f in frames:  # the very end of the tail shows in too few pixels to be found
                    if "tail5" in f:
                        f["tail5"] = [max(-20.0, min(20.0, a)) for a in f["tail5"]]
                if name in HEAD:
                    frames = [with_head(new_rest, name, n, f) for n, f in enumerate(frames)]
                lines.append(f' "{name}": [\n' + ",\n".join("  " + json.dumps(f, separators=(",", ":")) for f in frames) + "\n ]")
        path.write_text("{\n" + ",\n".join(lines) + "\n}\n")

    # the longest first, so that the processors stay busy to the end
    searched = sorted((a for a in wanted_actions if a not in ("Walk", "Stand")), key=lambda a: -len(targets[a]))
    with Pool() as pool:
        jobs = [(a, targets[a], radii, stand) for a in searched]
        for name, found in pool.imap_unordered(fit_action, jobs, chunksize=1):
            frames = []
            for v in found:
                new = v - stand  # what has changed since standing
                if name not in AIRBORNE:  # the feet of the two dragons leave the ground alike
                    new[1] += ((lowest_foot(rest, v) - lowest_foot(rest, stand))
                               - (lowest_foot(new_rest, new) - lowest_foot(new_rest, np.zeros(len(PARAMS)))))
                frames.append(new)
            motion[name] = frames
            save()
            print("Done", name, flush=True)
    save()
    print("Wrote motion.json:", ", ".join(f"{a} {len(motion[a])}" for a in ACTIONS if a in motion))


if __name__ == "__main__":
    main()
