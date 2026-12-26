#!/usr/bin/env python3
"""A round picture of the sky as splats on a sphere far behind the scene.

  python scripts/scene/sky/sky_splats.py sky.png --scene SCENE --out sky.ply

Any 360 degree picture that is twice as wide as high will do, also one of your own; its middle is where the first own photo of the scene looks. Large soft
splats carry the tone, small ones stand where the picture has its stars and the edges of its clouds. Then all of them are fitted to the picture for some
minutes. The colours do not depend on where you look from.

--radius   how far away the sky is, in units of the scene. Without it: 200 times as far as the person walked and 20 times as far as most things are, so the sky
           does not slide when you walk; but not more than 2,000, because viewers do not draw what is very far (ours ends at 3,000).
--n        number of splats. Fewer make a smaller file and softer stars

Beside sky.ply a picture sky.jpg is written: left what it should be, right what the splats show. Needs an NVIDIA card with torch and gsplat.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sky_io as sky  # noqa: E402
from sky_io import F, even, io, torch  # noqa: E402

C0 = 0.28209479177387814                                       # colour = 0.5 + C0 * first colour number of a splat
SEEN = 3000                                                    # viewers may leave out what is farther
CAP = 2000
WIDE, HIGH = 1280, 720


def radius_for(lev, given=None):
    """The distance of the sky for a scene of this size."""
    if given:
        return float(given)
    r = max(200 * lev["walk"], 20 * lev["far"]) or CAP
    if r > CAP:
        r = max(CAP, 1.5 * lev["far"])
        if r * 1.05 > SEEN:
            print(f"NOTE this scene is very large: the sky stands at {r:.0f} units, and a viewer that ends at {SEEN} does not show it. "
                  "Set its far limit higher or make the scene smaller")
    return r


def read_round(path, dev):
    if not Path(path).is_file():
        io.die(f"{path} does not exist; sky_picture.py makes it")
    Image.MAX_IMAGE_PIXELS = None
    im = Image.open(path).convert("RGB")
    if im.width != 2 * im.height:
        io.die(f"{path} is {im.width} x {im.height}; a 360 degree picture is twice as wide as high")
    return torch.tensor(np.asarray(im), device=dev).permute(2, 0, 1).float() / 255


def evenly(n, dev):
    """n level directions spread evenly over the whole sphere."""
    i = torch.arange(n, device=dev, dtype=torch.float64) + 0.5
    z, t = 1 - 2 * i / n, math.pi * (1 + 5 ** 0.5) * i
    r = torch.sqrt(1 - z * z)
    return torch.stack([r * torch.cos(t), r * torch.sin(t), z], -1).float()


def by_chance(weight, n, w):
    """n pixels of a round picture drawn with this weight, as level directions, a little beside the middle of the pixel."""
    total = torch.cumsum(weight.reshape(-1).double(), 0)
    i = torch.searchsorted(total, torch.rand(n, dtype=torch.float64, device=weight.device) * total[-1]).clamp_max(len(total) - 1)
    lat = math.pi / 2 - (i // w + torch.rand(n, device=weight.device)) * 2 * math.pi / w
    turn = ((i % w + torch.rand(n, device=weight.device)) / w - 0.5) * 2 * math.pi
    return torch.stack([torch.cos(lat) * torch.cos(turn), -torch.cos(lat) * torch.sin(turn), torch.sin(lat)], -1).float()


def look(A, turn, up):
    """Scene to camera (right, down, ahead) for a look ``turn`` degrees to the right of the middle and ``up`` degrees up, from the middle of the sphere."""
    t, u = math.radians(turn), math.radians(up)
    f = np.array([math.cos(u) * math.cos(t), -math.cos(u) * math.sin(t), math.sin(u)]) @ A
    r = np.cross(f, A[2])
    r /= np.linalg.norm(r)
    V = np.eye(4)
    V[:3, :3] = np.stack([r, np.cross(f, r), f])
    return torch.tensor(V, dtype=torch.float32, device="cuda")


class Sphere:
    """The splats of the sky while they are fitted, on a sphere of 10 units round the origin, in the axes of the scene."""

    def __init__(self, picture, A, n, raster):
        self.raster, self.picture, self.A = raster, picture, torch.tensor(A, dtype=torch.float32, device="cuda")
        self.w = w = picture.shape[2]
        h = w // 2
        px = 2 * math.pi / w
        tone = sky.blur(F.interpolate(picture[None], (h // sky.CELL, w // sky.CELL), mode="area")[0], 1.0)
        fine = (picture - F.interpolate(tone[None], (h, w), mode="bilinear", align_corners=False)[0]).abs().sum(0)
        fine = F.max_pool2d(fine[None, None], 3, 1, 1)[0, 0]
        lat = torch.deg2rad(sky.heights(w, h, "cuda"))
        flat = fine[lat > math.radians(sky.LOW)].mean() * 0.1 + 1e-4
        soft_n = min(100_000, n // 5)
        a = evenly(soft_n, "cuda")
        b = by_chance((fine + flat) * torch.cos(lat)[:, None] * (lat > math.radians(sky.LOW))[:, None], n - soft_n, w)
        rgb = torch.cat([sky.look_up(tone, a[None], -90)[:, 0], sky.look_up(picture, b[None], -90)[:, 0]], 1).T
        size = torch.cat([torch.full((soft_n,), math.sqrt(4 * math.pi / soft_n) * 0.8), torch.full((n - soft_n,), px)]).cuda()
        solid = torch.cat([torch.full((soft_n,), 0.95), torch.full((n - soft_n,), 0.4)]).cuda()
        self.far = torch.cat([torch.full((soft_n,), 1.05), torch.ones(n - soft_n)]).cuda()[:, None]                 # the stars stand before the tone
        self.turn = torch.tensor([[1.0, 0, 0, 0]], device="cuda").repeat(n, 1)
        self.d, self.size, self.solid, self.colour = (torch.nn.Parameter(x.contiguous().clone()) for x in (
            torch.cat([a, b]) @ self.A, torch.log(size)[:, None], torch.logit(solid), (rgb - 0.5) / C0))
        self.opt = torch.optim.Adam([dict(params=[self.d], lr=px * 0.02), dict(params=[self.size], lr=0.01), dict(params=[self.solid], lr=0.03),
                                     dict(params=[self.colour], lr=0.01)], eps=1e-15)
        self.limits = (math.log(px * 0.35), math.log(0.05))
        f = max(1 / px, WIDE / 2)                              # a pixel of the drawing is a pixel of the picture, but never wider than 90 degrees
        self.K = torch.tensor([[f, 0, WIDE / 2], [0, f, HIGH / 2], [0, 0, 1]], device="cuda")
        y, x = torch.meshgrid(torch.arange(HIGH, device="cuda") + 0.5, torch.arange(WIDE, device="cuda") + 0.5, indexing="ij")
        ray = torch.stack([(x - WIDE / 2) / f, (y - HIGH / 2) / f, torch.ones_like(x)], -1)
        self.ray = ray / ray.norm(dim=-1, keepdim=True)

    def places(self):
        return F.normalize(self.d, dim=-1) * self.far * 10

    def draw(self, V):
        x, a, _ = self.raster(self.places(), self.turn, torch.exp(self.size.expand(-1, 3) + math.log(10)), torch.sigmoid(self.solid), self.colour[:, None],
                              V[None], self.K[None], WIDE, HIGH, sh_degree=0, near_plane=0.05, far_plane=1e10, packed=True)
        return x[0], a[0, ..., 0]

    def should_be(self, V):
        return sky.look_up(self.picture, self.ray @ V[:3, :3] @ self.A.T, -90).permute(1, 2, 0)

    def fit(self, steps, rng):
        A = self.A.cpu().numpy()
        for i in range(steps):
            up = rng.uniform(-10, 88) if rng.random() < 0.9 else rng.uniform(-85, -10)
            V = look(A, rng.uniform(0, 360), up)
            y = self.should_be(V)
            x, a = self.draw(V)
            e = x - y
            loss = e.abs().mean() + 2 * (e ** 2).mean() + 0.05 * (1 - a).mean()
            self.opt.zero_grad()
            loss.backward()
            self.opt.step()
            with torch.no_grad():
                self.size.clamp_(*self.limits)
            for g in self.opt.param_groups:
                g["lr"] *= 0.1 ** (1 / steps)
            if i % 500 == 0 or i == steps - 1:
                print(f"  step {i + 1}: {-10 * math.log10(max(1e-9, float((e ** 2).mean()))):.1f} dB", flush=True)

    def save(self, path, centre, radius):
        from gigasplat.geometry.ply import write_ply
        from gigasplat.geometry.splats import Splats
        keep = torch.sigmoid(self.solid) > 0.02
        host = lambda x: x[keep].detach().float().cpu().numpy()  # noqa: E731
        n = int(keep.sum())
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        at, size = (host(self.places()) * (radius / 10) + centre).astype(np.float32), host(self.size) + np.float32(math.log(radius))
        write_ply(path, Splats(at, np.repeat(size, 3, 1), host(self.turn), host(self.solid), host(self.colour), np.zeros((n, 0), np.float32), 0))
        return n


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("picture", type=Path, help="sky.png")
    ap.add_argument("--scene", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True, help="sky.ply")
    ap.add_argument("--radius", type=float)
    ap.add_argument("--n", type=int, default=500_000)
    ap.add_argument("--steps", type=int, default=3000)
    ap.add_argument("--own", nargs="*", default=[], help="names of the person's own pictures, when views.json does not say it")
    a = ap.parse_args(argv)
    raster = sky.need_card("sky_splats.py")
    picture = read_round(a.picture, "cuda")
    lev = sky.level(a.scene, [f for f in even.pictures(a.scene, a.own)[1] if f["trusted"]])
    r = radius_for(lev, a.radius)
    print(f"up is {np.round(lev['A'][2], 3).tolist()}, from {lev['how']}")
    print(f"the person walked {lev['walk']:.1f} units, most things are nearer than {lev['far']:.0f}; the sky stands at {r:.0f}")
    torch.manual_seed(0)
    s = Sphere(picture, lev["A"], a.n, raster)
    s.fit(a.steps, np.random.default_rng(0))
    with torch.no_grad():
        n = s.save(a.out, lev["eye"], r)
        rows = []
        for turn, up in ((0, 20), (90, 35), (180, 15), (270, 60)):
            V = look(lev["A"], turn, up)
            rows.append(torch.cat([s.should_be(V), s.draw(V)[0]], 1).clamp(0, 1))
        sheet = (torch.cat(rows) * 255).byte().cpu().numpy()
    Image.fromarray(sheet).resize((1800, round(1800 * sheet.shape[0] / sheet.shape[1])), Image.LANCZOS).save(a.out.with_suffix(".jpg"), quality=90)
    print(f"written: {a.out}, {n} splats; look at {a.out.with_suffix('.jpg')} (left the picture, right the splats)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
