"""S14a pose probe: orientation + hfov search for the photo camera at a fixed eye, with 96x54 nearest-point renders.

PROTOTYPE. Run under memguard from the worktree root:

    python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python -X utf8 scripts/proto/growth_tree_pose_search.py \
        [--eye X Y Z] [--roll180]

Eye and rotations are in the Y-up world W of growth_tree.py (W = diag(1, -1, -1) · PLY). ``--roll180`` tests cameras
upside down in W (that is, raw PLY +Y up). Prints the 8 best (NCC, yaw, pitch, hfov, coverage) and writes
work/tree/probe/search.png (photo | best render). 21.12.2026 at the origin: best NCC 0.157 (W up), 0.187 (roll 180).
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import growth_tree as gt  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--eye", type=float, nargs=3, default=[0.0, 0.0, 0.0])
    ap.add_argument("--roll180", action="store_true")
    a = ap.parse_args()
    scene, _ = gt.load_scene()
    p = scene.pos.astype(np.float64) - np.array(a.eye)
    o = np.argsort(-np.linalg.norm(p, axis=1))          # far first: the nearest point is written last and wins
    p = p[o]
    lum = gt.grey(np.clip(0.5 + 0.28209479 * scene.f_dc[o].astype(np.float64), 0, 1))
    sw, sh = 96, 54
    g = gt.grey(np.asarray(Image.open(gt.PHOTO).convert("RGB").resize((sw, sh), Image.LANCZOS), float) / 255.0)
    roll = np.diag([-1.0, -1.0, 1.0]) if a.roll180 else np.eye(3)

    def prender(R, hfov):
        f = sw / (2 * np.tan(np.radians(hfov) / 2))
        pc = p @ R
        z = -pc[:, 2]
        m = z > 0.3
        u = (sw / 2 + f * pc[m, 0] / z[m]).astype(np.int32)
        v = (sh / 2 - f * pc[m, 1] / z[m]).astype(np.int32)
        k = (u >= 0) & (u < sw) & (v >= 0) & (v < sh)
        img = np.full(sh * sw, np.nan)
        img[v[k] * sw + u[k]] = lum[m][k]
        return img.reshape(sh, sw)

    res = []
    for yaw in range(0, 360, 10):
        for pitch in (-20, -10, 0, 10, 20):
            R = gt.rot_y(yaw) @ gt.rot_x(pitch) @ roll
            for hf in (50, 65, 80, 95):
                img = prender(R, hf)
                m = np.isfinite(img)
                if m.mean() > 0.5:
                    res.append((gt.ncc(img, g, m), yaw, pitch, hf, round(float(m.mean()), 2)))
    res.sort(reverse=True)
    for r in res[:8]:
        print([round(r[0], 3)] + list(r[1:]))
    _, yaw, pitch, hf, _ = res[0]
    img = prender(gt.rot_y(yaw) @ gt.rot_x(pitch) @ roll, hf)
    out = gt.OUT / "probe"
    out.mkdir(parents=True, exist_ok=True)
    pair = Image.new("L", (2 * sw, sh))
    pair.paste(Image.fromarray(np.uint8(g * 255)), (0, 0))
    pair.paste(Image.fromarray(np.uint8(np.nan_to_num(img) * 255)), (sw, 0))
    pair.resize((4 * sw, 2 * sh)).save(out / "search.png")


if __name__ == "__main__":
    main()
