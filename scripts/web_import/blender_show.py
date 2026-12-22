"""Step 4, inside the Studio window that holds work/web/web_light.blend alone (bridge exec). Offline.

Pictures after view-planning-v2's scripts/proto/vp2_cam_draw.py rules (small cameras of one size, a thin line to what
each looks at, one class per image with the others as grey dots, big Russian caption, top and side views).
The caller sets STAGE first: "build" (groups; UI hidden), "classes" (PNGs 01-04), "compare" (PNGs 05-06), "finish"
(UI back, overview of the "web" scene, file saved). Output: work/web/show/NN_*.png.
"""
import json
import pathlib

import bpy
import numpy as np

ROOT = pathlib.Path(r"C:/dev/gigasplat-wt/web-import/work/web")
CAMDRAW = r"C:/dev/gigasplat-wt/view-planning-v2/scripts/proto/vp2_cam_draw.py"
exec(open(CAMDRAW, encoding="utf-8").read())  # noqa: S102 - the project's own drawing prototype
OUT = ROOT / "show"
OUT.mkdir(exist_ok=True)
T = json.loads((ROOT / "analysis_np" / "triage.json").read_text(encoding="utf-8"))
rows = T["cameras"]
sc = bpy.data.scenes["web"]
GROUPS = {"all": (0.92, 0.92, 0.92), "keep": (0.2, 0.85, 0.3), "remove": (0.95, 0.25, 0.2),
          "regenerate": (1.0, 0.6, 0.1), "new": (0.2, 0.7, 1.0)}
C2W = np.array([r["c2w"] for r in rows])
NEW = np.array([v["c2w"] for v in T["new_views"]]).reshape(-1, 4, 4)
centres = np.concatenate([C2W[:, :3, 3], NEW[:, :3, 3]])
LO, HI = centres.min(0) - 12, centres.max(0) + 12
EXTENT = float(np.linalg.norm(HI - LO))
STAGE = globals().get("STAGE", "build")
CAP_TOP = 64  # below the window's tool header


def layer(name):
    return sc.view_layers[0].layer_collection.children.get(name)


def show_only(groups, atlas_points=False):
    for g in GROUPS:
        c = bpy.data.collections.get(f"web show {g}")
        if c:
            c.hide_viewport = g not in groups
    lc = layer("web cameras (Atlas)")
    if lc:
        lc.exclude = not atlas_points


def splat_sample(k=60000):
    o = bpy.data.objects["web splats (display 500k)"]
    attr = o.data.attributes["position"]
    buf = np.empty(len(attr.data) * 3, np.float32)
    attr.data.foreach_get("vector", buf)
    p = buf.reshape(-1, 3)
    return p[np.random.default_rng(0).choice(len(p), min(k, len(p)), replace=False)]


def cls(name):
    return [r for r in rows if r["class"] == name]


def clip_box(lo, hi):
    """Viewport clipping box (Alt+B): cuts the splats' sky dome above the cameras out of the top view."""
    rv = view3d()[3].region_3d
    if lo is None:
        rv.use_clip_planes = False
        return
    planes = [(1, 0, 0, -lo[0]), (-1, 0, 0, hi[0]), (0, 1, 0, -lo[1]), (0, -1, 0, hi[1]), (0, 0, 1, -lo[2]),
              (0, 0, -1, hi[2])]
    rv.clip_planes = planes
    rv.use_clip_planes = True


def two_views(title_rows, path, splats=False):
    shots = []
    cap_px = caption_height([(len(title_rows), 34)]) + CAP_TOP
    bpy.data.collections["web splats"].hide_viewport = not splats
    for kind in ("top", "side_x"):
        set_ortho(kind, LO, HI, cap_px=cap_px)
        if splats:
            z_hi = HI[2] - 10 if kind == "top" else HI[2] + 40
            clip_box(LO - np.array([0, 0, 40]), np.array([HI[0], HI[1], z_hi]))
        fit(kind)
        shots.append(grab())
        clip_box(None, None)
    bpy.data.collections["web splats"].hide_viewport = False
    return save_png(shots, OUT / path)


if STAGE == "build":
    ui(False)
    cloud = splat_sample()
    for g, rgb in GROUPS.items():
        c = group_collection(sc, f"web show {g}")
        if g == "all":
            draw_group(c, "all", C2W, rgb, EXTENT, 144, 720 / 1280, cloud=cloud, frustums=False)
        elif g == "new":
            if len(NEW):
                draw_group(c, "new", NEW, rgb, EXTENT, 144, 720 / 1280, cloud=cloud,
                           labels=[f"N{k + 1}" for k in range(len(NEW))], label_px=20)
        else:
            sel = cls(g)
            draw_group(c, g, np.array([r["c2w"] for r in sel]), rgb, EXTENT, 144, 720 / 1280, cloud=cloud,
                       labels=[f"{r['n']:03d}" for r in sel] if g == "regenerate" else None, label_px=20)
            others = np.array([[r["c2w"][i][3] for i in range(3)] for r in rows if r["class"] != g])
            draw_context(c, others, EXTENT)
    print("groups built", {g: len(bpy.data.collections[f'web show {g}'].objects) for g in GROUPS})

elif STAGE == "classes":
    n = {k: len(cls(k)) for k in ("keep", "remove", "regenerate")}
    cov = T["coverage"]
    cost = T["cost"]
    W_, G_ = (0.95, 0.95, 0.95), (0.65, 0.65, 0.65)
    specs = [
        ("all", [("Весь импорт из веб-интерфейса: 65 кадров", W_),
                 ("облака точек кадров 1,19 млн; линия = путь по порядку генерации; сплаты: 05, 06", G_),
                 ("точка = камера, линия = куда смотрит; сверху вид сверху, снизу вид сбоку", G_)],
         "01_import_splats_path.png", ["all"]),
        ("keep", [(f"ОСТАВИТЬ: {n['keep']} камер (с фото 000)", GROUPS["keep"]),
                  (f"держат {T['greedy_curve'][T['n_subset'] - 1][0]:.0%} покрытия пути и "
                   f"{T['greedy_curve'][T['n_subset'] - 1][1]:.0%} двойного", G_),
                  ("серые точки = остальные камеры", G_)], "02_keep.png", ["keep"]),
        ("remove", [(f"УДАЛИТЬ: {n['remove']} камер", GROUPS["remove"]),
                    ("всё, что они видят, уже видят оставленные (у каждой < 0,4 % лучей)", G_),
                    ("серые точки = остальные камеры", G_)], "03_remove.png", ["remove"]),
        ("regenerate", [(f"ПЕРЕГЕНЕРИРОВАТЬ: {n['regenerate']} камеры + НОВЫЕ ВИДЫ: {len(NEW)}", GROUPS["regenerate"]),
                        ("оранжевые: нужны для покрытия, но геометрия не сходится с соседями (20-23 %)", G_),
                        (f"голубые N1-N{len(NEW)}: дыры ниже 45° с 25 % до 2,5 %; цена >= {cost['batched_ge']:,} кр."
                         .replace(",", " "), GROUPS["new"])], "04_regenerate_new.png", ["regenerate", "new"]),
    ]
    out = []
    for g, title, fname, groups in specs:
        show_only(groups, atlas_points=(g == "all"))
        c = bpy.data.collections[f"web show {groups[0]}"]
        for kind in ("top", "side_x"):
            caption(c, f"caption {kind}", title if kind == "top" else title[:1] + [("вид сбоку", (0.65, 0.65, 0.65))],
                    34, CAP_TOP, view=kind)
        out.append(two_views(title, fname))
        for o in [o for o in c.objects if o.name.startswith(CAM_PFX + "caption")]:
            bpy.data.objects.remove(o, do_unlink=True)
    print("\n".join(out))

elif STAGE == "compare":
    keep = sorted(cls("keep"), key=lambda r: -r["confirmed"])
    pick = [keep[0]] + [max(keep[1:], key=lambda r: np.linalg.norm(np.subtract(r["pos"], keep[0]["pos"])) *
                            r["confirmed"])]
    show_only([], atlas_points=False)
    bpy.data.collections["web path"].hide_viewport = True
    _, _, reg, sp = view3d()
    sp.shading.type = "MATERIAL"
    out = []
    for k, r in enumerate(pick):
        name = f"web {r['n']:03d}"
        view(f"camera:{name}")
        redraw(3)
        top = grab()
        img = bpy.data.images.load(str(ROOT / "frames" / f"{r['n']:03d}.jpg"), check_existing=False)
        w, h = img.size
        px = np.empty(w * h * 4, np.float32)
        img.pixels.foreach_get(px)
        bpy.data.images.remove(img)
        px = px.reshape(h, w, 4)
        tw = top.shape[1]
        th = int(round(h * tw / w))
        ys = (np.arange(th) * h / th).astype(int)
        xs = (np.arange(tw) * w / tw).astype(int)
        gen = px[ys][:, xs]
        out.append(save_png([top, gen], OUT / f"0{5 + k}_camera_{r['n']:03d}_splats_vs_frame.png"))
    sp.shading.type = "SOLID"
    bpy.data.collections["web path"].hide_viewport = False
    print("\n".join(out), [p["n"] for p in pick])

elif STAGE == "finish":
    show_only([], atlas_points=True)
    ui(True)
    _, _, reg, sp = view3d()
    sp.shading.type, sp.shading.color_type = "SOLID", "VERTEX"
    rv = sp.region_3d
    rv.view_perspective = "PERSP"
    view("overview")
    bpy.ops.wm.save_mainfile()
    print("overview, saved", bpy.data.filepath)
