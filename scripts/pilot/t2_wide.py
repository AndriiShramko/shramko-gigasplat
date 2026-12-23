"""One large generation of «тест 2»: wide views around the whole walk in ONE atlasGenerate request.

World Labs' own guide: views that must agree go into one request, "Atlas then decides the unseen parts of the scene once, for
all of them"; separate requests do not know of each other. The small batches before this file broke exactly that rule.

Usage (from pilot-run, blender-panel venv, under memguard):
  t2_wide.py build    --out D [--fov 110] [--stations 5] [--context D1 D2 ...] [--views FILE]   free
  t2_wide.py rehearse --out D                                                                    free, mock transport
  t2_wide.py send     --out D --paid-send                                                        PAID, only the lead
  t2_wide.py after    --out D                                                                    free, checks again
The context is the 11 frames of the walk (the photo first); ``--context`` adds the accepted views of earlier wide requests.
``--views``: JSON list of {id, c2w (planner frame, OpenGL columns), fov_h_deg} instead of the rings.
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import t2_p1 as p1  # noqa: E402

# Atlas "rub" world -> the levelled planner frame (Z up): frame_fix of tree_his.json @ the PLY flip
LEVEL = np.array([[0.9954, -0.0957, -0.0029], [0.0029, 0.0613, -0.9981], [0.0957, 0.9935, 0.0613]])
W, H = 1280, 720
GROUND = -0.8                              # the median of the walk's lowest points under it, planner frame
BACK = 1.2                                 # a camera stands this far behind the station's centre: neighbours cross, no pure turn
CLEAR = 1.0                                # and at least this far from every surface the walk's frames show


def look(pos, yaw, pitch):
    """OpenGL c2w (right, up, back) in the planner frame: yaw from +y to the left, pitch up, degrees."""
    y, p = math.radians(yaw), math.radians(pitch)
    f = np.array([-math.sin(y) * math.cos(p), math.cos(y) * math.cos(p), math.sin(p)])
    r = np.array([math.cos(y), math.sin(y), 0.0])
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = np.stack([r, np.cross(r, f), -f], 1), pos
    return M


def quat(R):
    """xyzw of a rotation."""
    q = np.empty(4)
    t = np.trace(R)
    if t > 0:
        s = math.sqrt(t + 1) * 2
        q[:] = (R[2, 1] - R[1, 2]) / s, (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s, s / 4
    else:
        i = int(np.argmax(np.diag(R)))
        j, k = (i + 1) % 3, (i + 2) % 3
        s = math.sqrt(1 + R[i, i] - R[j, j] - R[k, k]) * 2
        q[i], q[j], q[k], q[3] = s / 4, (R[j, i] + R[i, j]) / s, (R[k, i] + R[i, k]) / s, (R[k, j] - R[j, k]) / s
    return q / np.linalg.norm(q)


def camera(c2w, fov):
    """The Atlas camera of a planner-frame pose."""
    u, _, vt = np.linalg.svd(LEVEL)
    A = (u @ vt).T
    f = W / 2 / math.tan(math.radians(fov / 2))
    return {"extrinsics": {"position": (A @ c2w[:3, 3]).round(6).tolist(), "quaternion": quat(A @ c2w[:3, :3]).round(8).tolist(),
                           "coordinateSystem": "rub"},
            "intrinsics": {"fx": f, "fy": f, "cx": W / 2, "cy": H / 2, "width": W, "height": H}}


def walk_points(step=4):
    """(camera centres of the walk, the surface points its frames show nearer than 60) in the planner frame."""
    F, X = p1.g.load_frames(str(p1.WEB_T2), 320, True), []
    for f in F:
        h, w = f.depth.shape
        v, u = np.mgrid[0:h:step, 0:w:step]
        z = f.depth[v, u]
        ok = f.valid[v, u] & np.isfinite(z) & (z < 60)
        loc = np.stack(((u + .5 - f.k["cx"]) / f.k["fx"] * z, -(v + .5 - f.k["cy"]) / f.k["fy"] * z, -z), -1)[ok]
        X.append((loc @ f.R.T + f.p) @ LEVEL.T)
    return np.array([LEVEL @ f.p for f in F]), np.concatenate(X)


def along(P, q):
    """The point at the share ``q`` of the walk and its horizontal yaw."""
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    d = P[-1] - P[0]
    return np.array([np.interp(q * s[-1], s, P[:, i]) for i in range(3)]), math.degrees(math.atan2(-d[0], d[1]))


def rings(P, X, stations=5, fov=110.0, per=6, up=20.0, down=-15.0, zenith=2):
    """``per`` views around every station, up and down in turn (the next station the other way round), and ``zenith`` views of
    the sky between stations. Every camera has its own position."""
    out = []

    def free(p):
        return np.linalg.norm(X - p, axis=1).min()

    for s in range(stations):
        c, y0 = along(P, s / (stations - 1))
        for k in range(per):
            yaw = y0 + 360 / per * (k + 0.5 * (s % 2))
            f = look(c, yaw, 0)[:3, 2] * -1
            pos = max((c - b * f for b in (BACK, BACK / 2, 0.3)), key=lambda q: (min(free(q), CLEAR), np.linalg.norm(q - c)))
            out.append((f"S{s}-Y{round((yaw - y0) % 360):03d}", look(pos, yaw, up if (k + s) % 2 == 0 else down)))
    for z in range(zenith):
        c, y0 = along(P, (z + 0.5) / zenith)
        out.append((f"Z{z}", look(c, y0 + 90 * z, 78.0)))
    return [dict(id=i, c2w=M.round(6).tolist(), fov_h_deg=fov, free=round(float(free(M[:3, 3])), 2)) for i, M in out]


def between(P, X, stations=8, fov=85.0, per=8, up=12.0, down=-22.0, side=1.5):
    """The second request: ``stations`` places between those of ``rings``, left and right of the walk in turn, ``per`` narrower
    views around each. They show what stands hidden behind the near objects and give the detail the wide views lack."""
    out = []
    for s in range(stations):
        c, y0 = along(P, (s + 0.5) / stations)
        r = look(c, y0, 0)[:3, 0]
        best = max((c + side * k * r for k in ((1, .5, 0, -.5, -1) if s % 2 else (-1, -.5, 0, .5, 1))),
                   key=lambda q: min(np.linalg.norm(X - q, axis=1).min(), CLEAR + 0.5))
        for k in range(per):
            yaw = y0 + 360 / per * (k + 0.5 * (s % 2))
            pos = best + 0.5 * look(best, yaw, 0)[:3, 2]
            out.append(dict(id=f"M{s}-Y{round((yaw - y0) % 360):03d}", c2w=look(pos, yaw, up if (k + s) % 2 == 0 else down).round(6).tolist(),
                            fov_h_deg=fov, free=round(float(np.linalg.norm(X - pos, axis=1).min()), 2)))
    return out


def coverage(views, P, X, viewers=12, n=1500, far=20.0):
    """Of what somebody on the walk can turn to, the share that at least 1 / 2 views show. The first surface on a ray: the walk's
    points where they know it, the ground, else ``far``; what stands before it in a view is not known and not counted."""
    i = np.arange(n) + 0.5
    ph, th = np.arccos(1 - 2 * i / n), np.pi * (1 + 5 ** 0.5) * i
    D = np.stack([np.cos(th) * np.sin(ph), np.sin(th) * np.sin(ph), np.cos(ph)], 1)
    hit, band = np.zeros((viewers, n), int), {}
    for a in range(viewers):
        c, _ = along(P, a / (viewers - 1))
        t = np.where(D[:, 2] < -1e-3, (GROUND - c[2]) / np.minimum(D[:, 2], -1e-3), far)
        Q = c + np.minimum(t, far)[:, None] * D
        for v in views:
            M = np.asarray(v["c2w"])
            q = (Q - M[:3, 3]) @ M[:3, :3]
            tx = math.tan(math.radians(v["fov_h_deg"] / 2))
            with np.errstate(divide="ignore", invalid="ignore"):
                hit[a] += (q[:, 2] < -0.3) & (np.abs(q[:, 0] / q[:, 2]) < tx) & (np.abs(q[:, 1] / q[:, 2]) < tx * H / W)
    el = np.degrees(np.arcsin(D[:, 2]))
    for lo, hi in ((-90, -45), (-45, -15), (-15, 15), (15, 45), (45, 90)):
        m = (el >= lo) & (el < hi)
        band[f"{lo}..{hi}"] = [round(float((hit[:, m] >= k).mean()), 3) for k in (1, 2)]
    return dict(once=round(float((hit >= 1).mean()), 3), twice=round(float((hit >= 2).mean()), 3), by_elevation=band)


def request_id(d):
    return f"t2-{pathlib.Path(d).name}"


def use(d):
    p1.PAID["p1"] = dict(task="atlasGenerate", req_id=request_id(d), level=1, known=True, stage="send")
    p1.command = lambda kind, cap: f"{p1.PY} -X utf8 scripts/pilot/t2_wide.py send --out {d} --paid-send"


def folder_points(d, step=4):
    """The surface points of a bought folder, planner frame."""
    X = []
    for f in p1.g.load_frames(str(pathlib.Path(d) / "real"), 320):
        h, w = f.depth.shape
        v, u = np.mgrid[0:h:step, 0:w:step]
        z = f.depth[v, u]
        ok = f.valid[v, u] & np.isfinite(z) & (z < 60)
        loc = np.stack(((u + .5 - f.k["cx"]) / f.k["fx"] * z, -(v + .5 - f.k["cy"]) / f.k["fy"] * z, -z), -1)[ok]
        X.append((loc @ f.R.T + f.p) @ LEVEL.T)
    return np.concatenate(X)


def clouds(folders, step=4, far=60.0):
    """Frame by frame, the walk's first: (surface points in the planner frame, the area each point stands for)."""
    for d, walk in [(p1.WEB_T2, True)] + [(pathlib.Path(x) / "real", False) for x in folders]:
        for f in p1.g.load_frames(str(d), 320, True) if walk else p1.g.load_frames(str(d), 320):
            h, w = f.depth.shape
            v, u = np.mgrid[0:h:step, 0:w:step]
            z = f.depth[v, u]
            ok = f.valid[v, u] & np.isfinite(z) & (z < far)
            loc = np.stack(((u + .5 - f.k["cx"]) / f.k["fx"] * z, -(v + .5 - f.k["cy"]) / f.k["fy"] * z, -z), -1)[ok]
            yield (loc @ f.R.T + f.p) @ LEVEL.T, (z[ok] * step / f.k["fx"]) ** 2


def occupied(views, frames, radius=CLEAR, share=0.3):
    """For each new view: how many known frames put a real piece of surface within ``radius`` of its camera.

    How many frames look through the place does not count. 23.12.2026: the map of free air called a place free when more frames looked
    through it than saw a surface there, so thin trunks and bushes passed as air, and 18 cameras of 512 that two or more known frames had
    warned about ended up inside something."""
    C, n = np.array([np.asarray(v["c2w"], float)[:3, 3] for v in views]), np.zeros(len(views), int)
    for X, area in frames:
        if len(X):
            for i in np.flatnonzero(np.all((C > X.min(0) - radius) & (C < X.max(0) + radius), axis=1)):
                n[i] += area[((X - C[i]) ** 2).sum(1) < radius ** 2].sum() > share * radius ** 2
    return n


def trusted(d):
    """The names of the views of a request that may go into a context: by votes of all frames (t2_votes.py) when they were taken,
    else by the pair check, which is made for requests up to 32 views."""
    f = pathlib.Path(d) / "votes.json"
    return set(p1.jload(f)["trusted"] if f.exists() else p1.jload(pathlib.Path(d) / "verdict.json")["passing"])


def context(folders):
    """The frames of the walk, then the accepted views of the given request folders. Failed and unchecked views stay out:
    atlasGenerate refuses a maskAsset on a context frame (422, 23.12.2026), so their good pixels cannot be sent alone."""
    rows = [p1.his_record(k) for k in range(len(p1.his_manifest()))]
    for d in map(pathlib.Path, folders):
        ok = trusted(d)
        for r in p1.jload(d / "real" / "frames.json")["frames"]:
            row = dict(id=f"{d.name}/{r['name']}", image=d / "real" / r["image"], depth=d / "real" / r["depth"], camera=r["camera"],
                       confidence=d / "real" / r["confidence"])
            if r["name"] in ok:
                rows.append(row)
    return rows


TOGETHER = 128                             # context + targets that Atlas holds in view at once (docs/build-spec.md, long-rollout)


def draft_tools():
    import t2_fuse_draft

    return t2_fuse_draft


def best_context(rows, room, d):
    """The walk's frames and, of the others, those that together show the most of the scene, ``room`` rows in all, order kept."""
    if len(rows) <= room:
        return rows
    fd = draft_tools()
    S = fd.seen(fd.load(rows, d, "context"))
    n = len(p1.his_manifest())
    k = fd.choose(S[n:], room - n)
    return rows[:n] + [rows[n + i] for i in k]


def near_context(rows, room, views, d, per=300, reach=25.0):
    """The photo and the ``room - 1`` other rows that show best what the ``views`` will look at. A point counts when a new view has it in
    its picture, by how near that view stands; a row shows it by how near IT stands. Generated frames agree within 3 % of their
    pixels when their cameras stand 3 apart and disagree in a quarter of them from 25 apart: a far frame is a poor witness."""
    if len(rows) <= room:
        return rows
    F, rng, X = draft_tools().load(rows, d, "context"), np.random.default_rng(0), []
    for f in F:
        v, u = np.nonzero(f.valid & np.isfinite(f.depth))
        k = rng.choice(len(v), min(per, len(v)), replace=False)
        z, u, v = f.depth[v[k], u[k]], u[k], v[k]
        X.append(np.stack(((u + .5 - f.k["cx"]) / f.k["fx"] * z, -(v + .5 - f.k["cy"]) / f.k["fy"] * z, -z), -1) @ f.R.T + f.p)
    X = np.concatenate(X)
    want = np.zeros(len(X))
    U, _, Vt = np.linalg.svd(LEVEL)
    A = (U @ Vt).T
    for v in views:
        M = np.asarray(v["c2w"])
        q = (X - A @ M[:3, 3]) @ (A @ M[:3, :3])
        e, tx = np.maximum(-q[:, 2], 1e-6), math.tan(math.radians(v["fov_h_deg"] / 2))
        ins = (q[:, 2] < -0.3) & (np.abs(q[:, 0]) < tx * e) & (np.abs(q[:, 1]) < tx * e * H / W) & (e < reach)
        want += ins / np.maximum(e, 2.0)
    show = []
    for f in F:
        q = (X - f.p) @ f.R
        z = np.maximum(-q[:, 2], 1e-6)
        a, b = f.k["fx"] * q[:, 0] / z + f.k["cx"], -f.k["fy"] * q[:, 1] / z + f.k["cy"]
        h, w = f.depth.shape
        ins = (q[:, 2] < -0.05) & (a >= 0) & (a < w) & (b >= 0) & (b < h)
        s = f.depth[np.clip(b, 0, h - 1).astype(int), np.clip(a, 0, w - 1).astype(int)]
        show.append(np.where(ins & np.isfinite(s) & (np.abs(s - z) < 0.1 * z), 1.0 / np.maximum(z, 2.0), 0.0))
    show, pick = np.array(show), [0]
    best = show[0].copy()
    while len(pick) < room:
        gain = (np.maximum(show - best, 0) * want).sum(1)
        gain[pick] = -1
        pick.append(int(gain.argmax()))
        best = np.maximum(best, show[pick[-1]])
    return [rows[i] for i in sorted(pick)]


def seen_from(cam):
    """(where an Atlas camera stands, which way it looks)."""
    x, y, z, w = cam["extrinsics"]["quaternion"]
    return np.asarray(cam["extrinsics"]["position"], float), -np.array([2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)])


def neighbours(views, rows, taken, far=6.0, turn=40.0):
    """(close neighbours of the new views among ``rows``, the share of them in ``taken``, new views that have some but none in it).
    Small detail (petals, leaves) passes to a new view only from its context: the same pattern in 31 % of the windows with a
    neighbour in the context, 19 % without (23.12.2026, 656 views)."""
    if not rows:
        return 0, 1.0, 0
    V, E = [seen_from(camera(np.asarray(v["c2w"]), v["fov_h_deg"])) for v in views], [seen_from(r["camera"]) for r in rows]
    d = np.linalg.norm(np.array([p for p, _ in V])[:, None] - np.array([p for p, _ in E])[None], axis=2)
    near = (d < far) & (np.array([f for _, f in V]) @ np.array([f for _, f in E]).T > math.cos(math.radians(turn)))
    inside = near & np.array([r["id"] in taken for r in rows])[None]
    return int(near.sum()), float(inside.sum() / max(near.sum(), 1)), int((near.any(1) & ~inside.any(1)).sum())


def build(d, a):
    P, X = walk_points()
    ctx = every = context(a.context)
    if a.views:
        views = json.loads(a.views.read_text(encoding="utf-8"))
    elif a.layout == "between":
        X = np.concatenate([X] + [folder_points(x) for x in a.context])
        views = between(P, X, a.stations, a.fov)
    else:
        views = rings(P, X, a.stations, a.fov)
    ctx = (near_context(ctx, TOGETHER - len(views), views, d) if a.near else best_context(ctx, TOGETHER - len(views), d))
    f, _ = p1.walk_fields()
    entry = [{"imageAsset": p1.asset(r["image"]), "camera": r["camera"],
              "depth": {"confidenceAsset": p1.asset(r["confidence"]), "depthAsset": p1.asset(r["depth"])}} for r in ctx]
    body = {"webhookUrl": f["webhookUrl"], "purgeContentOnOperationCompletion": f["purgeContentOnOperationCompletion"],
            "base64Outputs": False, "contextFrames": entry, "targetCameras": [camera(np.asarray(v["c2w"]), v["fov_h_deg"]) for v in views],
            "prompt": f["prompt"], "enhancePrompt": False, "returnDepth": True, "modelParameters": dict(f["mp"], seed=a.seed)}
    bad = check(body, views)
    if bad:
        raise SystemExit(f"wide body: {bad[:5]}")
    n = len(views)
    close, share, alone = neighbours(views, every, {r["id"] for r in ctx})
    print(f"close neighbours already bought: {close}, in the context {share:.0%}; new views whose neighbours all stay out: {alone}")
    if alone > n / 10 and n > 48:
        print(f"  ! {n} new views leave {TOGETHER - n} places for context. Split into requests of 32 to 48: 40 credits more each, and the detail agrees")
    hit = occupied(views, clouds(a.context))
    if (hit >= 2).any():
        print(f"  ! {(hit >= 2).sum()} new cameras stand where two or more known frames see a surface; move them before you pay: "
              + ", ".join(f"{views[i]['id']} ({hit[i]})" for i in np.argsort(-hit) if hit[i] >= 2))
    q = dict(normal=50.0 + 10 * (n - 1), worst=1.25 * (50 + 10 * (n - 1)), estimate=1.25 * (50 + 10 * (n - 1)), known=True,
             cap=1.25 * (50 + 10 * (n - 1)), rule="rate card 22.12.2026: RGBD 50 for the first frame + 10 for each further one")
    rows = [dict(name=f"{i + 1:03d}_{v['id']}", view=v["id"]) for i, v in enumerate(views)]
    p1.jdump(d / "request.json", body)
    p1.jdump(d / "quote.json", q)
    p1.jdump(d / "plan.json", dict(request_id=request_id(d), task="atlasGenerate", views=rows, planned=views, quote=q, seed=a.seed,
                                   context=[r["id"] for r in ctx], context_folders=[str(pathlib.Path(x).resolve()) for x in a.context],
                                   coverage=coverage(views, P, X)))
    print(f"wide: {n} views in one request, {len(ctx)} context frames, {len(ctx) + n} in all; {q['normal']:g} credits by the rate card, "
          f"worst {q['worst']:g}; nearest surface {min(v.get('free', 9) for v in views)}\n  {coverage(views, P, X)}\n  -> {d}")


def check(body, views):
    bad, c, t = [], body["contextFrames"], body["targetCameras"]
    if len({v["id"] for v in views}) != len(views):
        bad.append("two views with one id")
    if len({tuple(x["extrinsics"]["position"]) for x in t}) < min(2, len(t)):
        bad.append("all cameras in one place: no depth")
    if len({(x["camera"]["intrinsics"]["width"], x["camera"]["intrinsics"]["height"]) for x in c}) != 1:
        bad.append("context frames of two sizes")
    if len(c) + len(t) > TOGETHER:
        bad.append(f"{len(c)} context frames and {len(t)} targets: over {TOGETHER}")
    if any(x.get("maskAsset") for x in c):
        bad.append("a mask on a context frame: atlasGenerate refuses it")
    if any(abs(np.linalg.norm(x["extrinsics"]["quaternion"]) - 1) > 1e-4 for x in t):
        bad.append("a quaternion that is no rotation")
    if any(not str(x).startswith(p1.LOCAL) for x in p1.asset_ids(body)):
        bad.append("asset ids other than local file names")
    return bad


def after(d, make_client=None):
    """The returned views, judged by the votes of all frames (t2_votes.py) -> votes.json and
    verdict.json: pass = may go into a context, fail = goes into the training with its outvoted pixels masked.
    The pair check of the small requests is not run: for 96 views it takes six minutes and does not tell good views from bad."""
    import t2_votes

    real, plan = d / "real", p1.jload(d / "plan.json")
    if not (real / "frames.json").exists():
        with (make_client or p1.real_client)(d) as client:
            p1.download("p1", client, p1.fetch(client, d, "p1"), d)
    no_depth, placeholder = p1.write_cameras(real)
    folders = [pathlib.Path(x) for x in plan.get("context_folders", [])] + [d]
    votes = t2_votes.judge(folders, only=[d])                      # the verdicts of the earlier requests stay as they are
    for f, rows in votes.items():
        print(f"votes: {f.name} {sum(r['trusted'] for r in rows)} of {len(rows)} trusted")
    by = {r["name"]: r for r in votes[d]}
    views = []
    for v in plan["views"]:
        r = by.get(v["name"])
        good = bool(r and r["trusted"])
        views.append(dict(name=v["name"], view=v["view"], verdict="pass" if good else "fail" if r else "missing", use_for_context=good,
                          use_for_fusion=good, reasons=[] if good else [f"outvoted {r['outvoted']}, confirmed {r['confirmed']}" if r else
                                                                        "not returned or without depth"]))
    v = dict(request=request_id(d), check_rule="votes-1", views=views, passing=[x["name"] for x in views if x["use_for_context"]],
             **p1.view_lists(views), no_depth=no_depth, confidence_placeholder=placeholder, judged_with=[str(f) for f in folders])
    p1.jdump(d / "verdict.json", v)
    return v


LIMIT = p1.ROOT / "work" / "pilot" / "limit.json"         # {"views_and_drafts": credits}, kept out of git; no file, no paid run


def room(cap, limit=None, spent=None):
    """Views and drafts of this scene may cost ``limit`` credits together: stop when the worst case of this request does not fit."""
    if limit is None:
        if not LIMIT.exists():
            raise SystemExit(f"no spending limit: write {LIMIT}")
        limit = float(p1.jload(LIMIT)["views_and_drafts"])
    if spent is None:
        import t2_pn

        spent = t2_pn.lane_cost()[0]
    if spent + cap > limit:
        raise SystemExit(f"{spent:g} credits spent on views and drafts, this request may cost {cap:g}: over the limit of {limit:g}")
    return limit - spent - cap


def rehearse(d):
    from gigasplat.api.mock import MockAtlas

    p1.rehearse_paid("p1", d, d / "rehearse" / "w", MockAtlas(splats=p1.t2_splats(16)), p1.jload(d / "quote.json")["cap"], d / "journal.jsonl")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["build", "rehearse", "send", "after"])
    ap.add_argument("--out", type=pathlib.Path, required=True)
    ap.add_argument("--fov", type=float, default=110.0)
    ap.add_argument("--stations", type=int, default=5)
    ap.add_argument("--seed", type=int, default=60)
    ap.add_argument("--context", nargs="*", default=[])
    ap.add_argument("--layout", choices=["rings", "between"], default="rings")
    ap.add_argument("--views", type=pathlib.Path)
    ap.add_argument("--near", action="store_true", help="context frames that stand near what the new views look at")
    ap.add_argument("--paid-send", action="store_true")
    ap.add_argument("--retry-failed", action="store_true")
    a = ap.parse_args(argv)
    d = a.out.resolve()
    use(d)
    if a.stage == "build":
        if p1.sent_line(d / "journal.jsonl", request_id(d)):
            raise SystemExit(f"{d} is sent already: build into another folder")
        build(d, a)
    elif a.stage == "rehearse":
        rehearse(d)
    elif a.stage == "send":
        cap = p1.jload(d / "quote.json")["cap"]
        room(cap)
        if a.paid_send and p1.sent_line(d / "journal.jsonl", request_id(d)) is None:
            import t2_fuse_draft

            t2_fuse_draft.preupload(d)
        if p1.paid_stage("p1", d, a.paid_send, cap, p1.real_client, a.retry_failed) == "sent":
            after(d)
    else:
        after(d)


if __name__ == "__main__":
    main()
