"""What the growth scripts share on the graphics card: a trained splat scene from a .ply file and the depth a camera sees in it."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[3])]
import scene_io as io  # noqa: E402

try:
    import torch
    from gsplat import rasterization
except ImportError as e:
    io.die(f"{e}. This script needs an NVIDIA card, torch with CUDA and gsplat; see scripts/scene/growth/README.md")
if not torch.cuda.is_available():
    io.die("torch finds no NVIDIA card (torch.cuda.is_available() is False); see scripts/scene/growth/README.md")


def load(path):
    """Places, turns (w, x, y, z), sizes and opacities of the splats; the colours are not needed."""
    from gigasplat.geometry.ply import read_ply
    if not Path(path).is_file():
        io.die(f"{path} does not exist")
    s = read_ply(path)
    m = {k: torch.tensor(v, dtype=torch.float32, device="cuda") for k, v in dict(means=s.pos, quats=s.quat, size=s.log_scale, solid=s.logit_opacity).items()}
    return {**m, "size": m["size"].exp(), "solid": m["solid"].sigmoid()}


def depth(m, M, k, w, h, near):
    """Depth of the first surface in every pixel, inf where there is none: (n, h, w). M: cameras (right, up, back) -> world (n, 4, 4); k: fx, fy, cx, cy."""
    R = M[:, :3, :3] * torch.tensor([1.0, -1.0, -1.0], device="cuda")                          # gsplat wants the axes right, down, ahead
    V = torch.eye(4, device="cuda").repeat(len(M), 1, 1)
    V[:, :3, :3] = R.transpose(1, 2)
    V[:, :3, 3] = -torch.einsum("nji,nj->ni", R, M[:, :3, 3])
    K = torch.tensor([[k[0], 0, k[2]], [0, k[1], k[3]], [0, 0, 1.0]], dtype=torch.float32, device="cuda").repeat(len(M), 1, 1)
    with torch.no_grad():
        z, a, _ = rasterization(m["means"], m["quats"], m["size"], m["solid"], m["means"], V, K, w, h, near_plane=near, far_plane=1e10, render_mode="ED", packed=True)
    return torch.where((a[..., 0] > 0.5) & (z[..., -1] > 0), z[..., -1], float("inf"))
