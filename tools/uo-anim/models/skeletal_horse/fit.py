#!/usr/bin/env python3
"""Reads the horse's movements off the game's art. Writes motion.json.

For every frame of every action of body 200, looks for the angles of the skeleton
that make a fleshed-out version of it cover the same pixels in all five stored
facings, starting from the frame before. The skeletal horse then moves exactly as
the game's horse does, so a rider sits on it the same way.

Needs numpy, a C compiler (../skeletal_dragon/fit.c does the drawing) and the
horse's animation, which is the game's and is not in the repository:
    uoanim extract --uo "<UO folder>" --body 200 -o h200.vd
    python3 fit.py h200.vd [Action ...]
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

import rig

HERE = Path(__file__).parent
ACTIONS = ["Walk", "Run", "Stand", "Eat", "Unknown", "Attack1", "Attack2", "Attack3", "Die1", "Fidget1", "Fidget2",
           "LieDown", "Die2"]
FALLING = ("Die1", "Die2", "LieDown")
# frames whose art is off in the game's file (the five facings are shifted by one): take the pose of another
BROKEN = {"Unknown": {0: 1}}

# ---- the art -----------------------------------------------------------------

LEFT, TOP, WIDTH, HEIGHT = -120, -140, 240, 190  # origin and size in sprite pixels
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
            frames = []
            for start in struct.unpack_from(f"<{count}i", block, 516):
                at = 512 + start + 8  # centre and size; the runs are already relative to the anchor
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
        x = pixels[:, 0] - LEFT
        y = pixels[:, 1] - TOP
        self.mask[y, x] = True
        self.area = self.mask.sum()
        away = np.where(self.mask, 0.0, FAR)
        reached = self.mask
        for k in range(1, int(FAR)):
            wider = grow(reached)
            away[wider & ~reached] = k
            reached = wider
        self.centre = np.array([x.mean() + 0.5, y.mean() + 0.5])
        self.bytes = np.ascontiguousarray(self.mask, np.uint8)
        self.far = np.ascontiguousarray(away, np.float32)


# ---- the fleshed-out skeleton ------------------------------------------------

BODY = [("hips", "back", 11, 11.5), ("back", "chest", 11.5, 11.5), ("chest", "neck0", 11, 8),
        ("neck0", "neck1", 8, 7), ("neck1", "neck2", 7, 6), ("neck2", "skull", 6, 5.5), ("skull", "muzzle", 6, 3.5),
        ("hips", "tail0", 9, 3), ("tail0", "tail1", 3, 3), ("tail1", "tail2", 3, 3), ("tail2", "tail_tip", 3, 2)]
for s, _ in rig.SIDES:
    BODY += [("chest", f"f_shoulder_{s}", 7, 5), (f"f_shoulder_{s}", f"f_elbow_{s}", 5.5, 4.5),
             (f"f_elbow_{s}", f"f_knee_{s}", 3.8, 2.6), (f"f_knee_{s}", f"f_fetlock_{s}", 2.4, 2.4),
             (f"f_fetlock_{s}", f"f_hoof_{s}", 2.5, 3.2),
             ("hips", f"h_hip_{s}", 9, 8), (f"h_hip_{s}", f"h_stifle_{s}", 8, 5.5),
             (f"h_stifle_{s}", f"h_hock_{s}", 5, 3), (f"h_hock_{s}", f"h_fetlock_{s}", 2.8, 2.4),
             (f"h_fetlock_{s}", f"h_hoof_{s}", 2.5, 3.2)]

NAMES = list(rig.NODES)
INDEX = {n: i for i, n in enumerate(NAMES)}
AB = np.array([[INDEX[a], INDEX[b]] for a, b, _, _ in BODY], np.int32).copy(order="C")
TRIANGLES = np.zeros((0, 3), np.int32)
RADII = np.array([[ra, rb] for _, _, ra, rb in BODY], float)

ELEVATION = math.radians(27)
VIEWS = []
for d in range(5):
    yaw = -math.pi / 4 * d
    c, s, ce, se = math.cos(yaw), math.sin(yaw), math.cos(ELEVATION), math.sin(ELEVATION)
    VIEWS.append(np.array([[c, 0, s], [-s * se, -ce, c * se]]))
ORIGIN = np.array([-LEFT, -TOP], float)


def compiled():
    library = Path(tempfile.gettempdir()) / "uo_horse_fit.so"
    source = HERE.parent / "skeletal_dragon" / "fit.c"
    subprocess.run(["gcc", "-O3", "-ffast-math", "-shared", "-fPIC", str(source), "-o", str(library), "-lm"], check=True)
    miss = ctypes.CDLL(str(library)).miss
    array = lambda kind: np.ctypeslib.ndpointer(kind, flags="C_CONTIGUOUS")
    miss.restype = ctypes.c_double
    miss.argtypes = [array(np.float64), array(np.int32), ctypes.c_int, array(np.int32), array(np.float64), ctypes.c_int,
                     array(np.uint8), array(np.float32), ctypes.c_int, ctypes.c_int, array(np.float32)]
    return miss


MISS = compiled()
FIELD = np.empty((HEIGHT, WIDTH), np.float32)


def draw(points, radii, target):
    """How badly the horse drawn at `points` misses the art; leaves its distances in FIELD."""
    return MISS(np.ascontiguousarray(points), TRIANGLES, 0, AB, radii, len(AB), target.bytes, target.far,
                WIDTH, HEIGHT, FIELD)


# ---- the search --------------------------------------------------------------

PARAMS = [("root", i) for i in range(3)]
for node, (_, axes) in rig.NODES.items():
    PARAMS += [(node, "xyz".index(a)) for a in axes]
SPREAD = np.array([10.0 if n == "root" else 12.0 if n in ("hips", "back", "chest") else 25.0
                   if n.startswith(("neck", "skull", "tail")) else 45.0 for n, _ in PARAMS])
LOW = np.full(len(PARAMS), -180.0)
HIGH = np.full(len(PARAMS), 180.0)
for i, (node, axis) in enumerate(PARAMS):
    if node[:-2] in rig.LIMITS and axis == 0:
        LOW[i], HIGH[i] = rig.LIMITS[node[:-2]]
    elif node[:-2] in rig.LIMITS:  # legs hardly splay
        LOW[i], HIGH[i] = -25, 25


def to_pose(v):
    pose = {"root": [float(v[0]), float(v[1]), float(v[2])]}
    for value, (node, axis) in zip(v[3:], PARAMS[3:]):
        pose.setdefault(node, [0.0, 0.0, 0.0])[axis] = float(value)
    return pose


def positions(rest, pose):
    at, _ = rig.solve(rest, pose)
    return np.array([at[n] for n in NAMES])


class Problem:
    def __init__(self, rest, targets, radii, before, stay=0.0012):
        self.rest, self.targets, self.radii, self.before, self.stay = rest, targets, np.ascontiguousarray(radii), before, stay

    def loss(self, v):
        at = positions(self.rest, to_pose(v))
        total = 0.0
        for view, target in zip(VIEWS, self.targets):
            total += draw(at @ view.T + ORIGIN, self.radii, target) / target.area
        change = ((v - self.before) / SPREAD) ** 2
        return total / 5 + self.stay * change.sum()

    def descend(self, v, steps=(16.0, 10.0, 6.0, 4.0, 2.5, 1.5)):
        v = np.clip(v, LOW, HIGH)
        best = self.loss(v)
        for step in steps:
            for _ in range(3):
                better = False
                for i in range(len(v)):
                    size = step * (0.4 if i < 3 else 1.0)
                    for delta in (size, -size):
                        value_i = min(HIGH[i], max(LOW[i], v[i] + delta))
                        if value_i == v[i]:
                            continue
                        trial = v.copy()
                        trial[i] = value_i
                        value = self.loss(trial)
                        if value < best - 1e-5:
                            best, v, better = value, trial, True
                            break
                if not better:
                    break
        return v, best

    def centred(self, v):
        """The same pose moved so that its middle falls on the middle of the art."""
        for _ in range(2):
            at = positions(self.rest, to_pose(v))
            rows, gaps = [], []
            for view, target in zip(VIEWS, self.targets):
                draw(at @ view.T + ORIGIN, self.radii, target)
                ys, xs = np.nonzero(FIELD < 0)
                rows.append(view)
                gaps.append(target.centre - (xs.mean() + 0.5, ys.mean() + 0.5))
            move = np.linalg.lstsq(np.vstack(rows), np.concatenate(gaps), rcond=None)[0]
            v = v.copy()
            v[:3] += move
        return v


AT = {p: i for i, p in enumerate(PARAMS)}


def guesses(v, seed, falling, count=1500):
    """The pose with body, neck and legs thrown into random places, the same ones on every run."""
    rng = np.random.default_rng(seed)
    for _ in range(count):
        guess = v.copy()
        guess[AT["hips", 0]] += rng.uniform(-45, 45)
        if falling and rng.random() < 0.7:
            guess[AT["hips", 2]] = rng.choice((-1, 1)) * rng.uniform(30, 100)
        guess[AT["neck0", 0]] += rng.uniform(-40, 70)
        guess[AT["neck1", 0]] += rng.uniform(-30, 50)
        guess[AT["skull", 0]] += rng.uniform(-30, 40)
        front, hind = rng.uniform(-60, 40), rng.uniform(-40, 50)
        bend_front, bend_hind = rng.uniform(0, 130), rng.uniform(-110, 0)
        for s, _ in rig.SIDES:
            lone = rng.uniform(-20, 20)
            guess[AT["f_shoulder_" + s, 0]] = front + lone
            guess[AT["f_knee_" + s, 0]] = bend_front
            guess[AT["h_hip_" + s, 0]] = hind - lone
            guess[AT["h_stifle_" + s, 0]] = -bend_hind * 0.7
            guess[AT["h_hock_" + s, 0]] = bend_hind
        yield np.clip(guess, LOW, HIGH)


def turned(v, falling):
    """The pose with the whole body turned every way it may end up while rearing or falling."""
    for pitch in (-75, -40, 0, 40, 75):
        for yaw in (-90, -45, 0, 45, 90):
            for roll in ((-95, -60, 0, 60, 95) if falling else (-20, 0, 20)):
                for bend in (0, 1):
                    guess = v.copy()
                    guess[AT["hips", 0]] = pitch
                    guess[AT["hips", 1]] = yaw
                    guess[AT["hips", 2]] = roll
                    if bend:
                        for s, _ in rig.SIDES:
                            guess[AT["f_knee_" + s, 0]] = 100
                            guess[AT["f_shoulder_" + s, 0]] = -40
                            guess[AT["h_stifle_" + s, 0]] = 60
                            guess[AT["h_hock_" + s, 0]] = -100
                    yield np.clip(guess, LOW, HIGH)


EASY = 0.16  # a loss this low means the pose is found


def calibrate(rest_joints, targets):
    """Joints and radii that best fit the Stand pose."""
    joints = {k: list(v) for k, v in rest_joints.items()}
    radii = RADII.copy()
    zero = np.zeros(len(PARAMS))

    def loss(j, r):
        at = np.array([rig.rest_positions(j)[n] for n in NAMES])
        total = 0.0
        for view, target in zip(VIEWS, targets):
            total += draw(at @ view.T + ORIGIN, np.ascontiguousarray(r), target) / target.area
        drift = sum((j[n][i] - rest_joints[n][i]) ** 2 for n in j for i in range(3))
        return total / 5 + 0.00006 * drift + 0.0004 * float(((r / RADII - 1) ** 2).sum())

    best = loss(joints, radii)
    for step in (3.0, 2.0, 1.0, 0.5):
        for _ in range(4):
            for name in joints:
                for axis in ((1, 2) if not name.endswith("_l") else (0, 1, 2)):
                    for delta in (step, -step):
                        joints[name][axis] += delta
                        value = loss(joints, radii)
                        if value < best - 1e-5:
                            best = value
                            break
                        joints[name][axis] -= delta
            for i in range(len(BODY)):
                for end in (0, 1):
                    for factor in (1 + step * 0.06, 1 - step * 0.06):
                        keep = radii[i, end]
                        radii[i, end] *= factor
                        value = loss(joints, radii)
                        if value < best - 1e-5:
                            best = value
                            break
                        radii[i, end] = keep
        print(f"calibration loss {best:.3f}", flush=True)
    return joints, radii


def fit_action(job):
    name, frames, radii, joints = job
    rest = rig.rest_positions(joints)
    stand = np.zeros(len(PARAMS))
    found, before = [], stand
    for n, targets in enumerate(frames):
        problem = Problem(rest, targets, radii, before)
        v, loss = problem.descend(before)
        if loss > EASY:  # too far from the frame before to walk there: look around
            starts = [stand, problem.centred(stand), before, problem.centred(before)]
            places = sorted(guesses(problem.centred(stand), n, name in FALLING), key=problem.loss)[:14]
            places += sorted(guesses(problem.centred(before), n + 100, name in FALLING), key=problem.loss)[:6]
            if loss > 2 * EASY or name in FALLING:
                coarse = [problem.centred(g) for g in turned(stand, name in FALLING)]
                places += sorted(coarse, key=problem.loss)[:16]
            results = sorted((problem.descend(problem.centred(p), (20.0, 12.0, 7.0)) for p in places + starts),
                             key=lambda r: r[1])
            for start, _ in results[:3]:
                other, value = problem.descend(start, (24.0, 12.0, 6.0, 3.0, 1.5))
                if value < loss:
                    v, loss = other, value
        v, loss = problem.descend(v, (10.0, 5.0, 2.5, 1.2, 0.6))
        print(f"{name} {n}: {loss:.3f}", flush=True)
        found.append(v)
        before = v
    # and back again: a frame is often easier to find from the one after it
    for n in range(len(frames) - 2, -1, -1):
        judge = Problem(rest, frames[n], radii, found[n], stay=0.0)
        now = judge.loss(found[n])
        if now <= EASY:
            continue
        v, value = judge.descend(found[n + 1], (12.0, 7.0, 3.0, 1.5, 0.7))
        if value < now - 0.005:
            found[n] = v
            print(f"{name} {n} from the next frame: {value:.3f}", flush=True)
    return name, found


def main():
    art = read_vd(sys.argv[1])
    wanted = sys.argv[2:] or [a for a in ACTIONS if a in art]
    targets = {a: [[Target(art[a][d][n]) for d in range(5)] for n in range(len(art[a][0]))] for a in art}

    marked = json.loads((HERE / "joints.json").read_text())
    fitted_file = HERE / "fitted.json"
    if fitted_file.exists():
        saved = json.loads(fitted_file.read_text())
        joints, radii = saved["joints"], np.array(saved["radii"])
    else:
        joints, radii = calibrate(marked, targets["Stand"][0])
        joints = {k: [round(c, 2) for c in v] for k, v in joints.items()}
        radii = np.round(radii, 2)
        fitted_file.write_text('{\n "joints": ' + json.dumps(joints) + ',\n "radii": ' + json.dumps(radii.tolist()) + "\n}\n")

    path = HERE / "motion.json"
    motion = json.loads(path.read_text()) if path.exists() else {}
    motion["Stand"] = [{}]

    def save():
        for name, frames in BROKEN.items():
            for bad, good in frames.items():
                if name in motion:
                    motion[name][bad] = motion[name][good]
        lines = []
        for name in ACTIONS:
            if name in motion:
                frames = [m if isinstance(m, dict) else {k: [round(x, 1) for x in p] for k, p in to_pose(m).items()
                                                          if any(abs(x) >= 0.05 for x in p)} for m in motion[name]]
                lines.append(f' "{name}": [\n' + ",\n".join("  " + json.dumps(f, separators=(",", ":")) for f in frames) + "\n ]")
        path.write_text("{\n" + ",\n".join(lines) + "\n}\n")

    # the longest first, so that the processors stay busy to the end
    searched = sorted((a for a in wanted if a != "Stand"), key=lambda a: -len(targets[a]))
    with Pool() as pool:
        for name, found in pool.imap_unordered(fit_action, [(a, targets[a], radii, joints) for a in searched], chunksize=1):
            motion[name] = found
            save()
            print("Done", name, flush=True)
    save()
    print("Wrote motion.json:", ", ".join(f"{a} {len(motion[a])}" for a in ACTIONS if a in motion))


if __name__ == "__main__":
    main()
