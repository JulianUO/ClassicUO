"""Heads sculpted as distance fields and rendered with the game's camera.

Units are paperdoll pixels. x sideways, y up, z forward; 0 is the middle of the head.
A head renders to (gray, material) arrays: gray is the 0..31 index a skin hue maps,
so the same sculpt takes any skin hue, like the client's own bodies do.
"""
import numpy as np

SKIN, EYE, IVORY, DARK, PAINT = 1, 2, 3, 4, 5


def ell(p, c, r):
    q = (p - c) / r
    k0 = np.linalg.norm(q, axis=-1)
    k1 = np.linalg.norm(q / r, axis=-1)
    return k0 * (k0 - 1.0) / np.maximum(k1, 1e-9)


def cap(p, a, b, ra, rb=None):
    rb = ra if rb is None else rb
    a, b = np.array(a, float), np.array(b, float)
    pa, ba = p - a, b - a
    h = np.clip(pa @ ba / (ba @ ba), 0, 1)
    return np.linalg.norm(pa - h[..., None] * ba, axis=-1) - (ra + (rb - ra) * h)


def smin(a, b, k):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b + (a - b) * h - k * h * (1 - h)


def carve(a, b, k):
    return -smin(-a, b, k)


def mirror(p):
    q = p.copy()
    q[..., 0] = np.abs(q[..., 0])
    return q


def noise(p, scale, seed):
    q = p / scale
    i = np.floor(q).astype(np.int64)
    f = q - i
    f = f * f * (3 - 2 * f)

    def h(dx, dy, dz):
        n = (i[..., 0] + dx) * 374761393 + (i[..., 1] + dy) * 668265263 + (i[..., 2] + dz) * 2147483647 + seed * 97
        n = (n ^ (n >> 13)) * 1274126177
        return ((n ^ (n >> 16)) & 1023) / 1023.0

    x00 = h(0, 0, 0) * (1 - f[..., 0]) + h(1, 0, 0) * f[..., 0]
    x10 = h(0, 1, 0) * (1 - f[..., 0]) + h(1, 1, 0) * f[..., 0]
    x01 = h(0, 0, 1) * (1 - f[..., 0]) + h(1, 0, 1) * f[..., 0]
    x11 = h(0, 1, 1) * (1 - f[..., 0]) + h(1, 1, 1) * f[..., 0]
    y0 = x00 * (1 - f[..., 1]) + x10 * f[..., 1]
    y1 = x01 * (1 - f[..., 1]) + x11 * f[..., 1]
    return y0 * (1 - f[..., 2]) + y1 * f[..., 2]


def orc(p, kind):
    """kind: 'mordor' (torn ears, snub nose), 'moria' (small, big eyes, long ears), 'uruk' (heavy jaw, flat ears)."""
    m = mirror(p)
    goblin, uruk = kind == "moria", kind == "uruk"
    d = ell(p, np.array([0, 3.0, -1.0]), np.array([8.4, 7.8, 8.6]))
    jaw_w = 6.0 if goblin else (8.2 if uruk else 7.4)
    d = smin(d, ell(p, np.array([0, -4.2, 0.8]), np.array([jaw_w, 5.8, 6.2])), 2.5)
    # cheekbones, brow, chin
    d = smin(d, ell(m, np.array([5.0, -1.6, 4.6]), np.array([2.8, 1.9, 2.4])), 1.4)
    brow = cap(m, (0.0, 1.9, 7.2), (6.2, 3.0, 5.0), 1.9, 1.4)
    d = smin(d, brow, 1.0)
    d = carve(d, ell(m, np.array([3.2, -0.1, 8.4]), np.array([2.4, 1.6, 2.4])), 0.7)
    d = smin(d, ell(p, np.array([0, -8.2, 4.4]), np.array([4.6 if not goblin else 3.0, 2.2, 3.4])), 1.2)
    # nose
    nose = ell(p, np.array([0, -2.6, 8.0]), np.array([2.6, 1.7, 2.0]))
    nose = smin(nose, cap(p, (0, 1.2, 7.6), (0, -2.0, 8.8), 0.8, 1.2), 0.8)
    d = smin(d, nose, 0.8)
    # mouth
    mouth = ell(p, np.array([0, -5.7, 7.4]), np.array([3.7, 0.65, 2.4]))
    d = carve(d, mouth, 0.4)
    # ears
    if goblin:
        ears = cap(m, (7.2, -0.5, -1.0), (13.5, 3.5, -3.5), 2.2, 0.3)
    elif uruk:
        ears = cap(m, (7.6, -0.5, -1.0), (10.2, 3.0, -2.5), 2.0, 0.6)
    else:
        ears = cap(m, (7.4, -0.5, -1.0), (11.8, 3.8, -3.0), 2.2, 0.4)
        # a notch torn out of the right ear
        ears = np.maximum(ears, -(np.linalg.norm(p - np.array([10.8, 1.4, -2.4]), axis=-1) - 1.4))
    d = smin(d, ears, 0.8)
    d = smin(d, cap(p, (0, -6.0, -2.5), (0, -13.0, -2.0), 4.6, 5.0), 1.5)
    # warts and pits, the same on every facing
    d = d + (noise(p, 2.1, 7) - 0.5) * 0.55

    mat = np.full(d.shape, SKIN, np.uint8)

    def add(dist, material):
        nonlocal d
        hit = dist < d
        mat[hit] = material
        d = np.where(hit, dist, d)

    er = 1.15 if goblin else 0.82
    add(ell(m, np.array([3.1, -0.25, 6.5]), np.array([er + 0.25, er * 0.62, er])), EYE)
    tusk = 2.7 if uruk else 1.9
    add(cap(m, (2.6, -6.6, 7.6), (3.0, -6.6 + tusk, 8.4), 0.8, 0.25), IVORY)
    mat[(mouth < 0.5) & (mat == SKIN)] = DARK
    mat[(np.linalg.norm(m - np.array([1.2, -3.1, 9.7]), axis=-1) < 0.9) & (mat == SKIN)] = DARK
    if uruk:
        # smeared pale war paint across one side of the face
        stripe = (np.abs(np.abs(p[..., 0] - 1.0 - 0.15 * p[..., 1]) - 3.0) < 1.0) & (p[..., 1] > 2.2) & (p[..., 2] > 0.5)
        mat[stripe & (mat == SKIN) & (noise(p, 1.4, 3) > 0.28)] = PAINT
    return d, mat


def elf_ears(p):
    """Only the ears: Tolkien's are short, pointed and close to the head."""
    m = mirror(p)
    d = cap(m, (6.3, -1.0, -0.5), (7.6, 3.3, -2.2), 1.15, 0.2)
    return d, np.full(d.shape, SKIN, np.uint8)


def render(sculpt, width, height, center, yaw=0.0, elevation=0.0, scale=1.0, gain=1.0, light=(-0.55, 0.55, 0.62)):
    """center = output pixel of the sculpt's origin; scale = output pixels per sculpt unit."""
    ss = 4
    e, a = np.radians(elevation), np.radians(yaw)
    turn = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    right = np.array([1.0, 0, 0])
    up = np.array([0, np.cos(e), -np.sin(e)])
    to_cam = np.array([0, np.sin(e), np.cos(e)])
    xs = (np.arange(width * ss) + 0.5) / ss - center[0]
    ys = (np.arange(height * ss) + 0.5) / ss - center[1]
    U, V = np.meshgrid(xs / scale, ys / scale)
    origin = U[..., None] * right - V[..., None] * up + 40.0 * to_cam
    origin = origin @ turn           # rows times turn = turn.T applied: camera to body
    ray = (-to_cam) @ turn
    t = np.zeros(U.shape)
    hit = np.zeros(U.shape, bool)
    for _ in range(90):
        d, _m = sculpt(origin + t[..., None] * ray)
        hit |= d < 0.03
        t = np.where(hit | (t > 80), t, t + np.maximum(d * 0.7, 0.03))
        if (hit | (t > 80)).all():
            break
    p = origin + t[..., None] * ray
    _d, mat = sculpt(p)
    normal = np.zeros_like(p)
    for i in range(3):
        off = np.zeros(3)
        off[i] = 0.25
        normal[..., i] = sculpt(p + off)[0] - sculpt(p - off)[0]
    normal /= np.maximum(np.linalg.norm(normal, axis=-1, keepdims=True), 1e-9)
    ncam = normal @ turn.T
    L = np.array(light) / np.linalg.norm(light)
    lam = np.clip(ncam @ L, 0, 1)
    ao = np.clip(sculpt(p + normal * 1.8)[0] / 1.8, 0.25, 1.0)
    shade = (3.5 + 20.0 * lam) * (0.45 + 0.55 * ao) * gain
    shade += (noise(p, 1.6, 11) - 0.5) * 3.0

    gray = np.zeros((height, width), np.uint8)
    material = np.zeros((height, width), np.uint8)
    for y in range(height):
        for x in range(width):
            block = (slice(y * ss, y * ss + ss), slice(x * ss, x * ss + ss))
            h = hit[block]
            if h.sum() < ss * ss * 0.45:
                continue
            mats = mat[block][h]
            chosen = SKIN
            for want, need in ((EYE, 0.22), (IVORY, 0.22), (DARK, 0.35), (PAINT, 0.5)):
                if (mats == want).mean() >= need:
                    chosen = want
                    break
            take = mats == chosen
            values = shade[block][h]
            gray[y, x] = int(np.clip(values[take].mean() if take.any() else values.mean(), 1, 31))
            material[y, x] = chosen
    return gray, material
