#!/usr/bin/env python3
"""What does a visitor see who steps aside of the walk? The score at the pictures of the training does not tell: a scene can be good there and crumble beside it.

  python scripts/scene/growth/step_aside.py SCENE NAME=scene.ply [NAME=other.ply ...] [--aside 0 0.3 0.6] [--out DIR]

At five places of the walk, and as far to both sides of it as --aside says (shares of ``reach``, see scene_scale.py), a camera looks in six directions.
Places inside a thing of one of the scenes are left out for all of them. Printed for each scene and distance:

  one surface  share of the pixels whose splats lie at one depth. Loose layers move against each other when the visitor moves: that is the crumbling. MORE is better.
  specks       light of dots smaller than a line, against the light of all edges; the person's own photos are the measure, printed first. LESS is better, down to theirs.
  edges        how much detail there is at all. Fewer specks AND fewer edges is blur, not a better scene.
  veiled       share of the looks in which a thin splat right before the eyes changes more than a fifth of the picture. LESS is better.

Compare scenes only within one call: the same places, the same looks, the same size of the picture. --out writes one sheet for each scene: look at it, a number alone
misleads. The .ply must be in the coordinates of the scene folder. Needs an NVIDIA card with torch and gsplat.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import scene_scale as scale
from scene_scale import io
from splat_depth import rasterization, torch                    # says what is missing when there is no card

W, H, WIDE = 1280, 720, 80                                     # size of the drawn pictures and their width in degrees
PLACES, TURNS = np.linspace(0.05, 0.95, 5), range(0, 360, 60)
SPREAD, COVER = 0.15, 0.9                                      # one surface: depths within 15 per cent of each other, and nothing shines through
SKY = 10                                                       # farther than so many reaches everything counts as equally far: a sky behind mist is no loose layer
INSIDE = 30                                                    # so many solid splats within the clear room: the visitor would stand in a thing


class Scene:
    """A trained scene on the card."""
    def __init__(self, path):
        from gigasplat.geometry.ply import read_ply
        if not Path(path).is_file():
            io.die(f"{path} does not exist")
        s = read_ply(path)
        card = lambda x: torch.tensor(np.ascontiguousarray(x), dtype=torch.float32, device="cuda")         # noqa: E731
        n, self.degree = len(s), s.sh_degree
        self.sh = card(np.concatenate([s.f_dc[:, None], s.f_rest.reshape(n, 3, -1).transpose(0, 2, 1)] if self.degree else [s.f_dc[:, None]], 1))
        self.x, self.q, self.size, self.solid = card(s.pos), card(s.quat), card(s.log_scale).exp(), card(s.logit_opacity).sigmoid()
        self.hard = self.x[self.solid > 0.5]

    def draw(self, M, near, w=W, h=H, what=None):
        """Colours, or the numbers ``what`` of the splats, seen by a camera (right, up, back) -> world; and how much is covered."""
        V = np.eye(4)
        V[:3, :3] = (M[:3, :3] * [1, -1, -1]).T                # gsplat wants the axes right, down, ahead
        V[:3, 3] = -V[:3, :3] @ M[:3, 3]
        f = w / 2 / np.tan(np.radians(WIDE) / 2)
        V, K = (torch.tensor(x, dtype=torch.float32, device="cuda")[None] for x in (V, [[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]]))
        c, a, _ = rasterization(self.x, self.q, self.size, self.solid, self.sh if what is None else what(self.x @ V[0, 2, :3] + V[0, 2, 3]), V, K, w, h,
                                sh_degree=self.degree if what is None else None, near_plane=near, far_plane=1e10)
        return c[0], a[0, ..., 0]

    def inside(self, p, clear):
        return int(((self.hard - torch.tensor(p, dtype=torch.float32, device="cuda")).norm(dim=1) < clear).sum()) >= INSIDE


def specks(rgb):
    """(light of the dots, light of all edges). A dot is what the best line of 5 pixels, level, upright or slanting, does not explain."""
    pool = torch.nn.functional.max_pool2d

    def lines(g):
        out = []
        for k in ((1, 5), (5, 1)):
            p = (k[0] // 2, k[1] // 2)
            out.append(pool(-pool(-g, k, 1, p), k, 1, p))
        for s in (1, -1):
            low = torch.stack([torch.roll(g, (i, s * i), (2, 3)) for i in range(-2, 3)]).amin(0)
            out.append(torch.stack([torch.roll(low, (i, s * i), (2, 3)) for i in range(-2, 3)]).amax(0))
        return torch.stack(out).amax(0)

    g = (rgb @ rgb.new_tensor([0.299, 0.587, 0.114]))[None, None].clamp(0, 1)
    d = torch.maximum(g - lines(g), (1 - g) - lines(1 - g))[..., 4:-4, 4:-4]
    e = ((g[..., 1:, :-1] - g[..., :-1, :-1]) ** 2 + (g[..., :-1, 1:] - g[..., :-1, :-1]) ** 2).sqrt()
    return float(d.clamp(min=0).mean()), float(e.mean())


def looks(s, aside):
    """(distance, camera, share of the walk, turn) of all looks: along the walk, on both sides, in six directions."""
    p, out = s["path"], []
    c = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
    places = PLACES if c[-1] > s["clear"] else [0.0]           # one photo has no walk: one place
    for d in sorted({abs(x) for x in aside}):
        for q in places:
            at = np.array([np.interp(q * c[-1], c, p[:, i]) for i in range(3)])
            for side in ((1, -1) if d else (0,)):
                for turn in TURNS:
                    M = np.eye(4)
                    M[:3, :3] = s["A"] @ scale.turn(turn, 0)
                    M[:3, 3] = s["A"] @ (at + [side * d * s["reach"], 0, 0])
                    out.append((d, M, q, side, turn))
    return out


def judge(m, s, L):
    """One row for each look: one surface, specks, edges, veiled."""
    far, rows = SKY * s["reach"], []
    with torch.no_grad():
        for _, M, *_ in L:
            rgb = m.draw(M, 0.02 * s["reach"])[0].clamp(0, 1)
            z, a = m.draw(M, 0.02 * s["reach"], what=lambda z: torch.stack([(l := z.clamp(1e-3 * s["reach"], far).log()), l * l, (z > 0.999 * far).float()], 1))
            z = z / a[..., None].clamp(min=1e-4)
            thing = z[..., 2] < 0.5
            one = ((z[..., 1] - z[..., 0] ** 2).clamp(min=0).sqrt() < SPREAD) & (a > COVER)
            d, e = specks(rgb)
            all_, rest = (m.draw(M, n * s["clear"], 320, 180)[0].clamp(0, 1) for n in (0.02, 0.5))
            rows.append((float((one & thing).sum() / thing.sum().clamp(min=1)), d / max(e, 1e-9), e, float(((all_ - rest).abs().mean(-1) > 0.04).float().mean()) > 0.2))
    return np.array(rows, float)


def sheet(m, s, L, path):
    """Rows: the distances and sides, columns: directions, all at the place in the middle of the walk."""
    mid = sorted({q for _, _, q, _, _ in L})[len({q for _, _, q, _, _ in L}) // 2]
    own = [x for x in L if x[2] == mid]
    lanes = sorted({x[0] * x[3] for x in own})
    w, h, top = 480, 270, 20
    im = Image.new("RGB", (len(TURNS) * w, len(lanes) * (h + top)), "white")
    pen = ImageDraw.Draw(im)
    for d, M, _, side, turn in own:
        r, c = lanes.index(d * side), list(TURNS).index(turn)
        with torch.no_grad():
            x = (m.draw(M, 0.02 * s["reach"], w, h)[0].clamp(0, 1) * 255).byte().cpu().numpy()
        im.paste(Image.fromarray(x), (c * w, r * (h + top) + top))
        where = "on the walk" if not d else f"{d:g} of reach to the {'right' if side > 0 else 'left'}"
        pen.text((c * w + 6, r * (h + top) + 4), f"{where}, turned {turn} degrees to the left", fill="black")
    im.save(path, quality=90)


def run(scene, models, aside=(0, 0.3, 0.6), out=None, reach=None):
    F, D = scale.frames(scene)
    s = scale.measure(F, D, reach)
    L = looks(s, aside)
    free = np.ones(len(L), bool)
    for _, ply in models:
        m = Scene(ply)
        free &= [not m.inside(M[:3, 3], s["clear"]) for _, M, *_ in L]
        del m
        torch.cuda.empty_cache()
    if not free.any():
        io.die("every place stands inside a thing: is the .ply in the coordinates of the scene folder? Else give a smaller --aside")
    L = [x for x, ok in zip(L, free) if ok]
    d = np.array([x[0] for x in L])
    own = []
    for f in [f for f in F if f["walk"] and (Path(scene) / f["file_path"]).is_file()][:12]:
        with Image.open(Path(scene) / f["file_path"]) as im:
            w = round(W * 2 * np.arctan(f["w"] / 2 / f["fl_x"]) / np.radians(WIDE)) if "fl_x" in f else W
            own.append(specks(torch.tensor(np.asarray(im.convert("RGB").resize((w, round(w * im.height / im.width)), Image.LANCZOS)), device="cuda") / 255.0))
    if own:
        print(f"the person's own photos: specks {100 * np.mean([a / b for a, b in own]):.1f} %, edges {1000 * np.mean([b for _, b in own]):.1f}")
    print(f"{len(L)} looks, reach {s['reach']:.3g}" + (f"; {int((~free).sum())} left out, they stand inside a thing" if not free.all() else ""))
    result = {}
    for name, ply in models:
        m = Scene(ply)
        r = judge(m, s, L)
        result[name] = {float(x): dict(zip(("one_surface", "specks", "edges", "veiled"), r[d == x].mean(0).tolist())) for x in sorted(set(d))}
        for x, v in result[name].items():
            print(f"{name:14} {f'{x:g} of reach aside' if x else 'on the walk':20} one surface {100 * v['one_surface']:3.0f} %   specks {100 * v['specks']:4.1f} %   edges {1000 * v['edges']:5.1f}   veiled {100 * v['veiled']:3.0f} %", flush=True)
        if out:
            Path(out).mkdir(parents=True, exist_ok=True)
            sheet(m, s, L, Path(out) / f"{name}.jpg")
        del m
        torch.cuda.empty_cache()
    if out:
        print(f"look at the sheets in {out}")
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("models", nargs="+", metavar="NAME=PLY")
    ap.add_argument("--aside", type=float, nargs="+", default=[0, 0.3, 0.6], help="how far beside the walk, in shares of reach (default 0 0.3 0.6)")
    ap.add_argument("--out", type=Path, help="folder for the sheets")
    ap.add_argument("--reach", type=float, help="how far a visitor may leave the walk, in scene units (default: measured)")
    a = ap.parse_args(argv)
    wrong = [m for m in a.models if "=" not in m]
    if wrong:
        io.die(f"{wrong[0]}: write NAME=scene.ply")
    run(a.scene, [m.split("=", 1) for m in a.models], a.aside, a.out, a.reach)
    return 0


if __name__ == "__main__":
    sys.exit(main())
