"""Lane Show SH2 step 1: which frame are «His 65» in, and where do they stand over the mexica ground.

    <blender-panel venv python> -X utf8 scripts/proto/show_sh2_his65.py

His 65 = web-import/work/web/cameras.json (World Labs NOVA walk of 20.12: frame 000 = his posed photo, 001-064
generated; Atlas «rub» camera axes, y up). The mexica splats = the PLY export of the same world (S17 G2: the PLY
z-buffer equals his refined SPZ under identity). The show places both with Rp = frame_fix @ ply_to_tree_frame().

Evidence, all read-only inputs, outputs to work/show/sh2/:
- photo: his frame 000 under Rp against the plan's own photo_pose (S20d tree.json);
- reprojection: our splats (work/show/mexica/points.npz, tree frame, 300 k with colours) rendered through his cameras
  and correlated with his frames (frames/NNN.jpg) for the camera positions as built and for alternative frames
  (eye height over the surface below, export scale 0.5 / 2 about frame 000, 5 / 10 m lower); the true frame scores
  highest;
- heights over the surface right below (his cameras, and the S20d stations as the control);
- pictures: his65_reproj.png, his65_top.png, his65_side.png."""
from __future__ import annotations

import json
import pathlib
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for _p in (str(ROOT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import growth_tree_show as gts  # noqa: E402
import show_sh1  # noqa: E402

WEB = pathlib.Path("C:/dev/gigasplat-wt/web-import/work/web")
S20D = show_sh1.GP / "s20/s20d/mex/tree.json"
OUT = ROOT / "work" / "show" / "sh2"
FRAMES = [0, 9, 18, 27, 37, 46, 55, 64]
W, H = 320, 180
EYE = 1.6


def font(size):
    try:
        return ImageFont.truetype("arial.ttf", size)
    except OSError:
        return ImageFont.load_default()


def surface_below(P, xy, z, r=2.0):
    """z of the surface right under (xy, z): 90th percentile of the splats below within r (XY), or None."""
    d = np.hypot(P[:, 0] - xy[0], P[:, 1] - xy[1])
    zz = P[(d < r) & (P[:, 2] < z - 0.2), 2]
    return float(np.percentile(zz, 90)) if len(zz) >= 5 else None


def render(P, C, R, p, fov_h, w0):
    """Point z-buffer of the splats through a camera (Blender / rub axes: looks -Z, +Y up) at W x H."""
    f = (W / 2) / np.tan(np.radians(fov_h) / 2)
    X = (P - p) @ R  # world -> camera: R^T (P - p) for row vectors
    z = -X[:, 2]
    m = z > 0.3
    u = (W / 2 + f * X[m, 0] / z[m]).astype(int)
    v = (H / 2 - f * X[m, 1] / z[m]).astype(int)
    ok = (u >= 0) & (u < W) & (v >= 0) & (v < H)
    idx, dep, col = v[ok] * W + u[ok], z[m][ok], C[m][ok]
    order = np.argsort(dep)
    first = np.unique(idx[order], return_index=True)[1]
    img = np.zeros((H * W, 3), np.uint8)
    hit = np.zeros(H * W, bool)
    img[idx[order][first]] = col[order][first]
    hit[idx[order][first]] = True
    return img.reshape(H, W, 3), hit.reshape(H, W)


def corr(a, b, hit):
    ga, gb_ = a[hit].astype(float).mean(1), b[hit].astype(float).mean(1)
    if len(ga) < 50:
        return 0.0
    return float(np.corrcoef(ga, gb_)[0, 1])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    tree = json.loads(S20D.read_text(encoding="utf-8"))
    Rp = gts.ply_frame(tree) @ gts.ply_to_tree_frame()
    z = np.load(ROOT / "work/show/mexica/points.npz")
    P, C = z["P"].astype(float), z["C"]
    cams = show_sh1.plain_cams(WEB / "cameras.json")
    Rs = [Rp @ np.asarray(c["R"], float) for c in cams]
    ps = np.array([Rp @ np.asarray(c["p"], float) for c in cams])
    rep = dict(source=str(WEB / "cameras.json"), Rp=Rp.round(6).tolist(), n=len(cams))
    # 1. the photo camera: both sides have it
    ph = tree["photo_pose"]
    c2w = np.asarray(ph["c2w"], float)
    rep["photo"] = dict(his_000=ps[0].round(4).tolist(), plan_photo=c2w[:3, 3].round(4).tolist(),
                        dist_m=round(float(np.linalg.norm(ps[0] - c2w[:3, 3])), 4),
                        fwd_angle_deg=round(float(np.degrees(np.arccos(np.clip(-Rs[0][:, 2] @ -c2w[:3, 2], -1, 1)))), 3),
                        hfov_his=round(cams[0]["fov_h"], 3), hfov_plan=ph.get("hfov"))
    # 2. heights over the surface right below
    below = [surface_below(P, p[:2], p[2]) for p in ps]
    hh = np.array([p[2] - b for p, b in zip(ps, below) if b is not None])
    st = np.array([nd["position"] for nd in tree["nodes"]], float)
    used = {v["node"] for v in tree["views"] if not v["skipped"]}
    st = np.array([nd["position"] for nd in tree["nodes"] if nd["id"] in used], float)
    sb = [surface_below(P, p[:2], p[2]) for p in st]
    sh = np.array([p[2] - b for p, b in zip(st, sb) if b is not None])
    q = lambda a: [round(float(x), 2) for x in np.percentile(a, [10, 50, 90])]  # noqa: E731
    rep["height_his_p10_50_90"], rep["height_his_n"] = q(hh), int(len(hh))
    rep["height_s20d_p10_50_90"], rep["height_s20d_n"] = q(sh), int(len(sh))
    rep["his_z_range"] = [round(float(ps[:, 2].min()), 2), round(float(ps[:, 2].max()), 2)]
    rep["his_within_3m_of_eye"] = int(np.sum(np.abs(hh - EYE) < 1.5))
    # 3. reprojection against his frames for the frame as built and the alternatives
    eye = ps.copy()
    for i, b in enumerate(below):
        if b is not None:
            eye[i, 2] = b + EYE
    variants = {"as built (identity Atlas -> raw PLY, then Rp)": ps,
                f"eye height ({EYE} m over the surface below)": eye,
                "export scale 0.5 about frame 000": ps[0] + 0.5 * (ps - ps[0]),
                "export scale 2 about frame 000": ps[0] + 2.0 * (ps - ps[0]),
                "5 m lower": ps - [0, 0, 5.0], "10 m lower": ps - [0, 0, 10.0]}
    frames = {k: np.asarray(Image.open(WEB / f"frames/{k:03d}.jpg").convert("RGB").resize((W, H), Image.BOX))
              for k in FRAMES}
    scores, renders = {}, {}
    for name, pos in variants.items():
        cs = []
        for k in FRAMES:
            img, hit = render(P, C, Rs[k], pos[k], cams[k]["fov_h"], cams[k]["w"])
            cs.append(corr(img, frames[k], hit))
            renders[(name, k)] = img
        scores[name] = dict(mean=round(float(np.mean(cs)), 3), per_frame=[round(c, 3) for c in cs])
    rep["reprojection_corr"] = scores
    rep["frames"] = FRAMES
    names = list(variants)
    best = max(names, key=lambda n: scores[n]["mean"])
    rep["best"] = best
    # picture: his frame | as built | eye height, three frames
    fnt = font(14)
    show = [0, 27, 55]
    sheet = Image.new("RGB", (3 * W + 40, len(show) * (H + 22) + 30), (25, 25, 25))
    dr = ImageDraw.Draw(sheet)
    heads = ["his frame (Atlas jpg)", "our splats, his camera as built", f"our splats, camera at eye height"]
    for c, t in enumerate(heads):
        dr.text((10 + c * (W + 10), 6), t, fill=(255, 255, 255), font=fnt)
    for r, k in enumerate(show):
        y = 28 + r * (H + 22)
        j = FRAMES.index(k)
        for c, im in enumerate([frames[k], renders[(names[0], k)], renders[(names[1], k)]]):
            sheet.paste(Image.fromarray(im), (10 + c * (W + 10), y))
        dr.text((10, y + H + 2), f"frame {k:03d}: corr as built {scores[names[0]]['per_frame'][j]:.2f}, "
                f"eye height {scores[names[1]]['per_frame'][j]:.2f}; height over surface below "
                f"{(ps[k, 2] - below[k]) if below[k] is not None else float('nan'):.1f} m", fill=(230, 230, 120), font=fnt)
    sheet.save(OUT / "his65_reproj.png")
    top_view(P, C, ps, st, below)
    side_slice(P, C, ps, below)
    (OUT / "his65.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False)[:2400])


def top_view(P, C, ps, st, below, res=0.12):
    allxy = np.vstack([ps[:, :2], st[:, :2]])
    lo, hi = allxy.min(0) - 12, allxy.max(0) + 12
    zc = max(ps[:, 2].max(), st[:, 2].max()) + 3.0  # the World Labs dome above is cut, as in the window
    m = (P[:, 2] < zc) & np.all(P[:, :2] > lo, 1) & np.all(P[:, :2] < hi, 1)
    Q, Cq = P[m], C[m]
    w, h = (np.ceil((hi - lo) / res)).astype(int)
    img = np.full((h, w, 3), 20, np.uint8)
    o = np.argsort(Q[:, 2])  # the highest splat of a pixel wins (seen from above)
    u = ((Q[o, 0] - lo[0]) / res).astype(int).clip(0, w - 1)
    v = ((hi[1] - Q[o, 1]) / res).astype(int).clip(0, h - 1)
    for du in (0, 1):
        for dv in (0, 1):
            img[(v + dv).clip(0, h - 1), (u + du).clip(0, w - 1)] = Cq[o]
    im = Image.fromarray(img)
    dr = ImageDraw.Draw(im)
    fnt, big = font(13), font(18)
    px = lambda p: ((p[0] - lo[0]) / res, (hi[1] - p[1]) / res)  # noqa: E731
    for p in st:
        x, y = px(p)
        dr.ellipse((x - 5, y - 5, x + 5, y + 5), fill=(60, 220, 255))
    for i, p in enumerate(ps):
        x, y = px(p)
        hgt = p[2] - below[i] if below[i] is not None else float("nan")
        col = (255, 80, 80) if not (abs(hgt - EYE) < 1.5) else (80, 255, 80)
        dr.ellipse((x - 6, y - 6, x + 6, y + 6), outline=(255, 255, 255), width=2, fill=col)
        dr.text((x + 7, y - 7), f"{i + 1}:{hgt:.0f}m", fill=(255, 255, 255), font=fnt)
    dr.rectangle((0, 0, w, 52), fill=(0, 0, 0))
    dr.text((8, 4), f"mexica from above (splats below z {zc:.1f}, north up, {res} m/px). Red: His 65 (number: height "
            f"over the surface right below), green if within 1.5 m of eye height; blue: S20d stations",
            fill=(255, 255, 255), font=big)
    im.save(OUT / "his65_top.png")


def side_slice(P, C, ps, below, step=0.5, r=1.5, res=0.15):
    """Side slice unrolled along his walk: splats within r (XY) of the path 000 -> 064, distance along it vs z."""
    seg = np.diff(ps[:, :2], axis=0)
    L = np.concatenate([[0], np.cumsum(np.linalg.norm(seg, axis=1))])
    s = np.arange(0, L[-1], step)
    xy = np.stack([np.interp(s, L, ps[:, 0]), np.interp(s, L, ps[:, 1])], 1)
    key = lambda a: np.floor(a[:, 0]).astype(np.int64) * 100003 + np.floor(a[:, 1]).astype(np.int64)  # noqa: E731
    kp = key(P[:, :2])
    o = np.argsort(kp)
    ks = kp[o]
    pts_s, pts_i = [], []
    for j, q in enumerate(xy):
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                kk = (np.floor(q[0]) + dx).astype(np.int64) * 100003 + (np.floor(q[1]) + dy).astype(np.int64)
                a, b = np.searchsorted(ks, kk), np.searchsorted(ks, kk, side="right")
                if b > a:
                    ii = o[a:b]
                    ii = ii[np.hypot(P[ii, 0] - q[0], P[ii, 1] - q[1]) < r]
                    pts_i.append(ii)
                    pts_s.append(np.full(len(ii), s[j]))
    ii, ss = np.concatenate(pts_i), np.concatenate(pts_s)
    zlo, zhi = min(P[ii, 2].min(), ps[:, 2].min()) - 2, ps[:, 2].max() + 6
    keep = P[ii, 2] < zhi
    ii, ss = ii[keep], ss[keep]
    w, h = int(L[-1] / res) + 40, int((zhi - zlo) / res) + 60
    img = np.full((h, w, 3), 20, np.uint8)
    u = (20 + ss / res).astype(int).clip(0, w - 1)
    v = (50 + (zhi - P[ii, 2]) / res).astype(int).clip(0, h - 1)
    img[v, u] = C[ii]
    im = Image.fromarray(img)
    dr = ImageDraw.Draw(im)
    fnt, big = font(13), font(18)
    for i, p in enumerate(ps):
        x, y = 20 + L[i] / res, 50 + (zhi - p[2]) / res
        if below[i] is not None:
            yb = 50 + (zhi - below[i] - EYE) / res
            dr.line((x - 8, yb, x + 8, yb), fill=(80, 255, 80), width=2)
        dr.ellipse((x - 6, y - 6, x + 6, y + 6), outline=(255, 255, 255), width=2, fill=(255, 80, 80))
        if i % 4 == 0 or i == len(ps) - 1:
            dr.text((x + 7, y - 16), str(i + 1), fill=(255, 255, 255), font=fnt)
    dr.rectangle((0, 0, w, 40), fill=(0, 0, 0))
    dr.text((8, 4), f"Side slice along his walk 1 -> 65 (splats within {r} m of the path, {res} m/px, up is up). "
            f"Red: His 65; green tick: eye height ({EYE} m) over the surface right below", fill=(255, 255, 255), font=big)
    im.save(OUT / "his65_side.png")


if __name__ == "__main__":
    main()
