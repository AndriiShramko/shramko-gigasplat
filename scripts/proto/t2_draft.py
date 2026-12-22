"""SH-T2e: paid request 1 views and the draft splat of «тест 2» in the t2 window frame, and a correct splat render.

The draft (World Labs posedImages2Splats, ``draft.spz``) and the 28 views of request 1 (``frames.json``) are in the
Atlas "rub" world of his walk: the pilot sent the planner's cameras through ``walk_plan.plan_to_rub`` (the inverse of
``rub_to_plan(frame_fix) = frame_fix @ ply_to_tree_frame()``, no translation). The t2 window draws his points.npz in the
planner frame with an identity matrix, so the draft lands there through the same 3 x 3 (``rub_to_window``).

``ewa_render`` is a numpy EWA splat renderer (3DGS forward pass: 3D covariance -> 2D by the projection Jacobian plus
the 0.3 px low-pass, depth-sorted front-to-back alpha blending per pixel, alpha <= 0.99, contributions under 1/255
dropped). The pilot's oracle (``geometry.render.render``, nearest disc, no blending) is only a presence check.

    python -X utf8 scripts/proto/t2_draft.py prep        # window npz + views.json + his.json  (work/show/t2/draft)
    python -X utf8 scripts/proto/t2_draft.py renders     # draft_vs_views.jpg, draft_discs.jpg, discs.json
    python -X utf8 scripts/proto/t2_draft.py ncc <render.png> <out.json>   # overlay with his 000.jpg
"""
from __future__ import annotations

import gzip
import json
import math
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
for _p in (str(ROOT), str(ROOT / "scripts" / "proto")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

PILOT = pathlib.Path("C:/dev/gigasplat-wt/pilot-run/work/pilot/t2_p1")
P1 = PILOT / "p1"
DRAFT = PILOT / "draft"
SPZ = DRAFT / "real" / "draft.spz"
WEB_T2 = pathlib.Path("C:/dev/gigasplat-wt/web-import/work/web_t2")
OUT = ROOT / "work" / "show" / "t2"
SH_C0 = 0.28209479177387814
VERDICT_RGB = {"pass": (0.15, 0.85, 0.2), "warn": (1.0, 0.85, 0.1), "fail": (1.0, 0.12, 0.1)}
VERDICT_RU = {"pass": "пройдено", "warn": "предупреждение", "fail": "не прошёл"}
DISPLAY_MIN_OPACITY = 0.15


def jload(p):
    return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))


def frame_fix():
    return np.asarray(jload(WEB_T2 / "tree_his.json")["frame_fix"], np.float64)


def rub_to_window(ff=None) -> np.ndarray:
    """Atlas rub world -> the t2 window (planner frame, Z up): frame_fix @ (PLY flip, Y-up -> Z-up)."""
    from growth_tree_show import ply_to_tree_frame

    ff = frame_fix() if ff is None else np.asarray(ff, np.float64)
    return ff[:3, :3] @ ply_to_tree_frame()


def quat_wxyz_to_mat(q) -> np.ndarray:
    q = np.asarray(q, np.float64)
    q = q / np.linalg.norm(q, axis=-1, keepdims=True)
    w, x, y, z = q[..., 0], q[..., 1], q[..., 2], q[..., 3]
    return np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], -1),
                     np.stack([2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], -1),
                     np.stack([2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], -1)], -2)


def spz_flags(path=SPZ) -> int:
    raw = pathlib.Path(path).read_bytes()
    head = gzip.decompress(raw)[:16] if raw[:2] == b"\x1f\x8b" else raw[:16]
    return head[14]


def load_draft(path=SPZ, M=None) -> dict:
    """The draft as gaussians in the window frame: pos, rot (3 x 3 per splat), scale, rgb (sRGB 0-1, SH0), opacity."""
    from gigasplat.geometry.spz import read_spz
    from gigasplat.geometry.splats import sigmoid

    s = read_spz(path)
    M = rub_to_window() if M is None else np.asarray(M, np.float64)
    return dict(pos=np.asarray(s.pos, np.float64) @ M.T, rot=M @ quat_wxyz_to_mat(s.quat),
                scale=np.exp(np.asarray(s.log_scale, np.float64)),
                rgb=np.clip(0.5 + SH_C0 * np.asarray(s.f_dc, np.float64), 0.0, 1.0),
                opacity=np.asarray(sigmoid(np.asarray(s.logit_opacity, np.float64))),
                antialiased=bool(spz_flags(path) & 1))


def rub_c2w(extr, M) -> np.ndarray:
    from gigasplat.api import convert

    c = convert.frame_to_c2w(extr)
    out = np.eye(4)
    out[:3, :3], out[:3, 3] = M @ c[:3, :3], M @ c[:3, 3]
    return out


def request_views(M=None) -> list[dict]:
    """The 28 views of paid request 1 in the window frame with their verdict and generated image."""
    M = rub_to_window() if M is None else M
    fr = jload(P1 / "real" / "frames.json")["frames"]
    ver = {v["frame"].split("/")[-1]: v["verdict"] for v in jload(P1 / "report" / "verdict.json")["frames"]}
    out = []
    for f in fr:
        cam = f["camera"]
        out.append(dict(name=f["name"], c2w=rub_c2w(cam["extrinsics"], M).tolist(), intr=cam["intrinsics"],
                        image=str(P1 / "real" / f["image"]), verdict=ver[f["name"]]))
    return out


def his_cameras() -> list[dict]:
    """His 11 frames (tree_his.json: already in the planner frame = window frame)."""
    out = []
    for v in jload(WEB_T2 / "tree_his.json")["views"]:
        w, h = int(v["w"]), int(v["h"])
        fx = w / 2 / math.tan(math.radians(v["fov_h_deg"]) / 2)
        out.append(dict(name=f"{int(v['frame']):03d}", c2w=v["c2w"],
                        intr=dict(fx=fx, fy=fx, cx=w / 2, cy=h / 2, width=w, height=h),
                        image=str(WEB_T2 / "frames" / f"{int(v['frame']):03d}.jpg")))
    return out


def scaled(intr, k):
    return dict(fx=intr["fx"] / k, fy=intr["fy"] / k, cx=intr["cx"] / k, cy=intr["cy"] / k,
                width=int(round(intr["width"] / k)), height=int(round(intr["height"] / k)))


def project(G, c2w, intr, near=0.1):
    """Per splat: pixel centre (u, v), depth, conic (a, b, c), effective opacity, pixel box; only splats that can draw."""
    c2w = np.asarray(c2w, np.float64)
    R, t = c2w[:3, :3], c2w[:3, 3]
    W = np.diag([1.0, -1.0, -1.0]) @ R.T                     # world -> camera x right, y down, z forward
    q = (G["pos"] - t) @ W.T
    z = q[:, 2]
    fx, fy, cx, cy = intr["fx"], intr["fy"], intr["cx"], intr["cy"]
    w, h = int(intr["width"]), int(intr["height"])
    ok = (z > near) & (G["opacity"] >= 1.0 / 255.0)
    idx = np.nonzero(ok)[0]
    q, z = q[idx], z[idx]
    limx, limy = 1.3 * (w / 2) / fx, 1.3 * (h / 2) / fy
    tx = np.clip(q[:, 0] / z, -limx, limx) * z
    ty = np.clip(q[:, 1] / z, -limy, limy) * z
    J = np.zeros((len(idx), 2, 3))
    J[:, 0, 0], J[:, 0, 2] = fx / z, -fx * tx / (z * z)
    J[:, 1, 1], J[:, 1, 2] = fy / z, -fy * ty / (z * z)
    RS = G["rot"][idx] * G["scale"][idx][:, None, :]
    Sw = RS @ RS.transpose(0, 2, 1)
    T = J @ W
    S2 = T @ Sw @ T.transpose(0, 2, 1)
    det0 = S2[:, 0, 0] * S2[:, 1, 1] - S2[:, 0, 1] ** 2
    S2[:, 0, 0] += 0.3
    S2[:, 1, 1] += 0.3
    det = S2[:, 0, 0] * S2[:, 1, 1] - S2[:, 0, 1] ** 2
    op = G["opacity"][idx].copy()
    if G.get("antialiased"):
        op *= np.sqrt(np.clip(det0 / det, 0.0, 1.0))
    u = fx * q[:, 0] / z + cx
    v = fy * q[:, 1] / z + cy
    d2 = 2.0 * np.log(np.maximum(255.0 * op, 1.0))           # alpha >= 1/255 inside this Mahalanobis radius
    hx, hy = np.sqrt(d2 * S2[:, 0, 0]), np.sqrt(d2 * S2[:, 1, 1])
    x0 = np.clip(np.floor(u - hx), 0, w).astype(np.int64)
    x1 = np.clip(np.ceil(u + hx) + 1, 0, w).astype(np.int64)
    y0 = np.clip(np.floor(v - hy), 0, h).astype(np.int64)
    y1 = np.clip(np.ceil(v + hy) + 1, 0, h).astype(np.int64)
    good = (x1 > x0) & (y1 > y0) & (det > 0) & (d2 > 0)
    a, b, c = S2[:, 1, 1] / det, -S2[:, 0, 1] / det, S2[:, 0, 0] / det
    sel = np.nonzero(good)[0]
    return dict(i=idx[sel], u=u[sel], v=v[sel], z=z[sel], a=a[sel], b=b[sel], c=c[sel], op=op[sel],
                x0=x0[sel], x1=x1[sel], y0=y0[sel], y1=y1[sel], w=w, h=h)


def _band(P, rgb, rank, yb0, yb1, out, acc, dep):
    w = P["w"]
    m = np.nonzero((P["y0"] < yb1) & (P["y1"] > yb0))[0]
    if not len(m):
        return
    x0, x1 = P["x0"][m], P["x1"][m]
    y0, y1 = np.maximum(P["y0"][m], yb0), np.minimum(P["y1"][m], yb1)
    wx, cnt = x1 - x0, (x1 - x0) * (y1 - y0)
    tot = int(cnt.sum())
    k = np.repeat(np.arange(len(m)), cnt)
    loc = np.arange(tot, dtype=np.int64) - np.repeat(np.cumsum(cnt) - cnt, cnt)
    px = x0[k] + loc % wx[k]
    py = y0[k] + loc // wx[k]
    del loc
    s = m[k]
    dx, dy = px + 0.5 - P["u"][s], py + 0.5 - P["v"][s]
    power = -0.5 * (P["a"][s] * dx * dx + P["c"][s] * dy * dy) - P["b"][s] * dx * dy
    alpha = np.minimum(0.99, P["op"][s] * np.exp(np.minimum(power, 0.0)))
    keep = (alpha >= 1.0 / 255.0) & (power <= 0.0)
    s, alpha = s[keep], alpha[keep]
    pix = (py[keep] - yb0) * w + px[keep]
    del px, py, dx, dy, power, keep, k
    o = np.argsort(pix * len(rank) + rank[s], kind="stable")
    pix, s, alpha = pix[o], s[o], alpha[o]
    lg = np.log1p(-alpha)
    excl = np.cumsum(lg) - lg
    first = np.ones(len(pix), bool)
    first[1:] = pix[1:] != pix[:-1]
    start = np.maximum.accumulate(np.where(first, np.arange(len(pix)), 0))
    wgt = alpha * np.exp(excl - excl[start])
    n = (yb1 - yb0) * w
    for ch in range(3):
        out[yb0 * w:yb1 * w, ch] += np.bincount(pix, wgt * rgb[P["i"][s], ch], minlength=n)
    acc[yb0 * w:yb1 * w] += np.bincount(pix, wgt, minlength=n)
    dep[yb0 * w:yb1 * w] += np.bincount(pix, wgt * P["z"][s], minlength=n)


def ewa_render(G, c2w, intr, max_pairs=6_000_000, bg=0.0):
    """-> rgb (h, w, 3) sRGB 0-1 over ``bg``, alpha (h, w), depth (h, w; weighted mean, nan where alpha < 0.05)."""
    P = project(G, c2w, intr)
    w, h = P["w"], P["h"]
    rank = np.empty(len(P["z"]), np.int64)
    rank[np.argsort(P["z"])] = np.arange(len(P["z"]))
    out, acc, dep = np.zeros((w * h, 3)), np.zeros(w * h), np.zeros(w * h)
    bands, b0 = [], 0
    while b0 < h:                                      # bands sized by their pair count
        b1 = min(h, b0 + 64)
        while b1 - b0 > 1:
            m = (P["y0"] < b1) & (P["y1"] > b0)
            cnt = ((P["x1"][m] - P["x0"][m]) * (np.minimum(P["y1"][m], b1) - np.maximum(P["y0"][m], b0))).sum()
            if cnt <= max_pairs:
                break
            b1 = b0 + (b1 - b0) // 2
        bands.append((b0, b1))
        b0 = b1
    for yb0, yb1 in bands:
        _band(P, G["rgb"], rank, yb0, yb1, out, acc, dep)
    rgb = out + (1.0 - acc)[:, None] * bg
    depth = np.where(acc > 0.05, dep / np.maximum(acc, 1e-9), np.nan)
    return rgb.reshape(h, w, 3), acc.reshape(h, w), depth.reshape(h, w)


def to_u8(rgb):
    return (np.clip(rgb, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


def ncc_000(G, out_dir, k=4, name="draft_from000"):
    """EWA render from his camera 000 at 1/k, overlay with 000.jpg (t2_world_check.overlay: gradient NCC at shift 0)."""
    from PIL import Image
    from t2_world_check import overlay

    cam = his_cameras()[0]
    rgb, _, _ = ewa_render(G, cam["c2w"], scaled(cam["intr"], k))
    out_dir = pathlib.Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rp = out_dir / f"{name}_render.png"
    Image.fromarray(to_u8(rgb)).save(rp)
    return overlay(rp, cam["image"], out_dir / f"{name}_overlay.png", 68.014)


def prep(out=OUT / "draft"):
    """Window inputs: draft splat centres (opacity >= DISPLAY_MIN_OPACITY) as points.npz P, C; the 28 views; his 000."""
    out.mkdir(parents=True, exist_ok=True)
    G = load_draft()
    keep = G["opacity"] >= DISPLAY_MIN_OPACITY
    np.savez_compressed(out / "draft_window.npz", P=G["pos"][keep].astype(np.float32), C=to_u8(G["rgb"][keep]))
    views = request_views()
    (out / "views.json").write_text(json.dumps(dict(views=views, verdict_rgb=VERDICT_RGB, verdict_ru=VERDICT_RU),
                                               ensure_ascii=False, indent=1), encoding="utf-8")
    info = dict(splats=len(G["pos"]), shown=int(keep.sum()), min_opacity=DISPLAY_MIN_OPACITY,
                antialiased=G["antialiased"], M=rub_to_window().round(6).tolist(),
                verdicts={v: sum(x["verdict"] == v for x in views) for v in VERDICT_RGB},
                pos_p5_p50_p95=np.quantile(G["pos"][keep], [0.05, 0.5, 0.95], axis=0).round(2).tolist())
    (out / "prep.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    return info


def font(size):
    from PIL import ImageFont

    for f in ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/segoeui.ttf"):
        if pathlib.Path(f).is_file():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def label(img, text, size=22):
    from PIL import ImageDraw

    d = ImageDraw.Draw(img)
    f = font(size)
    x0, y0, x1, y1 = d.textbbox((8, 6), text, font=f)
    d.rectangle((x0 - 4, y0 - 3, x1 + 4, y1 + 3), fill=(0, 0, 0))
    d.text((8, 6), text, fill=(255, 255, 255), font=f)
    return img


def colour_share(rgb01, colour):
    """Pixels of the planted colour: the pilot's ``t2_p1.colour_mask`` rule (appears: share >= 0.15)."""
    r, g, b = rgb01[..., 0], rgb01[..., 1], rgb01[..., 2]
    if colour == "red":
        return (r >= 0.5) & (r - np.maximum(g, b) >= 0.35)
    return (b >= 0.5) & (b - np.maximum(r, g) >= 0.35)


def renders(out=OUT, k=2):
    """draft_vs_views.jpg (6 cameras, World Labs view or his frame | EWA render) and draft_discs.jpg."""
    from PIL import Image

    G = load_draft()
    his = {c["name"]: c for c in his_cameras()}
    views = {v["name"]: v for v in request_views()}
    rows = [("кадр Андрея 000 (фото)", his["000"]), ("кадр Андрея 003", his["003"])]
    rows += [(f"вид World Labs {n} ({VERDICT_RU[views[n]['verdict']]})", views[n])
             for n in ("01_N0-S30P0", "20_N3-Y0P0", "25_N6-Y180P0", "27_N11-Y90P-45")]
    tiles, rep = [], dict(renderer="numpy EWA (t2_draft.ewa_render), 1/%d resolution" % k, rows=[])
    for lab, cam in rows:
        intr = scaled(cam["intr"], k)
        rgb, acc, _ = ewa_render(G, cam["c2w"], intr)
        left = Image.open(cam["image"]).convert("RGB").resize((intr["width"], intr["height"]), Image.LANCZOS)
        right = Image.fromarray(to_u8(rgb))
        label(left, lab)
        label(right, f"черновой сплав · покрыто {np.mean(acc > 0.5):.0%}")
        row = Image.new("RGB", (2 * intr["width"] + 6, intr["height"]), (40, 40, 40))
        row.paste(left, (0, 0))
        row.paste(right, (intr["width"] + 6, 0))
        tiles.append(row)
        rep["rows"].append(dict(label=lab, covered_alpha_gt_half=round(float(np.mean(acc > 0.5)), 3),
                                mean_alpha=round(float(acc.mean()), 3)))
    W = tiles[0].width
    head = label(Image.new("RGB", (W, 40), (0, 0, 0)), "вид World Labs | черновой сплав  (слева кадр, справа "
                 "правильный рендер сплава с альфа-смешением)", 22)
    sheet = Image.new("RGB", (W, 40 + sum(t.height + 6 for t in tiles)), (40, 40, 40))
    sheet.paste(head, (0, 0))
    y = 40
    for t in tiles:
        sheet.paste(t, (0, y))
        y += t.height + 6
    sheet.save(out / "draft_vs_views.jpg", quality=90)

    plan = jload(DRAFT / "plan.json")["planted"]
    crops, discs = [], {}
    for colour, cap in (("red", "красный без маски"), ("blue", "синий под маской")):
        p = plan[colour]
        cam = views[p["view"]]
        (cx, cy), r = p["centre_px"], p["radius_px"]
        x0, y0 = int(max(0, cx - 2 * r)), int(max(0, cy - 2 * r))
        x1, y1 = int(min(1280, cx + 2 * r + 1)), int(min(720, cy + 2 * r + 1))
        intr = dict(cam["intr"], cx=cam["intr"]["cx"] - x0, cy=cam["intr"]["cy"] - y0, width=x1 - x0, height=y1 - y0)
        rgb, acc, depth = ewa_render(G, cam["c2w"], intr)
        yy, xx = np.mgrid[y0:y1, x0:x1]
        inside = (xx + 0.5 - cx) ** 2 + (yy + 0.5 - cy) ** 2 <= r * r
        m = colour_share(rgb, colour)
        share = float(m[inside].mean())
        planted = Image.open(p["image"]).convert("RGB").crop((x0, y0, x1, y1))
        seen = np.asarray(planted, float) / 255.0
        planted_share = float(colour_share(seen, colour)[inside].mean())
        pts = None
        if m.any() and np.isfinite(depth[m]).any():
            ok = m & np.isfinite(depth)
            u, v, zz = xx[ok] + 0.5, yy[ok] + 0.5, depth[ok]
            I = cam["intr"]
            c2w = np.asarray(cam["c2w"])
            q = np.stack([(u - I["cx"]) / I["fx"] * zz, -(v - I["cy"]) / I["fy"] * zz, -zz], 1)
            pts = (q @ c2w[:3, :3].T + c2w[:3, 3]).mean(0).round(3).tolist()
        discs[colour] = dict(view=p["view"], masked=p["masked"], share_in_disc=round(share, 4),
                             planted_share=round(planted_share, 4), appears=share >= 0.15, centre_world=pts,
                             camera=cam["c2w"])
        sc = 2
        a = label(planted.resize(((x1 - x0) * sc, (y1 - y0) * sc)), f"{cap}: отправленный кадр", 20)
        b = label(Image.fromarray(to_u8(rgb)).resize(((x1 - x0) * sc, (y1 - y0) * sc)),
                  f"{cap}: сплав, доля цвета {share:.0%}", 20)
        col = Image.new("RGB", (a.width, a.height * 2 + 6), (40, 40, 40))
        col.paste(a, (0, 0))
        col.paste(b, (0, a.height + 6))
        crops.append(col)
    sheet = Image.new("RGB", (sum(c.width for c in crops) + 6, 40 + max(c.height for c in crops)), (40, 40, 40))
    sheet.paste(label(Image.new("RGB", (sheet.width, 40), (0, 0, 0)), "красный без маски | синий под маской", 22), (0, 0))
    sheet.paste(crops[0], (0, 40))
    sheet.paste(crops[1], (crops[0].width + 6, 40))
    sheet.save(out / "draft_discs.jpg", quality=90)
    rep["discs"] = discs
    (out / "draft" / "renders.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return rep


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "prep":
        print(json.dumps(prep(), indent=1))
    elif cmd == "renders":
        print(json.dumps(renders(), ensure_ascii=False, indent=1)[:3000])
    elif cmd == "ncc":
        from t2_world_check import overlay

        res = overlay(sys.argv[2], his_cameras()[0]["image"], sys.argv[3].replace(".json", "_overlay.png"), 68.014)
        pathlib.Path(sys.argv[3]).write_text(json.dumps(res, indent=1), encoding="utf-8")
        print(json.dumps(res))
    elif cmd == "probe":
        k = int(sys.argv[2]) if len(sys.argv) > 2 else 4
        import time

        t0 = time.time()
        G = load_draft()
        print(json.dumps(ncc_000(G, OUT / "draft", k)), round(time.time() - t0, 1), "s")
