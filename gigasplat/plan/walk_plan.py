"""Walk plan (lane walk-plan, docs/wip/walk-plan.md): the world planned along the maintainer's own walk.

He walks the path he wants most detailed in the World Labs web app (step, generate, step again; several lines to the
places that need more). ``WalkMould`` is the viewer planner (``viewer_plan.ViewerMould``) with one change of input:
its candidate stations stand on his lines instead of the whole walk lattice.

- Lines: one or more walks, each a list of camera positions in the planner frame, in walk order (``walks``).
  ``walk_lines`` splits one web walk into lines at its branch points (a step that starts from an earlier frame).
- Stations: the lines are sampled every ``SAMPLE_M``; foot variant at ``cam_height`` over the ground under the line
  (the viewer zone, else the first surface under his camera); drone variant adds ``walk_tiers_m`` (3, 12, 48 m) over
  the same ground and the viewer-zone goal ring (``goal_ring``, direct). Spacing: one Poisson sample per tier,
  outward by geodesic distance, radius r_i = s0 / w_i ** ``walk_weight_power`` (w = how densely he walked there:
  his cameras within ``walk_weight_r`` of the sample, mean 1, clipped to [1/3, 3] x s0); s0 is set so each tier has
  ``walk_station_factor`` x (max_views - 1) / node_views_max candidate stations, so the plan fits the cap with room
  for the gain choice. ``b`` = 2 r (the planner's 0.5 b station rule = the line spacing).
- Views: as the planner does (bands outward, gain over the whole sphere, the Y3 window, Z4 / Z5, pruning to
  ``max_views``, Z14 packing, copy check). The frontier fallback is off (its stations leave his lines); in the drone
  variant the 0.5 b rule and Z1 heaps count stations of the same tier only (the tiers stack by design).
- His frames (``walk_frames``: id, c2w, fov) and ``walk_context``: "poses" (default) uses his poses only; "frames"
  puts his frames first in every request's context (most overlapping, up to ``request_context_max``) and the copy
  check runs against them. Both modes report how many kept targets would copy one of his frames (``copy_vs_his``).
- Reach (N1b W1, ``walk_reach``): "walk" (default) seeds the geodesic field at the photo and along his walk (his
  cameras and his segments free of voxels; drone at his heights, foot at eye height under them), so every place he
  walked is reachable; "photo" = the field from the photo only (N1).
"""
from __future__ import annotations

import copy
import json
import math
import pathlib

import numpy as np

from gigasplat.plan import mould_plan as mp
from gigasplat.plan import photogrammetry as pg
from gigasplat.plan import tree_plan as tp
from gigasplat.plan.tree_order import band_of, geo_field, los_free
from gigasplat.plan.viewer_plan import ViewerMould, copy_flags

SAMPLE_M = 0.5              # line sampling step (m)
CLIP = 3.0                  # station radius within [s0 / CLIP, s0 * CLIP]
WALK_DEFAULTS = {"walk_variant": None, "walks": None, "walk_frames": None, "walk_tiers_m": [3.0, 12.0, 48.0],
                 "walk_station_factor": 2.0, "walk_weight_power": 1.0, "walk_weight_r": 0.0,
                 "walk_context": "poses", "walk_ring": True, "walk_reach": "walk"}


# ---------------------------------------------------------------- his web walk -> the planner frame
def rub_to_plan(frame_fix) -> np.ndarray:
    """Atlas "rub" world (= the raw PLY frame, S17 G2) -> the planner's corrected frame: frame_fix @ (x, z, -y).
    The same chain as ``growth_tree_show.ply_to_tree_frame`` (PLY flip, then Y-up -> Z-up) under the scene's
    frame_fix (SH2: his frame 000 lands on the planner's photo pose at 0 mm)."""
    from gigasplat.blender.axes import to_blender

    ff = np.asarray(frame_fix, np.float64)[:3, :3]
    return ff @ (np.asarray(to_blender(np.eye(3)), np.float64).T @ np.diag([1.0, -1.0, -1.0]))


def quat_xyzw(q) -> np.ndarray:
    x, y, z, w = np.asarray(q, np.float64) / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def load_atlas_walk(cameras_json, frame_fix) -> list:
    """web-import ``cameras.json`` (Atlas frames, rub, quaternion x y z w; frame 0 = the posed photo) -> frames in
    the planner frame: [{"id", "c2w" (4x4, rub columns), "fov" (deg), "position"}] in file (creation) order."""
    frames = json.loads(pathlib.Path(cameras_json).read_text(encoding="utf-8"))["frames"]
    M = rub_to_plan(frame_fix)
    out = []
    for n, f in enumerate(frames):
        e, k = f["camera"]["extrinsics"], f["camera"]["intrinsics"]
        if e.get("coordinateSystem", "rub") != "rub":
            raise ValueError(f"frame {n}: coordinate system {e.get('coordinateSystem')}")
        c2w = np.eye(4)
        c2w[:3, :3] = M @ quat_xyzw(e["quaternion"])
        c2w[:3, 3] = M @ np.asarray(e["position"], np.float64)
        out.append({"id": n, "c2w": c2w, "fov": math.degrees(2 * math.atan(k["width"] / 2 / k["fx"])),
                    "position": c2w[:3, 3].copy()})
    return out


def walk_lines(P) -> list:
    """One web walk (positions in creation order) -> lines (lists of indices). Each step starts from the nearest
    earlier camera (the web app steps from the current view); a step whose start is not the previous camera opens
    a new line from that start (a branch)."""
    P = np.asarray(P, np.float64)
    if len(P) == 0:
        return []
    lines, cur = [], [0]
    for i in range(1, len(P)):
        j = int(np.argmin(np.linalg.norm(P[:i] - P[i], axis=1)))
        if j == cur[-1]:
            cur.append(i)
        else:
            lines.append(cur)
            cur = [j, i]
    lines.append(cur)
    return lines


def walk_settings(frames, lines=None, variant="foot") -> dict:
    """Settings for ``tp.plan`` from his frames: walks (positions per line) and walk_frames (generated frames, not
    the photo, for the context modes and the copy report)."""
    P = np.array([f["position"] for f in frames])
    lines = walk_lines(P) if lines is None else lines
    return {"walk_variant": variant, "walks": [P[ln].round(4).tolist() for ln in lines],
            "walk_frames": [{"id": int(f["id"]), "c2w": np.round(f["c2w"], 7).tolist(), "fov": round(float(f["fov"]), 4)}
                            for f in frames if int(f["id"]) != 0]}


def _poisson(P, r, order):
    acc, ar, keep = np.zeros((len(P), 3)), np.zeros(len(P)), []
    na = 0
    for i in order:
        if na and (np.linalg.norm(acc[:na] - P[i], axis=1) < np.minimum(r[i], ar[:na])).any():
            continue
        acc[na], ar[na] = P[i], r[i]
        na += 1
        keep.append(i)
    return np.asarray(keep, np.int64)


def _q(a):
    a = np.asarray(a, np.float64)
    a = a[np.isfinite(a)]
    return [round(float(x), 2) for x in np.percentile(a, [10, 50, 90])] if len(a) else None


# ---------------------------------------------------------------- N1d W9: "all directions" as a metric
def path_stations(lines, step=2.0) -> np.ndarray:
    """Points every ``step`` m along each of his lines (his camera heights interpolated) and each line's end."""
    out = []
    for L in lines:
        L = np.asarray(L, np.float64).reshape(-1, 3)
        if len(L) < 2:
            out.append(L)
            continue
        sl = np.linalg.norm(np.diff(L, axis=0), axis=1)
        ca = np.r_[0.0, np.cumsum(sl)]
        a = np.r_[np.arange(0.0, ca[-1], step), ca[-1]]
        out.append(np.stack([np.interp(a, ca, L[:, i]) for i in range(3)], axis=1))
    return np.concatenate(out) if out else np.zeros((0, 3))


def direction_cover(stations, views, near=4.0, elev=60.0, ndir=4000) -> dict:
    """N1d W9: per station, the share of the view sphere between -``elev`` and +``elev`` deg elevation (directions
    of ``tp.fib_dirs``, the planner's candidate sphere; uniform in solid angle) that falls inside the frustum of a
    view whose camera stands within ``near`` m (directions from the view's own camera). ``views``: [{"c2w" 4x4 (rub
    columns, forward -z), "fov_h", "fov_v"} deg]. -> {"stations", "mean", "min", "worst" [[i, xyz, share]] x 3,
    "shares"}"""
    S = np.asarray(stations, np.float64).reshape(-1, 3)
    D = tp.fib_dirs(int(ndir))
    D = D[np.abs(D[:, 2]) <= math.sin(math.radians(elev)) + 1e-12]
    C = [np.asarray(v["c2w"], np.float64) for v in views]
    O = np.array([c[:3, 3] for c in C]).reshape(-1, 3)
    sh = np.zeros(len(S))
    for i, p in enumerate(S):
        cov = np.zeros(len(D), bool)
        for j in np.flatnonzero(np.linalg.norm(O - p, axis=1) <= near) if len(O) else []:
            dc = D @ C[j][:3, :3]
            f = -dc[:, 2]
            hh, hv = math.radians(float(views[j]["fov_h"])) / 2, math.radians(float(views[j]["fov_v"])) / 2
            cov |= (f > 1e-9) & (np.abs(np.arctan2(dc[:, 0], f)) <= hh) & (np.abs(np.arctan2(dc[:, 1], f)) <= hv)
        sh[i] = cov.mean()
    w = np.argsort(sh, kind="stable")[:3]
    return {"stations": int(len(S)), "near_m": near, "elev_deg": elev, "dirs": int(len(D)),
            "mean": round(float(sh.mean()), 4) if len(S) else None, "min": round(float(sh.min()), 4) if len(S) else None,
            "worst": [[int(i), np.round(S[i], 2).tolist(), round(float(sh[i]), 4)] for i in w],
            "shares": np.round(sh, 4).tolist()}


# ---------------------------------------------------------------- the planner
class WalkMould(ViewerMould):
    def __init__(self, grid, S):
        super().__init__(grid, S)
        self.variant = str(S.get("walk_variant") or "foot").strip().lower()
        if self.variant not in ("foot", "drone"):
            raise ValueError(f"walk_variant {self.variant!r}: foot or drone")
        self.lines = [np.asarray(ln, np.float64).reshape(-1, 3) for ln in (S.get("walks") or []) if len(ln)]
        if not self.lines:
            raise ValueError("walk plan: no walks")
        self.ctx_mode = str(S.get("walk_context") or "poses").strip().lower()
        if self.ctx_mode not in ("poses", "frames"):
            raise ValueError(f"walk_context {self.ctx_mode!r}: poses or frames")
        self.reach = str(S.get("walk_reach") or "walk").strip().lower()
        if self.reach not in ("walk", "photo"):
            raise ValueError(f"walk_reach {self.reach!r}: walk or photo")
        # N1d: "ground" (eye height / tiers over the ground under his line) or "his" (tier 0 at his own camera
        # height along the line, ``walk_tiers_m`` over it; «тест 2»: his foot path 1.1-5.5 m over the ground)
        self.height_mode = str(S.get("walk_height") or "ground").strip().lower()
        if self.height_mode not in ("ground", "his"):
            raise ValueError(f"walk_height {self.height_mode!r}: ground or his")
        self.z8 = False                               # the frontier fallback's stations leave his lines
        if self.variant == "drone":
            self.z1 = False                           # the tiers stack over his line by design
            self.ring_on = bool(S.get("walk_ring", True))
            self.chain_info["goal_ring"] = self.ring_on
        self._his = None
        self.walk_info = {"variant": self.variant, "context": self.ctx_mode, "lines": len(self.lines)}

    # ---- stations along his lines
    def grow_steps(self, st, pitch, hfov, D_photo):
        """No trunk steps: they stand inside the photo frustum, off his lines; his walk is the way out of the photo
        (the photo station's own views, Z2b, stay)."""
        self.walk_info["trunk_steps"] = "off (his line leaves the photo)"

    def candidates(self, trunk_pos, trunk_fov):
        self.trunk_T = int(self.gen_cnt)
        S, g = self.S, self.g
        if not S.get("fov_deg"):
            self.resolve_fov(trunk_fov)
        Q, lid, arc, sfree, cam = [], [], [], [], []
        seen = np.zeros((0, 3))                       # W1: arc length along his walk from the photo, per camera
        seen_arc = np.zeros(0)
        nseg = nfree = 0
        for k, L in enumerate(self.lines):
            if len(seen):
                j = int(np.argmin(np.linalg.norm(seen - L[0], axis=1)))
                a0 = float(seen_arc[j] + np.linalg.norm(seen[j] - L[0]))
            else:
                a0 = float(np.linalg.norm(L[0] - trunk_pos))
            sl = np.linalg.norm(np.diff(L, axis=0), axis=1)
            ca = a0 + np.r_[0.0, np.cumsum(sl)]
            fr = los_free(g, L[:-1], L[1:]) if len(L) > 1 else np.zeros(0, bool)
            nseg, nfree = nseg + len(fr), nfree + int(np.sum(fr))
            for s, (a, b) in enumerate(zip(L[:-1], L[1:])):
                n = max(1, int(math.ceil(sl[s] / SAMPLE_M)))
                t = np.arange(n) / n
                Q.append(a + t[:, None] * (b - a))
                lid += [k] * n
                arc.append(ca[s] + t * sl[s])
                sfree += [bool(fr[s])] * n
                cam += [True] + [False] * (n - 1)
            Q.append(L[-1:])
            lid.append(k)
            arc.append(ca[-1:])
            sfree.append(False)
            cam.append(True)
            seen, seen_arc = np.r_[seen, L], np.r_[seen_arc, ca]
        Q, lid, arc = np.concatenate(Q), np.asarray(lid), np.concatenate(arc)
        sfree, cam = np.asarray(sfree, bool), np.asarray(cam, bool)
        V = np.concatenate(self.lines)
        steps = np.concatenate([np.linalg.norm(np.diff(L, axis=0), axis=1) for L in self.lines if len(L) > 1] or
                               [np.zeros(0)])
        r_w = float(S.get("walk_weight_r") or 0.0) or (2.0 * float(np.median(steps)) if len(steps) else 10.0)
        cnt = np.array([(np.linalg.norm(V - q, axis=1) < r_w).sum() for q in Q], np.float64)
        w = cnt / max(cnt.mean(), 1e-9)
        # the ground under his line: the viewer zone (else the walk map), else the first surface under his camera
        gz = g.walk_at(Q)
        src = np.where(np.isfinite(gz), 0, 1)
        gb = g.ground_below(Q)
        gz = np.where(np.isfinite(gz), gz, gb)
        self.walk_info["reach"] = {"mode": self.reach, "segments": nseg, "segments_free": nfree}
        if self.reach == "walk":
            self.walk_reach(Q, gz, arc, cam, sfree, trunk_pos)
        his_h = self.height_mode == "his"
        tiers = [float(h) for h in S.get("walk_tiers_m") or []] if self.variant == "drone" else []
        heights = [0.0] + tiers if his_h else [float(S["cam_height"])] + tiers
        cap = max(1, int(S.get("max_views") or 33) - 1)
        n_t = max(1, int(round(float(S.get("walk_station_factor") or 2.0) * cap / max(1, int(S["node_views_max"])))))
        pw = float(S.get("walk_weight_power") if S.get("walk_weight_power") is not None else 1.0)
        deep = tp.fov_for_depth(S["fov_schedule"], 99, trunk_fov)
        out = {k: [] for k in ("pos", "tier", "geo", "r", "w", "hag", "D", "line")}
        info = {"samples": int(len(Q)), "length_m": round(float(sum(steps)) if len(steps) else 0.0, 1),
                "weight_r_m": round(r_w, 2), "weight_p10_50_90": _q(w), "ground_from_zone": int((src == 0).sum()),
                "ground_below_camera": int(((src == 1) & np.isfinite(gb)).sum()), "no_ground": int((~np.isfinite(gz)).sum()),
                "drop_below_line_m": _q(Q[:, 2] - gz), "target_per_tier": n_t, "tiers": []}
        s_ref = None
        for t, h in enumerate(heights):
            ok = np.isfinite(gz)
            P, wt, li, q0 = np.c_[Q[ok, :2], (Q[ok, 2] if his_h else gz[ok]) + h], w[ok], lid[ok], int(ok.sum())
            G = gz[ok]
            T = np.full(len(P), t, np.int64)
            k = self.valid(P)
            P, T, wt, li, G = P[k], T[k], wt[k], li[k], G[k]
            k = self.node_ok(P, T)
            P, T, wt, li, G = P[k], T[k], wt[k], li[k], G[k]
            geo = self.field.at(P)
            hi_ = ~np.isfinite(geo) & ((T > 0) | his_h)   # high tiers above the geodesic field: the band of the eye
            if hi_.any():                              # point under them (the same place on his line)
                E = P[hi_].copy()
                E[:, 2] = G[hi_] + float(S["cam_height"])
                geo[hi_] = self.field.at(E)
            k = np.isfinite(geo) & (np.linalg.norm(P - trunk_pos, axis=1) > 0.25)
            ti = {"tier": t, "height_m": h, "with_ground": q0, "valid": int(len(P)), "reachable": int(k.sum())}
            P, T, wt, li, geo = P[k], T[k], wt[k], li[k], geo[k]
            if not len(P):
                info["tiers"].append(dict(ti, stations=0))
                continue
            order = np.argsort(geo, kind="stable")
            rel = np.clip(1.0 / np.maximum(wt, 1e-6) ** pw, 1.0 / CLIP, CLIP)
            lo, hi = 0.05, max(1.0, float(np.ptp(P, axis=0).max()) * 2.0)
            for _ in range(30):                       # s0: the largest radius that still gives n_t stations
                mid = math.sqrt(lo * hi)
                if len(_poisson(P, mid * rel, order)) >= n_t:
                    lo = mid
                else:
                    hi = mid
            if lo <= 0.05 + 1e-9 and s_ref:            # too few points for n_t: the eye tier's spacing
                lo = s_ref
            s_ref = s_ref or lo
            keep = _poisson(P, lo * rel, order)
            hag = P[keep, 2] - g.walk_at(P[keep])
            out["pos"].append(P[keep])
            out["tier"].append(T[keep])
            out["geo"].append(geo[keep])
            out["r"].append(lo * rel[keep])
            out["w"].append(wt[keep])
            out["hag"].append(hag)
            out["D"].append(self.station_depth(P[keep], hag))
            out["line"].append(li[keep])
            info["tiers"].append(dict(ti, stations=int(len(keep)), s0_m=round(lo, 3)))
        if not out["pos"]:
            raise ValueError("walk plan: no station on his lines passed the planner's station tests")
        C = {k: np.concatenate(v) for k, v in out.items()}
        T = C["tier"]
        b0 = pg.spacing(C["D"], deep)
        self.band_w = float(np.median(b0[T == 0])) if (T == 0).any() else float(np.median(b0))
        C["band"] = (np.floor(C["geo"] / self.band_w) + 1).astype(np.int64)
        C["fov"] = np.where(T > 0, S["fov_up"] or S["fov_deg"], S["fov_deg"]).astype(np.float64)
        C["b"] = 2.0 * C["r"]
        # the planner's own keys only (the ring's chain_station extends every key of C); his weight and line apart
        self.walk_extra = {k: C.pop(k) for k in ("r", "w", "line")}
        self.cinfo = {"stations": int(len(T)), "per_tier": {int(t): int((T == t).sum()) for t in np.unique(T)},
                      "band_m": round(self.band_w, 3), "walk": True}
        info["stations"] = int(len(T))
        self.walk_info.update(info)
        return C

    # ---- N1b W1: reach follows his walk
    def walk_reach(self, Q, gz, arc, cam, sfree, trunk_pos):
        """The geodesic field seeded at the photo and along his walk (replaces the photo-only field). Seeds: his
        cameras and the samples of his segments that are free of voxels, each at its arc length along his walk from
        the photo. Drone: at his position (a point above the field's band drops straight down to the band top when
        that vertical path is free); foot: at eye height over the ground under the sample when the vertical path from
        his line down to it is free. Columns under his line without walk map take the ground under it, so the band
        holds the seeds there."""
        g, S = self.g, self.S
        c, cs = g.cell, g.cell * g.vox
        ok = (cam | sfree) & np.isfinite(gz)
        E = np.c_[Q[:, :2], gz + float(S["cam_height"])]
        if self.variant == "drone" or self.height_mode == "his":
            E[:, 2] = np.minimum(Q[:, 2], gz + band_of(S)[1] - 0.75 * cs)
        idx = np.flatnonzero(ok)
        mv = np.abs(E[idx, 2] - Q[idx, 2]) > 1e-6
        vfree = np.ones(len(idx), bool)
        if mv.any():
            vfree[mv] = los_free(g, Q[idx[mv]], E[idx[mv]])
        idx = idx[vfree]
        d0 = arc[idx] + np.linalg.norm(E[idx] - Q[idx], axis=1)
        g2 = copy.copy(g)
        g2.walk = np.array(g.walk, copy=True)
        nw = np.flatnonzero(np.isfinite(gz) & ~np.isfinite(g.walk_at(Q)))
        ci = np.floor((Q[nw, :2] - np.asarray(g.origin[:2])) / cs).astype(np.int64) * c + c // 2
        k = (ci >= 0).all(1) & (ci[:, 0] < g.walk.shape[0]) & (ci[:, 1] < g.walk.shape[1])
        nw, ci = nw[k], ci[k]
        k = ~np.isfinite(g2.walk[ci[:, 0], ci[:, 1]])
        g2.walk[ci[k, 0], ci[k, 1]] = gz[nw[k]]
        self.field = geo_field(g2, np.asarray(trunk_pos, np.float64), S, seeds=(E[idx], d0))
        self.walk_info["reach"].update(seed_points=int(ok.sum()), vertical_blocked=int((~vfree).sum()),
                                       seeds=int(len(idx)), seeds_in_band=self.field.info.get("seeds_in_band", 0),
                                       walk_columns_added=int(k.sum()),
                                       reached_cells=self.field.info["reached_cells"])

    # ---- drone: the 0.5 b rule and Z1 within a tier
    def spacing_at(self, p, b, band, gen=None, tier=0, ring_rule=True):
        if self.variant != "drone":
            return super().spacing_at(p, b, band, gen, tier=tier, ring_rule=ring_rule)
        if not self.z_ok(p, b, tier, gen):
            return False
        ns = [n for n in self.nodes if n.get("b") is not None]
        if not ns:
            return True
        p = np.asarray(p, np.float64)
        Q = np.array([n["pos"] for n in ns], np.float64)
        bb = 0.5 * (np.array([n["b"] for n in ns]) + b)
        same = np.array([int(n.get("tier", 0)) == int(tier) for n in ns])
        rg = np.array([n["ring"] for n in ns])
        g0 = np.array([n.get("g0") or 0 for n in ns])
        wall = np.array([bool(n.get("behind_wall")) for n in ns])
        d = np.linalg.norm(Q - p, axis=1)
        if ((d < mp.NN_MIN * bb) & same).any():       # Y2 within the tier
            return False
        far = (d < np.maximum(bb, self.band_w or 0.0)) & (rg < band - 1) & ~wall & bool(ring_rule)
        if gen is not None:
            far |= (d < bb) & (self.phase(g0) <= self.phase(gen) - mp.F1_GAP)
        close = np.flatnonzero(far)
        if not len(close):
            return True
        return not los_free(self.g, np.repeat(p[None], len(close), 0), Q[close]).any()

    # ---- his frames: context ("frames") and the copy report
    def his_views(self):
        if self._his is None:
            fr = self.S.get("walk_frames") or []
            self._his = []
            if fr:
                O = [np.asarray(f["c2w"], np.float64)[:3, 3] for f in fr]
                R = [np.asarray(f["c2w"], np.float64)[:3, :3] for f in fr]
                A = self.cast_rays(O, R, [float(f["fov"]) for f in fr], tp.RAYS_W, tp.RAYS_H)
                for i, f in enumerate(fr):
                    c = np.asarray(A["c4"][i])
                    hu, hc = np.unique(c[c >= 0], return_counts=True)
                    fw = -R[i][:, 2]
                    dm = float(A["dmed"][i]) if "dmed" in A and np.isfinite(A["dmed"][i]) else None
                    self._his.append({"node": {"id": "his", "pos": O[i], "views": []}, "dir": f"{int(f['id']):03d}",
                                      "yaw": tp.heading_of(fw), "pitch": math.degrees(math.asin(float(np.clip(fw[2], -1, 1)))),
                                      "o": O[i], "photo": False, "hu4": hu, "hcnt4": hc, "nhit4": int((c >= 0).sum()),
                                      "depth_median_m": dm})
        return self._his

    def pack(self, kgen):
        reqs, ctx = super().pack(kgen)
        if self.ctx_mode != "frames" or not self.his_views():
            return reqs, ctx
        cmax, his, out = max(0, int(self.S.get("request_context_max", 10))), self.his_views(), []
        H = np.array([np.asarray(h["o"], np.float64) for h in his])
        for vs, cx in zip(reqs, ctx):
            U = np.unique(np.concatenate([np.asarray(e["hu4"], np.int64) for e in vs])) if vs else np.zeros(0, np.int64)
            ov = [int(np.isin(h["hu4"], U).sum()) for h in his]
            # N1d W8: his frames nearest the patch (that see its cells) first; our bordering views keep at least
            # half the slots when there are any (request 1 has none: his frames may fill all)
            O = np.array([np.asarray(e["o"], np.float64) for e in vs]).reshape(-1, 3)
            dn = [float(np.min(np.linalg.norm(O - H[j], axis=1))) if len(O) else 0.0 for j in range(len(his))]
            nh = cmax - min(len(cx), cmax // 2)
            top = sorted((j for j in range(len(his)) if ov[j] > 0), key=lambda j: (dn[j], j))[:nh]
            out.append(([his[j] for j in top] + list(cx))[:cmax])
        return reqs, out

    def fusion_extra(self):
        """N1c W5: his web frames go into the fusion as fusion-only frames (``his-NNN``), never as context in the
        default mode (N1: as context they make copies)."""
        return [f"his-{int(f['id']):03d}" for f in (self.S.get("walk_frames") or [])]

    def make_generations(self, kgen):
        super().make_generations(kgen)
        his = self.his_views()
        if not his:
            return
        k1, deg = float(self.S.get("copy_known1", 0.5)), float(self.S.get("copy_heading_deg", 5.0))
        kept = [e for e in kgen if e.get("order") and not e["photo"]]
        fl = [(f"{e['node']['id']}-{e['dir']}", copy_flags(e, his, k1, deg, lambda c: self.chain_step_m(c["node"], c)))
              for e in kept]
        self.walk_info["copy_vs_his"] = {"targets": len(kept), "flagged": int(sum(bool(f) for _, f in fl)),
                                         "examples": [[v, [[k, c["dir"], x] for k, c, x in f][:2]] for v, f in fl if f][:8]}

    def viewer_info(self):
        d = super().viewer_info()
        nodes = [n for n in self.nodes[1:]]
        if nodes:
            V = np.concatenate(self.lines)
            dxy = [float(np.min(np.linalg.norm(V[:, :2] - np.asarray(n["pos"])[:2], axis=1))) for n in nodes]
            self.walk_info["node_xy_to_his_cameras_m"] = _q(dxy)
        d["walk"] = self.walk_info
        return d
