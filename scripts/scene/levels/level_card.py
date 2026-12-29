"""The part of make_levels.py that works on the graphics card: the pictures of a scene and looks of the scene itself as teachers, splats joined to fewer, and
the short training at the new size.

Every length in here is a share of the middle viewing distance of the scene (how far away the middle pixel of its pictures looks), so a cup, a room and a valley are
treated alike.
"""
from __future__ import annotations

import math
import sys
import time

import numpy as np

import level_files as files
from level_files import io

try:
    import torch
    import torch.nn.functional as F
except ImportError:
    io.die("the levels are trained with torch and gsplat, and torch is not here. python scripts/scene/check_tools.py says where to get both")

DEVICE = "cuda"
rasterization = None                                           # of gsplat, set by need_card()
KEYS = ("means", "turn", "size", "solid", "colour")            # size: logarithm, solid: logit of the opacity
SH = 0.28209479177387814
NEAR = 0.01                                                    # nothing nearer to a camera is drawn
BETWEEN = (0.01, 1.0)                                          # so far apart two cameras may stand for a free one between them
ASIDE = 0.45                                                   # a free camera looks up to so much (radians) to the side
LONG, SWELL = 6.0, 3.0                                         # a splat longer than 6 times its width is held back; none grows to more than 3 times the size it was joined with
AT_ONCE = 2_000_000                                            # splats worked on together while joining, so that a large scene does not fill the card
SHOT = 40                                                      # pictures, and as many free cameras, on which a level is measured


def need_card():
    """The drawing function of gsplat, or one clear line."""
    global rasterization
    if rasterization is None:
        try:
            from gsplat import rasterization as r
        except ImportError as e:
            io.die(f"{e}. The levels are trained with gsplat on an NVIDIA card: python scripts/scene/check_tools.py says where to get it")
        if not torch.cuda.is_available():
            io.die("torch finds no NVIDIA card; the levels are trained on one")
        rasterization = r


def card(x):
    return torch.tensor(np.asarray(x), dtype=torch.float32, device=DEVICE)


def memory(reset=False):
    """The most memory of the card that was in use, and all it has, in GB."""
    if DEVICE != "cuda":
        return 0.0, 1.0
    if reset:
        torch.cuda.reset_peak_memory_stats()
    return torch.cuda.max_memory_allocated() / 1e9, torch.cuda.get_device_properties(0).total_memory / 1e9


# --- splats --------------------------------------------------------------------------------------------------------
def load(path, unit=1.0):
    """A splat file on the card, read in blocks; ``unit`` of the scene becomes 1."""
    from gigasplat.geometry.ply import iter_ply
    n, at = files.count_of(path), 0
    s = dict(means=torch.empty(n, 3, device=DEVICE), turn=torch.empty(n, 4, device=DEVICE), size=torch.empty(n, 3, device=DEVICE), solid=torch.empty(n, device=DEVICE),
             colour=torch.empty(n, 3, device=DEVICE))
    for b in iter_ply(path, files.AT_ONCE):
        for k, v in dict(means=b.pos / np.float32(unit), turn=b.quat, size=b.log_scale - np.float32(math.log(unit)), solid=b.logit_opacity, colour=b.f_dc).items():
            s[k][at:at + len(v)] = torch.from_numpy(np.ascontiguousarray(v, np.float32))
        at += len(b.pos)
    return s


def save(path, s, unit=1.0):
    """The splats as a file in the units of the scene. It gets its name when it is whole."""
    from gigasplat.geometry.ply import write_ply
    from gigasplat.geometry.splats import Splats
    v = {k: s[k].detach().cpu().numpy() for k in KEYS}
    if not all(np.isfinite(x).all() for x in v.values()):
        raise SystemExit("error: the training made values that are no numbers; nothing was written")
    part = path.with_suffix(".part")
    write_ply(part, Splats(v["means"] * np.float32(unit), v["size"] + np.float32(math.log(unit)), v["turn"], v["solid"], v["colour"], np.zeros((len(v["solid"]), 0), np.float32)))
    part.replace(path)


def axes(q):
    """The three axes of each splat as columns, from its quaternion (w first)."""
    a, b, c, e = F.normalize(q, dim=1).unbind(1)
    return torch.stack([1 - 2 * (c * c + e * e), 2 * (b * c - a * e), 2 * (b * e + a * c), 2 * (b * c + a * e), 1 - 2 * (b * b + e * e), 2 * (c * e - a * b),
                        2 * (b * e - a * c), 2 * (c * e + a * b), 1 - 2 * (b * b + c * c)], 1).view(-1, 3, 3)


def quaternion(R):
    """The way back, from the largest of the four numbers so that nothing is divided by zero."""
    m = R
    t = torch.stack([1 + m[:, 0, 0] + m[:, 1, 1] + m[:, 2, 2], 1 + m[:, 0, 0] - m[:, 1, 1] - m[:, 2, 2], 1 - m[:, 0, 0] + m[:, 1, 1] - m[:, 2, 2], 1 - m[:, 0, 0] - m[:, 1, 1] + m[:, 2, 2]], 1)
    x, y, z = m[:, 2, 1] - m[:, 1, 2], m[:, 0, 2] - m[:, 2, 0], m[:, 1, 0] - m[:, 0, 1]
    a, b, c = m[:, 0, 1] + m[:, 1, 0], m[:, 0, 2] + m[:, 2, 0], m[:, 1, 2] + m[:, 2, 1]
    Q = torch.stack([torch.stack([t[:, 0], x, y, z], 1), torch.stack([x, t[:, 1], a, b], 1), torch.stack([y, a, t[:, 2], c], 1), torch.stack([z, b, c, t[:, 3]], 1)], 1)
    return F.normalize(Q[torch.arange(len(m), device=m.device), t.argmax(1)], dim=1)


def shape_of(s, i):
    """The covariance of the splats ``i``."""
    R = axes(s["turn"][i])
    return torch.einsum("nij,nj,nkj->nik", R, (2 * s["size"][i]).exp(), R)


def area(S):
    """How large a splat of the covariance S looks, the middle over all sides."""
    trace = S.diagonal(dim1=1, dim2=2).sum(1)
    return ((trace * trace - (S * S).sum((1, 2))) / 2).clamp_min(1e-24).sqrt()


def light(s):
    """Opacity times area of every splat: what it paints when nothing stands before it."""
    A = torch.cat([area(shape_of(s, i)) for i in torch.arange(len(s["means"]), device=DEVICE).split(AT_ONCE)])
    return s["solid"].sigmoid() * A, A


# --- drawing -------------------------------------------------------------------------------------------------------
def view(M):
    """World to camera (right, down, ahead) from camera to world (right, up, back)."""
    V = torch.eye(4, device=DEVICE)
    V[:3, :3] = (M[:3, :3] * card([1.0, -1, -1])).T
    V[:3, 3] = -V[:3, :3] @ M[:3, 3]
    return V


def draw(s, cam, q=1, paint=None, near=NEAR):
    """The scene from cam = (camera to world, (fx, fy, cx, cy), width, height), at 1/q of the width. ``paint``: other values than the colours."""
    M, k, w, h = cam
    I = card([[k[0] / q, 0, k[2] / q], [0, k[1] / q, k[3] / q], [0, 0, 1]])  # noqa: E741
    c = (s["colour"] * SH + 0.5).clamp_min(0) if paint is None else paint
    x, _, info = rasterization(s["means"], s["turn"], s["size"].exp(), s["solid"].sigmoid(), c, view(M)[None], I[None], w // q, h // q, sh_degree=None, near_plane=near, far_plane=1e10, packed=True)
    return x[0].permute(2, 0, 1)[None], info


def distance(s, cams):
    """The middle viewing distance, in the units of ``s``: the depth of what is seen, over all pixels of the cameras. First guessed from the splats in view, because the
    drawing has to know what is too near to be drawn."""
    guess = []
    some = s["means"][::max(1, len(s["means"]) // 200_000)]
    for M, k, w, h in cams:
        x = (some - M[:3, 3]) @ M[:3, :3]
        z = -x[:, 2]
        guess.append(z[(z > 0) & ((x[:, 0] * k[0]).abs() < z * w / 2) & ((x[:, 1] * k[1]).abs() < z * h / 2)])
    guess = torch.cat(guess)
    if not len(guess):
        io.die("no camera of the pictures sees a splat: the scene and transforms.json do not belong together, or the scene was turned or resized after the training")
    guess, seen = float(guess.median()), []
    for cam in cams:
        z = -((s["means"] - cam[0][:3, 3]) @ cam[0][:3, 2])
        x = draw(s, cam, 4, torch.stack([z, torch.ones_like(z)], 1), NEAR * guess)[0][0]
        seen.append((x[0] / x[1].clamp_min(1e-6))[x[1] > 0.5])
    seen = torch.cat(seen)
    return float(seen.median()) if len(seen) else guess


# --- the teachers --------------------------------------------------------------------------------------------------
class Teachers:
    """Every picture once, on the disk, with the best scene painted in where the picture teaches nothing (mask, sky); after them the looks of the best scene from free
    cameras between the pictures."""

    def __init__(self, book, work, best, unit, extra, seed=77):
        self.book, self.work, self.best, self.unit = book, work, best, unit
        self.base, self.F = len(book.F), list(book.F)
        self.M = card([f["M"] for f in book.F])
        self.M[:, :3, 3] /= unit
        rng, more = np.random.default_rng(seed), []
        for i in rng.integers(0, self.base, extra):
            more.append(self.free(int(i), rng)[0])
            self.F.append(book.F[int(i)])
        self.M = torch.cat([self.M, *(m[None] for m in more)])
        self.at = np.cumsum([0, *(f["w"] * f["h"] * 3 for f in self.F)], dtype=np.int64)
        self.weight = np.array([f["weight"] for f in book.F])
        self.A = None

    def cam(self, i):
        return self.M[i], self.F[i]["k"], self.F[i]["w"], self.F[i]["h"]

    def free(self, i, rng):
        """A camera nobody has a picture of: between picture i and another that stands near and looks a like way, turned a little."""
        X = self.M[:self.base]
        d, a = (X[:, :3, 3] - self.M[i, :3, 3]).norm(dim=1), (X[:, :3, 2] * self.M[i, :3, 2]).sum(1)
        near, M = ((d > BETWEEN[0]) & (d < BETWEEN[1]) & (a > 0.5)).nonzero()[:, 0], self.M[i].clone()
        if len(near):
            j, u = near[int(rng.integers(len(near)))], float(rng.uniform(0.25, 0.75))
            B = M * (1 - u) + self.M[j] * u
            z = F.normalize(B[:3, 2], dim=0)
            x = F.normalize(torch.linalg.cross(B[:3, 1], z), dim=0)
            M[:3, :3], M[:3, 3] = torch.stack([x, torch.linalg.cross(z, x), z], 1), B[:3, 3]
        t = float(rng.uniform(-ASIDE, ASIDE))
        M[:3, :3] = card([[math.cos(t), 0, math.sin(t)], [0, 1, 0], [-math.sin(t), 0, math.cos(t)]]) @ M[:3, :3]
        return M, self.F[i]["k"], self.F[i]["w"], self.F[i]["h"]

    def file(self, how):
        return np.memmap(self.work / "pictures.u8", np.uint8, how, shape=(int(self.at[-1]),))

    def seen(self, i):
        """The best scene from camera i, as bytes."""
        with torch.no_grad():
            return (draw(self.best, self.cam(i))[0][0].permute(1, 2, 0).clamp(0, 1) * 255).round().byte()

    def fits(self):
        """The error of the best scene against its pictures, as a share of its error against wrong pictures. Only what the pictures teach counts."""
        A, right, wrong = self.file("r+"), [], []
        ids = np.unique(np.linspace(0, self.base - 1, min(self.base, 24)).astype(int))
        looks = {int(i): self.seen(i).float() / 255 for i in ids}
        for i, x in looks.items():
            y, m = self.picture(A, i).float() / 255, self.book.teaches(self.work, i)
            m = torch.from_numpy(m).to(DEVICE)
            for j, other in looks.items():
                if other.shape == x.shape and m.any():
                    (right if i == j else wrong).append(float(((other - y)[m] ** 2).mean()))
        return np.mean(right) / max(np.mean(wrong), 1e-12) if wrong and right else 0.0

    def picture(self, A, i):
        f = self.F[i]
        return torch.from_numpy(np.array(A[self.at[i]:self.at[i + 1]])).to(DEVICE).view(f["h"], f["w"], 3)

    def paint(self):
        """Fills the file: the best scene into every place that teaches nothing, then the free looks. Stopped half way it is simply done again."""
        A, lost = self.file("r+"), 0.0
        for i in range(self.base):
            m = self.book.teaches(self.work, i)
            if not m.all():
                y = torch.where(torch.from_numpy(m).to(DEVICE)[..., None], self.picture(A, i), self.seen(i))
                A[self.at[i]:self.at[i + 1]] = y.cpu().numpy().reshape(-1)
                lost += 1 - m.mean()
        for i in range(self.base, len(self.F)):
            A[self.at[i]:self.at[i + 1]] = self.seen(i).cpu().numpy().reshape(-1)
        A.flush()
        return lost / self.base

    def open(self):
        self.A = self.file("r")

    def close(self):
        """Windows deletes no file that is still mapped."""
        self.A = None

    def get(self, i, q=1):
        y = self.picture(self.A, i).permute(2, 0, 1)[None].float() / 255
        return y if q == 1 else F.avg_pool2d(y, q)


# --- fewer splats --------------------------------------------------------------------------------------------------
def worth(s, T, ids):
    """How much every splat paints on the pictures in all: what paints least can be joined first."""
    one = torch.ones(len(s["means"]), 1, device=DEVICE, requires_grad=True)
    for i in ids:
        draw(s, T.cam(int(i)), 4, one)[0].sum().backward()
    return one.grad[:, 0]


def join(s, i, j, w):
    """Splat i and splat j as one each: the middle place, the shape that covers both, the mixed colour, and as much light as the two had."""
    p = w[i] / (w[i] + w[j] + 1e-20)
    d = s["means"][j] - s["means"][i]
    S = p[:, None, None] * shape_of(s, i) + (1 - p)[:, None, None] * shape_of(s, j) + (p * (1 - p))[:, None, None] * d[:, :, None] * d[:, None, :]
    e, U = torch.linalg.eigh(S)
    U = U * torch.linalg.det(U)[:, None, None].sign()
    return dict(means=s["means"][i] + (1 - p)[:, None] * d, turn=quaternion(U), size=e.clamp_min(1e-12).log() / 2, solid=((w[i] + w[j]) / area(S)).clamp(0.004, 0.995).logit(),
                colour=p[:, None] * s["colour"][i] + (1 - p)[:, None] * s["colour"][j])


def seen_change(s, i, j, w, A, solid, W):
    """What a visitor would notice of joining i and j: a mixed colour, a larger outline, another opacity, weighed by how much the two paint on the pictures."""
    p = w[i] / (w[i] + w[j] + 1e-20)
    mixed, d = 4 * p * (1 - p), s["means"][j] - s["means"][i]
    S = p[:, None, None] * shape_of(s, i) + (1 - p)[:, None, None] * shape_of(s, j) + (p * (1 - p))[:, None, None] * d[:, :, None] * d[:, None, :]
    grown = (area(S) / (A[i] + A[j])).log().clamp_min(0)
    colour = ((s["colour"][i] - s["colour"][j]) * SH).square().sum(1)
    return (W[i] + W[j]) * (mixed * colour + 0.15 * grown * grown + 0.05 * grown + 0.1 * mixed * (solid[i] - solid[j]).square() + 0.001)


def thin(s, want, W=None):
    """From many splats to ``want``: again and again those two neighbours become one whose joining is seen least. ``W``: worth() of every splat."""
    W = torch.ones(len(s["means"]), device=DEVICE) if W is None else W.clone()
    for turn in range(400):
        n = len(s["means"])
        if n <= want:
            break
        solid, (w, A) = s["solid"].sigmoid(), light(s)
        m = W.mean().clamp_min(1e-20)
        seen = W / m + 0.05 * w / w.mean().clamp_min(1e-20) + 1e-3
        best, mate = torch.full((n,), 1e30, device=DEVICE), torch.full((n,), -1, device=DEVICE)
        some = s["means"][::max(1, n // 200_000)]
        centre = some.median(0).values
        size = (some - centre).norm(dim=1).median().clamp_min(1e-12)
        for shift in range(3):                                 # three lines through space: two neighbours that one of them parts are together on another
            o = files.curve(s["means"], centre, size, [files.MOST * ((g * shift * (1 + turn)) % 1) for g in (0.37, 0.91, 0.53)]).argsort()
            for step in (1, 2, 3):
                for a in range(0, n - step, AT_ONCE):
                    b = min(a + AT_ONCE, n - step)
                    i, j = o[a:b], o[a + step:b + step]
                    c = seen_change(s, i, j, w, A, solid, seen)
                    for u, v in ((i, j), (j, i)):
                        k = c < best[u]
                        best[u[k]], mate[u[k]] = c[k], v[k]
        a = torch.arange(n, device=DEVICE)
        i = a[(mate >= 0) & (mate[mate.clamp_min(0)] == a) & (a < mate)]      # both want each other
        i = i[best[i].topk(min(n - want, max(1, int(0.22 * n)), len(i)), largest=False).indices]
        j = mate[i]
        new = [join(s, x, y, w) for x, y in zip(i.split(AT_ONCE // 4), j.split(AT_ONCE // 4))]
        keep = torch.ones(n, dtype=torch.bool, device=DEVICE)
        keep[i] = keep[j] = False
        W = torch.cat([W[keep], W[i] + W[j]])
        s = {k: torch.cat([s[k][keep], *(x[k] for x in new)]) for k in KEYS}
    if len(s["means"]) != want:
        raise SystemExit(f"error: joined to {len(s['means'])} splats, not to {want}")
    return s


# --- the short training -------------------------------------------------------------------------------------------
def ssim(x, y):
    g = torch.exp(-(torch.arange(11.0, device=DEVICE) - 5) ** 2 / 4.5)
    g = g / g.sum()
    a, b = g[None, None, None].expand(3, 1, 1, 11), g[None, None, :, None].expand(3, 1, 11, 1)
    c = lambda q: F.conv2d(F.conv2d(q, a, padding=(0, 5), groups=3), b, padding=(5, 0), groups=3)  # noqa: E731
    mx, my, xx, yy, xy = (c(v) for v in (x, y, x * x, y * y, x * y))
    sx, sy, sxy = xx - mx * mx, yy - my * my, xy - mx * my
    return (((2 * mx * my + 1e-4) * (2 * sxy + 9e-4)) / ((mx * mx + my * my + 1e-4) * (sx + sy + 9e-4))).mean()


def plan(n, steps):
    """How a level of n splats is trained. The fewer splats, the more steps and the larger ones; and small levels are looked at from afar, so they learn on small pictures."""
    k = 0 if n > 6e6 else 1 if n > 3e6 else 2 if n > 8e5 else 3
    return dict(steps=steps[k], speed=(1.0, 1.0, 2.0, 3.0)[k], widths=({1: 0.5, 2: 0.5}, {1: 0.5, 2: 0.5}, {1: 0.34, 2: 0.33, 4: 0.33}, {2: 0.4, 4: 0.6})[k])


def train(s, T, steps, widths, speed, free=0.5, slow=0.0, most=0.9, seed=4, say=print, name=""):
    """Trains the splats of ``s`` in place, all of them, none added, none moved elsewhere. ``widths``: how often at 1/q of the width; ``free``: share of the looks from
    free cameras. Raises SystemExit(4) when a step takes more than ``slow`` seconds or the card is fuller than ``most``."""
    rng, chance = np.random.default_rng(seed), T.weight / T.weight.sum()
    N = {k: torch.nn.Parameter(s[k]) for k in KEYS}
    moments = {k: (torch.zeros_like(s[k]), torch.zeros_like(s[k])) for k in KEYS}
    rate = dict(means=1e-2 * speed, turn=1e-3 * speed, size=5e-3 * speed, solid=2.5e-2 * speed, colour=2.5e-3 * speed)
    times, large = torch.zeros(len(s["means"]), device=DEVICE), s["size"].max(1).values + math.log(SWELL)
    qs, share = list(widths), np.array(list(widths.values())) / sum(widths.values())
    memory(reset=True)
    t0, error, n = time.time(), 0.0, 0
    for it in range(1, steps + 1):
        i = int(rng.integers(T.base, len(T.F))) if len(T.F) > T.base and rng.random() < free else int(rng.choice(T.base, p=chance))
        q = int(rng.choice(qs, p=share))
        y = T.get(i, q)
        x, info = draw(N, T.cam(i), q)
        G, l1 = info["gaussian_ids"], (x - y).abs().mean()
        z = N["size"][G].sort(1).values
        (0.8 * l1 + 0.2 * (1 - ssim(x, y)) + 0.2 * F.relu(z[:, 2] - z[:, 1] - math.log(LONG)).sum() / max(1, len(G))).backward()
        slower = 0.05 + 0.95 * 0.5 * (1 + math.cos(math.pi * it / steps))
        with torch.no_grad():                                  # Adam, for the splats in view only: the others keep their memory of the last time they were seen
            times[G] += 1
            wide = N["size"][G].median(1).values.exp()[:, None]
            for k in KEYS:
                g, (m1, m2) = N[k].grad[G], moments[k]
                a, b = m1[G] * 0.9 + 0.1 * g, m2[G] * 0.999 + 0.001 * g * g
                m1[G], m2[G] = a, b
                t = times[G].view(-1, *[1] * (g.dim() - 1))
                N[k].data[G] -= rate[k] * (wide if k == "means" else 1) * slower * (a / (1 - 0.9 ** t)) / ((b / (1 - 0.999 ** t)).sqrt() + 1e-15)
                N[k].grad = None
            N["size"].data[G] = torch.minimum(N["size"].data[G], large[G][:, None])
            error, n = error + float(l1), n + 1
        if it in (20, 200) or it % 1000 == 0 or it == steps:
            each, (used, has) = (time.time() - t0) / it, memory()
            say(f"  {name} step {it} of {steps}: {each * 1000:.0f} ms a step, {used:.1f} of {has:.0f} GB of the card, about {each * (steps - it):.0f} s to go, error {error / n:.4f}")
            error, n = 0.0, 0
            if it <= 200 and it < steps and (used > most * has or slow and it > 20 and each > slow):
                say(f"STOP: {each * 1000:.0f} ms a step (limit {slow * 1000:.0f}), {used:.1f} GB (limit {most * has:.0f}): the card is busy with something else, or full. Nothing is lost, call again later")
                sys.exit(4)
    for k in KEYS:
        s[k] = N[k].detach()
    return s


def likeness(s, T, ids, free):
    """dB, more is better: against the pictures and, from free cameras, against the best scene; at the full width and at a quarter of it, as far away as a small level is seen."""
    db = lambda x, y: float(-10 * torch.log10(((x - y) ** 2).mean().clamp_min(1e-10)))  # noqa: E731
    out = {}
    with torch.no_grad():
        for q, name in ((1, "full"), (4, "quarter")):
            out[f"pictures {name}"] = float(np.mean([db(draw(s, T.cam(i), q)[0].clamp(0, 1), T.get(i, q)) for i in ids]))
            out[f"scene {name}"] = float(np.mean([db(draw(s, c, q)[0].clamp(0, 1), F.avg_pool2d(draw(T.best, c)[0].clamp(0, 1), q)) for c in free]))
    return out


# --- all levels ---------------------------------------------------------------------------------------------------
def make(book, state, a, say):
    """Makes every level that is not there yet. Returns 0 when all are there, 3 when the time of this run is over, 1 when a level came out worse than it went in."""
    need_card()
    torch.set_num_threads(a.cores)
    began, counts, work = time.time(), state["counts"], state.folder
    todo = [k for k in range(1, len(counts)) if not state.ready(k)]
    say(f"levels to make: {', '.join(f'{k} ({counts[k]:,} splats)' for k in todo) or 'none'}")
    if not todo:
        return 0
    pick = lambda seed: [int(i) for i in np.random.default_rng(seed).choice(len(book.F), SHOT, replace=len(book.F) < SHOT)]  # noqa: E731
    if not state.get("distance"):
        best = load(state["scene"])
        state.put(distance=distance(best, [(card(book.F[i]["M"]), book.F[i]["k"], book.F[i]["w"], book.F[i]["h"]) for i in pick(3)]))
        del best
    unit = state["distance"]
    best = load(state["scene"], unit)
    T = Teachers(book, work, best, unit, a.free_looks)
    if not state.get("painted"):
        fits, t = T.fits(), time.time()
        if fits > 0.7:                                         # 1.5 dB. A scene with its own pictures stands far below, a turned one near 1
            io.die(f"the scene does not look like its pictures: its error is {fits:.0%} of the error against wrong pictures. Give the scene as it came out of the training, not a turned or "
                   "resized one, with the pictures and cameras of that training")
        lost = T.paint()
        state.put(painted=True)
        say(f"middle viewing distance {unit:.3g} units; {len(book.F)} pictures, {lost:.0%} of their area painted in from the scene, {a.free_looks} looks from free cameras; {time.time() - t:.0f} s")
    T.open()
    rng, ids = np.random.default_rng(8), pick(1)
    free, every = [T.free(i, rng) for i in pick(2)], range(0, T.base, max(1, T.base // 300))
    r = likeness(best, T, ids, free)
    say(f"level 0: {r['pictures full']:.2f} dB against the pictures, {r['pictures quarter']:.2f} at a quarter of the width")
    last = 0.0
    for k in todo:
        if a.minutes and last and time.time() - began + last > a.minutes * 60:
            say("the time of this run is over; the same command goes on")
            T.close()
            return 3
        t = time.time()
        s = load(state["scene"] if k == 1 else state.level(k - 1), unit)
        s = thin(s, counts[k], worth(s, T, every))
        before = likeness(s, T, ids, free)
        train(s, T, **plan(counts[k], a.steps), slow=a.slow, most=a.most_memory, say=say, name=f"level {k}")
        after = likeness(s, T, ids, free)
        last = time.time() - t
        say(f"level {k}: {counts[k]:,} splats, {last:.0f} s; joined -> trained: pictures {before['pictures full']:.2f} -> {after['pictures full']:.2f} dB, at a quarter "
            f"{before['pictures quarter']:.2f} -> {after['pictures quarter']:.2f}; free cameras {before['scene full']:.2f} -> {after['scene full']:.2f}, at a quarter "
            f"{before['scene quarter']:.2f} -> {after['scene quarter']:.2f}")
        if all(after[x] < before[x] for x in ("pictures quarter", "scene quarter")):
            say(f"error: the training made level {k} worse, so it was not written")
            T.close()
            return 1
        save(state.level(k), s, unit)
        state.put(levels={**state.get("levels", {}), str(k): dict(seconds=round(last), joined=before, trained=after)})
        del s
        if DEVICE == "cuda":
            torch.cuda.empty_cache()
    T.close()
    return 0
