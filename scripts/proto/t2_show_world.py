"""The world of «тест 2» made of large wide requests, in the open t2 window: every bought camera by its verdict, the walk, and
the splats trained from these views, drawn as splats by Blender's own 3DGS import. The live view ends on the walk, looking ahead,
the scene alone; cameras and path wait in their collections behind the eye icon.

    python -X utf8 scripts/proto/t2_show_world.py --splats <3dgs .ply> --bought <request folder> [...] --shots <folder> [--prefix x_]

Uses the drawing of ``t2_show_batch.py`` (collection «партия» is replaced, the rest of the file stays hidden). Writes
``<prefix>top.png`` and ``<prefix>start.png``. Exit 1 when the window holds other cameras than the folders.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import t2_draft as td  # noqa: E402
import t2_show_batch as sb  # noqa: E402


SPLATS = """
import numpy as np
from mathutils import Euler, Quaternion, Vector
sys.path[:0] = [r"{root}", r"{root}/scripts/proto"]
import growth_tree_blend as gb
old = [o for o in bpy.data.objects if o.name.startswith("Сплаты нового мира")]
for o in old:
    d = o.data
    bpy.data.objects.remove(o, do_unlink=True)
    if d.users == 0:
        bpy.data.pointclouds.remove(d)
bpy.data.objects["партия точки"].hide_set(True)
ob = gb.splat_points("Сплаты нового мира", r"{ply}", np.array({M}), bpy.data.collections["партия · точки"])
ob = ob[0] if isinstance(ob, tuple) else ob
for area in (a for w in bpy.context.window_manager.windows for a in w.screen.areas if a.type == "VIEW_3D"):
    sp = area.spaces.active
    rv, region = sp.region_3d, next(r for r in area.regions if r.type == "WINDOW")
    r = bpy.context.scene.render
    r.resolution_x, r.resolution_y, r.resolution_percentage, r.image_settings.file_format = 1600, 900, 100, "PNG"
    for o in bpy.context.selected_objects:
        o.select_set(False)
    for lc in bpy.context.view_layer.layer_collection.children:          # the scene alone: no cameras, no path, no plates
        lc.hide_viewport = lc.name != "партия"
        for x in (lc.children if lc.name == "партия" else ()):
            x.hide_viewport = "точки" not in x.name
    sp.shading.background_type, sp.shading.background_color = "VIEWPORT", (0.012, 0.013, 0.02)
    sp.overlay.show_overlays = False
    for k, (at, to) in enumerate({looks}):
        d = Vector(to) - Vector(at)
        rv.view_perspective, sp.lens, sp.clip_start, sp.clip_end = "PERSP", 24.0, 0.05, 5000.0
        rv.view_rotation = d.to_track_quat("-Z", "Y")
        rv.view_distance = 4.0
        rv.view_location = Vector(at) + d.normalized() * 4.0
        rv.update()
        r.filepath = r"{shots}" + f"_{{k}}.png"
        with bpy.context.temp_override(area=area, region=region):
            bpy.ops.render.opengl(write_still=True, view_context=True)
    break
bpy.ops.wm.save_mainfile()
print("SPLATS", len(ob.data.points))
"""


def operations(folders):
    M, ops = td.rub_to_window(), []
    for k, d in enumerate((Path(f).resolve() for f in folders), 1):
        ver, p, views = sb.verdicts(d), sb.jload(d / "plan.json"), []
        for r in sb.jload(d / "real" / "frames.json")["frames"]:
            i = r["camera"]["intrinsics"]
            views.append(dict(id=r["name"], name=r["name"], c2w=td.rub_c2w(r["camera"]["extrinsics"], M).tolist(), w=i["width"], h=i["height"],
                              fov_h=float(2 * np.degrees(np.arctan(i["width"] / 2 / i["fx"]))), state=ver[r["name"]],
                              image=str(d / "real" / r["image"]), shown_result=True))
        if len(views) != len(ver):
            raise sb.BadInput(f"{d}: {len(views)} frames, {len(ver)} verdicts")
        ops.append(dict(send=k, request=k, operation=1, credits=p["quote"]["normal"], views=views, rgb=sb.OP_RGB[k - 1], bought=True,
                        shown_result=True))
    return ops


def planned(folder, k):
    """A request that is not bought yet (t2_wide.py build), its cameras in the colour of a plan."""
    p = sb.jload(Path(folder) / "plan.json")
    views = [dict(id=v["id"], name=v["id"], c2w=v["c2w"], w=1280, h=720, fov_h=float(v["fov_h_deg"]), state="planned", image=None,
                  shown_result=False)
             for v in p["planned"]]
    return dict(send=k, request=k, operation=1, credits=p["quote"]["normal"], views=views, rgb=sb.OP_RGB[(k - 1) % len(sb.OP_RGB)],
                bought=False, shown_result=False)


def rows(ops, n, before=0):
    plan = [o for o in ops if not o["bought"]]
    if len(plan) == len(ops):
        views, credits = sum(len(o["views"]) for o in plan), sum(o["credits"] for o in plan)
        return [f"План, ещё не отправлен: {views} видов, {credits:g} кредитов",
                [(f"запрос {o['send']}: {len(o['views'])}", o["rgb"]) for o in plan]
                + ([(f"уже есть: {before}", sb.OLD_RGB)] if before else []) + [("путь", sb.HIS_RGB)],
                f"В окне {n:,}".replace(",", " ") + " сплатов нынешней сцены"]
    st = [v["state"] for o in ops for v in o["views"]]
    return [f"Новый мир: {len(ops)} больших запроса, {len(st)} широких видов вокруг всего пути" if len(ops) > 1 else
            f"Новый мир: один запрос, {len(st)} широких вида вокруг всего пути",
            [(f"{sb.STATE_RU[k]}: {st.count(k)}", sb.STATE_RGB[k]) for k in sb.STATE_RU],
            [("путь", sb.HIS_RGB)], f"В окне {n:,}".replace(",", " ") + " сплатов сцены, обученной на этом компьютере"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--splats", type=Path, required=True)
    ap.add_argument("--bought", type=Path, nargs="*", default=[])
    ap.add_argument("--planned", type=Path, nargs="*", default=[], help="requests that are built and not sent")
    ap.add_argument("--before", type=Path, nargs="*", default=[], help="bought requests, drawn small and grey behind a plan")
    ap.add_argument("--shots", type=Path, required=True)
    ap.add_argument("--prefix", default="world_")
    a = ap.parse_args(argv)
    out = sb.OUT.parent / "world"
    out.mkdir(parents=True, exist_ok=True)
    a.shots.mkdir(parents=True, exist_ok=True)
    ops = operations(a.bought)
    ops += [planned(d, len(ops) + k) for k, d in enumerate(a.planned, 1)]
    if not ops:
        ap.error("--bought or --planned")
    old = [dict(v, name=f"{o['send']} {v['name']}") for o in operations(a.before) for v in o["views"]]
    P = np.array([np.asarray(v["c2w"])[:3, 3] for o in ops for v in o["views"]], np.float32)     # a dot per camera, hidden later
    np.savez(out / "points.npz", P=P, C=np.zeros((len(P), 3), np.uint8), V=np.zeros(len(P), np.int32), names=np.array(["камеры"]))
    (out / "spec.json").write_text(json.dumps(dict(plan="world", mode="result", operations=ops, old=old, state_rgb=sb.STATE_RGB,
                                                   old_rgb=sb.OLD_RGB, npz=str(out / "points.npz")), ensure_ascii=False), encoding="utf-8")
    raw, dump = {k: out / f"{k}_raw.png" for k in ("top", "start")}, out / "window.json"
    for f in (*raw.values(), dump):
        f.unlink(missing_ok=True)
    session, started, mem = sb.roomy_window(sb.WORK, sb.BLEND)
    session, started = sb.draw(session, started, sb.WORK, sb.BLEND, SPEC=str(out / "spec.json"), OUT_JSON=str(dump),
                               BLEND=str(sb.BLEND.resolve()), SHOTS={k: str(v) for k, v in raw.items()})
    from gigasplat.studio import client

    walk = np.array([td.rub_c2w(f["camera"]["extrinsics"], td.rub_to_window())[:3, 3] for f in sb.jload(td.WEB_T2 / "cameras.json")["frames"]])
    looks = []
    for k, turn in ((0, 0), (0, 180), (5, 0), (5, 90), (5, 180), (5, 270), (8, 0), (8, 180), (10, 180), (3, 0)):
        f = (walk[-1] - walk[0]) * [1, 1, 0]
        a_ = np.radians(turn)
        f = np.array([f[0] * np.cos(a_) - f[1] * np.sin(a_), f[0] * np.sin(a_) + f[1] * np.cos(a_), 0]) / np.linalg.norm(f)
        looks.append((walk[k].tolist(), (walk[k] + f).tolist()))
    r = client.exec_code("import bpy, sys\n" + SPLATS.format(root=HERE.parents[1], ply=a.splats.resolve(), M=td.rub_to_window().tolist(),
                                                             looks=looks, shots=out / "eye"), sb.WORK, 180.0)
    if r["status"] != "ok":
        raise SystemExit(f"the window: {r['status']}\n{r['output'][-1500:]}")
    n = int(r["output"].split("SPLATS")[1].split()[0])
    got = {(c["send"], c["id"]) for c in sb.jload(dump)["cameras"]}
    want = {(o["send"], v["id"]) for o in ops for v in o["views"]}
    for k in raw:
        sb.caption(raw[k], a.shots / f"{a.prefix}{k}.png", rows(ops, n, len(old)))
    print(json.dumps(dict(cameras=len(got), wanted=len(want), same=got == want, splats=n, pid=session["pid"], started=started,
                          memory=mem, shots=[str(a.shots / f"{a.prefix}{k}.png") for k in raw]), ensure_ascii=False))
    return 0 if got == want else 1


if __name__ == "__main__":
    sys.exit(main())
