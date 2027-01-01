"""Fits a family's skeleton to a creature's mesh and gives it the family's movements.

Everything here is in UO pixels: X to the creature's left, Y up, Z to its front."""

import math

# joints the family computes from others; they are not marked
DERIVED = ("jaw", "tail0", "h_hip_", "wing_", "w_second_", "w_inner_", "flank_")
PARTS = {"wings": ("wing_", "w_"), "tail": ("tail",)}
# how thick the flesh around each bone is, as a part of the creature's height
THICK = {"hips": 0.11, "back": 0.11, "shoulders": 0.11, "neck": 0.045, "skull": 0.045, "jaw": 0.03, "tail": 0.03,
         "f_shoulder": 0.04, "f_elbow": 0.025, "f_wrist": 0.02, "h_hip": 0.05, "h_knee": 0.03, "h_ankle": 0.02}


def editable(name):
    return not name.startswith(DERIVED)


# ---- the mesh ----------------------------------------------------------------

def normalize(primitives, turn, height, feet_z):
    """Turns the mesh to face +Z, makes it `height` pixels tall, puts its lowest point on the
    ground, centres it sideways and puts its feet where the family's are."""
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    spin = lambda p: (p[0] * c + p[2] * s, p[1], -p[0] * s + p[2] * c)
    for p in primitives:
        p["positions"] = [spin(v) for v in p["positions"]]
        p["normals"] = [spin(v) for v in p["normals"]]
    points = [v for p in primitives for v in p["positions"]]
    low = [min(v[i] for v in points) for i in range(3)]
    high = [max(v[i] for v in points) for i in range(3)]
    k = height / (high[1] - low[1])
    # where most of the body is: a wing held further out on one side does not move it
    middle = sorted(v[0] for v in points)[len(points) // 2]
    feet = [v[2] for v in points if v[1] < low[1] + 0.04 * (high[1] - low[1])]
    forward = feet_z - (min(feet) + max(feet)) / 2 * k
    for p in primitives:
        p["positions"] = [((x - middle) * k, (y - low[1]) * k, z * k + forward) for x, y, z in p["positions"]]


def bounds(points):
    return [min(v[i] for v in points) for i in range(3)], [max(v[i] for v in points) for i in range(3)]


# ---- first guess of the joints -------------------------------------------------

def mean(points):
    return tuple(sum(p[i] for p in points) / len(points) for i in range(3))


def extreme(points, key, share=0.004):
    ranked = sorted(points, key=key)
    return mean(ranked[:max(3, int(len(ranked) * share))])


def guess(points, family):
    """The family's joints stretched over the mesh, then its extremities pulled to the mesh's."""
    (low, high), (f_low, f_high) = bounds(points), family["bounds"]
    height = high[1] - low[1]
    ky, kz = (high[1] - low[1]) / (f_high[1] - f_low[1]), (high[2] - low[2]) / (f_high[2] - f_low[2])
    kx = min(ky, (high[0] - low[0]) / (f_high[0] - f_low[0]))
    at = {n: [p[0] * kx, p[1] * ky, low[2] + (p[2] - f_low[2]) * kz] for n, p in family["joints_marked"].items() if editable(n)}

    def move(names_and_shares, delta):
        for name, share in names_and_shares:
            if name in at:
                at[name] = [at[name][i] + delta[i] * share for i in range(3)]

    ground = [v for v in points if v[1] < low[1] + 0.07 * height]
    feet = "f_foot_l" in at  # a family that names its feet otherwise keeps them where they fall
    split = (at["f_foot_l"][2] + at["h_foot_l"][2]) / 2 if feet else 0
    for side, sx in (("l", 1), ("r", -1)) if feet else ():
        for limb, ahead, chain in (("f", True, (("f_foot", 1), ("f_wrist", 1), ("f_elbow", 0.5))),
                                   ("h", False, (("h_foot", 1), ("h_ankle", 1), ("h_knee", 0.5)))):
            # off the middle, where a tail that drags would be, and near where this foot should be
            now = at[f"{limb}_foot_{side}"]
            foot = [v for v in ground if v[0] * sx > 0.06 * height and (v[2] > split) == ahead
                    and math.hypot(v[0] - now[0], v[2] - now[2]) < 0.28 * height]
            if foot:
                found = mean(foot)
                move([(f"{j}_{side}", k) for j, k in chain], (found[0] - now[0], 0, found[2] - now[2]))

    head = [v for v in points if v[1] > low[1] + 0.45 * height and abs(v[0]) < 0.15 * height]
    if head and "snout" in at:
        tip = extreme(head, lambda v: -v[2])
        delta = [tip[i] - at["snout"][i] for i in range(3)]
        move((("snout", 1), ("skull", 1), ("neck_top", 0.75), ("neck_mid", 0.5), ("neck_low", 0.25)), delta)
    behind = [v for v in points if abs(v[0]) < 0.2 * height]
    if behind and "tail_tip" in at:
        tip = extreme(behind, lambda v: v[2])
        delta = [tip[i] - at["tail_tip"][i] for i in range(3)]
        move([("tail_tip", 1)] + [(f"tail{i}", i / 6) for i in range(1, 6)], delta)
    for side, sx in (("l", 1), ("r", -1)):
        name = f"w_wrist_{side}"
        wing = [v for v in points if v[0] * sx > 0.08 * height]
        if wing and name in at:
            top = extreme(wing, lambda v: -v[1])
            move(((name, 1), (f"w_elbow_{side}", 0.5)), [top[i] - at[name][i] for i in range(3)])
    return {n: [round(v, 2) for v in p] for n, p in at.items()}


def rest_joints(rig, marks, scale):
    """Every node of the rig, from the marked joints."""
    at = rig.rest_positions({n: [v / scale for v in p] for n, p in marks.items()})
    return {n: tuple(v * scale for v in at[n]) for n in rig.NODES}


# ---- skinning ----------------------------------------------------------------

def segments(rig, rest, height, without):
    """(node, start, end, thickness): the bones flesh can hang from."""
    gone = tuple(prefix for part in without for prefix in PARTS[part])
    found = []
    for name, (parent, _) in rig.NODES.items():
        if parent is None or name.startswith(("flank", "jaw")) or name.startswith(gone) or parent.startswith(gone):
            continue
        a, b = rest[parent], rest[name]
        if math.dist(a, b) < 0.005 * height:
            continue
        thick = next((v for k, v in THICK.items() if parent.startswith(k)), 0.008)
        found.append((parent, a, b, thick * height))
    if "jaw" in rig.NODES:
        drop = lambda p, by: (p[0], p[1] - by * height, p[2])
        found.append(("jaw", drop(rest["skull"], 0.03), drop(rest["snout"], 0.035), THICK["jaw"] * height * 0.5))
    return found


def keep(primitives, rig):
    """Uses the bones the model already names, when all of it names bones of this family."""
    order = list(rig.NODES)
    if not all(p["bound"] and all(n in rig.NODES for v in p["bound"] for n in v) for p in primitives):
        return False
    for p in primitives:
        p["joints"], p["weights"] = [], []
        for vertex in p["bound"]:
            top = sorted(vertex.items(), key=lambda e: (-e[1], order.index(e[0])))[:4]
            total = sum(w for _, w in top) or 1.0
            p["joints"].append([order.index(n) for n, _ in top] + [0] * (4 - len(top)))
            p["weights"].append([w / total for _, w in top] + [0.0] * (4 - len(top)))
    return True


def skin(primitives, rig, rest, height, without, smooth=4):
    """Gives every vertex up to four bones, by how near their flesh is, then evens the weights
    out along the surface so that joints bend instead of breaking."""
    order = list(rig.NODES)
    bones = []
    for node, a, b, thick in segments(rig, rest, height, without):
        d = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        side = 1 if node.endswith("_l") else -1 if node.endswith("_r") else 0
        bones.append((order.index(node), a, d, d[0] * d[0] + d[1] * d[1] + d[2] * d[2], thick, side))
    floor, across = 0.006 * height, 0.02 * height

    # vertices that lie on each other are one point of the surface
    where, points, of = {}, [], []
    for p in primitives:
        ids = []
        for v in p["positions"]:
            key = (round(v[0], 2), round(v[1], 2), round(v[2], 2))
            if key not in where:
                where[key] = len(points)
                points.append(v)
            ids.append(where[key])
        of.append(ids)

    weights = []
    for x, y, z in points:
        best = {}
        for node, a, d, length, thick, side in bones:
            px, py, pz = x - a[0], y - a[1], z - a[2]
            t = (px * d[0] + py * d[1] + pz * d[2]) / length
            t = 0.0 if t < 0 else 1.0 if t > 1 else t
            far = math.sqrt((px - d[0] * t) ** 2 + (py - d[1] * t) ** 2 + (pz - d[2] * t) ** 2) - thick
            far = (far if far > 0 else 0.0) + floor
            if side and x * side < -across:
                far *= 4  # a left bone does not pull the right flank
            if node not in best or far < best[node]:
                best[node] = far
        near = min(best.values())
        share = {node: (near / far) ** 6 for node, far in best.items() if far < near * 2}
        total = sum(share.values())
        weights.append({node: w / total for node, w in share.items()})

    links = [set() for _ in points]
    for p, ids in zip(primitives, of):
        indices = p["indices"]
        for i in range(0, len(indices) - 2, 3):
            a, b, c = ids[indices[i]], ids[indices[i + 1]], ids[indices[i + 2]]
            links[a].update((b, c))
            links[b].update((a, c))
            links[c].update((a, b))
    links = [sorted(n - {i}) for i, n in enumerate(links)]

    for _ in range(smooth):
        evened = []
        for i, own in enumerate(weights):
            mix = {node: w * 0.5 for node, w in own.items()}
            if links[i]:
                part = 0.5 / len(links[i])
                for n in links[i]:
                    for node, w in weights[n].items():
                        mix[node] = mix.get(node, 0.0) + w * part
            evened.append(mix)
        weights = evened

    for p, ids in zip(primitives, of):
        p["joints"], p["weights"] = [], []
        for i in ids:
            top = sorted(weights[i].items(), key=lambda e: (-e[1], e[0]))[:4]
            total = sum(w for _, w in top)
            top = [(node, w / total) for node, w in top] + [(0, 0.0)] * (4 - len(top))
            p["joints"].append([node for node, _ in top])
            p["weights"].append([w for _, w in top])


# ---- movement ----------------------------------------------------------------

def transpose(m):
    return tuple(zip(*m))


def quaternion(m):
    trace = m[0][0] + m[1][1] + m[2][2]
    if trace > 0:
        s = math.sqrt(trace + 1) * 2
        return ((m[2][1] - m[1][2]) / s, (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s, s / 4)
    i = max(range(3), key=lambda k: m[k][k])
    j, k = (i + 1) % 3, (i + 2) % 3
    s = math.sqrt(1 + m[i][i] - m[j][j] - m[k][k]) * 2
    q = [0.0, 0.0, 0.0, (m[k][j] - m[j][k]) / s]
    q[i], q[j], q[k] = s / 4, (m[j][i] + m[i][j]) / s, (m[k][i] + m[i][k]) / s
    return tuple(q)


def retarget(rig, family, motion, rest, scale, standing=True):
    """{action: [(positions, turns) of every node, per frame]}. A creature modelled standing
    (standing=True) keeps its own shape and each bone turns as the family's does from its Stand
    pose. One modelled in the family's rest pose takes the family's angles as they are."""
    fam_rest = rig.rest_positions(family["joints_marked"])
    jaw = family.get("jaw", {})

    def posed(action, number):
        pose = dict(motion[action][number])
        if action in jaw:
            pose["jaw"] = [jaw[action][number % len(jaw[action])], 0, 0]
        return pose

    shift = family.get("shift", (0, 0, 0))  # where the game's creature stands off its own centre
    still = posed("Stand", 0) if standing else {}
    _, still_turn = rig.solve(fam_rest, still)
    # a rig whose poses are not plain angles says itself how far the body moves
    travel = getattr(rig, "moved", lambda at, pose: pose.get("root", (0, 0, 0)))
    stood = travel(fam_rest, still)

    result = {}
    for action in family["actions"]:
        frames = []
        for number in range(len(motion[action])):
            pose = posed(action, number)
            _, turn = rig.solve(fam_rest, pose)
            moved = travel(fam_rest, pose)
            turns = {n: rig.matmul(turn[n], transpose(still_turn[n])) for n in rig.NODES}
            at = {}
            for name, (parent, _) in rig.NODES.items():
                if parent is None:
                    at[name] = tuple(rest[name][i] + (moved[i] - stood[i] + shift[i]) * scale for i in range(3))
                else:
                    offset = rig.apply(turns[parent], tuple(rest[name][i] - rest[parent][i] for i in range(3)))
                    at[name] = tuple(at[parent][i] + offset[i] for i in range(3))
            frames.append((at, turns))
        result[action] = frames
    return result


def tracks(rig, frames):
    """The animation channels of one action: local rotations, and the hips' position."""
    order = list(rig.NODES)
    result = {}
    for index, name in enumerate(order):
        parent = rig.NODES[name][0]
        rotations = [quaternion(turns[name] if parent is None else rig.matmul(transpose(turns[parent]), turns[name]))
                     for _, turns in frames]
        result[index] = (rotations, None if parent else [at[name] for at, _ in frames])
    return result
