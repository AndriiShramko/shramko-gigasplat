"""What the scripts of this folder share: the pictures of a scene with their sky marks, which way is up, and the round picture of a sky.

The round picture is the usual 360 degree picture, twice as wide as high: the middle column looks where the person's first photo looks, right is right, the
top row is straight up. Inside the scripts it ends LOW degrees under the horizon, because there is no sky further down.
"Level" directions are (ahead, left, up); ``A`` has these three as rows in the axes of the scene, so ``level @ A`` is a direction in the scene.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1] / "even"), str(HERE.parents[1] / "growth"), str(HERE.parents[3])]
import even_io as even  # noqa: E402
import scene_scale  # noqa: E402
from even_io import io  # noqa: E402

try:
    import torch
    import torch.nn.functional as F
except ImportError:
    io.die("this script needs torch (a version for the processor is enough for sky_marks.py and sky_picture.py)")

LOW = -12.0                                                    # degrees: the round picture goes so far under the horizon
CELL = 8                                                       # slow parts of the sky are worked out this many times smaller
WHOLE = 480                                                    # widths are multiples of this, so that LOW falls between two rows at every size


def device():
    return "cuda" if torch.cuda.is_available() else "cpu"


def need_card(why):
    """The gsplat drawing function, or one clear line."""
    try:
        from gsplat import rasterization
    except ImportError as e:
        io.die(f"{e}. {why} needs an NVIDIA card, torch with CUDA and gsplat")
    if not torch.cuda.is_available():
        io.die(f"torch finds no NVIDIA card; {why} needs one")
    return rasterization


# --- pictures and marks --------------------------------------------------------------------------------------------
def pictures(scene, marks, own=()):
    """The pictures of a scene, each once, without those that votes.json speaks against. ``mark``: the file with the sky of the picture or None,
    ``source``: who drew its sky. Every own photo is a source by itself, the views of one request are one source together."""
    marks = Path(marks)
    if not marks.is_dir():
        io.die(f"{marks} is no folder: --marks wants the folder with one sky mark for each picture (NAME.png, 255 = sky)")
    _, frames = even.pictures(scene, own)
    request = {n.get("file"): n.get("request") for n in io.notes_of(scene)["frames"]}
    out, alone = [], 0
    for f in frames:
        if not f["trusted"]:
            continue
        r = next((request[n] for n in f["names"] if request.get(n) is not None), None)
        alone += r is None and not f["walk"]
        source = f"photo {even.stem(f)}" if f["walk"] else f"picture {even.stem(f)}" if r is None else f"request {r}"
        m = marks / f"{even.stem(f)}.png"
        out.append({**f, "source": source, "mark": m if m.is_file() else None})
    if alone:
        print(f"NOTE {alone} added pictures: views.json does not say which request made them, so each counts as a request of its own")
    if not any(f["mark"] for f in out):
        io.die(f"no picture of the scene has a mark in {marks}: the files must be named like the pictures (000.jpg -> 000.png)")
    return out


def read_mark(f, w, h):
    """The sky mark of a picture at the size w x h, 0 to 1."""
    im = Image.open(f["mark"]).convert("L")
    return np.asarray(im if im.size == (w, h) else im.resize((w, h), Image.BOX if im.width > w else Image.BILINEAR), np.float32) / 255


def per_degree(f, w=None):
    """Pixels per degree in the middle of a picture (drawn ``w`` wide)."""
    return f["fl_x"] * (w or f["w"]) / f["w"] * math.pi / 180


def level(scene, frames):
    """Which way is up, measured like growth/scene_scale.py does it: dict(A, how, eye, walk, far).
    eye: the middle of the person's own cameras; walk: how far these stand from each other; far: how far things are, 9 of 10 points are nearer."""
    own = [f for f in frames if f["walk"]] or frames
    Z, k = scene_scale.small_depths(scene, own, own[0].get("depth_step", io.DEPTH_STEP))
    X = scene_scale.points([{**f, "k": q} for f, q in zip(own, k)], Z)
    P = np.array([f["M"][:3, 3] for f in own])
    near = float(np.percentile(Z[Z > 0], 25)) if (Z > 0).any() else 1.0
    up, how = scene_scale.upright(np.array([f["M"] for f in frames]), X, P, near)
    ahead = next(d for d in (-own[0]["M"][:3, 2], own[0]["M"][:3, 1], np.eye(3)[0]) if np.linalg.norm(d - (d @ up) * up) > 0.1)
    ahead = ahead - (ahead @ up) * up
    ahead /= np.linalg.norm(ahead)
    eye = P.mean(0)
    far = float(np.percentile(np.linalg.norm(X - eye, axis=1), 90)) if len(X) else 0.0
    return dict(A=np.stack([ahead, np.cross(up, ahead), up]), how=how, eye=eye, walk=float(np.linalg.norm(np.ptp(P, axis=0))), far=far)


# --- the round picture ---------------------------------------------------------------------------------------------
def rows(w, low=LOW):
    return round(w * (90 - low) / 360)


def heights(w, h, dev="cpu"):
    """Degrees over the horizon of every row."""
    return 90 - (torch.arange(h, device=dev) + 0.5) * 360 / w


def directions(w, r0, r1, c0, c1, dev):
    """Level directions of a piece of the round picture: (r1 - r0, c1 - c0, 3)."""
    lat = math.pi / 2 - (torch.arange(r0, r1, device=dev) + 0.5) * 2 * math.pi / w
    turn = ((torch.arange(c0, c1, device=dev) + 0.5) / w - 0.5) * 2 * math.pi
    c = torch.cos(lat)[:, None]
    return torch.stack([c * torch.cos(turn), -c * torch.sin(turn), torch.sin(lat)[:, None].expand(-1, len(turn))], -1)


def look_up(field, d, low=LOW, mode="bilinear"):
    """Values of a round picture (c, h, w) in the level directions ``d`` (a, b, 3): (c, a, b). It has no seam where its ends meet."""
    h, w = field.shape[1:]
    pad = 4
    turn, lat = torch.atan2(-d[..., 1], d[..., 0]), torch.asin(d[..., 2].clamp(-1, 1))
    gx = turn / math.pi * w / (w + 2 * pad)
    gy = (math.pi / 2 - lat) / math.radians(90 - low) * 2 - 1
    x = F.pad(field[None], (pad, pad, 0, 0), mode="circular")
    return F.grid_sample(x, torch.stack([gx, gy], -1)[None].to(x.dtype), mode=mode, padding_mode="border", align_corners=False)[0]


def blur(x, degrees):
    """A round picture (c, h, w) made soft by ``degrees`` on the sphere: towards the top a circle of one height is short, so a pixel there is wider."""
    h, w = x.shape[1:]
    s = degrees / 360 * w
    y = torch.arange(h, device=x.device, dtype=torch.float32)
    down = torch.exp(-(y[:, None] - y[None]) ** 2 / (2 * s * s))
    x = torch.einsum("ij,cjw->ciw", down / down.sum(1, keepdim=True), x)
    wide = (s / torch.cos(torch.deg2rad(heights(w, h, x.device))).clamp_min(0.02)).clamp_max(w / 3)
    f = torch.fft.rfftfreq(w, device=x.device)
    return torch.fft.irfft(torch.fft.rfft(x) * torch.exp(-2 * (math.pi * f[None] * wide[:, None]) ** 2)[None], n=w)


def larger(x, k=CELL):
    """A small round picture drawn ``k`` times larger, without a seam."""
    h, w = x.shape[1:]
    y = F.interpolate(F.pad(x[None], (1, 1, 0, 0), mode="circular"), (h * k, (w + 2) * k), mode="bilinear", align_corners=False)
    return y[0, :, :, k:-k]


def save_round(path, x):
    """Writes a round picture (3, h, w) as the usual 2 : 1 picture; under LOW its lowest row goes on to the bottom."""
    a = (x.clamp(0, 1).permute(1, 2, 0) * 255 + 0.5).byte().cpu().numpy()
    w = a.shape[1]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.concatenate([a, np.repeat(a[-1:], w // 2 - len(a), 0)])).save(path, compress_level=4)
