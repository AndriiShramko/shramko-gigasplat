"""What the scripts of this folder work out with numpy alone: floor, walls and things in a grid of cubes, the rings round a thing, and which pictures show
one and the same thing. No graphics card, so tests/test_things_kinds.py checks this part everywhere. All lengths are cubes or shares of ``reach``
(scene_scale.py); no number of one scene and no name of a thing is in here.
"""
from __future__ import annotations

import numpy as np

CUBE = 1 / 40                                                  # of reach: the side of a cube
LOW, SOFT = 2, 2                                               # cubes: what still belongs to the floor; blur of the map from above
SMALL, BIG = 0.02, 1.0                                         # least surface of a thing (reach^2); the widest thing one ring can hold (reach)
WALL = 2.0                                                     # an outer wall is no thicker than so many cubes
JOIN = 0.6                                                     # two crowds are one thing when they hang together by so much of the cut across the thinner one (the top of an arch: all of it)
STEP, RISE, TOP = 15, 22, 62                                   # degrees: between neighbours of a ring, between rings, the steepest look down on a thing
FILL_W, FILL_H = 0.8, 0.85                                     # share of half the frame that a thing may fill, across and upwards
FARTHEST, CLOSE = 1.25, 0.2                                    # of reach: how far a camera stands from the middle of its thing at most, and at least from its side
TALLER = 1.4                                                   # a thin end that a thing holds up belongs into its frame when the whole is no taller than so many times its body
LIMIT, LEAST = 0.10, 60                                        # share of looks that may contradict in one drawing; looks two pictures must share before they are compared


# --- floor, walls and things -------------------------------------------------------------------------------------------

def blur(x, sigma):
    """Gaussian blur of a map, mirrored at its border."""
    n = int(4 * sigma + 0.5)
    g = np.exp(-np.arange(-n, n + 1) ** 2 / (2 * sigma ** 2))
    for axis in (0, 1):
        x = np.apply_along_axis(np.convolve, axis, np.pad(x, [(n, n) if a == axis else (0, 0) for a in (0, 1)], "symmetric"), g / g.sum(), "valid")
    return x


def low_part(x, percent, size):
    """The value under which so many per cent of the size x size cells round every cell lie."""
    n, k = size // 2, int(size * size * percent / 100)
    p = np.lib.stride_tricks.sliding_window_view(np.pad(x, n, "symmetric"), (size, size))
    return np.concatenate([np.partition(p[i:i + 16].reshape(-1, x.shape[1], size * size), k, axis=2)[..., k] for i in range(0, len(x), 16)])


def shell(on):
    """Height of the floor in every column (cubes), and which cubes belong to the ceiling and to outer walls. ``on``: the solid cubes, (right, on, up)."""
    nz, r = on.shape[2], 1 / CUBE
    low = np.where(on.any(2), on.argmax(2), nz).astype(float)
    if not on.any():
        return np.zeros(low.shape), np.zeros_like(on)
    size = 2 * int(0.3 * r) + 1
    floor = low_part(low, 15, size)
    floor = np.minimum(blur(np.where(floor >= nz, np.median(low[low < nz]), floor), size / 6), nz - 1)
    skin = np.zeros_like(on)
    area = on.any(2).sum()
    for k in range(nz):                                        # a ceiling: one or two layers over most of the map
        if on[:, :, max(0, k - 1):k + 1].any(2).sum() > 0.5 * area and k > np.median(floor) + 0.3 * r:
            skin[:, :, max(0, k - 1):k + 2] = True
    p = np.argwhere(on & ~skin)
    p = p[p[:, 2] > floor[p[:, 0], p[:, 1]] + LOW]
    ground = np.argwhere(on.any(2))                            # every column that somebody has seen

    def stands_free(a, first, e0, e1):
        """Short enough for a ring, and the ground goes on behind it, past its ends or through it: an arch or a hedge, not the end of the world."""
        if e1 - e0 > BIG * r:
            return False
        t, along = ground[:, 0] * np.cos(a) + ground[:, 1] * np.sin(a) - first, -ground[:, 0] * np.sin(a) + ground[:, 1] * np.cos(a)
        deep, side = 0.35 * r, 0.5 * (e1 - e0)
        near = (along > e0 - side) & (along < e1 + side)
        both = [(near & (t < -1) & (t > -1 - deep)).sum(), (near & (t > WALL + 1) & (t < WALL + 1 + deep)).sum()]
        return min(both) > 0.25 * deep * (e1 - e0 + 2 * side)

    for _ in range(12):                                        # walls: flat, upright, long, well filled, and nothing seen behind them
        if len(p) < 300:
            break
        tall, best = max(1.0, np.percentile(p[:, 2], 98) - np.percentile(p[:, 2], 2)), None
        for a in np.radians(np.arange(0, 180, 2)):
            t = p[:, 0] * np.cos(a) + p[:, 1] * np.sin(a)
            along = -p[:, 0] * np.sin(a) + p[:, 1] * np.cos(a)
            start = t.min()
            t = t - start
            h = np.bincount(t.astype(int), minlength=3)
            h = h[:-1] + h[1:]
            for i in np.argsort(-h)[:4]:
                j = (t >= i) & (t < i + WALL)
                if j.sum() < 100:
                    continue
                e0, e1 = np.percentile(along[j], [2, 98])
                full = len(np.unique(np.round(along[j]) * 10000 + p[j, 2])) / max(1, (e1 - e0) * tall)
                if e1 - e0 < 0.35 * r or full < 0.35 or (best and full * (e1 - e0) <= best[0]):
                    continue
                beside = (along > e0 + 1) & (along < e1 - 1)
                if min((beside & (t < i - 1)).sum(), (beside & (t > i + WALL + 1)).sum()) < 0.1 * j.sum() and not stands_free(a, start + i, e0, e1):
                    best = (full * (e1 - e0), j)
        if best is None:
            break
        q = p[best[1]]
        skin[q[:, 0], q[:, 1], q[:, 2]] = True
        p = p[~best[1]]
    return floor, skin


def crowds(mass, least=0.6):
    """Hills of the map from above: every cell belongs to the peak it climbs to; low saddles stay borders."""
    nx, ny = mass.shape
    lab, peak, parent = np.zeros(mass.shape, int), [0.0], [0]

    def root(a):
        while parent[a] != a:
            a = parent[a]
        return a

    for i in np.argsort(-mass, axis=None, kind="stable"):
        x, y = divmod(int(i), ny)
        if mass[x, y] < least:
            break
        near = {root(lab[u, v]) for u in range(max(0, x - 1), min(nx, x + 2)) for v in range(max(0, y - 1), min(ny, y + 2)) if lab[u, v]}
        if not near:
            peak.append(mass[x, y])
            parent.append(len(parent))
            lab[x, y] = len(peak) - 1
            continue
        near = sorted(near, key=lambda a: -peak[a])
        lab[x, y] = near[0]
        for b in near[1:]:
            if mass[x, y] > 0.72 * peak[b]:                    # hardly a saddle at all: the same hill
                parent[b] = near[0]
    return np.array([root(a) for a in range(len(parent))])[lab]


def join(lab):
    """Parts that hang together by a thick piece (the two legs of an arch) are one thing, while it stays small enough for one ring."""
    names = [i for i in np.unique(lab) if i]
    where = {i: np.argwhere(lab == i) for i in names}
    vol, touch = {i: len(p) for i, p in where.items()}, {}
    for ax in range(3):
        a, b = np.moveaxis(lab, ax, 0)[:-1], np.moveaxis(lab, ax, 0)[1:]
        j = (a != b) & (a > 0) & (b > 0)
        for p, q in zip(a[j], b[j]):
            k = (min(p, q), max(p, q))
            touch[k] = touch.get(k, 0) + 1

    def wide(p):
        return float(np.linalg.norm(np.percentile(p[:, :2], 97, 0) - np.percentile(p[:, :2], 3, 0)))

    def thick(i):                                              # cubes of a cut across its longest side
        return vol[i] / max(1.0, *(np.percentile(where[i], 98, 0) - np.percentile(where[i], 2, 0)))

    own = {i: i for i in names}
    while touch:
        k = max(touch, key=lambda k: touch[k] / min(thick(k[0]), thick(k[1])))
        t, (a, b) = touch.pop(k), k
        if t < JOIN * min(thick(a), thick(b)):
            break
        both = np.concatenate([where[a], where[b]])
        if wide(both) > BIG / CUBE:
            continue
        where[a], vol[a] = both, vol[a] + vol[b]
        own = {i: (a if o == b else o) for i, o in own.items()}
        for q in list(touch):
            if b in q:
                o = q[0] if q[1] == b else q[1]
                n = (min(a, o), max(a, o))
                touch[n] = touch.get(n, 0) + touch.pop(q)
    out = np.zeros_like(lab)
    for i, o in own.items():
        out[lab == i] = o
    return out


def parts(on):
    """(the height of the floor, the number of its part for every solid cube, 0 = floor, ceiling or wall)."""
    floor, skin = shell(on)
    body = on & ~skin & (np.arange(on.shape[2]) > floor[..., None] + LOW)
    return floor, join(np.where(body, crowds(blur(body.sum(2).astype(float), SOFT))[..., None], 0))


def ends_of_a_strip(p):
    """A straight and thin piece seen from above: two places (cubes) on its two sides, else None. Such a piece is a wall when nobody looks past it on both
    sides: a sparse walk shows a wall in such pieces. A post is thin too, but it stands free."""
    m = p[:, :2].mean(0)
    w = np.linalg.svd(p[:, :2] - m, full_matrices=False)[2]
    (a0, a1), (b0, b1) = (np.percentile((p[:, :2] - m) @ x, [4, 96]) for x in w)
    if b1 - b0 > WALL + 0.2:
        return None
    return [np.array([[*(m + t * w[0]), h] for h in np.percentile(p[:, 2], [30, 50, 70])]) for t in (a0 - 3, a1 + 3)]


# --- which pictures show one thing -------------------------------------------------------------------------------------

def one_world(yes, no, seed, limit=LIMIT, least=LEAST):
    """The largest group of pictures round ``seed`` that shows one thing, the best next picture first. yes[i, j], no[i, j]: looks of picture i that picture j
    confirms and contradicts; a pair that shares fewer than ``least`` looks says nothing. Returns who is in, and for every picture the share of its looks that contradict the group."""
    a, b = yes + yes.T, no + no.T
    np.fill_diagonal(a, 0)
    np.fill_diagonal(b, 0)
    take = np.zeros(len(a), bool)
    take[seed] = True
    while True:
        A, B = a[:, take].sum(1), b[:, take].sum(1)
        rate = np.where(A + B >= least, B / np.maximum(A + B, 1), 1.0)
        r = np.where(take, 9.0, rate)
        i = int(r.argmin())
        if r[i] > limit:
            return take, rate
        take[i] = True


# --- rings round a thing -----------------------------------------------------------------------------------------------

def look_at(p, q):
    """Camera (right, up, back) in the level frame that stands at p and looks at q, never rolled."""
    b = (p - q) / np.linalg.norm(p - q)
    r = np.cross([0, 0, 1.0], b)
    r = r / np.linalg.norm(r)
    return np.stack([r, np.cross(b, r), b], 1)


def on_ring(q, d, az, el):
    """The place at distance d from q, az degrees round it, el degrees above it."""
    a, e = np.radians(az), np.radians(el)
    return q + d * np.array([np.sin(a) * np.cos(e), -np.cos(a) * np.cos(e), np.sin(e)])


def distance(wide, high, fill):
    """How far a camera stands so that a thing fills its frame. ``fill``: tangents of the half angles it may fill, across and upwards."""
    return max(wide / 2 / fill[0], high / 2 / fill[1]) + wide / 4


def stand_off(wide, high, fill, reach):
    """The same, but never too near and never farther than a visitor would stand."""
    return float(np.clip(distance(wide, high, fill), CLOSE * reach + wide / 2, FARTHEST * reach + wide / 4))


def tip(p, low, top):
    """How high the thin end reaches that a thing holds up: a mast, a spire, a raised arm with what it holds. ``p``: the cubes of the thing, (right, on, up);
    ``low``, ``top``: the foot and the top of its body, in cubes. The top of the body leaves out the highest hundredths, so that a crumb does not move it; an end
    counts when it goes up from there cube by cube. One that fits into the border the frame leaves free is in the picture anyway, and one much taller than the body
    (a pole on a house) would make the body small in it: then ``top`` stays."""
    k = int(np.floor(top))
    now, high = p[p[:, 2] == k][:, :2], k
    while len(now):
        over = p[p[:, 2] == high + 1][:, :2]
        now = over[(np.abs(over[:, None] - now[None]).max(2) <= 1).any(1)] if len(over) else over
        high += bool(len(now))
    free = (1 / FILL_H - 1) / 2
    return float(high) if top + free * (top - low) < high <= low + TALLER * (top - low) else float(top)


def storeys(low, top, wide, fill, reach):
    """The heights rings aim at, (from, to): the whole thing, or up to four storeys when it is too tall for one frame. A thing that is too wide for one frame
    is not cut into storeys for that: they would all show the same."""
    n = 1
    while distance(wide, (top - low) / n, fill) > max(FARTHEST * reach, distance(wide, 0, fill)) and n < 4:
        n += 1
    cut = np.linspace(low, top, n + 1)
    return [(float(cut[i]), float(cut[i + 1])) for i in range(n)]


def heights(eye, middle, d):
    """Degrees above the middle of the thing: the ring from the height of the eye, the rings over it, and the one below."""
    first = float(np.degrees(np.arcsin(np.clip((eye - middle) / d, -0.6, 0.6))))
    return first, [first + i * RISE for i in (1, 2, 3) if first + i * RISE <= TOP], first - RISE


def visits(first):
    """Degrees above a storey from which people look at it: level with it and from three heights over it. A storey over their heads (``first`` is negative)
    they see from below: the face of a giant is not looked at from the air."""
    return [e + min(0.0, first) for e in (0, 11, 33, 50)]


def buy(credits, wanted, first, more):
    """Which requests to buy when the credits do not reach for all, the best one first. ``wanted``: for each thing (its weight, new sides of each request,
    views of each request). The requests of one thing keep their order, because the later ones hold on to the earlier. Returns [(thing, request), ...]."""
    took, order = [0] * len(wanted), []
    while True:
        best = None
        for n, (weight, new, views) in enumerate(wanted):
            cost = gain = 0.0
            for i in range(took[n], len(new)):                 # a poor request may be the way to a rich one behind it
                cost, gain = cost + first + more * (views[i] - 1), gain + weight * new[i]
                if cost > credits:
                    break
                if gain > 0 and (best is None or gain / cost > best[0]):
                    best = gain / cost, n
        if best is None:
            return order
        n = best[1]
        credits -= first + more * (wanted[n][2][took[n]] - 1)
        order.append((n, took[n]))
        took[n] += 1


def sides(el, step=STEP):
    """The places round a thing on a ring over the first one: the higher, the fewer, because the ring gets shorter."""
    return 360 / max(6, round(360 / step * 0.67 * np.cos(np.radians(el))))
