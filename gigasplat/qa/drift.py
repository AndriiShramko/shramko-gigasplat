"""Per-view colour gain and depth scale of generated views against the photo, and the correction that removes them.

Generated frames drift: the same surface comes back brighter and at a slightly other depth scale than in the frames the
view was made from. Both are estimated from the frames themselves (no network):

1. ``pair_obs(a, b)``: a's confident pixels are lifted and projected into b (gen_checks' geometry, cone and far limit);
   pixels whose depth agrees with b's within a window around the pair's own mode (and whose point in b lands back on
   the same pixel of a: no occlusions) are the SAME surface. On them: the
   median log ratio b / a of the luminance and of R, G, B (values as stored, 0..1), and the median log depth ratio.
2. ``solve(obs, names, fixed)``: one number per view from all pairs at once: least squares over ``x_b - x_a = r`` with
   Cauchy weights (a pair that shows other content does not pull), a weak pull to 0 for views with few pairs, and the
   ``fixed`` views (the photo) held at 0. Depth: a scale e^x of a's depth moves the point along a's rays only, so its
   depth in b changes by ``c * x`` with c = (z - z0) / z, z0 = the depth of a's camera centre in b.
3. ``estimate(frames, fixed)``: the depth scales in a few rounds (re-projected with the scales found so far), then the
   colour gains on the corrected geometry.
4. ``tied(est)`` drops the corrections of views that share too few surfaces with the rest; ``apply(frame, est)``: the
   corrected clone: rgb / gain per channel, depth / scale. Poses never change.

``estimate`` with every accepted view (already corrected) in ``fixed`` gives the correction of one new view.
Not wired into any runner (study: scripts/qa/drift_study.py).
"""
from __future__ import annotations

import math

import numpy as np

from gigasplat.qa import gen_checks as g

# win: log window around the pair's mode that counts as the same surface; con: the tighter window for colour;
# lum: only pixels whose geometric mean luminance lies in this range (dark noise, clipped highlights);
# shrink, fb_px: the mode is refined in narrower windows on pixels whose surface point in b lands back within fb_px
# working pixels. Without them occlusions (always BEHIND the other surface) push every pair the same way: on the 88 t2
# views every scale read 0.93..0.97 and "correcting" by it raised the failed views from 16 to 29 (22.12.2026)
# near_k: use only pixels nearer than near_k x the median depth (off); parallax False: relative scales only
# prior_*: sd (log units) of the pull to 0; n_half: pixels at which a pair reaches half of its full weight
CFG = {"step": 2, "win": math.log(1.2), "con": 0.08, "min_px": 150, "lum": (0.03, 0.9), "eps": 0.005,
       "prior_gain": 0.5, "prior_scale": 0.07, "n_half": 1000.0, "min_overlap": 0.04,
       "shrink": (math.log(1.1), math.log(1.05), math.log(1.03)), "near_k": None, "fb_px": 1.5, "parallax": True}
CHANNELS = ("lum", "red", "green", "blue")     # keys of a pair record ("a" and "b" are its frame names)


def pair_obs(a, b, step=None, colour=True, fb_px=None):
    """Directed observation a -> b, or None when fewer than ``min_px`` pixels show the same surface."""
    step = step or CFG["step"]
    fb_px = fb_px or CFG["fb_px"]
    ys, xs, X = g._lift(a, step)
    if not len(xs):
        return None
    u, v, z = g._project(X, b)
    h, w = b.depth.shape
    with np.errstate(invalid="ignore"):
        ins = (z > 1e-6) & (u >= 0) & (v >= 0) & (u <= w - 1) & (v <= h - 1)
    nk = CFG["near_k"]
    ins &= a.depth[ys, xs] <= (nk * a.med_depth if nk else g.far_limit(a))
    ys, xs, u, v, z = ys[ins], xs[ins], u[ins], v[ins], z[ins]
    if len(xs) < CFG["min_px"]:
        return None
    ui, vi = np.rint(u).astype(int), np.rint(v).astype(int)
    db = b.depth[vi, ui]
    ok = b.valid[vi, ui] & (db <= (nk * b.med_depth if nk else g.far_limit(b))) & g.in_cone(a, xs, ys) & g.in_cone(b, u, v)
    ys, xs, u, v, z, db = ys[ok], xs[ok], u[ok], v[ok], z[ok], db[ok]
    if len(xs) < CFG["min_px"]:
        return None
    lr = np.log(z / db)
    if fb_px and fb_px < math.inf:                            # b's surface point must land back on a's pixel (drops occlusions)
        K = b.k
        loc = np.stack(((ui[ok] + 0.5 - K["cx"]) / K["fx"] * db, -(vi[ok] + 0.5 - K["cy"]) / K["fy"] * db, -db), 1)
        u2, v2, z2 = g._project(loc @ b.R.T + b.p, a)
        keep = (z2 > 0) & (np.hypot(u2 - xs, v2 - ys) <= fb_px)
        ys, xs, u, v, z, db, lr = ys[keep], xs[keep], u[keep], v[keep], z[keep], db[keep], lr[keep]
        if len(xs) < CFG["min_px"]:
            return None
    m = 0.0                                     # the mode reached from 0 (as gen_checks.depth_scale)
    for win in (CFG["win"], *(() if fb_px == math.inf else CFG["shrink"])):    # then in narrower windows: occlusions sit on one side of the mode
        for _ in range(30):
            k = np.abs(lr - m) <= win
            if k.sum() < (CFG["min_px"] if win == CFG["win"] else CFG["min_px"] / 2):
                if win == CFG["win"]:
                    return None
                break
            new = float(np.median(lr[k]))
            if abs(new - m) < 1e-4:
                break
            m = new
    z0 = float(-((a.p - b.p) @ b.R)[2])
    out = {"a": a.name, "b": b.name, "n": int(k.sum()), "share": float(k.sum() * step * step / max(a.valid.sum(), 1)),
           "scale": m, "c": float(np.median((z[k] - z0) / z[k])) if CFG["parallax"] else 1.0,
           "scale_mad": float(1.4826 * np.median(np.abs(lr[k] - m)))}
    if not colour:
        return out
    k = np.abs(lr - m) <= CFG["con"]
    ca, cb = a.rgb[ys[k], xs[k]].astype(np.float64), g._bilinear(b.rgb, u[k], v[k]).astype(np.float64)
    lw = np.array([0.299, 0.587, 0.114])
    ca, cb = np.c_[ca @ lw, ca] + CFG["eps"], np.c_[cb @ lw, cb] + CFG["eps"]
    gm = np.sqrt(ca[:, 0] * cb[:, 0])            # symmetric in a and b: no selection bias towards either
    s = (gm > CFG["lum"][0]) & (gm < CFG["lum"][1])
    if s.sum() < CFG["min_px"]:
        return dict(out, n_col=0)
    ll = np.log(cb[s] / ca[s])
    med = np.median(ll, axis=0)
    dark = gm[s] <= np.median(gm[s])
    out.update(n_col=int(s.sum()), **{ch: float(med[i]) for i, ch in enumerate(CHANNELS)},
               lum_mad=float(1.4826 * np.median(np.abs(ll[:, 0] - med[0]))),
               lum_dark=float(np.median(ll[dark, 0])), lum_bright=float(np.median(ll[~dark, 0])),
               # distance of the surface from b / from a: the haze control (a view closer to a surface may see it in
               # another brightness without any drift)
               dlogd=float(np.median(np.log(z[k][s]) - np.log(a.depth[ys[k][s], xs[k][s]]))))
    return out


def all_obs(frames, fixed=(), colour=True, pairs=None, fb_px=None):
    """Both directions of every overlapping pair (pairs with both frames in ``fixed`` are skipped)."""
    fixed = set(fixed)
    obs = []
    for i, a in enumerate(frames):
        for b in frames[i + 1:]:
            if a.name in fixed and b.name in fixed:
                continue
            if pairs is not None and (a.name, b.name) not in pairs and (b.name, a.name) not in pairs:
                continue
            if max(g.quick_overlap(a, b), g.quick_overlap(b, a)) < CFG["min_overlap"]:
                continue
            obs += [o for o in (pair_obs(a, b, colour=colour, fb_px=fb_px), pair_obs(b, a, colour=colour, fb_px=fb_px)) if o]
    return obs


def solve(obs, names, fixed, key="lum", prior=None, start=None, weights=None):
    """{name: log value} minimising the robust pair equations of ``key`` ("scale" or a channel); names in ``fixed``
    are 0. ``start``: values already applied (the pull to 0 acts on start + result). ``weights``: extra weight per
    observation (bootstrap counts). Returns (values, sigma of the pair residuals, observations per view)."""
    free = [n for n in names if n not in set(fixed)]
    idx = {n: i for i, n in enumerate(free)}
    scale = key == "scale"
    prior = prior or (CFG["prior_scale"] if scale else CFG["prior_gain"])
    rows = [(j, o) for j, o in enumerate(obs) if o.get(key) is not None and (scale or o.get("n_col", 0) > 0)
            and (o["a"] in idx or o["b"] in idx)]
    count = {n: 0 for n in names}
    for _, o in rows:
        count[o["a"]] = count.get(o["a"], 0) + 1
        count[o["b"]] = count.get(o["b"], 0) + 1
    A = np.zeros((len(rows), len(free)))
    y, w = np.zeros(len(rows)), np.zeros(len(rows))
    for i, (j, o) in enumerate(rows):
        n = o["n"] if scale else o["n_col"]
        # depth: log z/d = c x_a - x_b; colour: log b/a = x_b - x_a
        if o["a"] in idx:
            A[i, idx[o["a"]]] = o["c"] if scale else -1.0
        if o["b"] in idx:
            A[i, idx[o["b"]]] = -1.0 if scale else 1.0
        y[i] = o[key]
        w[i] = n / (n + CFG["n_half"]) * (1.0 if weights is None else weights[j])
    x0 = np.array([0.0 if start is None else start.get(n, 0.0) for n in free])
    x, sigma = np.zeros(len(free)), 0.05
    if len(rows) and w.sum() > 0:
        rob = np.ones(len(rows))
        for _ in range(40):
            W = w * rob / sigma ** 2
            H = (A.T * W) @ A + np.eye(len(free)) / prior ** 2
            new = np.linalg.solve(H, A.T @ (W * y) - x0 / prior ** 2)
            res = y - A @ new
            sigma = max(0.005, 1.4826 * float(np.median(np.abs(res[w > 0]))))
            rob = 1.0 / (1.0 + (res / (2.385 * sigma)) ** 2)
            done = np.abs(new - x).max() < 1e-6
            x = new
            if done:
                break
    vals = {n: 0.0 for n in names}
    vals.update({n: float(x[i]) for n, i in idx.items()})
    return vals, sigma, count


def tied(est, min_pairs=4, max_sd=0.1):
    """The part of ``est`` that is safe to apply: a colour gain or a scale seen in fewer than ``min_pairs`` pair
    observations, or with a bootstrap sd (``sd_log_gain`` / ``sd_log_scale``, when given) above ``max_sd``, becomes 1.
    On t2 a view with few shared surfaces read a gain of 1.90 and "corrected" to nearly black."""
    out = {}
    for n, e in est.items():
        e = dict(e)
        if e.get("pairs_colour", 0) < min_pairs or e.get("sd_log_gain", 0.0) > max_sd:
            e.update(gain=1.0, gain_rgb=[1.0, 1.0, 1.0])
        if e.get("pairs", 0) < min_pairs or e.get("sd_log_scale", 0.0) > max_sd:
            e["scale"] = 1.0
        out[n] = e
    return out


def apply(frame, est):
    """Corrected clone of ``frame``. est: {"gain_rgb": (r, g, b), "scale": s} as ``estimate`` returns it for the
    view (its colour = gain x the photo's, its depth = scale x the poses' unit); missing keys mean 1."""
    out = frame.clone()
    gain = np.asarray(est.get("gain_rgb", (1.0, 1.0, 1.0)), np.float64)
    s = float(est.get("scale", 1.0))
    if not (np.isfinite(gain).all() and (gain > 0).all() and math.isfinite(s) and s > 0):
        raise ValueError(f"bad correction for {frame.name}: {est}")
    out.rgb = np.clip(frame.rgb / gain, 0.0, 1.0).astype(np.float32)
    out.depth = (frame.depth / s).astype(np.float32)
    return out.derive()


def estimate(frames, fixed, rounds=8, colour=True):
    """({name: {"gain", "gain_rgb", "scale", "pairs"}}, final observations, info). ``fixed``: names held at gain 1 and
    scale 1 (the photo; or every accepted, already corrected view when one new view is estimated)."""
    names = [f.name for f in frames]
    fixed = set(fixed)
    logs = {n: 0.0 for n in names}
    cur = list(frames)
    step = []
    for i in range(rounds):                     # round 0 wide open: climbs to a large scale error
        loose = CFG["fb_px"] * (math.inf, 6.0)[i] if CFG["fb_px"] and i < 2 else None
        obs = all_obs(cur, fixed, colour=False, fb_px=loose)
        # a tight pull while the pairs still disagree would hold a large scale error back: weak in the open rounds
        d, sig, _ = solve(obs, names, fixed, "scale", start=logs, prior=CFG["prior_scale"] * (3 if loose else 1))
        logs = {n: logs[n] + d[n] for n in names}
        step.append(max(abs(v) for v in d.values()))
        cur = [f if f.name in fixed else apply(f, {"scale": math.exp(logs[f.name])}) for f in frames]
        if i >= 2 and step[-1] < 0.002:
            break
    obs = all_obs(cur, fixed, colour=colour)
    info = {"rounds_max_step": [round(s, 4) for s in step], "sigma_scale": sig}
    _, _, count = solve(obs, names, fixed, "scale", start=logs)
    est = {n: {"scale": math.exp(logs[n]), "pairs": count.get(n, 0)} for n in names}
    if colour:
        ch = {}
        for key in CHANNELS:
            ch[key], info[f"sigma_{key}"], cc = solve(obs, names, fixed, key)
        for n in names:
            est[n].update(gain=math.exp(ch["lum"][n]), gain_rgb=[math.exp(ch[c][n]) for c in CHANNELS[1:]],
                          pairs_colour=cc.get(n, 0))
    return est, obs, info
