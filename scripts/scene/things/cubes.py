"""What the scripts of this folder share on the graphics card: the pictures as cameras, places looked at from many of them, and the folder of find_things.py."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "growth"))
from blind_sides import FONT, nearest_look  # noqa: E402, F401
from scene_scale import WIDE, frames, io, measure, request_camera  # noqa: E402, F401
from splat_depth import torch  # noqa: E402

SOFT = 0.05                                                    # share of a distance that two depths of one surface may differ
FAR = 1.45                                                     # of reach: what a picture shows farther away says nothing about a thing
FARAWAY = 1e9                                                  # the depth of open sky


def card(x):
    return torch.tensor(np.asarray(x), dtype=torch.float32, device="cuda")


def cams(F):
    """Cameras (right, up, back) -> world, and fx, fy, cx, cy, width, height at the small size of each picture."""
    size = [io.small(f, WIDE)[:2] for f in F]
    return card([f["M"] for f in F]), card([[*f["k"], *z] for f, z in zip(F, size)])


def seen(X, M, k, margin=0):
    """Depth and pixel of the places X in every picture, and whether they lie in the frame: (pictures, places)."""
    q = torch.einsum("jba,jnb->jna", M[:, :3, :3], X[None] - M[:, :3, 3][:, None])
    z = -q[..., 2]
    u, v = k[:, 0, None] * q[..., 0] / z + k[:, 2, None], -k[:, 1, None] * q[..., 1] / z + k[:, 3, None]
    return z, u, v, (z > 0) & (u >= margin) & (u < k[:, 4, None] - margin) & (v >= margin) & (v < k[:, 5, None] - margin)


def seen_through(X, M, k, D):
    """Has any picture looked through these places of the world? A place where a picture knows no depth counts as open sky."""
    out = torch.zeros(len(X), dtype=torch.bool, device="cuda")
    z, u, v, inside = seen(X, M, k)
    g, n = inside.nonzero(as_tuple=True)
    e = D[g, v[g, n].long(), u[g, n].long()]
    out[n[(e <= 0) | (e > z[g, n] * 1.03)]] = True
    return out


def skies(scene, F, D):
    """Where the pictures show open sky, at the small size: <scene>/sky/<name of the picture>.png, white is sky. No file: nothing of that picture is known to be sky."""
    out = np.zeros(D.shape, bool)
    for i, f in enumerate(F):
        p = Path(scene) / "sky" / (Path(f["file_path"]).stem + ".png")
        if p.is_file():
            with Image.open(p) as m:
                out[i] = io.pick(np.asarray(m.convert("L")), *io.small(f, WIDE)[:2])[:D.shape[1], :D.shape[2]] > 127
    return torch.tensor(out, device="cuda")


def deepen(D, sky=None):
    """The nearest surface in the 3 x 3 pixels round each pixel: an edge never contradicts. Where none of them knows a depth the picture says nothing (nan, every
    comparison is false): a service leaves out leaves and mist as well as the sky, and a leaf without depth was not looked through. Only where the picture is
    known to show ``sky`` it looks through everything."""
    near = torch.nn.functional.unfold(torch.where(D > 0, D, torch.full_like(D, FARAWAY))[:, None], 3, padding=1).amin(1).view_as(D)
    nothing = torch.full_like(near, float("nan"))
    return torch.where(near < FARAWAY, near, nothing if sky is None else torch.where(sky, near, nothing))


def compare(X, M, k, deep, s):
    """Every place asked of every picture that has it in its frame: numbers of the picture and of the place, does the picture have a surface there, does it look through."""
    z, u, v, inside = seen(X, M, k, 1)
    a, b = (inside & (z > s["clear"])).nonzero(as_tuple=True)
    e, z = deep[a, v[a, b].long(), u[a, b].long()], z[a, b]
    return a, b, (e > z * (1 - SOFT) - s["tol"]) & (e < z * (1 + SOFT) + s["tol"]), e > z * (1 + 3 * SOFT) + 2 * s["tol"]


def places(f, z, far, every=1):
    """World places of what one picture shows nearer than ``far``."""
    v, u = (x * every for x in np.nonzero((z[::every, ::every] > 0) & (z[::every, ::every] < far)))
    return card(io.lift(u, v, z[v, u], f["k"], f["M"]))


def cube_of(X, A, lo, c, shape):
    """Which places lie in the box of cubes, and the cube of each of these."""
    q = torch.floor((X @ A - lo) / c).long()
    j = ((q >= 0) & (q < torch.tensor(shape, device="cuda"))).all(1)
    return j, q[j]


def load(folder):
    """The folder of find_things.py: the things, the grid of cubes, and the scale they were found with. Everything later uses that scale, because the
    cubes lie in its level frame; a scene folder with new pictures would measure up a hair differently."""
    J = io.read_json(Path(folder) / "things.json")
    with np.load(Path(folder) / "things.npz") as z:
        grid = {k: z[k] for k in z.files}
    return J["things"], grid, {k: np.array(v) if isinstance(v, list) else v for k, v in J["scale"].items()}


def numbers(text):
    """'5:2,3' -> (5, {2, 3})"""
    try:
        n, r = text.split(":")
        return int(n), {int(x) for x in r.split(",")}
    except ValueError:
        io.die(f"--ring {text}: write THING:REQUEST,REQUEST, for example 5:2,3")
