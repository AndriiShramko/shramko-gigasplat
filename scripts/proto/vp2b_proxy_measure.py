"""PROTOTYPE measurement for docs/design/view-planning-v2.md §2.13 "Proxy: splats or mesh". Not the planner.

On a draft world (a World Labs .ply), measures what view planning needs from the proxy:
1. normals: splat flatness (shortest axis is a normal only for flat splats, GaussianShader arXiv 2311.17977 §3.3);
   proxy normals (mean shortest axis per cell, gigasplat.geometry.proxy) against two fused-surface normals, the
   gradient of a smoothed opacity density (occupancy fusion) and the gradient of a TSDF fused from depth rendered off
   the splats (the field a mesh is extracted from: 2DGS arXiv 2403.17888 §6.1 TSDF, Open3D-style fusion, here numpy);
2. floaters (3DGS arXiv 2308.04079 §5.2, §7.3): 26-connected occupancy components of <= FLOATER_VOXELS cells, their
   share of the occupancy and of the first hits of the hole-metric rays from the viewer zone;
3. time: proxy build, hole-ray cast, depth renders and TSDF fusion, in seconds; credits are 0 for every local path.

  python -X utf8 scripts/proto/vp2b_proxy_measure.py work/splats1/splats-1.yaml --out work/vp2b/proxy_measure.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from scipy import ndimage

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import vp2b_proto as B  # noqa: E402

from gigasplat.detail.viewer import probe_points  # noqa: E402
from gigasplat.geometry.camera import Camera  # noqa: E402
from gigasplat.geometry.normals import splat_normals  # noqa: E402
if "OpenEXR" not in sys.modules:  # render.py imports exr.py for EXR writing, unused here (no OpenEXR on this PC)
    import types
    sys.modules["OpenEXR"] = types.ModuleType("OpenEXR")
from gigasplat.geometry.render import render  # noqa: E402
from gigasplat.plan import pipeline  # noqa: E402
from gigasplat.plan.candidates import look_at_many  # noqa: E402
from gigasplat.plan.visibility import Occupancy, pack_keys  # noqa: E402
from gigasplat.scene import load_l0_splats, load_scene  # noqa: E402

V_FUSE = 0.25  # fused-field voxel (m) = the proxy voxel of splats-1
REGION_PAD = 25.0  # fused region: the viewer zone's probes +- this (m), y from the lowest probe - 6 m to + 25 m
FLOATER_VOXELS = 8  # a component of <= 8 cells (0.35 m) = <= 0.34 m3 floating alone (ours)
V_FLOAT = 0.5  # 43 M cells for a 230 x 130 x 180 m world; int32 labels 170 MB (laptop budget)
RENDER_PX = 256


def ang(a, b):
    """Sign-free angle (deg) between unit vectors."""
    return np.degrees(np.arccos(np.clip(np.abs(np.einsum("ij,ij->i", a, b)), 0, 1)))


def stats(a):
    return {"median_deg": round(float(np.median(a)), 1), "p90_deg": round(float(np.percentile(a, 90)), 1),
            "share_within_15deg": round(float(np.mean(a <= 15)), 3), "share_within_30deg": round(float(np.mean(a <= 30)), 3)}


def grad_normals(field, lo, v, pts, sign=-1.0):
    g = np.stack(np.gradient(field), -1)
    ijk = np.floor((pts - lo) / v).astype(int)
    ok = np.all((ijk >= 1) & (ijk < np.array(field.shape) - 1), axis=1)
    out = np.full((len(pts), 3), np.nan)
    gg = g[ijk[ok, 0], ijk[ok, 1], ijk[ok, 2]] * sign
    n = np.linalg.norm(gg, axis=1)
    good = n > 1e-9
    tmp = np.full((ok.sum(), 3), np.nan)
    tmp[good] = gg[good] / n[good, None]
    out[ok] = tmp
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scene")
    ap.add_argument("--out", required=True)
    ap.add_argument("--allow-full", action="store_true")
    ap.add_argument("--render-px", type=int, default=RENDER_PX)
    ap.add_argument("--disc-px", type=int, default=16)
    a = ap.parse_args()
    res = {}
    t = time.perf_counter()
    spec = load_scene(a.scene)
    sp = load_l0_splats(spec)
    res["load_s"] = round(time.perf_counter() - t, 1)
    res["available_at_start_gb"] = B.memory_guard(len(sp.pos), a.allow_full)
    res["splats"] = int(len(sp.pos))
    t = time.perf_counter()
    prep = pipeline.prepare(spec, sp)
    res["prepare_s"] = round(time.perf_counter() - t, 1)
    res["proxy_samples"] = int(len(prep.proxy.pos))
    op = sp.opacity_lin()
    sc = np.sort(sp.scale_lin(), axis=1)
    opaque = op >= 0.1
    ratio = sc[opaque, 0] / sc[opaque, 1]
    res["splat_flatness"] = {"opacity_ge_0.1_share": round(float(opaque.mean()), 3),
                             "min_over_mid_scale_p10_p50_p90": [round(float(x), 3) for x in np.percentile(ratio, [10, 50, 90])],
                             "share_flat_ratio_lt_0.3": round(float(np.mean(ratio < 0.3)), 3),
                             "share_isotropic_within_10pct": round(float(np.mean(sc[opaque, 2] <= 1.1 * sc[opaque, 0])), 3)}
    # region around the viewer zone
    f = prep.params.factor
    probes = probe_points(spec.detail.primitives, spec.viewer.eye_height_m, f)
    lo = np.array([probes[:, 0].min() - REGION_PAD, probes[:, 1].min() - 6.0, probes[:, 2].min() - REGION_PAD])
    hi = np.array([probes[:, 0].max() + REGION_PAD, probes[:, 1].max() + 25.0, probes[:, 2].max() + REGION_PAD])
    shape = np.ceil((hi - lo) / V_FUSE).astype(int)
    res["fused_region"] = {"lo": lo.tolist(), "hi": hi.tolist(), "voxels": int(np.prod(shape)), "voxel_m": V_FUSE}
    inr = np.all((prep.proxy.pos >= lo + 1) & (prep.proxy.pos <= hi - 1), axis=1)
    ppos, pnrm = prep.proxy.pos[inr], prep.proxy.normal[inr]
    res["proxy_samples_in_region"] = int(inr.sum())
    # 1a. density fusion
    t = time.perf_counter()
    m = opaque & np.all((sp.pos >= lo) & (sp.pos < hi), axis=1)
    ijk = np.floor((sp.pos[m] - lo) / V_FUSE).astype(int)
    dens = np.zeros(shape, np.float32)
    np.add.at(dens, (ijk[:, 0], ijk[:, 1], ijk[:, 2]), op[m].astype(np.float32))
    dens = ndimage.gaussian_filter(dens, 1.0)
    n_dens = grad_normals(dens, lo, V_FUSE, ppos)
    res["density_fusion_s"] = round(time.perf_counter() - t, 1)
    # 1b. TSDF from depth renders at the probes (6 cube faces each, 90 deg)
    t = time.perf_counter()
    cams = []
    faces = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], float)
    for p in probes:
        c2w = look_at_many(np.repeat(p[None], 6, 0), p[None] + faces)
        for k, m4 in enumerate(c2w):
            cams.append(Camera.from_hfov(f"L0-{len(cams):05d}", 0, m4, 90.0, a.render_px, a.render_px))
    # the numpy renderer z-buffers screen-aligned discs at the splat-centre depth, so a large disc makes a
    # fronto-parallel step and tilts the fused normal toward the camera: small discs at a finer raster sample the
    # surface at the splat centres instead (--render-px 512 --disc-px 3)
    res["render"] = {"px": a.render_px, "max_disc_radius_px": a.disc_px}
    cache = Path(a.out).with_name(f"proxy_measure_depths_{a.render_px}_{a.disc_px}.npz")  # renders of the world: work/ only, never committed
    if cache.exists():
        depths = list(np.load(cache)["d"])
        res["depth_render_s"] = json.loads(Path(a.out).read_text(encoding="utf-8")).get("depth_render_s") \
            if Path(a.out).exists() else None
    else:
        depths = []
        sp_op = sp.take(np.nonzero(opaque)[0])
        for c in cams:
            _, d = render(sp_op, c, max_radius_px=a.disc_px)
            depths.append(d)
        np.savez_compressed(cache, d=np.stack(depths))
        res["depth_render_s"] = round(time.perf_counter() - t, 1)
    res["depth_frames"] = len(cams)
    t = time.perf_counter()
    tau = 3 * V_FUSE
    nvox = int(np.prod(shape))
    tsdf = np.zeros(nvox, np.float32)
    wsum = np.zeros(nvox, np.float32)
    for c, d in zip(cams, depths):
        for c0 in range(0, nvox, 1 << 21):  # voxel centres made per chunk (2 M x 3 float64 = 48 MB)
            gi = np.stack(np.unravel_index(np.arange(c0, min(c0 + (1 << 21), nvox)), shape), -1)
            pc = c.world_to_cam(lo + (gi + 0.5) * V_FUSE)
            z = -pc[:, 2]
            ok = z > 0.05
            u = np.floor(c.cx + c.fx * pc[:, 0] / np.where(ok, z, 1)).astype(int)
            v = np.floor(c.cy - c.fy * pc[:, 1] / np.where(ok, z, 1)).astype(int)
            ok &= (u >= 0) & (u < c.width) & (v >= 0) & (v < c.height)
            dz = np.full(len(z), np.nan, np.float32)
            dz[ok] = d[v[ok], u[ok]]
            sdf = dz - z
            ok &= np.isfinite(sdf) & (sdf >= -tau)
            val = np.clip(sdf / tau, -1, 1)
            idx = np.nonzero(ok)[0] + c0
            tsdf[idx] += val[ok]
            wsum[idx] += 1
    tsdf = np.where(wsum > 0, tsdf / np.maximum(wsum, 1), 1.0).reshape(shape)
    n_tsdf = grad_normals(tsdf, lo, V_FUSE, ppos, sign=1.0)
    res["tsdf_fusion_s"] = round(time.perf_counter() - t, 1)
    res["tsdf_observed_voxels_share"] = round(float(np.mean(wsum > 0)), 3)
    # PCA of the 32 nearest opaque splat centres (point-cloud normal, Hoppe et al. 1992), planarity l0/l1
    t = time.perf_counter()
    from scipy.spatial import cKDTree
    tree = cKDTree(sp.pos[opaque])
    _, nb = tree.query(ppos, k=32)
    q = sp.pos[opaque][nb] - sp.pos[opaque][nb].mean(1, keepdims=True)
    ev, evec = np.linalg.eigh(np.einsum("nki,nkj->nij", q, q))
    n_pca = evec[:, :, 0]
    planar = ev[:, 0] / np.maximum(ev[:, 1], 1e-12)
    res["pca_normals_s"] = round(time.perf_counter() - t, 1)
    # free-space normal of the occupancy (vp2b_proto.HoleTargets), on the planner's own visibility grid
    occv = B.visibility_occupancy(prep.proxy) if B.visibility_occupancy(prep.proxy).grid is not None else None
    nbd = np.array([(i, j, k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1) if (i, j, k) != (0, 0, 0)], float)
    nbd /= np.linalg.norm(nbd, axis=1, keepdims=True)
    occ_f = Occupancy(np.unique(pack_keys(np.floor((sp.pos[opaque] - lo) / V_FUSE).astype(np.int64))), V_FUSE, lo, dilate=0)
    free = ~occ_f.at((ppos[:, None, :] + 2 * V_FUSE * nbd[None]).reshape(-1, 3)).reshape(-1, len(nbd))
    fn = free.astype(float) @ nbd
    n_free = fn / np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
    okf = np.linalg.norm(fn, axis=1) > 1e-9
    ok1 = np.isfinite(n_dens[:, 0])
    ok2 = np.isfinite(n_tsdf[:, 0]) & (np.abs(tsdf[tuple(np.floor((ppos - lo) / V_FUSE).astype(int).T)]) < 0.99)
    res["normals_proxy_vs_density_fusion"] = {**stats(ang(pnrm[ok1], n_dens[ok1])), "samples": int(ok1.sum())}
    res["normals_proxy_vs_tsdf"] = {**stats(ang(pnrm[ok2], n_tsdf[ok2])), "samples": int(ok2.sum()),
                                    "note": "only samples near the TSDF zero level seen by the probe renders"}
    both = ok1 & ok2
    res["normals_density_vs_tsdf"] = {**stats(ang(n_dens[both], n_tsdf[both])), "samples": int(both.sum())}
    res["normals_pca_vs_tsdf"] = {**stats(ang(n_pca[ok2], n_tsdf[ok2])), "samples": int(ok2.sum())}
    flat = planar < 0.1
    res["normals_pca_vs_tsdf_planar_l0_l1_lt_0.1"] = {**stats(ang(n_pca[ok2 & flat], n_tsdf[ok2 & flat])),
                                                     "samples": int((ok2 & flat).sum())}
    res["share_samples_planar_l0_l1_lt_0.1"] = round(float(flat.mean()), 3)
    res["normals_free_space_vs_tsdf"] = {**stats(ang(n_free[ok2 & okf], n_tsdf[ok2 & okf])), "samples": int((ok2 & okf).sum())}
    res["normals_proxy_vs_pca"] = {**stats(ang(pnrm, n_pca)), "samples": int(len(pnrm))}
    vert = np.abs(n_pca[:, 1]) < 0.5
    res["normals_proxy_vs_pca_on_steep_surfaces"] = {**stats(ang(pnrm[vert], n_pca[vert])), "samples": int(vert.sum())}
    res["normals_proxy_vs_pca_on_flat_ground"] = {**stats(ang(pnrm[~vert], n_pca[~vert])), "samples": int((~vert).sum())}
    # per-splat shortest axis against the PCA normal of its nearest sample, flat vs round splats
    rng = np.random.default_rng(0)
    pool = np.nonzero(opaque & np.all((sp.pos >= lo + 1) & (sp.pos <= hi - 1), axis=1))[0]
    pick = rng.choice(pool, min(200000, len(pool)), replace=False)
    ns, _ = splat_normals(sp.quat[pick], sp.log_scale[pick])
    _, near = cKDTree(ppos).query(sp.pos[pick])
    sc_p = np.sort(sp.scale_lin()[pick], axis=1)
    flat_s = sc_p[:, 0] / sc_p[:, 1] < 0.3
    a_s = ang(ns, n_pca[near])
    res["splat_axis_vs_pca"] = {"flat_splats": stats(a_s[flat_s]), "round_splats": stats(a_s[~flat_s]),
                                "flat_share": round(float(flat_s.mean()), 3)}
    # 2. floaters on a dense occupancy of the whole world
    t = time.perf_counter()
    p = sp.pos[opaque]
    org = p.min(0)
    ijk = np.floor((p - org) / V_FLOAT).astype(int)
    shp = ijk.max(0) + 1
    grid = np.zeros(shp, bool)
    grid[ijk[:, 0], ijk[:, 1], ijk[:, 2]] = True
    lab, n = ndimage.label(grid, structure=np.ones((3, 3, 3), bool))
    size = np.bincount(lab.ravel())
    size[0] = 0
    small = size <= FLOATER_VOXELS
    small[0] = False
    fl_cells = small[lab]
    res["floaters"] = {"voxel_m": V_FLOAT, "components": int(n), "small_components": int(small.sum()),
                       "occupied_share_in_small": round(float(fl_cells.sum() / grid.sum()), 4),
                       "opaque_splats_share_in_small": round(float(fl_cells[ijk[:, 0], ijk[:, 1], ijk[:, 2]].mean()), 4),
                       "label_s": round(time.perf_counter() - t, 1)}
    # effect on the hole rays from the probes: first hit in a floater cell; how far the ray goes without floaters
    keys_all = pack_keys(np.argwhere(grid))
    keys_clean = pack_keys(np.argwhere(grid & ~fl_cells))
    occ_all = Occupancy(keys_all, V_FLOAT, org, dilate=1)
    occ_clean = Occupancy(keys_clean, V_FLOAT, org, dilate=1)
    dirs, w = B.cube_dirs()
    o = np.repeat(probes, len(dirs), 0)
    dd = np.tile(dirs, (len(probes), 1))
    t = time.perf_counter()
    d_all = B.cast(occ_all, o, dd)
    t_cast = time.perf_counter() - t
    d_clean = B.cast(occ_clean, o, dd)
    ww = np.tile(w, len(probes))
    changed = np.isfinite(d_all) & ((~np.isfinite(d_clean)) | (d_clean > d_all + 2 * V_FLOAT))
    res["floaters"]["hole_rays"] = int(len(o))
    res["floaters"]["ray_solid_angle_share_stopped_by_floater"] = round(float(ww[changed].sum() / ww.sum()), 4)
    res["floaters"]["median_extra_depth_behind_floater_m"] = (round(float(np.median(np.where(np.isfinite(
        d_clean[changed]), d_clean[changed], np.nan) - d_all[changed])), 2) if changed.any() else None)
    res["hole_cast_s"] = round(t_cast, 2)
    res["hole_cast_rays_per_s"] = int(len(o) / max(t_cast, 1e-9))
    res["sky_share_of_probe_sphere"] = round(float(ww[~np.isfinite(d_all)].sum() / ww.sum()), 4)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    res["peak_rss_gb"] = B.peak_rss_gb()
    Path(a.out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
