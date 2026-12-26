#!/usr/bin/env python3
"""The last step of a scene: the added pictures are replaced by looks of the trained scene that an open model has cleaned. Then the training goes on for a while.

  python scripts/scene/repair/repair_looks.py SCENE SCENE.ply --out SCENE-repaired [--most 800] [--own NAME ...]

Pictures from different requests draw the fine lines of one bark differently, and a trainer averages them to a soft surface. All looks here come from ONE trained
scene, so they show one drawing, and the model (Difix3D+ by NVIDIA) gives back the crispness. The work goes outward from the person's own pictures: a look is
cleaned beside the picture that shares most of the place, an own picture first, then looks cleaned before. Own pictures are never changed.

On by default. The model is for research and evaluation; for a commercial scene set GIGASPLAT_REPAIR=off or say --off, and the scene stays as it is.
A model like this also makes things up where it sees little, roots on dark empty water for example. So a cleaned look counts only where it draws no more than the look or
the old picture did and keeps their colour; when that leaves less than 80 % of it, the old picture stays. Places where the scene has lost fine things of the old picture, stars
for example, are left out too.

--most N   N places spread evenly over the scene (default: 800; 0 takes all). About 2 seconds each on a laptop card with 8 GB.
--own ...  names of the person's own pictures, when atlas_to_scene.py did not make the scene (else views.json says it)
--as-is    writes the same places with their old pictures: train both ways to see what the step gives
Look at SCENE-repaired/repair.jpg: old picture, look of the scene, cleaned look; red is what was left out.
"""
from __future__ import annotations

import argparse
import io as memory
import os
import shutil
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / "things"), str(Path(__file__).resolve().parent)]
import get_model  # noqa: E402
import scene_io as io  # noqa: E402

WIDE, SHARE, KEEP, NEAR = 1024, 0.3, 0.8, 48                    # width the model likes; least common part of a neighbour; least usable part of a cleaned look; places compared


def around(x, k=33):
    """Mean over k x k pixels; at the border over those that are there."""
    def run(a):
        r, n = k // 2, a.shape[0]
        c = np.concatenate([np.zeros((1, *a.shape[1:])), np.cumsum(a, 0, dtype=np.float64)])
        lo, hi = np.maximum(np.arange(n) - r, 0), np.minimum(np.arange(n) + r + 1, n)
        return (c[hi] - c[lo]) / (hi - lo).reshape(-1, *[1] * (a.ndim - 1))
    return run(run(np.asarray(x, np.float64)).T).T


def lines(x):
    """How much fine drawing there is at every pixel."""
    g = np.asarray(x, np.float32).mean(-1)
    out = np.zeros_like(g)
    out[1:-1, 1:-1] = np.abs(4 * g[1:-1, 1:-1] - g[2:, 1:-1] - g[:-2, 1:-1] - g[1:-1, 2:] - g[1:-1, :-2])
    return out


def honest(cleaned, look, old, more=1.6, shift=14):
    """Where a cleaned look may be used: no more drawing than the look or the old picture has around there, and the same colour."""
    most = np.maximum(around(lines(look)), around(lines(old)))
    mean = [around(np.asarray(x, np.float32).mean(-1)) for x in (cleaned, look)]
    return (around(lines(cleaned)) <= more * most + 1) & (np.abs(mean[0] - mean[1]) < shift)


def kept(cleaned, old, least=0.35):
    """Where a cleaned look still has the drawing of the old picture. Stars or gravel that the trained scene has lost are not in its looks either: such a place is left out, not taught away."""
    return around(lines(cleaned)) >= least * around(lines(old)) - 1


def where(M):
    """Places and directions of cameras as points: near points look at nearly the same."""
    x = M[:, :3, 3]
    return np.concatenate([x / (np.linalg.norm(x - x.mean(0), axis=1).mean() + 1e-9), -0.7 * M[:, :3, 2]], 1)


def spread(q, n):
    """n of the points q, spread evenly."""
    if not n or n >= len(q):
        return list(range(len(q)))
    take = [int(np.argmin(np.linalg.norm(q - q.mean(0), axis=1)))]
    d = np.linalg.norm(q - q[take[0]], axis=1)
    while len(take) < n:
        take.append(int(d.argmax()))
        d = np.minimum(d, np.linalg.norm(q - q[take[-1]], axis=1))
    return sorted(take)


def outward(V, own, clean, at_once=40):
    """Cleans the looks from the own pictures outward. V[i, j]: share of look i that picture j shows; the first ``own`` are the person's. clean(i, j) with j the picture beside it
    or None; it says whether the result may be used, and only then the next ones lean on it. Returns the used ones."""
    done, left, used = list(range(own)), set(range(own, len(V))), []
    while left:
        now = sorted(left, key=lambda i: -V[i, done].max())[:at_once]
        good = []
        for i in now:
            j = max(range(own), key=lambda j: V[i, j])
            if V[i, j] < SHARE:
                j = max(done, key=lambda j: V[i, j])
            if clean(i, j if V[i, j] >= SHARE else None):
                good.append(i)
        left -= set(now)
        done += good
        used += good
    return used


def packed(x):
    b = memory.BytesIO()
    Image.fromarray(np.ascontiguousarray(x)).save(b, "JPEG", quality=97, subsampling=0)
    return b.getvalue()


def opened(b):
    return np.asarray(Image.open(memory.BytesIO(b)).convert("RGB"))


def shares(F, own, Z, S):
    """V of outward(): which part of the surfaces in picture i picture j shows too. Z: small depths, 0 = nothing."""
    M = np.array([f["M"] for f in F])
    q, V = where(M), np.zeros((len(F), len(F)), np.float32)
    for i in range(own, len(F)):
        z = Z[i][::2, ::2]
        v, u = np.nonzero(z > 0)
        if len(v) < 20:
            continue
        w, h, k = S[i]
        X = io.lift(2 * u, 2 * v, z[v, u], k, M[i]).astype(np.float32)
        for j in {*range(own), *np.argsort(np.linalg.norm(q - q[i], axis=1))[:NEAR + 1].tolist()} - {i}:
            w, h, k = S[j]
            a, b, d = io.project(X, k, M[j])
            ok = (d > 0) & (a >= 0) & (a < w) & (b >= 0) & (b < h)
            e = Z[j][b[ok].astype(int), a[ok].astype(int)]
            V[i, j] = (np.abs(e - d[ok]) < 0.05 * d[ok]).sum() / z.size
    return V


def model():
    """A function (look, picture beside it or None) -> cleaned look."""
    at = get_model.folder()
    if not get_model.ready(at):
        get_model.main()
    sys.path[:0] = [str(at / "packages"), str(at / "unet"), str(at / "vae")]
    import torch
    from autoencoder_kl import AutoencoderKL
    from unet_2d_condition import UNet2DConditionModel
    half, moment = torch.float16, 199
    ask = torch.load(at / "prompt.pt", weights_only=True).to("cuda", half)
    a = float(torch.cumprod(1 - torch.linspace(.00085 ** .5, .012 ** .5, 1000, dtype=torch.float64) ** 2, 0)[moment])
    vae = AutoencoderKL.from_pretrained(at / "vae", torch_dtype=half).to("cuda").eval()
    net = UNet2DConditionModel.from_pretrained(at / "unet", torch_dtype=half).to("cuda").eval()

    def code(x):
        return vae.encode(torch.tensor(x.copy(), device="cuda").to(half).permute(2, 0, 1)[None] / 127.5 - 1).latent_dist.mode() * vae.config.scaling_factor

    @torch.no_grad()
    def clean(look, beside):
        other = code(look if beside is None else beside)
        both = torch.cat([code(look), other])                  # the look goes last through the encoder: its fine lines are handed on to the decoder
        noise = net(both, torch.tensor(moment, device="cuda"), encoder_hidden_states=ask.expand(2, -1, -1), return_dict=False)[0]
        out = ((both.float() - (1 - a) ** .5 * noise.float()) / a ** .5)[:1]
        vae.decoder.incoming_skip_acts = vae.encoder.current_down_blocks
        x = vae.decode(out.to(half) / vae.config.scaling_factor, return_dict=False)[0]
        vae.encoder.current_down_blocks = vae.decoder.incoming_skip_acts = None
        return ((x[0].float().permute(1, 2, 0) / 2 + .5).clamp(0, 1) * 255).byte().cpu().numpy()
    return clean


def link(a, b):
    b.parent.mkdir(parents=True, exist_ok=True)
    b.unlink(missing_ok=True)
    try:
        os.link(a, b)
    except OSError:
        shutil.copyfile(a, b)


def repair(scene, ply, out, most=800, own=(), as_is=False, clean=None):
    scene, out, t0 = Path(scene), Path(out), time.time()
    if out.resolve() == scene.resolve():
        io.die("--out must be a new folder: the scene itself stays as it is")
    top, F, notes = io.read_json(scene / "transforms.json"), io.frames_of(scene), io.notes_of(scene)
    walk = {n.get("file") for n in notes["frames"] if n.get("walk")}
    names = set(own)
    mine = [i for i, f in enumerate(F) if f["file_path"] in walk or Path(f["file_path"]).name in names or Path(f["file_path"]).stem in names]
    if not mine:
        io.die("none of the person's own pictures is known: name them with --own (the work starts from them)")
    groups = io.groups(F, scene)
    first_own, added = [g[0] for g in groups if g[0] in set(mine)], [g[0] for g in groups if g[0] not in set(mine)]
    if not added:
        io.die("this scene has only own pictures, there is nothing to repair")
    added = [added[i] for i in spread(where(np.array([F[i]["M"] for i in added])), most)]
    stay = [top["frames"][i] for i in mine]
    new = {i: dict(top["frames"][i]) for i in added}
    changed, dropped, crisp, pages = 0, 0, [], []
    if not as_is:
        from thing_score import card, colours, torch
        import splat_depth
        order = first_own + added
        P, draw, bones = [F[i] for i in order], colours(ply), splat_depth.load(ply)
        near = 1e-3 * float(np.linalg.norm(np.ptp(np.array([f["M"][:3, 3] for f in F]), 0)) + 1e-9)
        size, looks, solid, Z, S = [], [], [], [], []
        for n, f in enumerate(P):
            w, h, k = io.small(f, WIDE)
            w, h = w // 8 * 8, h // 8 * 8                        # the model works in blocks of 8
            k = np.array([f["fl_x"] * w / f["w"], f["fl_y"] * h / f["h"], f["cx"] * w / f["w"], f["cy"] * h / f["h"]])
            z = splat_depth.depth(bones, card(f["M"][None]), k, w, h, near)[0].cpu().numpy()
            there = np.isfinite(z)
            old = io.picture(scene / f["file_path"], w, h)
            look = old if n < len(first_own) else np.where(there[..., None], (draw(f["M"], k, w, h, near).cpu().numpy() * 255).round(), old).astype(np.uint8)
            size.append((w, h, k)), looks.append(packed(look)), solid.append(np.packbits(there))
            s = io.small({**f, "w": w, "h": h, "fl_x": k[0], "fl_y": k[1], "cx": k[2], "cy": k[3]}, 128)
            S.append(s), Z.append(io.pick(np.where(there, z, 0), s[0], s[1]))
        del draw, bones
        torch.cuda.empty_cache()
        V, clean, ok = shares(P, len(first_own), Z, S), clean or model(), {}

        def one(i, j):
            look = opened(looks[i])
            x = clean(look, None if j is None else opened(looks[j]))
            old = io.picture(scene / P[i]["file_path"], *size[i][:2])
            u = honest(x, look, old)
            crisp.append((lines(look).mean(), lines(x).mean()))
            good = u.mean() >= KEEP
            u &= kept(x, old)
            if len(pages) < 24 and (not good or i % max(1, len(P) // 16) == 0):
                pages.append((old, look, np.where(u[..., None], x, x * .35 + [120, 0, 0]).astype(np.uint8)))
            if good:
                looks[i], ok[i] = packed(x), np.packbits(u)
            if len(crisp) % 40 == 0:
                print(f"  {len(crisp)} of {len(added)} looks, {time.time() - t0:.0f} s", flush=True)
            return good
        used = outward(V, len(first_own), one)
        changed, dropped = len(used), len(added) - len(used)
        for i in used:
            w, h, k = size[i]
            e, bit = new[order[i]], lambda b: np.unpackbits(b)[:w * h].reshape(h, w).astype(bool)      # noqa: B023
            mask = bit(ok[i]) & bit(solid[i])
            if e.get("mask_path"):
                mask &= io.pick(np.asarray(Image.open(scene / e["mask_path"]).convert("L")), w, h) > 127
            stem = Path(e["file_path"]).with_suffix("").as_posix().replace("/", "_")
            if e.get("depth_file_path"):
                z = np.load(scene / e["depth_file_path"]).squeeze() if e["depth_file_path"].endswith(".npy") else np.asarray(Image.open(scene / e["depth_file_path"]))
                (out / "depth_repaired").mkdir(parents=True, exist_ok=True)
                e["depth_file_path"] = f"depth_repaired/{stem}{Path(e['depth_file_path']).suffix}"
                np.save(out / e["depth_file_path"], io.pick(z, w, h)) if e["depth_file_path"].endswith(".npy") else Image.fromarray(io.pick(z, w, h)).save(out / e["depth_file_path"])
            for d in ("images_repaired", "masks_repaired"):
                (out / d).mkdir(parents=True, exist_ok=True)
            e["file_path"], e["mask_path"] = f"images_repaired/{stem}.jpg", f"masks_repaired/{stem}.png"
            Image.fromarray(opened(looks[i])).save(out / e["file_path"], quality=96, subsampling=0)
            Image.fromarray((mask * 255).astype(np.uint8)).save(out / e["mask_path"])
            e.update(w=w, h=h, fl_x=float(k[0]), fl_y=float(k[1]), cx=float(k[2]), cy=float(k[3]))
    result = stay + [new[i] for i in added]
    for e in result:
        for key in ("file_path", "mask_path", "depth_file_path"):
            if e.get(key) and not e[key].split("/")[0].endswith("_repaired"):
                link(scene / e[key], out / e[key])
    if top.get("ply_file_path"):
        link(scene / top["ply_file_path"], out / top["ply_file_path"])
    io.write_json(out / "transforms.json", {**top, "frames": result})
    if pages:
        w, h = 480, 270
        sheet = Image.new("RGB", (3 * w, len(pages) * h))
        for r, row in enumerate(pages):
            for c, x in enumerate(row):
                sheet.paste(Image.fromarray(x).resize((w, h)), (c * w, r * h))
        sheet.save(out / "repair.jpg", quality=88)
        print(f"{changed} pictures replaced, {dropped} left as they were because the cleaned look made things up; fine drawing {np.mean(crisp, 0)[0]:.1f} -> {np.mean(crisp, 0)[1]:.1f}")
        print(f"look at {out / 'repair.jpg'}: old picture, look of the scene, cleaned look (red: left out)")
    print(f"{len(mine)} own and {len(added)} added pictures in {out}. Now go on from the trained scene for about a quarter of its steps, for example with Spirula:\n"
          f"  spirula train 3dgs --disable-viewer 1 --data {out} --init-ply {ply} --num-iterations 10000")
    return dict(replaced=changed, dropped=dropped, added=len(added))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("ply", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--most", type=int, default=800)
    ap.add_argument("--own", nargs="*", default=[])
    ap.add_argument("--as-is", action="store_true")
    ap.add_argument("--off", action="store_true", help="leave the step out (the same as GIGASPLAT_REPAIR=off)")
    a = ap.parse_args(argv)
    if a.off or get_model.switched_off():
        print("The repair step is switched off: nothing was changed, the trained scene is the result.")
        return None
    if not a.as_is:
        print("Repair with Difix3D+ (NVIDIA), for research and evaluation. For a commercial scene: GIGASPLAT_REPAIR=off")
    return repair(a.scene, a.ply, a.out, a.most, a.own, a.as_is)


if __name__ == "__main__":
    main()
