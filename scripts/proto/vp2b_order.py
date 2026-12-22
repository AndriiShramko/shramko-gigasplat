"""PROTOTYPE (v2b, decision D29): turn a selected camera set into a generation order, rounds that obey the half-known
rule against the views generated before them. Not the planner, and not the frontier growth from a walked path (that
is S13, branch growth-planner): here the set is fixed by selection and only its order is derived.

Rule (Atlas `atlas-splats/references/scene.md`, "Build the scene out"): start from the camera of the source image;
"look through each camera at the scene's points before generating it": a view may be generated once at least K_MIN
of its frame is known ("a frame about half filled with known points is a good step"; a sliver "tends to disagree"),
known = shown by the source or by a view of an earlier round; a round is one request of a few views (<= 12 while its
seed knows < 80 %, <= 32 inside known content, spec §2.7), seeded by the admissible view showing most new content and
grown by content shared with the seed; what a round shows becomes known for the next one. A view whose known share
never reaches K_MIN is reported as unreachable by the rule and placed last, flagged.

Frame content: NX x NY rays per frame from its centre, marched on the hole grid of vp2b_proto (the same occupancy the
hole metric uses). A hit is a CELL_M cell of the surface; a ray that leaves the world is a sky direction (cube texel).
A pixel is known when its cell or one of the 26 neighbours (noisy generated surfaces seen from two sides land in
neighbouring cells) was shown before, or its sky texel was.

  python -X utf8 scripts/proto/vp2b_order.py <scene.yaml> --cameras work/splats1/cameras.json --write
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vp2b_proto as B  # noqa: E402  (puts the repository on sys.path)

from gigasplat.plan.visibility import pack_keys  # noqa: E402
from gigasplat.scene import load_l0_splats, load_scene  # noqa: E402

K_MIN = 0.5  # scene.md: a new frame about half filled with known points
K_INSIDE = 0.8  # spec §2.7: seed knows >= 80 % -> up to 32 targets, else <= 12
K_FULL = 0.95  # scene.md: a nearly full frame "is a view you already have"; reported, not dropped (detail views)
EDGE, INSIDE = 12, 32
NX = 32  # rays across a frame (NY from the aspect): the "pixels" of the known share (ours)
CELL_M = 0.5  # content cell (ours; 2 x the 0.25-0.27 m hole voxel)
NB26 = np.array([(i, j, k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)], np.int64)


def c2w_from(cam):
    f, u, p = (np.asarray(cam[k], float) for k in ("forward", "up", "position"))
    b = -f / np.linalg.norm(f)
    u = u - b * float(u @ b)
    u = u / np.linalg.norm(u)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = np.cross(u, b), u, b, p
    return m


def cube_face_cams(c):
    """Six 90-degree views from c: the source as a full panorama (Marble's pano-first world)."""
    out = []
    for fwd, up in (((0, 0, -1), (0, 1, 0)), ((0, 0, 1), (0, 1, 0)), ((1, 0, 0), (0, 1, 0)), ((-1, 0, 0), (0, 1, 0)),
                    ((0, 1, 0), (0, 0, 1)), ((0, -1, 0), (0, 0, -1))):
        out.append(c2w_from({"forward": fwd, "up": up, "position": c}))
    return np.stack(out)


def dir_texel(d, n=B.CUBE_N):
    """Cube-map texel id of unit directions (6 faces x n x n; our own indexing, used only inside this script)."""
    ax = np.argmax(np.abs(d), 1)
    sgn = (np.take_along_axis(d, ax[:, None], 1)[:, 0] < 0).astype(np.int64)
    major = np.abs(np.take_along_axis(d, ax[:, None], 1)[:, 0])
    o1, o2 = (ax + 1) % 3, (ax + 2) % 3
    u = np.take_along_axis(d, o1[:, None], 1)[:, 0] / major
    v = np.take_along_axis(d, o2[:, None], 1)[:, 0] / major
    i = np.clip(((u + 1) / 2 * n).astype(np.int64), 0, n - 1)
    j = np.clip(((v + 1) / 2 * n).astype(np.int64), 0, n - 1)
    return (ax * 2 + sgn) * n * n + i * n + j


def frame_content(occ, org, c2w, hfov, w, h, nx=NX):
    """-> list per view of content ids (int64): >= 0 surface cell keys, < 0 sky texels (-1 - texel)."""
    ny = max(1, int(round(nx * h / w)))
    th = math.tan(math.radians(hfov) / 2)
    tv = th * h / w
    X, Y = np.meshgrid(((np.arange(nx) + 0.5) / nx * 2 - 1) * th, ((np.arange(ny) + 0.5) / ny * 2 - 1) * tv)
    loc = np.stack([X.ravel(), Y.ravel(), -np.ones(X.size)], 1)
    loc /= np.linalg.norm(loc, axis=1, keepdims=True)
    R = c2w[:, :3, :3]
    d = np.einsum("vij,pj->vpi", R, loc).reshape(-1, 3)
    o = np.repeat(c2w[:, :3, 3], len(loc), 0)
    dist = B.cast(occ, o, d)
    hit = np.isfinite(dist)
    ids = np.empty(len(d), np.int64)
    hp = o[hit] + d[hit] * dist[hit][:, None]
    ids[hit] = pack_keys(np.floor((hp - org) / CELL_M).astype(np.int64))
    ids[~hit] = -1 - dir_texel(d[~hit])
    return list(ids.reshape(len(c2w), len(loc)))


class Content:
    """Global index of all content ids, the 26-neighbourhood of each surface cell, per-view (index, pixel count)."""

    def __init__(self, per_view):
        allid = np.unique(np.concatenate(per_view))
        self.ids = allid
        self.views = []
        for ids in per_view:
            u, cnt = np.unique(ids, return_counts=True)
            self.views.append((np.searchsorted(allid, u), cnt))
        cells = allid >= 0
        from gigasplat.plan.visibility import unpack_keys
        ijk = unpack_keys(allid[cells])
        nb = pack_keys((ijk[:, None, :] + NB26[None]).reshape(-1, 3))
        pos = np.searchsorted(allid, nb)
        ok = (pos < len(allid)) & (allid[np.minimum(pos, len(allid) - 1)] == nb)
        src = np.repeat(np.nonzero(cells)[0], len(NB26))
        self.nb_src, self.nb_dst = src[ok], pos[ok]

    def mark(self, known, view_ids):
        """Mark the content of views (and the 26 neighbours of their surface cells) as known."""
        if not len(view_ids):
            return
        idx = np.unique(np.concatenate([self.views[v][0] for v in view_ids]))
        m = np.zeros(len(self.ids), bool)
        m[idx] = True
        known |= m
        sel = m[self.nb_src]
        known[self.nb_dst[sel]] = True

    def k(self, known, v, surface_only=False):
        idx, cnt = self.views[v]
        if surface_only:  # sky pixels left out; a frame of sky only counts as known
            m = self.ids[idx] >= 0
            idx, cnt = idx[m], cnt[m]
            if not cnt.sum():
                return 1.0
        return float(cnt[known[idx]].sum() / cnt.sum())


def rounds(C, views, known0, cen, k_min=K_MIN, surface_only=False):
    """Greedy rounds over view indices `views` (centres `cen`). A round of one centre takes the best admissible view
    from another centre in place of its last one (returnDepth needs >= 2 centres; spec §2.7 "Centres").
    -> (rounds, k per view at its generation, unreachable, their final k, rounds left with one centre)."""
    known = known0.copy()
    rem = list(views)
    out, k_gen, one_centre = [], {}, 0
    while rem:
        k = np.array([C.k(known, v, surface_only) for v in rem])
        e = np.nonzero(k >= k_min)[0]
        if not len(e):
            break
        new = np.array([C.views[rem[i]][1][~known[C.views[rem[i]][0]]].sum() for i in e])
        seed = e[int(np.argmax(new))]  # grow the known world fastest among the admissible views
        smask = np.zeros(len(C.ids), bool)
        smask[C.views[rem[seed]][0]] = True
        share = np.array([C.views[rem[i]][1][smask[C.views[rem[i]][0]]].sum() for i in e])
        idx = np.argsort(-share, kind="stable")
        grow = e[idx][share[idx] > 0]
        cap = INSIDE if k[seed] >= K_INSIDE else EDGE
        take = [int(seed)] + [int(i) for i in grow if i != seed]
        take = take[:cap]
        c0 = cen[rem[take[0]]]
        if all(np.linalg.norm(cen[rem[i]] - c0) < 0.05 for i in take):
            other = [int(i) for i in e[np.argsort(-share, kind="stable")] if np.linalg.norm(cen[rem[i]] - c0) >= 0.05]
            if other:
                take = (take[:cap - 1] if len(take) >= cap else take) + other[:1]
            else:
                one_centre += 1
        out.append([rem[i] for i in take])
        for i in take:
            k_gen[rem[i]] = float(k[i])
        C.mark(known, [rem[i] for i in take])
        rem = [v for j, v in enumerate(rem) if j not in set(take)]
    k_left = {v: C.k(known, v, surface_only) for v in rem}
    return out, k_gen, rem, k_left, one_centre


def shown_empty(occ, rd, src_frames, allc2w, fov):
    """Diagnostic for scene.md's other rule, "they stand in space the frames so far show as empty" (enforced by the
    frontier growth of S13, not here): per generated view, does an earlier frame (the source or an earlier round) hold
    its centre in its frustum with a free ray up to it? -> number of views that stand where no earlier frame looked."""
    prev = list(src_frames)
    bad = 0
    for r in rd:
        F = allc2w[prev]
        for v in r:
            c = allc2w[v, :3, 3]
            rel = c[None] - F[:, :3, 3]
            loc = np.einsum("fij,fi->fj", F[:, :3, :3], rel)
            z = -loc[:, 2]
            th = np.array([math.tan(math.radians(fov[f][0]) / 2) for f in prev])
            tv = th * np.array([fov[f][1] for f in prev])
            inside = (z > 1e-6) & (np.abs(loc[:, 0]) <= th * z) & (np.abs(loc[:, 1]) <= tv * z)
            ok = False
            if inside.any():
                d = np.linalg.norm(rel[inside], axis=1)
                hit = B.cast(occ, F[inside, :3, 3], rel[inside] / np.maximum(d, 1e-9)[:, None])
                ok = bool(np.any(hit > d))
            bad += not ok
        prev += list(r)
    return bad


def summary(cams, sel, rd, kg, left, kl, known0_share, one_centre, not_shown_empty=None):
    g = np.array(list(kg.values()))
    fam = {}
    for j in left:
        f = cams[sel[j]]["family"]
        fam[f] = fam.get(f, 0) + 1
    klv = np.array(list(kl.values()))
    ctx, before = 0, 1  # upper-bound price as plan/slots.py: 40 credits per slot, slots = targets + context (<= 11)
    for r in rd:
        ctx += min(11, before)
        before += len(r)
    return {"known_at_start_share_of_content": round(known0_share, 4), "rounds": len(rd),
            "gen_credits_upper_11_context": 40 * (sum(len(r) for r in rd) + ctx),
            "views_per_round": [len(r) for r in rd], "generated": len(g), "unreachable": len(left),
            "unreachable_ids": [cams[sel[j]]["id"] for j in left], "unreachable_families": fam,
            "unreachable_final_k_p50_max": [round(float(np.median(klv)), 3), round(float(klv.max()), 3)] if len(klv)
            else None,
            "k_at_generation_p10_p50_p90": [round(float(x), 3) for x in np.percentile(g, [10, 50, 90])] if len(g)
            else None,
            "share_nearly_full_gt_0.95": round(float(np.mean(g > K_FULL)), 3) if len(g) else None,
            "rounds_with_one_centre": one_centre,
            "generated_views_standing_where_no_earlier_frame_looked": not_shown_empty}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scene")
    ap.add_argument("--cameras", required=True)
    ap.add_argument("--source-hfov", type=float, default=None, help="source image HFOV (default: the plan's)")
    ap.add_argument("--allow-full", action="store_true")
    ap.add_argument("--voxel", type=float, default=None, help="hole-grid voxel (default: the planner's vis rule)")
    ap.add_argument("--source-pos", help="x,y,z of the source camera when the plan has no input camera")
    ap.add_argument("--source-dir", help="x,y,z look direction of the source camera")
    ap.add_argument("--write", action="store_true", help="write rounds and the generation order into --cameras")
    ap.add_argument("--out")
    a = ap.parse_args()
    t0 = time.perf_counter()
    spec = load_scene(a.scene)
    sp = load_l0_splats(spec)
    avail = B.memory_guard(len(sp.pos), a.allow_full)
    doc = json.loads(Path(a.cameras).read_text(encoding="utf-8"))
    hfov, w, h = doc["hfov_deg"], doc["width"], doc["height"]
    op = sp.opacity_lin() >= 0.1
    p = np.asarray(sp.pos[op], np.float64)
    if a.voxel is None:  # the planner's rule (proxy.vis_v): max(voxel, 2 x median nearest-neighbour splat spacing)
        from scipy.spatial import cKDTree
        sub = p[np.random.default_rng(1).choice(len(p), min(20_000, len(p)), replace=False)]
        a.voxel = max(B.DENSE_HOLE_V_M, 2.0 * float(np.median(cKDTree(p).query(sub, k=2)[0][:, 1])))
    occ, v, lo, _ = B.dense_occupancy(p, a.voxel)  # as vp2b_proto.hole_occupancy (world units = metres here)
    cams = doc["cameras"]
    src_i = [i for i, c in enumerate(cams) if c["family"] == "input"]
    if src_i:  # the posed input of the plan
        src = c2w_from(cams[src_i[0]])[None]
        src_desc = {"kind": "input camera of the plan", "id": cams[src_i[0]]["id"]}
    else:  # a draft world without a posed input: the source pose is not in the file, so it is given or assumed
        if a.source_pos:
            c = np.array([float(x) for x in a.source_pos.split(",")])
            fwd = np.array([float(x) for x in a.source_dir.split(",")]) if a.source_dir else np.array([0, 0, -1.0])
            kind = "given"
        elif spec.l0.source == "ply":  # World Labs: the source camera is the world origin looking +z of its y-down
            c, fwd = np.zeros(3), np.array([0, 0, -1.0])  # export, i.e. -Z once turned to Y-up (the scene's ply)
            kind = "World Labs convention: source camera at the world origin, looking -Z in the Y-up turned frame"
        else:  # the first point of the first viewer path, looking along the path
            pts_m = np.asarray(spec.detail.primitives[0].points_m, float)
            c, fwd = pts_m[0], pts_m[1] - pts_m[0]
            kind = "assumed: first point of the viewer path, looking along it"
        fwd = fwd / np.linalg.norm(fwd)
        src = c2w_from({"forward": fwd, "up": (0, 1, 0), "position": c})[None]
        src_desc = {"kind": kind, "position": [round(float(x), 3) for x in c], "forward": [round(float(x), 3) for x in fwd],
                    "in_solid": bool(occ.at(c[None])[0])}
    sel = [i for i in range(len(cams)) if i not in src_i]
    c2w = np.stack([c2w_from(cams[i]) for i in sel])
    t1 = time.perf_counter()
    shfov = a.source_hfov or hfov
    per_view = frame_content(occ, lo, c2w, hfov, w, h)
    n = len(per_view)
    per_view += frame_content(occ, lo, src, shfov, w, h)  # n: the source image
    per_view += frame_content(occ, lo, cube_face_cams(src[0, :3, 3]), 90.0, 1, 1, nx=24)  # n+1..n+6: as a panorama
    C = Content(per_view)
    allc2w = np.concatenate([c2w, src, cube_face_cams(src[0, :3, 3])])
    fov = [(hfov, h / w)] * n + [(shfov, h / w)] + [(90.0, 1.0)] * 6
    t_seen = time.perf_counter() - t1
    cen = c2w[:, :3, 3]
    dmin = np.sort(np.linalg.norm(cen[:, None] - cen[None], axis=2), axis=1)[:, 1] if len(cen) > 1 else np.full(1, np.inf)
    sky_px = np.mean([np.mean(x < 0) for x in per_view[:n]])
    res = {"scene": spec.name, "views": n, "source": src_desc, "source_hfov_deg": shfov, "grid_voxel": round(occ.v, 3),
           "content": {"rays_per_frame": int(len(per_view[0])), "cell_m": CELL_M, "ids": int(len(C.ids)),
                       "sky_pixel_share_mean": round(float(sky_px), 3)},
           "views_sharing_a_centre_lt_5cm": int((dmin < 0.05).sum()),  # scene.md: "each has its own position"
           "content_s": round(t_seen, 1),
           "rule": {"k_min": K_MIN, "k_inside": K_INSIDE, "edge_targets": EDGE, "inside_targets": INSIDE}}
    primary = None
    for name, srcv, km in (("source image", [n], K_MIN), ("source as 360 panorama", list(range(n + 1, n + 7)), K_MIN),
                           ("source image, k >= 0.25 (spec L0 keep rule)", [n], 0.25),
                           ("source image, sky pixels not counted", [n], -K_MIN)):
        known0 = np.zeros(len(C.ids), bool)
        C.mark(known0, srcv)
        rd, kg, left, kl, oc = rounds(C, range(n), known0, cen, abs(km), surface_only=km < 0)
        res[name] = summary(cams, sel, rd, kg, left, kl, float(known0.mean()), oc,
                            shown_empty(occ, rd, srcv, allc2w, fov))
        if primary is None:
            primary = (rd, kg, left, kl)
    res["seconds"] = round(time.perf_counter() - t0, 1)
    res["memory"] = {"available_at_start_gb": avail, "peak_rss_gb": B.peak_rss_gb()}
    print(json.dumps({k: ({kk: vv for kk, vv in v.items() if kk != "unreachable_ids"} if isinstance(v, dict) else v)
                      for k, v in res.items()}, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    if a.write:
        rd, kg, left, kl = primary
        new, order = [], 0
        for i in src_i:
            cams[i].update(order=order, round=0, request=0, k_at_generation=None)
            new.append(cams[i])
            order += 1
        for r, views in enumerate(rd, 1):
            for j in views:
                c = cams[sel[j]]
                c.update(order=order, round=r, request=r, k_at_generation=round(kg[j], 3))
                c.pop("unreachable_half_known", None)
                new.append(c)
                order += 1
        for j in left:
            c = cams[sel[j]]
            c.update(order=order, round=None, request=None, k_at_generation=None,
                     unreachable_half_known=True, k_final=round(kl[j], 3))
            new.append(c)
            order += 1
        doc["cameras"] = new
        doc["requests"] = len(rd)
        if spec.l0.source == "ply" and "_yup" in str(spec.l0.ply):
            doc["frame"] = ("Y-up project frame: the World Labs export (y-down, OpenCV) turned 180 deg about X, i.e. "
                            "raw ply = (x, -y, -z); camera c2w rub (looks -Z, up +Y); quaternion [x, y, z, w]; metres")
        doc["generation_order"] = {
            "rule": "D29: rounds from the source camera; a view is generated once >= 50 % of its frame is known "
                    "(shown by the source or an earlier round); <= 12 views per round at the edge, <= 32 inside; "
                    "unreachable views are listed last with unreachable_half_known; scripts/proto/vp2b_order.py",
            "source": src_desc, "rounds": len(rd), "unreachable": [cams[sel[j]]["id"] for j in left],
            "summary": {k: v for k, v in res["source image"].items() if k != "unreachable_ids"},
            "if_source_is_a_360_panorama": {k: v for k, v in res["source as 360 panorama"].items()
                                            if k != "unreachable_ids"}}
        Path(a.cameras).write_text(json.dumps(doc, indent=1), encoding="utf-8")
        print("wrote", a.cameras)


if __name__ == "__main__":
    main()
