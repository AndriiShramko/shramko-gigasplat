"""T2c: check T2b's two headline claims (Atlas depth not metric; one joint request keeps far views consistent).

No World Labs call. Reuses T2b's scan renders (work/t_bed/t2b/gt) and Atlas depth npy (work/t_bed/t2b/atlas).
  read   (blender-panel venv, it has OpenEXR) our reading of Atlas depth and of the photo depth we sent:
         EXR headers, grid against the intrinsics, z-depth or range along the ray, row order, units
  scale  (system Python) one scale per request fitted on the pixels the photo saw; consistency inside a request,
         across requests (A) and in E, near and far; spread of the per-view seen scale inside each request
         -> work/t_bed/t2c/scale.json
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import struct
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "proto"))

TB = ROOT / "work" / "t_bed"
T2 = TB / "t2"
T2B = TB / "t2b"
OUT = TB / "t2c"
NEAR_M = 3.0
MIN_SEEN = 100


def jdump(obj, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else float(o)),
                    encoding="utf-8")


def ray_factor(cam):
    """range / z for every pixel (pixel centres at +0.5)."""
    v, u = np.mgrid[0:cam.height, 0:cam.width]
    x = (u + 0.5 - cam.cx) / cam.fx
    y = (v + 0.5 - cam.cy) / cam.fy
    return np.sqrt(1 + x * x + y * y)


# ------------------------------------------------------------------------------------------------ 1 reading check
def cmd_read(a):
    import OpenEXR
    import t2b_eval as tb2
    from gigasplat.geometry.exr import read_depth

    def header(p):
        with OpenEXR.File(str(p)) as f:
            h = f.header()
            ch = {k: (str(c.pixels.dtype), c.pixels.shape) for k, c in f.channels().items()}
        keep = {k: str(h[k]) for k in ("compression", "dataWindow", "displayWindow", "lineOrder", "type") if k in h}
        extra = sorted(k for k in h if k not in keep and k not in ("channels", "pixelAspectRatio",
                                                                     "screenWindowCenter", "screenWindowWidth"))
        return dict(channels=ch, **keep, extra_attrs={k: str(h[k])[:80] for k in extra})

    fs = {f["key"]: f for f in tb2.frames()}
    keys = ["A/N0-W36P0", "A/N3-Y90P-45", "E/N0-W36P0", "E/N2-Y147P-45"]
    keys = [k for k in keys if k in fs] or list(fs)[:2]
    res = {}
    k0 = keys[0]
    res["atlas_exr_header"] = header(fs[k0]["depth"])
    print(f"Atlas EXR {k0}: {res['atlas_exr_header']}")
    sent = T2 / "photo" / "photo-depth.exr"
    res["sent_photo_exr_header"] = header(sent)
    print(f"sent photo EXR: {res['sent_photo_exr_header']}")
    pd_sent = read_depth(sent)
    pd_npy = np.load(TB / "photo" / "photo_depth.npy")
    both = np.isfinite(pd_sent) & np.isfinite(pd_npy)
    res["sent_vs_npy"] = dict(shape=pd_sent.shape, max_abs=float(np.abs(pd_sent[both] - pd_npy[both]).max()),
                              nan_sent=int((~np.isfinite(pd_sent)).sum()), nan_npy=int((~np.isfinite(pd_npy)).sum()),
                              median_m=float(np.nanmedian(pd_sent)), p05_p95=np.nanpercentile(pd_sent, [5, 95]))
    print(f"sent photo depth vs photo_depth.npy: {res['sent_vs_npy']}")
    png = (TB / "photo" / "photo.png").read_bytes()[16:24]
    res["photo_png_wh"] = struct.unpack(">II", png)
    req1 = json.load(open(T2 / "A" / "req1" / "request.json", encoding="utf-8"))
    res["sent_photo_camera"] = req1["contextFrames"][0]["camera"]
    print(f"photo.png {res['photo_png_wh']}, sent photo intrinsics {res['sent_photo_camera']['intrinsics']}")
    # per view: grid against intrinsics, row order (flip), z-depth against range along the ray
    rows = {}
    for k in keys:
        f = fs[k]
        cam = tb2.cam_of(f)
        ad = read_depth(f["depth"]).astype(np.float64)
        gd = np.load(tb2.gt_path(f))["depth"].astype(np.float64)
        r = dict(grid=list(ad.shape), intr_wh=[cam.width, cam.height])
        for name, x in (("as_read", ad), ("flipped_rows", ad[::-1])):
            m = np.isfinite(gd) & np.isfinite(x) & (x > 0)
            lr = np.log(gd[m] / x[m])
            r[name] = dict(scale=float(np.exp(np.median(lr))), log_mad=float(np.median(np.abs(lr - np.median(lr)))))
        m = np.isfinite(gd) & np.isfinite(ad) & (ad > 0)
        lr = np.log(gd[m] / ad[m])
        lf = np.log(ray_factor(cam))[m]
        b = float(np.polyfit(lf, lr, 1)[0])          # 0 if Atlas writes z-depth, -1 if it writes range along the ray
        z_as_range = ad / ray_factor(cam)             # if it were range, this would be z
        lr2 = np.log(gd[m] / z_as_range[m])
        r.update(slope_logratio_on_logfactor=b, ray_factor_max=float(ray_factor(cam).max()),
                 log_mad_if_range=float(np.median(np.abs(lr2 - np.median(lr2)))))
        rows[k] = r
        print(f"{k}: {r}")
    res["views"] = rows
    jdump(res, OUT / "read.json")


# ------------------------------------------------------------------------------------------------ 2 scale per request
def cmd_scale(a):
    import t_bed as tb
    import t2b_eval as tb2
    fs = tb2.frames()
    pcam, pdep = tb.load_photo()
    feats = json.load(open(T2B / "features.json", encoding="utf-8"))
    t2b_scale = {k: v["scale"] for k, v in json.load(open(T2B / "errors.json", encoding="utf-8"))["views"].items()}
    adep, info, lr_req, lr_req_all = {}, {}, defaultdict(list), defaultdict(list)
    for f in fs:
        k, rk = f["key"], f"{f['V']}{f['req']}"
        ad = np.load(tb2.atlas_depth_path(f)).astype(np.float32)
        adep[k] = ad
        gd = np.load(tb2.gt_path(f))["depth"].astype(np.float32)
        m = np.isfinite(gd) & np.isfinite(ad) & (ad > 0)
        seen = tb.seen_mask(tb2.cam_of(f), gd, pcam, pdep) & m
        lr_s = np.log(gd[seen].astype(np.float64) / ad[seen])
        lr_a = np.log(gd[m].astype(np.float64) / ad[m])
        lr_req[rk].append(lr_s[::3])
        lr_req_all[rk].append(lr_a[::7])
        info[k] = dict(V=f["V"], req=f["req"], rk=rk, dist=float(feats[k]["dist_photo"]), n_seen=int(seen.sum()),
                       s_seen=float(np.exp(np.median(lr_s))) if len(lr_s) >= MIN_SEEN else None,
                       s_mask=t2b_scale.get(k))
    req = {}
    for rk in lr_req:
        s = np.concatenate(lr_req[rk])
        sa = np.concatenate(lr_req_all[rk])
        vs = [v["s_seen"] for v in info.values() if v["rk"] == rk and v["s_seen"] is not None]
        vm = [v["s_mask"] for v in info.values() if v["rk"] == rk and v["s_mask"] is not None]
        req[rk] = dict(views=sum(1 for v in info.values() if v["rk"] == rk), views_seen=len(vs),
                       seen_px_sampled=int(len(s)),
                       s_req=float(np.exp(np.median(s))) if len(s) >= MIN_SEEN // 3 else None,
                       s_req_mask=float(np.exp(np.median(sa))),
                       seen_view_scale_p0_p10_p50_p90_p100=np.percentile(vs, [0, 10, 50, 90, 100]).round(3).tolist()
                       if vs else None,
                       seen_view_spread_max_over_min=float(max(vs) / min(vs)) if vs else None,
                       mask_view_scale_p10_p50_p90=np.percentile(vm, [10, 50, 90]).round(3).tolist() if vm else None)
    for k, v in info.items():
        v["s_req"] = req[v["rk"]]["s_req"]
    modes = {"raw": {k: 1.0 for k in info},
             "per_request": {k: (v["s_req"] or 1.0) for k, v in info.items()},
             "per_view_seen": {k: (v["s_seen"] or v["s_req"] or 1.0) for k, v in info.items()},
             "per_view_mask": {k: (v["s_mask"] or 1.0) for k, v in info.items()}}
    # per-view consistency, aggregated over its pairs of a class (T2b's rule: a pair counts for both views)
    agg = defaultdict(lambda: [0, 0])
    pooled = defaultdict(lambda: [0, 0])
    for mode, sc in modes.items():
        for V in ("A", "E", "C"):
            ks = [f for f in fs if f["V"] == V]
            for fi, fj in itertools.permutations(ks, 2):
                ag, cf, n = tb2.pair_counts(tb2.cam_of(fi), adep[fi["key"]] * sc[fi["key"]], tb2.cam_of(fj),
                                            adep[fj["key"]] * sc[fj["key"]])
                if ag + cf < max(200, 0.005 * n):
                    continue
                cls = "within" if fi["req"] == fj["req"] else "across"
                for c in (cls, "all"):
                    for kk in (fi["key"], fj["key"]):
                        agg[(mode, c, kk)][0] += ag
                        agg[(mode, c, kk)][1] += cf
                    nf = "near" if max(info[fi["key"]]["dist"], info[fj["key"]]["dist"]) <= NEAR_M else "far"
                    pooled[(mode, V, c, nf)][0] += ag
                    pooled[(mode, V, c, nf)][1] += cf
    table = {}
    for mode in modes:
        for V in ("A", "E", "C"):
            for c in ("within", "across", "all"):
                row = {}
                for nf in ("near", "far"):
                    vals = [agg[(mode, c, k)][0] / sum(agg[(mode, c, k)]) for k, v in info.items()
                            if v["V"] == V and (v["dist"] <= NEAR_M) == (nf == "near") and sum(agg[(mode, c, k)]) > 0]
                    p = pooled[(mode, V, c, nf)]
                    row[nf] = dict(median_view=float(np.median(vals)) if vals else None, n_views=len(vals),
                                   pooled_pairs=p[0] / sum(p) if sum(p) else None)
                table[f"{mode}|{V}|{c}"] = row
    jdump(dict(near_m=NEAR_M, requests=req, views=info, consistency=table), OUT / "scale.json")
    for rk, r in req.items():
        if rk[0] in "AE" or rk in ("C1", "C2"):
            print(rk, {k: r[k] for k in ("views", "views_seen", "s_req", "s_req_mask",
                                         "seen_view_scale_p0_p10_p50_p90_p100", "seen_view_spread_max_over_min")})
    c_s = [r["s_req"] for rk, r in req.items() if rk[0] == "C" and r["s_req"]]
    print("C per-request seen scale p0/p50/p100:", np.percentile(c_s, [0, 50, 100]).round(2).tolist() if c_s else None,
          f"({len(c_s)} of {sum(1 for rk in req if rk[0] == 'C')} requests)")
    fmt = lambda x: "-" if x is None else f"{x:.2f}"
    for key, row in table.items():
        mode, V, c = key.split("|")
        if (V == "E" and c != "all") or (V == "C" and c != "all") or (V == "A" and c == "all" and mode != "raw"):
            continue
        print(f"{mode:14s} {V} {c:7s} near {fmt(row['near']['median_view'])} ({row['near']['n_views']}, pooled "
              f"{fmt(row['near']['pooled_pairs'])})  far {fmt(row['far']['median_view'])} ({row['far']['n_views']}, "
              f"pooled {fmt(row['far']['pooled_pairs'])})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("read").set_defaults(fn=cmd_read)
    sub.add_parser("scale").set_defaults(fn=cmd_scale)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
