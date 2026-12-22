"""N1o (lane walk-plan, docs/wip/walk-plan.md "## N1o"): bought views in the plan of the next requests.

A bought request (Atlas folder ``real/``: frames.json with the cameras, jpg, depth exr, confidence png; the checks'
``verdict.json``) gives its ACCEPTED views to the planner as setting ``walk_bought`` ([{"id", "c2w", "fov"}], planner
frame): they pre-cover the targets, count for W9 like his frames, stand as context candidates and go into the fusion as
bought; a failed view (verdict "fail", or ``use_for_context`` / ``use_for_fusion`` false) is not known at all
(pilot.md P1: «вид за порогом не идёт ни в контекст, ни в сплав»). ``add_depth`` puts their real depth into the grid:
surface voxels become seen-occupied, the voxels before the surface along each ray become free where the grid had
unknown space (blocked, not seen-occupied).
"""
import json
import math
from pathlib import Path

import numpy as np

DEPTH_CAP_M = 60.0       # never trust depth beyond this
DEPTH_MED_K = 6.0        # pilot.md: free space / doubles are not checked deeper than 6 x the frame's median depth
STRIDE = 8               # every 8th pixel (1280 x 720 -> 160 x 90 rays a view)
FREE_GAP_VOX = 2.0       # the last voxels before the surface stay as they were (depth noise)
CHUNK = 2000             # rays per carving chunk


def verdict_parts(verdict):
    """N1p: a verdict file -> (accepted, failed, holdout) view ids. Reads the checks' ``report/verdict.json``
    ("frames") and the runner's ``p<n>/verdict.json`` ("views": the same verdicts with the probe / holdout flags).
    Failed: verdict "fail", or not usable in context or fusion; holdout: passed, kept out of context and fusion. N2: a
    view with verdict "unchecked" (no full pair: compared with nothing) is in none of the three (``unchecked_views``)."""
    ok, bad, hold = [], [], []
    for f in verdict.get("views") or verdict["frames"]:
        vid = f.get("view") or Path(f["frame"]).name.split("_", 1)[1]
        if f.get("verdict") == "fail":
            bad.append(vid)
        elif f.get("verdict") == "unchecked":
            continue
        elif f.get("holdout"):
            hold.append(vid)
        else:
            (ok if f.get("use_for_context", True) and f.get("use_for_fusion", True) else bad).append(vid)
    return ok, bad, hold


def verdict_split(verdict):
    """verdict.json (scripts/qa/request_report.py) -> (accepted view ids, failed view ids). A frame is accepted when
    its verdict is not "fail" and it may go into both context and fusion (a holdout may not: ``verdict_parts``)."""
    ok, bad, hold = verdict_parts(verdict)
    return ok, bad + hold


def unchecked_views(verdict):
    """N2: the views compared with nothing. Not accepted (neither context nor fusion nor known ground), not failed either:
    a later accepted neighbour that makes a full pair with one settles it for free."""
    return [f.get("view") or Path(f["frame"]).name.split("_", 1)[1] for f in verdict.get("views") or verdict["frames"]
            if f.get("verdict") == "unchecked"]


def read_verdict(p_dir, compared=False, rescored=None):
    """The runner's verdict (with holdout flags) of a bought request folder, else the checks' own. ``compared`` (N2): the
    states of the check since P0e: ``rescored`` (the verdict.json of a later re-score, or None) replaces the verdicts,
    the flags stay; an accepted view without a checked pair in the folder's own report is "unchecked"."""
    p = Path(p_dir)
    f = p / "verdict.json"
    v = json.loads((f if f.exists() else p / "report" / "verdict.json").read_text(encoding="utf-8"))
    if not compared:
        return v
    key = "views" if v.get("views") else "frames"
    name = lambda x: x.get("view") or Path(x["frame"]).name.split("_", 1)[1]
    src = Path(rescored) if rescored else p / "report" / "verdict.json"
    new = {name(x): x for x in json.loads(src.read_text(encoding="utf-8"))["frames"]} if src.exists() else {}
    if rescored and set(new) != {name(x) for x in v[key]}:
        raise ValueError(f"{rescored} is not a re-score of {p}")
    rows = []
    for x in v[key]:
        n = new.get(name(x))
        if n is not None and rescored:
            x = dict(x, **{k: n[k] for k in ("verdict", "use_for_context", "use_for_fusion", "reasons") if k in n})
        if x["verdict"] != "fail" and n is not None and not n.get("checked_pairs", 1):
            x = dict(x, verdict="unchecked", use_for_context=False, use_for_fusion=False)
        rows.append(x)
    return dict(v, **{key: rows})


def refused_views(p_dir, tree_views, **kw):
    """``kw``: ``read_verdict``'s (N2: an unchecked view is not refused). N1p: the bought views that are not known (setting ``walk_refused``): [{"id", "c2w", "fov", "why": "failed" /
    "holdout"}]. Their poses are never planned again; they are in no context, no fusion and not in the grid."""
    _, bad, hold = verdict_parts(read_verdict(p_dir, **kw))
    by_id = {v["id"]: v for v in tree_views}
    return [{"id": x, "c2w": np.asarray(by_id[x]["c2w"], np.float64).round(7).tolist(),
             "fov": float(by_id[x]["fov_h_deg"]), "why": w} for w, xs in (("failed", bad), ("holdout", hold)) for x in xs]


def accepted_views(p1_dir, tree_views, frame_fix=None, **kw):
    """The accepted views of a bought request: [{"id", "c2w" (planner frame, the camera the request was made from),
    "fov", "frame" (file stem in real/), "pos_err_m" (frames.json camera vs the planned one, when frame_fix is
    given)}], and the failed ids (a holdout is in neither). ``kw``: ``read_verdict``'s. ``tree_views``: the planned tree's views (id -> c2w,
    fov_h_deg)."""
    p1 = Path(p1_dir)
    frames = json.loads((p1 / "real" / "frames.json").read_text(encoding="utf-8"))["frames"]
    ok, bad, _ = verdict_parts(read_verdict(p1, **kw))
    by_id = {v["id"]: v for v in tree_views}
    M = None
    if frame_fix is not None:
        from gigasplat.plan.walk_plan import rub_to_plan
        M = rub_to_plan(frame_fix)
        t_fix = np.asarray(frame_fix, np.float64)[:3, 3]
    out = []
    for f in frames:
        vid = f["view"]
        if vid not in ok:
            continue
        v = by_id[vid]
        e = {"id": vid, "c2w": np.asarray(v["c2w"], np.float64).round(7).tolist(), "fov": float(v["fov_h_deg"]),
             "frame": f["name"], "image": f["image"], "depth": f["depth"], "confidence": f.get("confidence")}
        if M is not None:
            p = M @ np.asarray(f["camera"]["extrinsics"]["position"], np.float64) + t_fix
            e["pos_err_m"] = round(float(np.linalg.norm(p - np.asarray(v["c2w"])[:3, 3])), 4)
        out.append(e)
    return out, bad


def _rays(depth, conf, fov_h, stride=STRIDE):
    """Camera-frame points (OpenGL: x right, y up, -z forward; z-depth as gen_checks reads it) of every ``stride``-th
    pixel with finite positive depth, confidence > 0 and depth under min(DEPTH_CAP_M, DEPTH_MED_K x median)."""
    h, w = depth.shape
    ys, xs = np.mgrid[stride // 2:h:stride, stride // 2:w:stride]
    d = depth[ys, xs].astype(np.float64)
    ok = np.isfinite(d) & (d > 0)
    if conf is not None:
        ok &= conf[ys, xs] > 0
    if not ok.any():
        return np.zeros((0, 3))
    lim = min(DEPTH_CAP_M, DEPTH_MED_K * float(np.median(d[ok])))
    ok &= d <= lim
    fx = (w / 2.0) / math.tan(math.radians(fov_h) / 2.0)
    x, y, d = xs[ok], ys[ok], d[ok]
    return np.stack(((x + 0.5 - w / 2.0) / fx * d, -(y + 0.5 - h / 2.0) / fx * d, -d), 1)


def add_depth(g, known_occ, views, load, stride=STRIDE):
    """Put the real depth of ``views`` (accepted_views entries; ``load(view) -> (depth, confidence or None)``) into
    the grid in place: surface voxels -> occupied (dist 0) and seen-occupied (``known_occ``); voxels along the ray
    before the surface (minus FREE_GAP_VOX) that were unknown (blocked, not seen-occupied) -> free with dist 1 (the
    smallest clearance: rays pass, no station stands in newly carved space without a rebuilt distance field). Voxels
    his frames saw as occupied are never carved (counted as ``conflicts``). -> report dict."""
    rep = {"views": 0, "rays": 0, "surface_vox_new_known": 0, "surface_vox_was_free": 0, "carved_vox": 0,
           "conflicts_vox": 0, "out_of_grid_rays": 0, "stride": stride, "depth_cap_m": DEPTH_CAP_M,
           "depth_median_k": DEPTH_MED_K}
    vox = float(g.vox)
    for v in views:
        depth, conf = load(v)
        Pc = _rays(depth, conf, float(v["fov"]), stride)
        if not len(Pc):
            continue
        c2w = np.asarray(v["c2w"], np.float64)
        o = c2w[:3, 3]
        P = Pc @ c2w[:3, :3].T + o
        rep["views"] += 1
        rep["rays"] += int(len(P))
        q = g.ijk(P)
        inb = g.inb(q)
        rep["out_of_grid_rays"] += int((~inb).sum())
        fs = np.unique(g.flat(q[inb]))
        rep["surface_vox_new_known"] += int((~known_occ[fs]).sum())
        rep["surface_vox_was_free"] += int((g.dist[fs] > 0).sum())
        known_occ[fs] = True
        g.dist[fs] = 0
        L = np.linalg.norm(P - o, axis=1)
        for a in range(0, len(P), CHUNK):
            Pa, La = P[a:a + CHUNK], L[a:a + CHUNK]
            n = np.maximum(0, np.floor(La / vox - FREE_GAP_VOX)).astype(np.int64)
            if not n.sum():
                continue
            r = np.repeat(np.arange(len(Pa)), n)
            k = np.arange(int(n.sum())) - np.repeat(np.cumsum(n) - n, n)
            s = (k + 0.5) * vox / La[r]
            X = o + (Pa[r] - o) * s[:, None]
            qq = g.ijk(X)
            ok = g.inb(qq)
            f = np.unique(g.flat(qq[ok]))
            blocked = g.dist[f] == 0
            seen = known_occ[f]
            rep["conflicts_vox"] += int((blocked & seen).sum())
            cv = f[blocked & ~seen]
            rep["carved_vox"] += int(len(cv))
            g.dist[cv] = 1
    return rep


def file_loader(real_dir):
    """``load`` for add_depth: real/<depth exr>, real/<confidence png>."""
    from gigasplat.geometry.exr import read_depth
    real = Path(real_dir)

    def load(v):
        d = read_depth(real / v["depth"])
        c = None
        if v.get("confidence") and (real / v["confidence"]).exists():
            from PIL import Image
            c = np.asarray(Image.open(real / v["confidence"]))
            if c.ndim == 3:
                c = c[..., 0]
        return d, c
    return load


def rate_card_credits(n_views, first=50, each=10):
    """World Labs rate card (22.12.2026, RGBD): 50 credits for an operation's first output frame + 10 each next."""
    n = int(n_views)
    return 0 if n <= 0 else first + each * (n - 1)
