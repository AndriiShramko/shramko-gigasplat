"""Checks for generated views: copies, doubled surfaces, new objects, depth / colour disagreement.

Input: folders of posed RGBD frames in web-import's ``cameras.json`` format (rub camera-to-world pose, xyzw quaternion,
pinhole intrinsics, z-depth EXR, confidence PNG). A folder spec is ``PATH`` or ``PATH@SEL`` with SEL a list of
indices and ranges into cameras.json (``PATH@0-10``, ``PATH@3,5,7``). The frames under test are checked against each
other and against the optional ``--earlier`` frames (pairs among earlier frames are not checked: already accepted).

Per overlapping pair (A, B), both directions: every confident pixel of the source frame is lifted with its depth and
projected into the other frame, which is sampled there (nearest depth, bilinear colour). Pixels that land more than
``viol_rel`` BEHIND the other frame's surface are hidden there (legal occlusion, or the other direction's violation)
and leave the overlap; the overlap is the co-visible rest. A pair overlaps when one direction has >= ``min_overlap``.

- geometry: median relative depth error ``|z - d_ref| / d_ref`` in the overlap, share of pixels above 10 %;
- colour: mean L1 (RGB, 0..1, per-pair offset removed) and masked SSIM (grey, 7 x 7) of the reprojected colour;
- doubled surfaces / new objects: a FRONT violation (the source puts a surface clearly in front of what the other
  frame sees along the same ray, so the other frame looks through it) never comes from a legal occlusion. Front
  violations whose colour agrees are the same surface placed at two depths (doubled); those whose colour disagrees
  are something present in the source frame and absent in the other (new object). Both as connected regions after a
  3 x 3 opening, at least ``min_region`` of the frame;
- copies: direct image similarity (NCC of 80-px greys, no warp) against similarity after the depth warp; a frame
  that matches another frame better unwarped than warped while the poses predict visible motion is a copy.

Which pairs give a verdict: the full check needs a mutual overlap >= ``verdict_overlap`` and a turn <= ``verdict_turn``
("checked"). The turn: two frames that look at each other see the two sides of a trunk or a leaf, a few percent apart in
depth and of different colour. Renders of two finished worlds, which cannot contradict themselves, failed the colour test in 1 %
of 566 pairs up to 60 deg, 5 % of 292 at 60-90 and 37 % of 87 above 90. Any other pair gets the geometry check (P0e): free space and front regions (doubled + new object together: the split
between them is a colour test, which a turn breaks) of the directions whose own overlap is large enough, with
thresholds and turn limits of their own (gen_thresholds_geometry.json, scripts/qa/calibrate_turn.py). It can fail
a frame, never accept one: planted defects in the frame such a pair would accept are mostly missed (a wide partner
stands far away, so the frame's own depth errors are small there; a surface too far reads as occluded). A frame without
a full pair was compared with nothing that could speak for it: its verdict is ``unchecked`` (not a failure, and not
accepted: it goes neither into a context nor into the fusion).

``python -m gigasplat.qa.gen_checks FRAMES [--earlier SPEC ...] --out DIR [--width 320] [--pics 8]
[--thresholds FILE]`` writes ``DIR/gen_checks.json`` (per pair and per frame scores and verdicts, regions) and
``DIR/pairs/<a>__<b>.png`` heat maps for the worst pairs.
"""
from __future__ import annotations

import collections
import json
import math
import pathlib
import sys
import time

import numpy as np
from PIL import Image, ImageDraw

THRESH_FILE = pathlib.Path(__file__).with_name("gen_thresholds.json")
GEO_FILE = pathlib.Path(__file__).with_name("gen_thresholds_geometry.json")

# pixel-level parameters of the detectors (part of their definition, not calibrated per request)
PIX = {"conf_min": 0.3, "hidden_rel": 0.2, "front_k": 4.0, "front_min": 0.1, "front_max": 0.3, "col_new": 0.12,
       "col_k": 2.0, "min_region": 0.002, "min_overlap": 0.10, "verdict_overlap": 0.2, "verdict_turn": 90.0, "copy_sdir_min": 0.8,
       "copy_motion_min": 0.02, "ssim_win": 3, "wide_hfov_deg": 100.0,
       # noise filters (P0c, calibrated in docs/wip/pilot-checks.md): free space / doubled / new objects skip source
       # pixels deeper than far_k x the frame's median confident depth (generated sky depth follows the camera);
       # no detector tests a pixel further than max_axis_deg from the optical axis in either frame (the border of
       # 144 deg frames). None switches a filter off.
       "far_k": 6.0, "max_axis_deg": 60.0}

# verdict thresholds before calibration (gen_thresholds.json overrides them); "bad": which side is bad
DEFAULT_THRESHOLDS = {
    "depth_med_rel": {"warn": 0.10, "fail": 0.20, "bad": "high"},
    "depth_share10": {"warn": 0.40, "fail": 0.60, "bad": "high"},
    "colour_l1": {"warn": 0.08, "fail": 0.15, "bad": "high"},
    "ssim": {"warn": 0.50, "fail": 0.30, "bad": "low"},
    "freespace_share": {"warn": 0.05, "fail": 0.10, "bad": "high"},
    "doubled_share": {"warn": 0.03, "fail": 0.08, "bad": "high"},
    "new_share": {"warn": 0.01, "fail": 0.03, "bad": "high"},
    "copy_score": {"warn": 0.10, "fail": 0.20, "bad": "high"},
}
# free_space: share of co-visible pixels the other frame looks through (Merrell 2007 free-space violation),
# before regions; doubled / new_object are its connected regions split by colour
DETECTORS = {"geometry": ["depth_med_rel", "depth_share10"], "colour": ["colour_l1", "ssim"],
             "free_space": ["freespace_share"], "doubled": ["doubled_share"], "new_object": ["new_share"],
             "copy": ["copy_score"]}
RANK = {"pass": 0, "warn": 1, "unchecked": 2, "fail": 3, "n/a": -1}
ACCEPTED = ("pass", "warn")        # the frame verdicts that may go into a context or the fusion
# the geometry check of one-sided pairs: detector -> metric; front_share = doubled_share + new_share, shown as "doubled"
GEO_DETECTORS = {"free_space": "freespace_share", "doubled": "front_share"}


# --- frames ---------------------------------------------------------------------------------------------------------
def quat_xyzw(q):
    x, y, z, w = np.asarray(q, float) / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


class Frame:
    """One posed RGBD frame at working resolution. rgb (h, w, 3) 0..1, depth (h, w) z-depth, conf (h, w) 0..1,
    k = working intrinsics (pixel centres at i + 0.5), R camera-to-world (rub), p position."""

    def __init__(self, name, rgb, depth, conf, k, R, p, earlier=False, px_scale=1.0):
        self.name, self.rgb, self.depth, self.conf = name, rgb, depth, conf
        self.k, self.R, self.p, self.earlier = dict(k), np.asarray(R, float), np.asarray(p, float), earlier
        self.px_scale = float(px_scale)            # full-resolution pixels per working pixel
        self.derive()

    @property
    def hfov(self):
        return math.degrees(2 * math.atan(self.k["width"] / 2 / self.k["fx"]))

    def derive(self):
        d = self.depth
        self.valid = np.isfinite(d) & (d > 0) & (self.conf >= PIX["conf_min"])
        self.med_depth = float(np.median(d[self.valid])) if self.valid.any() else float("inf")
        self.grey = self.rgb @ np.array([0.299, 0.587, 0.114], np.float32)
        h, w = self.grey.shape
        s = max(1, w // 80)
        g = self.grey[:h // s * s, :w // s * s]
        self.small = g.reshape(h // s, s, w // s, s).mean(axis=(1, 3))
        return self

    def clone(self, name=None):
        return Frame(name or self.name, self.rgb.copy(), self.depth.copy(), self.conf.copy(), self.k, self.R.copy(),
                     self.p.copy(), self.earlier, self.px_scale)


def _scalar_image(path):
    im = Image.open(path)
    a = np.asarray(im, dtype=np.float32)
    a = a[..., 0] if a.ndim == 3 else a
    return a / (65535.0 if im.mode.startswith("I;16") or a.max() > 255 else 255.0)


def _parse_sel(sel, n):
    out = []
    for part in sel.split(","):
        if "-" in part:
            a, b = part.split("-")
            out.extend(range(int(a), int(b) + 1))
        elif part:
            out.append(int(part))
    return [i for i in out if 0 <= i < n]


def load_frames(spec, width=320, earlier=False):
    """Frames of a folder spec ``PATH`` or ``PATH@SEL`` at working width ``width`` (block mean colour, block-centre
    depth and confidence)."""
    from gigasplat.geometry.exr import read_depth
    spec = str(spec)
    path, sel = (spec.rsplit("@", 1) + [None])[:2] if "@" in spec else (spec, None)
    W = pathlib.Path(path)
    man = json.loads((W / "cameras.json").read_text(encoding="utf-8"))["frames"]
    idx = _parse_sel(sel, len(man)) if sel else list(range(len(man)))
    tag = W.name
    frames = []
    for i in idx:
        item = man[i]
        cam = item["camera"]
        k0 = cam["intrinsics"]
        s = max(1, int(round(k0["width"] / width)))
        rgb = np.asarray(Image.open(W / item["imageAsset"]["localPath"]).convert("RGB"), np.float32) / 255.0
        d = read_depth(W / item["depth"]["depthAsset"]["localPath"]).astype(np.float32)
        c = _scalar_image(W / item["depth"]["confidenceAsset"]["localPath"])
        h, w = d.shape[0] // s, d.shape[1] // s
        rgb = rgb[:h * s, :w * s].reshape(h, s, w, s, 3).mean(axis=(1, 3))
        d = d[s // 2::s, s // 2::s][:h, :w].copy()
        c = c[s // 2::s, s // 2::s][:h, :w].copy()
        k = {"fx": k0["fx"] / s, "fy": k0["fy"] / s, "cx": k0["cx"] / s, "cy": k0["cy"] / s, "width": w, "height": h}
        stem = pathlib.Path(item["imageAsset"]["localPath"]).stem
        e = cam["extrinsics"]
        frames.append(Frame(f"{tag}/{stem}", rgb.astype(np.float32), d, c, k, quat_xyzw(e["quaternion"]),
                            e["position"], earlier, k0["width"] / w))
    return frames


# --- geometry -------------------------------------------------------------------------------------------------------
def _lift(f, step=1):
    ys, xs = np.nonzero(f.valid[::step, ::step])
    ys, xs = ys * step, xs * step
    d = f.depth[ys, xs]
    k = f.k
    loc = np.stack(((xs + 0.5 - k["cx"]) / k["fx"] * d, -(ys + 0.5 - k["cy"]) / k["fy"] * d, -d), 1)
    return ys, xs, loc @ f.R.T + f.p


def _project(X, f):
    xc = (X - f.p) @ f.R
    z = -xc[:, 2]
    k = f.k
    with np.errstate(divide="ignore", invalid="ignore"):
        u = xc[:, 0] / z * k["fx"] + k["cx"] - 0.5
        v = -xc[:, 1] / z * k["fy"] + k["cy"] - 0.5
    return u, v, z


def quick_overlap(a, b, step=4):
    """Share of a's confident pixels (sub-sampled) that land inside b's image in front of it."""
    _, _, X = _lift(a, step)
    if not len(X):
        return 0.0
    u, v, z = _project(X, b)
    h, w = b.depth.shape
    ins = (z > 1e-6) & (u > -0.5) & (v > -0.5) & (u < w - 0.5) & (v < h - 0.5)
    return float(ins.mean())


def _bilinear(img, u, v):
    h, w = img.shape[:2]
    u = np.clip(u, 0, w - 1.001)
    v = np.clip(v, 0, h - 1.001)
    x0, y0 = np.floor(u).astype(int), np.floor(v).astype(int)
    fx, fy = u - x0, v - y0
    if img.ndim == 3:
        fx, fy = fx[:, None], fy[:, None]
    return (img[y0, x0] * (1 - fx) * (1 - fy) + img[y0, x0 + 1] * fx * (1 - fy) + img[y0 + 1, x0] * (1 - fx) * fy
            + img[y0 + 1, x0 + 1] * fx * fy)


def _box_sum(a, r):
    n = 2 * r + 1
    p = np.pad(a, ((r + 1, r), (r + 1, r)))
    c = p.cumsum(0).cumsum(1)
    return c[n:, n:] - c[:-n, n:] - c[n:, :-n] + c[:-n, :-n]


def masked_ssim(x, y, m, r=3):
    """Mean SSIM of greys x, y (0..1) over mask m, windows (2r+1)^2 restricted to the mask (>= 80 % covered)."""
    m = m.astype(np.float64)
    x, y = np.where(m > 0, x, 0.0), np.where(m > 0, y, 0.0)
    W = _box_sum(m, r)
    ok = (m > 0) & (W >= 0.8 * (2 * r + 1) ** 2)
    if ok.sum() < 20:
        return None
    Wd = np.maximum(W, 1e-9)
    mx, my = _box_sum(m * x, r) / Wd, _box_sum(m * y, r) / Wd
    sxx = _box_sum(m * x * x, r) / Wd - mx * mx
    syy = _box_sum(m * y * y, r) / Wd - my * my
    sxy = _box_sum(m * x * y, r) / Wd - mx * my
    c1, c2 = 0.01 ** 2, 0.03 ** 2
    s = ((2 * mx * my + c1) * (2 * sxy + c2)) / ((mx * mx + my * my + c1) * (sxx + syy + c2))
    return float(s[ok].mean())


def _ncc(a, b):
    a = a - a.mean()
    b = b - b.mean()
    den = math.sqrt(float((a * a).sum() * (b * b).sum()))
    return float((a * b).sum() / den) if den > 1e-12 else 0.0


def _open(mask):
    e = mask.copy()
    e[1:] &= mask[:-1]
    e[:-1] &= mask[1:]
    e[:, 1:] &= mask[:, :-1]
    e[:, :-1] &= mask[:, 1:]
    d = e.copy()
    d[1:] |= e[:-1]
    d[:-1] |= e[1:]
    d[:, 1:] |= e[:, :-1]
    d[:, :-1] |= e[:, 1:]
    return d & mask


def regions(mask, min_px):
    """4-connected regions of a boolean mask with at least min_px pixels -> list of flat index arrays."""
    h, w = mask.shape
    flat = mask.ravel()
    seen = np.zeros(h * w, bool)
    out = []
    for s in np.flatnonzero(flat):
        if seen[s]:
            continue
        seen[s] = True
        q, comp = collections.deque([s]), [s]
        while q:
            i = q.popleft()
            y, x = divmod(i, w)
            for j, ok in ((i - w, y > 0), (i + w, y < h - 1), (i - 1, x > 0), (i + 1, x < w - 1)):
                if ok and flat[j] and not seen[j]:
                    seen[j] = True
                    q.append(j)
                    comp.append(j)
        if len(comp) >= min_px:
            out.append(np.array(comp))
    return out


def in_cone(f, x, y):
    """True where pixel (x, y) of frame f (pixel centres at i + 0.5, x / y may be fractional indices) lies within
    PIX["max_axis_deg"] of the optical axis (all True when the cap is None)."""
    cap = PIX.get("max_axis_deg")
    if not cap:
        return np.ones(np.shape(x), bool)
    k = f.k
    t2 = ((np.asarray(x) + 0.5 - k["cx"]) / k["fx"]) ** 2 + ((np.asarray(y) + 0.5 - k["cy"]) / k["fy"]) ** 2
    return t2 <= math.tan(math.radians(cap)) ** 2


def far_limit(f):
    """Depth beyond which f's pixels are not tested by free space / doubled / new objects (inf when off)."""
    k = PIX.get("far_k")
    return k * f.med_depth if k else float("inf")


def check_direction(src, ref, keep_maps=False):
    """src's confident pixels against ref. Returns stats, regions (in src's grid) and optionally full maps.
    The cone (max_axis_deg) is the frame: tested = co-visible src pixels inside the cone of both frames; overlap
    (pairs "checked") and the shares are of src's confident pixels inside its cone (the whole frame on narrow frames).
    The copy statistics (ncc_warp, motion: frame-level) use the whole co-visible part (overlap_all). Free space /
    doubled / new objects test only pixels not deeper than far_limit(src). Sweeps 22.12: "checked" on the whole frame
    kept pairs whose in-cone part barely overlaps (free space 0.4..1.0 on a few pixels, free-space detection lost)."""
    ys, xs, X = _lift(src)
    u, v, z = _project(X, ref)
    h, w = ref.depth.shape
    hs, ws = src.depth.shape
    ui, vi = np.rint(u), np.rint(v)
    ins = (z > 1e-6) & (ui >= 0) & (vi >= 0) & (ui < w) & (vi < h)
    ui, vi = np.where(ins, ui, 0).astype(int), np.where(ins, vi, 0).astype(int)
    ov = ins & ref.valid[vi, ui]
    n_all = len(xs)
    with np.errstate(divide="ignore", invalid="ignore"):
        rel_all = (z - ref.depth[vi, ui]) / ref.depth[vi, ui]
    hidden = ov & (rel_all > PIX["hidden_rel"])        # behind the other frame's surface: occluded there, not tested
    ov &= ~hidden
    res = {"src": src.name, "ref": ref.name, "overlap_all": float(ov.sum() / max(n_all, 1)),
           "hidden": float(hidden.sum() / max(n_all, 1))}
    if ov.sum() >= 50:
        res["ncc_warp"] = _ncc(src.grey[ys[ov], xs[ov]], _bilinear(ref.grey, u[ov], v[ov]))
        res["motion"] = float(np.median(np.hypot(u[ov] - xs[ov], v[ov] - ys[ov]))) / ws
    cone_src = in_cone(src, xs, ys)
    n_valid = max(int(cone_src.sum()), 1)
    ov &= cone_src & in_cone(ref, u, v)
    res["overlap"] = float(ov.sum() / n_valid)         # co-visible share of the in-cone part: the cone is the frame
    if ov.sum() < 50:
        return res, [], None
    ys, xs, u, v, z, rel = ys[ov], xs[ov], u[ov], v[ov], z[ov], rel_all[ov]
    col_ref = _bilinear(ref.rgb, u, v)
    col_src = src.rgb[ys, xs]
    cons = np.abs(rel) < 0.1
    off = np.median(col_ref[cons] - col_src[cons], axis=0) if cons.sum() >= 50 else np.zeros(3, np.float32)
    cdiff = np.abs(col_src + off - col_ref).mean(axis=1)
    hs, ws = src.depth.shape
    mov = np.zeros((hs, ws), bool)
    mov[ys, xs] = True
    rel_map = np.full((hs, ws), np.nan, np.float32)
    rel_map[ys, xs] = rel
    col_map = np.full((hs, ws), np.nan, np.float32)
    col_map[ys, xs] = cdiff
    gref = np.zeros((hs, ws), np.float32)
    gref[ys, xs] = _bilinear(ref.grey, u, v)
    # the far layer (sky, haze) is left out of the free-space tests: its generated depth follows the camera
    near = src.depth[ys, xs] <= far_limit(src)
    near_map = np.zeros((hs, ws), bool)
    near_map[ys[near], xs[near]] = True
    # thresholds adapt to this direction's own noise floor (generated frames only roughly agree)
    rel_near = rel[near] if near.sum() >= 50 else rel
    front_thr = float(np.clip(PIX["front_k"] * np.median(np.abs(rel_near)), PIX["front_min"], PIX["front_max"]))
    col_thr = max(PIX["col_new"], PIX["col_k"] * float(np.median(cdiff)))
    front = _open(near_map & (rel_map < -front_thr))
    new_m = np.zeros((hs, ws), bool)
    dbl_m = np.zeros((hs, ws), bool)
    min_px = max(20, int(PIX["min_region"] * hs * ws))
    regs = []
    for comp in regions(front, min_px):
        ry, rx = np.divmod(comp, ws)
        kind = "new_object" if float(np.median(col_map.ravel()[comp])) > col_thr else "doubled"
        (new_m if kind == "new_object" else dbl_m).ravel()[comp] = True
        regs.append({"frame": src.name, "other": ref.name, "kind": kind, "px": int(len(comp)),
                     "share_of_frame": round(len(comp) / float(n_valid), 4),
                     "bbox_xyxy_frac": [round(rx.min() / ws, 3), round(ry.min() / hs, 3),
                                        round((rx.max() + 1) / ws, 3), round((ry.max() + 1) / hs, 3)],
                     "median_rel_depth": round(float(np.median(rel_map.ravel()[comp])), 3),
                     "median_colour_diff": round(float(np.median(col_map.ravel()[comp])), 3), "_idx": comp})
    res.update({
        "n": int(mov.sum()),
        "depth_med_rel": float(np.median(np.abs(rel))),
        "depth_share10": float((np.abs(rel) > 0.1).mean()),
        "colour_l1": float(cdiff.mean()),
        "ssim": masked_ssim(src.grey, gref, mov, PIX["ssim_win"]),
        "freespace_share": float((rel[near] < -front_thr).mean()) if near.any() else 0.0,
        "far_skipped": float(1.0 - near.mean()),
        "doubled_share": float(sum(r["px"] for r in regs if r["kind"] == "doubled") / n_valid),
        "new_share": float(sum(r["px"] for r in regs if r["kind"] == "new_object") / n_valid),
        "front_thr": front_thr, "col_thr": col_thr,
    })
    maps = {"rel": rel_map, "col": col_map, "new": new_m, "dbl": dbl_m} if keep_maps else None
    return res, regs, maps


def rot_deg(Ra, Rb):
    return math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(Ra.T @ Rb) - 1) / 2))))


def check_pair(a, b, keep_maps=False):
    """Both directions + copy statistics -> pair record (scores, regions) and maps (or None)."""
    ab, regs_a, maps_a = check_direction(a, b, keep_maps)
    ba, regs_b, maps_b = check_direction(b, a, keep_maps)
    dirs = [d for d in (ab, ba) if d["overlap"] >= PIX["min_overlap"] and "depth_med_rel" in d]
    rec = {"a": a.name, "b": b.name, "overlap_ab": round(ab["overlap"], 3), "overlap_ba": round(ba["overlap"], 3),
           "rot_deg": round(rot_deg(a.R, b.R), 2), "dist": round(float(np.linalg.norm(a.p - b.p)), 3),
           "overlapping": bool(dirs),
           "checked": bool(dirs) and min(ab["overlap"], ba["overlap"]) >= PIX["verdict_overlap"]
           and rot_deg(a.R, b.R) <= PIX["verdict_turn"]}
    sc = {}
    if dirs:
        for m in ("depth_med_rel", "depth_share10", "colour_l1", "freespace_share", "doubled_share", "new_share"):
            sc[m] = max(d[m] for d in dirs)
        ss = [d["ssim"] for d in dirs if d["ssim"] is not None]
        sc["ssim"] = min(ss) if ss else None
    # copies: direct similarity against similarity after the warp
    sdir = _ncc(a.small, b.small) if a.small.shape == b.small.shape else 0.0
    best = max(dirs, key=lambda d: d["overlap"]) if dirs else None
    swarp = best["ncc_warp"] if best else 0.0
    motion = best["motion"] if best else 1.0
    big_motion = motion >= PIX["copy_motion_min"] or not best
    sc["copy_score"] = max(0.0, sdir - max(swarp, 0.0)) if (sdir >= PIX["copy_sdir_min"] and big_motion) else 0.0
    rec.update({"ncc_direct": round(sdir, 3), "ncc_warp": round(swarp, 3), "motion": round(motion, 4)})
    rec["scores"] = {k: (None if v is None else round(float(v), 4)) for k, v in sc.items()}
    rec["regions"] = regs_a + regs_b
    rec["directions"] = [{"src": d["src"], "ref": d["ref"], "overlap": round(d["overlap"], 4),
                          "hidden": round(d["hidden"], 4), "freespace_share": round(d["freespace_share"], 4),
                          "front_share": round(d["doubled_share"] + d["new_share"], 4)}
                         for d in (ab, ba) if "n" in d]
    return rec, ({"a": maps_a, "b": maps_b} if keep_maps else None)


# --- L1 multi-view agreement, L2 depth scale ------------------------------------------------------------------------
# MVSNet's geometric check (Yao 2018): a reference pixel is supported by a source view when its forward-backward
# reprojection lands within 1 px and its depth within 1 %. "ref" is that reference; the others are looser settings
# for generated frames, which agree only roughly (px in FULL-resolution pixels, converted with Frame.px_scale).
MV_SETTINGS = {"ref_1px_1pct": (1.0, 0.01), "4px_3pct": (4.0, 0.03), "8px_5pct": (8.0, 0.05),
               "16px_10pct": (16.0, 0.10)}
MV_MIN_OTHERS = 2                 # a pixel counts as supported when >= this many OTHER frames agree


def fb_agree(ref, src, settings=None):
    """Forward-backward check of ref's confident pixels against src -> {setting: bool map on ref's grid}.

    ref pixel -> 3D with ref's depth -> src image (continuous u, v); src's depth there (bilinear, nearest must be
    confident) lifts the src pixel back to 3D -> ref image: error in pixels and relative depth against ref's depth."""
    settings = settings or MV_SETTINGS
    h, w = ref.depth.shape
    out = {k: np.zeros((h, w), bool) for k in settings}
    ys, xs, X = _lift(ref)
    if not len(X):
        return out
    u, v, z = _project(X, src)
    hs, ws = src.depth.shape
    ins = (z > 1e-6) & (u >= 0) & (v >= 0) & (u <= ws - 1) & (v <= hs - 1)
    ui, vi = np.where(ins, np.rint(u), 0).astype(int), np.where(ins, np.rint(v), 0).astype(int)
    ins &= src.valid[vi, ui]
    if ins.sum() < 1:
        return out
    ys, xs, u, v = ys[ins], xs[ins], u[ins], v[ins]
    ds = _bilinear(np.where(src.valid, src.depth, 0.0).astype(np.float32), u, v)
    k = src.k
    loc = np.stack(((u + 0.5 - k["cx"]) / k["fx"] * ds, -(v + 0.5 - k["cy"]) / k["fy"] * ds, -ds), 1)
    u2, v2, z2 = _project(loc @ src.R.T + src.p, ref)
    dref = ref.depth[ys, xs]
    err = np.hypot(u2 - xs, v2 - ys) * ref.px_scale
    rel = np.abs(z2 - dref) / dref
    ok = np.isfinite(err) & np.isfinite(rel) & (ds > 0)
    for key, (px, r) in settings.items():
        m = ok & (err <= px) & (rel <= r)
        out[key][ys[m], xs[m]] = True
    return out


def _ratios(src, ref):
    """src's confident pixels in ref: depth of the point in ref's camera / ref's depth there (in view, confident)."""
    ys, xs, X = _lift(src)
    if not len(xs):
        return np.zeros(0), 0
    u, v, z = _project(X, ref)
    h, w = ref.depth.shape
    ui, vi = np.rint(u), np.rint(v)
    ins = (z > 1e-6) & (ui >= 0) & (vi >= 0) & (ui < w) & (vi < h)
    ui, vi = np.where(ins, ui, 0).astype(int), np.where(ins, vi, 0).astype(int)
    ins &= ref.valid[vi, ui]
    return z[ins] / ref.depth[vi[ins], ui[ins]], len(xs)


def depth_scale(t, photo, min_overlap=None, iters=40):
    """L2: depth scale of frame t against the photo frame in their shared visible area.

    ratio = depth of t's point in the photo camera / the photo's depth there. The scale s is the local mode of the
    ratios reached from s = 1: s = median of the ratios within a factor (1 + hidden_rel) of s, iterated (a median
    shift). An occluded mode far behind and generated clutter in front stay outside the window; a real scale beyond the
    window is climbed step by step. (A plain median over "not hidden behind" drifts low on generated frames, whose
    ratios spread widely, and the reverse direction is unusable: generated sky depth follows the camera and puts the
    photo's background in front of t's; both checked on t2 004-010.) The shared visible area = ratios <= s x (1 +
    hidden_rel) (in view and not hidden behind the photo's surface); its median ratio and p95 |log ratio| are reported
    with its share of t's confident pixels (None when it is < min_overlap)."""
    min_overlap = PIX["min_overlap"] if min_overlap is None else min_overlap
    r, n = _ratios(t, photo)
    none = {"shared": 0.0, "scale": None, "median_ratio": None, "p95_abs_log": None}
    if len(r) < 50:
        return none
    lr = np.log(np.maximum(r, 1e-9))
    win = math.log(1 + PIX["hidden_rel"])
    ls = 0.0
    for _ in range(iters):
        k = lr[np.abs(lr - ls) <= win]
        if len(k) < 50:
            return none
        ls_new = float(np.median(k))
        if abs(ls_new - ls) < 1e-4:
            break
        ls = ls_new
    vis = lr <= ls + win
    shared = float(vis.sum() / max(n, 1))
    if shared < min_overlap or vis.sum() < 50:
        return dict(none, shared=round(shared, 4))
    return {"shared": round(shared, 4), "scale": round(math.exp(ls), 4),
            "median_ratio": round(float(np.exp(np.median(lr[vis]))), 4),
            "p95_abs_log": round(float(np.percentile(np.abs(lr[vis]), 95)), 4)}


# --- verdicts -------------------------------------------------------------------------------------------------------
def load_thresholds(path=None, profile="narrow"):
    """Metric thresholds of a profile ("narrow": HFOV <= wide_hfov_deg, like t2; "wide": like mexica's 144 deg)."""
    p = pathlib.Path(path) if path else THRESH_FILE
    if p.exists():
        doc = json.loads(p.read_text(encoding="utf-8"))
        return doc["profiles"][profile]["metrics"] if "profiles" in doc else doc["metrics"]
    return DEFAULT_THRESHOLDS


def profile_of(frames):
    hf = sorted(f.hfov for f in frames)
    return "wide" if hf and hf[len(hf) // 2] > PIX["wide_hfov_deg"] else "narrow"


def level(value, t):
    if value is None:
        return "n/a"
    if t["bad"] == "low":
        return "fail" if value < t["fail"] else "warn" if value < t["warn"] else "pass"
    return "fail" if value > t["fail"] else "warn" if value > t["warn"] else "pass"


def verdicts(scores, th, checked=True):
    """Detector -> pass / warn / fail; pairs without mutual overlap >= verdict_overlap get the copy verdict only."""
    out = {}
    for det, ms in DETECTORS.items():
        lv = [level(scores.get(m), th[m]) for m in ms if m in scores] if (checked or det == "copy") else []
        out[det] = max(lv, key=lambda s: RANK[s]) if lv else "n/a"
    return out


def load_geometry(profile="narrow", path=None):
    """The geometry check of one-sided pairs: {"min_overlap", "metrics": {metric: warn, fail, bad, max_turn_deg}} of a
    profile; None when it is not calibrated."""
    p = pathlib.Path(path) if path else GEO_FILE
    if not p.exists():
        return None
    doc = json.loads(p.read_text(encoding="utf-8"))
    ms = {m: t for m, t in doc["profiles"].get(profile, {}).get("metrics", {}).items() if t["max_turn_deg"] > 0}
    return {"min_overlap": doc["min_overlap"], "metrics": ms} if ms else None


def geometry_scores(rec, geo):
    """The geometry check of a pair without a full check -> (scores, the source frames of the tested directions) or None.
    Tested directions: own overlap >= geo["min_overlap"]; metrics: those calibrated at the pair's turn."""
    if not geo or rec["checked"]:
        return None
    dirs = [d for d in rec.get("directions", []) if d["overlap"] >= geo["min_overlap"]]
    ms = [m for m, t in geo["metrics"].items() if rec["rot_deg"] <= t["max_turn_deg"]]
    if not dirs or not ms:
        return None
    return {m: max(d[m] for d in dirs) for m in ms}, [d["src"] for d in dirs]


def judge_pair(rec, th, geo=None):
    """Adds verdicts, verdict and badness to a pair record; with ``geo`` also the geometry check of a one-sided pair
    (rec["geometry"]), whose fail counts and whose pass proves nothing."""
    v = verdicts(rec["scores"], th, rec["checked"])
    b = badness(rec["scores"], th, rec["checked"])
    got = geometry_scores(rec, geo)
    if got:
        sc, tested = got
        rec["geometry"] = {"scores": sc, "tested": tested}
        v.update({det: level(sc[m], geo["metrics"][m]) for det, m in GEO_DETECTORS.items() if m in sc})
        b = max(b, badness(sc, geo["metrics"]))
    rec["verdicts"], rec["verdict"], rec["badness"] = v, worst(v.values()), round(b, 3)
    return rec


def badness(scores, th, checked=True):
    """Largest value / fail threshold over the metrics (ssim: (1 - v) / (1 - fail))."""
    b = 0.0
    for m, v in scores.items():
        if v is None or m not in th or (not checked and m != "copy_score"):
            continue
        t = th[m]
        b = max(b, (1 - v) / max(1 - t["fail"], 1e-9) if t["bad"] == "low" else v / max(t["fail"], 1e-9))
    return b


def worst(levels):
    lv = [x for x in levels if x != "n/a"]
    return max(lv, key=lambda s: RANK[s]) if lv else "n/a"


def frame_verdict(levels, compared):
    """The verdict of a frame with ``compared`` full pairs: a found defect fails it; without a full pair it is
    unchecked, whatever the rest says."""
    v = worst(levels)
    return v if v == "fail" or (compared and v != "n/a") else "pass" if compared else "unchecked"


# --- pictures -------------------------------------------------------------------------------------------------------
def _hot(t):
    t = np.clip(t, 0, 1)
    return np.stack((np.clip(3 * t, 0, 1), np.clip(3 * t - 1, 0, 1), np.clip(3 * t - 2, 0, 1)), -1)


def _panel(f, maps, mode):
    img = f.rgb.copy()
    if mode == "img":
        if maps is not None:
            for key, colr in (("dbl", (1.0, 0.9, 0.0)), ("new", (1.0, 0.1, 0.1))):
                m = maps[key]
                img[m] = 0.45 * img[m] + 0.55 * np.array(colr, np.float32)
        return img
    base = 0.25 * img.mean(axis=2, keepdims=True).repeat(3, 2)
    if maps is None:
        return base
    val = np.abs(maps["rel"]) / 0.5 if mode == "depth" else maps["col"] / 0.3
    ok = np.isfinite(val)
    base[ok] = _hot(val[ok])
    return base


def pair_picture(a, b, maps, rec, path, verdict):
    cells = [(_panel(a, maps["a"], "img"), f"{a.name} (regions red=new, yellow=doubled)"),
             (_panel(b, maps["b"], "img"), f"{b.name}"),
             (_panel(a, maps["a"], "depth"), "depth disagreement |rel| 0..50 %"),
             (_panel(b, maps["b"], "depth"), "depth disagreement |rel| 0..50 %"),
             (_panel(a, maps["a"], "col"), "colour difference 0..0.3"),
             (_panel(b, maps["b"], "col"), "colour difference 0..0.3")]
    h = max(c[0].shape[0] for c in cells)
    w = max(c[0].shape[1] for c in cells)
    lab = 16
    canvas = Image.new("RGB", (2 * w, 3 * (h + lab) + 34), (20, 20, 20))
    dr = ImageDraw.Draw(canvas)
    sc = rec["scores"]
    dr.text((4, 2), f"{a.name} x {b.name}: {verdict}", fill=(255, 255, 255))
    dr.text((4, 17), "  ".join(f"{k} {v}" for k, v in sc.items()), fill=(200, 200, 200))
    for i, (arr, txt) in enumerate(cells):
        x, y = (i % 2) * w, 34 + (i // 2) * (h + lab)
        canvas.paste(Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8)), (x, y + lab))
        dr.text((x + 3, y + 2), txt, fill=(230, 230, 230))
        if i < 2:                                   # region boxes on the two image panels
            fr_ = a if i == 0 else b
            fh, fw = fr_.depth.shape
            for r in rec.get("regions", []):
                if r["frame"] != fr_.name:
                    continue
                x0, y0, x1, y1 = r["bbox_xyxy_frac"]
                dr.rectangle((x + x0 * fw, y + lab + y0 * fh, x + x1 * fw - 1, y + lab + y1 * fh - 1),
                             outline=(255, 40, 40) if r["kind"] == "new_object" else (255, 220, 0))
    pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
    canvas.save(path)


# --- run ------------------------------------------------------------------------------------------------------------
def _safe(name):
    return name.replace("/", "_").replace("\\", "_")


def run(frames, earlier=(), out=None, pics=8, thresholds=None, log=print, multiview=True, geometry=True):
    """All pairs among ``frames`` and between ``frames`` and ``earlier`` -> result dict (written to out).
    ``geometry`` False: no geometry check of one-sided pairs (the rule before P0e; also with a thresholds dict)."""
    profile = profile_of(frames)
    th = load_thresholds(thresholds, profile) if not isinstance(thresholds, dict) else thresholds
    geo = load_geometry(profile) if geometry and not isinstance(thresholds, dict) else None
    t0 = time.perf_counter()
    cand = [(a, b) for i, a in enumerate(frames) for b in frames[i + 1:]] + [(e, f) for f in frames for e in earlier]
    pairs = []
    for a, b in cand:
        ov = max(quick_overlap(a, b), quick_overlap(b, a))
        if ov >= PIX["min_overlap"] * 0.5:
            rec, _ = check_pair(a, b)
        else:                                   # no overlap: copies only
            sdir = _ncc(a.small, b.small) if a.small.shape == b.small.shape else 0.0
            rec = {"a": a.name, "b": b.name, "overlap_ab": round(ov, 3), "overlap_ba": None,
                   "rot_deg": round(rot_deg(a.R, b.R), 2), "dist": round(float(np.linalg.norm(a.p - b.p)), 3),
                   "overlapping": False, "checked": False, "ncc_direct": round(sdir, 3), "ncc_warp": None,
                   "motion": None, "scores": {"copy_score": round(sdir, 4) if sdir >= PIX["copy_sdir_min"] else 0.0},
                   "regions": []}
        pairs.append(judge_pair(rec, th, geo))
    pairs.sort(key=lambda r: -r["badness"])
    by_name = {f.name: f for f in list(frames) + list(earlier)}
    # L1: per pixel of each frame under test, the number of other frames that agree (forward-backward)
    counts = {f.name: {k: np.zeros(f.depth.shape, np.int16) for k in MV_SETTINGS} for f in frames}
    nbrs = collections.Counter()
    if multiview:
        for rec in pairs:
            if not rec["overlapping"]:
                continue
            for x, y in ((rec["a"], rec["b"]), (rec["b"], rec["a"])):
                if x in counts:
                    nbrs[x] += 1
                    for k, m in fb_agree(by_name[x], by_name[y]).items():
                        counts[x][k] += m
    fr = []
    for f in frames:
        mine = [p for p in pairs if f.name in (p["a"], p["b"])]
        v = {det: worst(p["verdicts"][det] for p in mine) for det in DETECTORS}
        regs = [r for p in mine for r in p["regions"] if r["frame"] == f.name]
        chk = [p for p in mine if p["checked"]]
        fr.append({"frame": f.name, "pairs": len(mine), "overlapping_pairs": sum(p["overlapping"] for p in mine),
                   "checked_pairs": len(chk), "geometry_pairs": sum("geometry" in p for p in mine), "verdicts": v,
                   "verdict": frame_verdict(v.values(), len(chk)),
                   "worst_pair": (lambda m: [m["a"], m["b"], m["badness"]])(max(mine, key=lambda p: p["badness"]))
                   if mine else None,
                   "max_scores": {m: (max((p["scores"].get(m) for p in chk if p["scores"].get(m) is not None),
                                          default=None) if th[m]["bad"] == "high" else
                                      min((p["scores"].get(m) for p in chk if p["scores"].get(m) is not None),
                                          default=None)) for m in th},
                   "regions": {"new_object": sum(r["kind"] == "new_object" for r in regs),
                               "doubled": sum(r["kind"] == "doubled" for r in regs)}})
        if multiview:
            nv = max(int(f.valid.sum()), 1)
            fr[-1]["multiview"] = {"overlapping_frames": nbrs[f.name], **{
                k: {"ge1": round(float(((c >= 1) & f.valid).sum() / nv), 4),
                    f"ge{MV_MIN_OTHERS}": round(float(((c >= MV_MIN_OTHERS) & f.valid).sum() / nv), 4)}
                for k, c in counts[f.name].items()}}
    pics_done = []
    if out is not None:
        out = pathlib.Path(out)
        for rec in pairs[:pics] if pics else []:
            if not rec["overlapping"]:
                continue
            a, b = by_name[rec["a"]], by_name[rec["b"]]
            _, maps = check_pair(a, b, keep_maps=True)
            p = out / "pairs" / f"{_safe(a.name)}__{_safe(b.name)}.png"
            pair_picture(a, b, maps, rec, p, rec["verdict"])
            rec["picture"] = str(p.relative_to(out)).replace("\\", "/")
            pics_done.append(rec["picture"])
    for rec in pairs:
        for r in rec["regions"]:
            r.pop("_idx", None)
    result = {"date": time.strftime("%Y-%m-%d"), "params": PIX, "profile": profile, "thresholds": th, "geometry": geo,
              "frames_checked": [f.name for f in frames], "earlier": [f.name for f in earlier],
              "n_pairs": len(pairs), "n_overlapping": sum(p["overlapping"] for p in pairs),
              "unchecked": [f["frame"] for f in fr if f["verdict"] == "unchecked"],
              "verdict": worst(f["verdict"] for f in fr), "frames": fr, "pairs": pairs,
              "seconds": round(time.perf_counter() - t0, 1)}
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        (out / "gen_checks.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
        log(f"gen_checks: {len(frames)} frames (+{len(earlier)} earlier), {len(pairs)} pairs, "
            f"{result['n_overlapping']} overlapping, verdict {result['verdict']}, {len(result['unchecked'])} "
            f"unchecked, {len(pics_done)} pictures, "
            f"{result['seconds']} s -> {out / 'gen_checks.json'}")
    return result


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("frames", help="folder spec PATH or PATH@SEL of the frames under test")
    ap.add_argument("--earlier", nargs="*", default=[], help="folder specs of earlier (accepted) frames")
    ap.add_argument("--out", required=True)
    ap.add_argument("--width", type=int, default=320)
    ap.add_argument("--pics", type=int, default=8)
    ap.add_argument("--thresholds")
    a = ap.parse_args(argv)
    frames = load_frames(a.frames, a.width)
    earlier = [f for s in a.earlier for f in load_frames(s, a.width, earlier=True)]
    res = run(frames, earlier, a.out, a.pics, a.thresholds)
    return 0 if res["verdict"] != "fail" else 1


if __name__ == "__main__":
    sys.exit(main())
