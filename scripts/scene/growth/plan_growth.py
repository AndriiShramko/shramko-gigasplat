#!/usr/bin/env python3
"""Where the next cameras stand so that every near thing is shown from every side a visitor can see it from, and in which order to ask for them.

  python scripts/scene/growth/plan_growth.py growth [--views 384] [--per 32] [--fov 85] [--width 1280] [--height 720]

``growth`` is the folder blind_sides.py wrote. Any scene: a room, a street, one thing, a wood; there is no list of kinds, the free places and the blind
sides decide. Asked for are the looks whose nearest known look is over 10 degrees away, heavier close to the walk and close to the eye. A camera may
stand at the places a visitor can reach, with free room round it, and look all round, a little down and a little up. The view that answers most is
taken, its looks are answered, and so on: arcs round trunks, columns and tables.
Growth, as a slime mould finds its way: a view is taken only when at least half of what it sees is already shown from nearly the same side, by a known
picture or by a view taken before it. So the plan creeps from the walk outwards and round the things, and no side is drawn from a jump. The views of
one request (--per, drawn together by the service) lie side by side.
Writes growth.json, growth.jpg (map from above, one colour for each request) and request-N-cameras.json, the ``targetCameras`` of request N.
Needs an NVIDIA card with torch and gsplat.
"""
from __future__ import annotations

import argparse
import colorsys
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from blind_sides import FONT, angle, faces, frame_of_map, toward
from scene_scale import io, request_camera, turn
from splat_depth import torch

SOFT, NEAR = 12.0, 0.39                                        # degrees at which an answer is worth half; the worth of 15 degrees, a step that holds
HOLD, SMALL, LEAST = 0.5, 16, 1e-4                             # known share a view must hold on to; fewest views of a request; gain (share of all that is asked) worth a picture
POINTS = 15_000                                                # so many looks stand for all


def answer(degrees):
    """How well a picture shows a side it sees from so many degrees aside: 1 = from that very side."""
    return 1 / (1 + (degrees / SOFT) ** 2)


def plan(folder, views=384, per=32, fov=85.0, width=1280, height=720):
    t, folder = time.time(), Path(folder)
    s = {k: np.array(v) if isinstance(v, list) else v for k, v in io.read_json(folder / "blind.json")["scale"].items()}
    A = s["A"]
    b, air = np.load(folder / "blind.npz"), np.load(folder / "air.npz")
    b = {k: b[k] for k in b.files}
    w = np.clip((b["ang"] - 10) / 20, 0, 1) * np.where(b["aside"] < 0.6 * s["reach"], 1.0, 0.5) / np.maximum(b["dist"], s["close"])
    asked = min(POINTS, int((w > 0).sum()))
    if asked == 0:
        print("no blind side is left")
        return None
    rng = np.random.default_rng(0)
    k = np.concatenate([rng.choice(len(w), asked, replace=False, p=w / w.sum()), rng.choice(len(w), min(POINTS, len(w)), replace=False)])      # what is asked for, and all there is to see
    X, look, ang = (torch.tensor(b[x][k], dtype=torch.float32, device="cuda") for x in ("X", "look", "ang"))
    at, C = torch.tensor(air["at"], device="cuda"), torch.tensor(air["C"], device="cuda")
    R = faces(A)[0]
    dirs = [(yaw, pitch) for yaw in range(0, 360, 30) for pitch in ((-14, 10) if (yaw // 30) % 2 else (-4, 20))]
    T = torch.tensor(np.array([A @ turn(*d) for d in dirs]), dtype=torch.float32, device="cuda")
    tx = np.tan(np.radians(fov / 2)) * 0.95
    row, col, val = [], [], []                                 # which view (place x direction) shows which look, and how well: the few pairs that count
    for i in range(len(at)):
        away = (X - at[i]).norm(dim=1)
        a = answer(angle(at[i], X, look))
        a[(toward(C[i], R, at[i], X) < away * 0.92 - s["tol"]) | (away < s["clear"])] = 0      # something stands in the way
        j = (a > 0.02).nonzero()[:, 0]
        q = torch.einsum("dji,nj->dni", T, X[j] - at[i])
        z = -q[..., 2]
        e = ((z > 0) & (q[..., 0].abs() < tx * z) & (q[..., 1].abs() < tx * height / width * z)).nonzero()
        row.append((e[:, 0] + i * len(dirs)).int())
        col.append(j[e[:, 1]].int())
        val.append(a[j[e[:, 1]]])
    row, col, val = torch.cat(row), torch.cat(col), torch.cat(val)
    start = torch.searchsorted(row, torch.arange(len(at) * len(dirs) + 1, device="cuda", dtype=torch.int32))
    clear = (val > NEAR).float()                               # these sides the view really shows

    def add(x):
        return torch.zeros(len(at) * len(dirs), device="cuda").index_add_(0, row, x)

    def share(now):
        return float((now[:asked] > NEAR).float().mean())

    now = torch.where(ang < 180, answer(ang), torch.zeros_like(ang))                           # the best answer of the known pictures to every look
    was = share(now)
    much = add(clear).clamp(min=1)
    groups, curve, used, forced = [], [], torch.zeros(len(much), dtype=torch.bool, device="cuda"), 0
    ask = (col < asked).float()
    while len(curve) < views:
        patch, g, holds = torch.zeros(len(k), device="cuda"), [], []
        while len(g) < per and len(curve) < views:
            have = now[col]
            gain = add((val - have).clamp(min=0) * ask)
            gain[used] = 0
            fit = add(clear * (have > NEAR)) / much            # share of what the view sees that is already shown
            side = add(clear * patch[col]) / much if g else torch.ones_like(gain)
            worth, holds_on = gain * (0.03 + side ** 2), (fit >= HOLD) & (gain > LEAST * asked)
            free = holds_on & (side > 0.25)
            if not bool(free.any()):
                if len(g) >= SMALL or (g and not bool(holds_on.any())) or float(gain.max()) <= LEAST * asked:
                    break                                      # this patch is finished, or nothing is left that is worth a picture
                if g:                                          # too small for a request of its own: go on at the nearest open place
                    worth, free = gain * (0.03 + side), holds_on
                else:                                          # an island: enter it where it is known best
                    worth, free, forced = gain * fit, gain > LEAST * asked, forced + 1
            c = int(torch.where(free, worth, torch.full_like(worth, -1)).argmax())
            i, d = divmod(c, len(dirs))
            used[c] = True
            holds.append(round(float(fit[c]), 2))
            M = np.eye(4)
            M[:3, :3], M[:3, 3] = A @ turn(*dirs[d]), at[i].cpu().numpy()
            g.append(dict(pos=(M[:3, 3] @ A).round(6).tolist(), yaw=dirs[d][0], pitch=dirs[d][1], c2w_world=M.round(7).tolist()))
            e = slice(int(start[c]), int(start[c + 1]))
            j = col[e].long()
            now[j] = torch.maximum(now[j], val[e])
            patch[j] = torch.maximum(patch[j], clear[e])
            curve.append(round(share(now), 4))
        if not g:
            break
        groups.append(dict(least_known=min(holds), views=g))
    if not curve:
        print("no view would add anything")
        return None
    marks = sorted({x for x in range(per, len(curve), max(per, len(curve) // 8 // per * per))} | {len(curve)})
    print(f"blind sides shown within 15 degrees: now {100 * was:.0f} %, after n views " + ", ".join(f"{x}: {100 * curve[x - 1]:.0f} %" for x in marks))
    res = dict(fov=fov, width=width, height=height, A=A.tolist(), reach=s["reach"], shown_before=round(was, 4), curve=curve, entered_from_a_jump=forced, groups=groups)
    (folder / "growth.json").write_text(json.dumps(res), encoding="utf-8")
    for f in folder.glob("request-*.json"):                    # of an older plan
        f.unlink()
    for n, g in enumerate(groups, 1):
        io.write_json(folder / f"request-{n}-cameras.json", [request_camera(v["c2w_world"], fov, width, height) for v in g["views"]])
    chart(folder, s, groups)
    print(f"{len(curve)} views in {len(groups)} requests ({', '.join(str(len(g['views'])) for g in groups)}); known share that the loosest view of each holds on to: "
          f"{', '.join(str(g['least_known']) for g in groups)}; {time.time() - t:.0f} s")
    if forced:
        print(f"NOTE {forced} views start in a part that no known picture leads to; the service will invent there")
    print(f"look at {folder / 'growth.jpg'}; next: python scripts/scene/growth/pick_context.py SCENE --model scene.ply --plan {folder / 'growth.json'} --group 1")
    return res


def chart(folder, s, groups):
    im = Image.open(folder / "blind.jpg").convert("RGB")
    dr, (lo, hi, k) = ImageDraw.Draw(im), frame_of_map(s)
    for i, g in enumerate(groups):
        colour = tuple(int(255 * c) for c in colorsys.hsv_to_rgb(0.5 + 0.45 * i / len(groups), 0.6, 1))
        for v in g["views"]:
            x, y = (v["pos"][0] - lo[0]) * k, (hi[1] - v["pos"][1]) * k
            f = -turn(v["yaw"], 0)[:, 2]
            dr.line([x, y, x + 12 * f[0], y - 12 * f[1]], fill=colour, width=2)
        c = np.mean([v["pos"] for v in g["views"]], 0)
        dr.text(((c[0] - lo[0]) * k, (hi[1] - c[1]) * k), f"R{i + 1}", fill=colour, font=FONT, stroke_width=2, stroke_fill=(0, 0, 0))
    im.save(folder / "growth.jpg", quality=90)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path, help="the --out folder of blind_sides.py; the plan is written there too")
    ap.add_argument("--views", type=int, default=384, help="at most so many views in all (default 384)")
    ap.add_argument("--per", type=int, default=32, help="views of one request (default 32, what the service draws in one step)")
    ap.add_argument("--fov", type=float, default=85.0, help="degrees from side to side (default 85)")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    a = ap.parse_args(argv)
    plan(a.folder, a.views, a.per, a.fov, a.width, a.height)
    return 0


if __name__ == "__main__":
    sys.exit(main())
