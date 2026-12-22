"""Lane Show SH1, Blender side: one .blend with a scene's splats and several plans, each its own collection.

mode «build»: splats (Blender's 3DGS PLY point cloud, as the builder's «points» style), then every plan through
``growth_tree_blend.build_tree`` (generation colours, «gen·k» numbers, frusta, «Размер камер»). The first plan is the
panel's active tree (standard names, slider ``gs_step`` at N, the 12 keys); the others are built first, renamed with a
prefix, freed from the slider (all views shown) and hidden in the view layer (eye icon). Plain cameras (``cams``) and
the source photo (``photo``) are frusta with numbers in collections of their own.
mode «check»: open the saved file, count points / cameras per collection / generations, render a top (orthographic,
clipped 3 m over the highest station) and an oblique Workbench picture of the active plan."""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Euler, Matrix

HERE = Path(__file__).resolve().parent
for _p in (str(HERE.parents[1]), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import growth_tree_blend as gb  # noqa: E402
from gigasplat.blender import bl  # noqa: E402

KINDS = ("objects", "materials", "images", "cameras", "curves", "meshes", "collections")
PLAN_KEY = "gs_plan"


def snapshot():
    return {k: set(getattr(bpy.data, k)) for k in KINDS}


def rename_new(before, prefix):
    for k in KINDS:
        for x in set(getattr(bpy.data, k)) - before[k]:
            x.name = prefix + x.name


def free_from_slider(colls):
    """Views of a non-active plan: every «s < o» driver removed and shown, the white highlight («s != o») hidden."""
    for c in colls:
        for o in c.all_objects:
            ad = o.animation_data
            if not ad:
                continue
            todo = []
            for fc in ad.drivers:
                if fc.data_path in ("hide_viewport", "hide_render") and any(
                        t.data_path == f'["{gb.STEP}"]' for v in fc.driver.variables for t in v.targets):
                    todo.append((fc.data_path, fc.driver.expression.startswith("s !=")))
            for path, hide in todo:
                o.driver_remove(path)
                setattr(o, path, hide)


def regroup(label, names):
    """The plan's top collections (tree, skipped, pruned) under one collection named ``label``."""
    sc = bpy.context.scene.collection
    parent = bl.collection(label)
    moved = []
    for n in names:
        c = bpy.data.collections.get(n)
        if c is not None and c.name in sc.children:
            sc.children.unlink(c)
            parent.children.link(c)
            moved.append(c)
    return parent, moved


def plain_frusta(label, items, d, yaw, rgb, numbered=True):
    """``items``: [(name, c2w 4x4, fov_h_deg, w, h)] as camera + frustum + number, in collection ``label``."""
    coll = bl.collection(label)
    mat = gb.colour_mat(f"{label} цвет", rgb)
    for i, (name, c2w, fov_h, w, h) in enumerate(items, 1):
        M = Matrix(np.asarray(c2w, float).tolist())
        hw = d * math.tan(math.radians(fov_h) / 2)
        hh = hw * h / w
        cd = bpy.data.cameras.new(f"{label} {name}")
        cd.sensor_fit, cd.sensor_width, cd.lens = "HORIZONTAL", 36.0, 18.0 / math.tan(math.radians(fov_h) / 2)
        cd.display_size = 0.25 * d
        bl.add_object(f"{label} {name} камера", cd, coll, M)
        gb.lines(f"{label} {name} рамка", gb.frustum_segs(hw, hh, d), 0.02 * d, mat, coll, M)
        if numbered:
            base = np.asarray(c2w, float)[:3, :3] @ [0.0, 0.0, -d] + np.asarray(c2w, float)[:3, 3]
            gb.text(f"{label} {name} номер", name, base + np.array([0.0, 0.0, hh + 0.3 * d]), yaw, 0.4 * d, mat, coll)
    return coll


def his_numbers(frames, d):
    """SH-T2: his frusta's own depth (0.25 x his median step, at least the plan's ``d``, at most 3 m) and where
    ``plain_frusta`` puts each number (above the frustum base)."""
    pts = np.asarray([np.asarray(f["c2w"], float)[:3, 3] for f in frames])
    step = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    dh = float(np.clip(0.25 * np.median(step), d, 3.0)) if len(step) else d  # his steps ~4.6 m: own size, readable
    out = []
    for f in frames:
        M = np.asarray(f["c2w"], float)
        hh = dh * math.tan(math.radians(f["fov_h"]) / 2) * f["h"] / f["w"]
        out.append(M[:3, :3] @ [0.0, 0.0, -dh] + M[:3, 3] + np.array([0.0, 0.0, hh + 0.3 * dh]))
    return dh, np.asarray(out)


def walk_style(scene, meta, tree, d, theta, fixed_xy, fixed_r):
    """SH-T2b: the walk plan readable at whole-path scale. Thicker frusta, a flat direction arrow per view (apex ->
    beyond the base, in the view's colour), short labels «request·index» set larger, turned to the path's top view and
    pushed apart in the ground plane (``label_layout.spread``; his numbers are fixed obstacles), a leader line from the
    arrow tip to a label that moved. New parts hang on the view's apex pivot («Размер камер») and follow the slider;
    ``meta`` gets the new label place, radius and text (the panel's overlay numbers use them)."""
    from gigasplat.studio import label_layout as ll
    from gigasplat.studio import tree_nav as nav

    views = {v["id"]: v for v in tree["views"]}
    ms = sorted(meta, key=lambda m: m["order"])
    lay = ll.plan_labels([dict(views[m["id"]], order=m["order"], request=m.get("request")) for m in ms], d,
                         fixed_xy, fixed_r, (tree.get("photo_pose") or {}).get("c2w"))
    r, texts, A, arrows, X = lay["r"], lay["texts"], lay["anchors"], lay["arrows"], lay["xy"]
    for m, ph in zip(ms, lay["photo"]):  # a view without a request that is not the photo: grey, not photo-white
        if m.get("request") is None and not ph:
            grey = [0.6, 0.6, 0.6]
            set_rgb(bpy.data.materials[m["mat"]], grey)
            m["colors"] = dict(m.get("colors") or {}, request=grey)
    n_lead = 0
    for m, body, a, arr, x in zip(ms, texts, A, arrows, X):
        tag, o = f"#{m['order']:03d} {m['id']}", m["order"]
        cm = bpy.data.materials[m["mat"]]
        vc = bpy.data.collections[tag]
        pv = bpy.data.objects[f"{tag} вершина"]
        inv = Matrix(np.asarray(views[m["id"]]["c2w"], float).tolist()).inverted()
        for nm, k in ((f"{tag} рамка", 0.035), (f"{tag} выделение", 0.06)):
            ob = bpy.data.objects.get(nm)
            if ob is not None:
                ob.data.bevel_depth = k * d
        lp = np.array([x[0], x[1], a[2]])
        disc = bpy.data.objects[f"{tag} номер фон"]
        disc.scale = (r / m["r"],) * 3
        disc.location, disc.rotation_euler = lp.tolist(), (0.0, 0.0, theta)
        num = bpy.data.objects[m["ink"]]
        num.data.body = body
        num.data.size = (r / 0.8) * min(1.0, 1.5 / nav.label_width(body))
        if hasattr(num.data, "offset"):
            num.data.offset = 0.035 * num.data.size
        num.location, num.rotation_euler = (lp + [0.0, 0.0, 0.01 * r]).tolist(), (0.0, 0.0, theta)
        new = []
        start = a
        if arr is not None:
            ap, tip, back, hw = arr
            g = (tip - ap) / np.linalg.norm(tip - ap)
            side = np.array([-g[1], g[0], 0.0])
            new.append(gb.lines(f"{tag} стрелка", [(tuple(ap), tuple(back))], 0.035 * d, cm, vc))
            me = bpy.data.meshes.new(f"{tag} стрелка конец")
            me.from_pydata([tuple(tip), tuple(back + hw * side), tuple(back - hw * side)], [], [(0, 1, 2)])
            me.materials.append(cm)
            new.append(bl.add_object(f"{tag} стрелка конец", me, vc))
            start = tip
        gap = lp[:2] - start[:2]
        L = float(np.linalg.norm(gap))
        if L > 1.5 * r:  # moved off its place: a thin leader from the arrow tip to the disc's edge
            end = np.array([*(lp[:2] - gap / L * r), lp[2]])
            new.append(gb.lines(f"{tag} выноска", [(tuple(start), tuple(end))], 0.02 * d, cm, vc))
            n_lead += 1
        for ob in new:
            gb.drive_hide(ob, scene, f"s < {o}")
            ob.parent = pv
            ob.matrix_parent_inverse = inv
        m.update(label=lp.round(4).tolist(), r=round(r, 4), text=body)
    moved = np.linalg.norm(X - A[:, :2], axis=1)
    return dict(label_r=round(r, 3), min_gap_r=round(ll.min_gap(X, r), 3), anchor_gap_r=round(ll.min_gap(A[:, :2], r), 3),
                moved_max_m=round(float(moved.max()), 2), moved_median_m=round(float(np.median(moved)), 2),
                leaders=n_lead, arrows=sum(a is not None for a in arrows), texts=texts[:6])


CONTEXT = "опора"  # SH3: D-wide's context-only skeleton frames (show_sh1.CONTEXT)
CONTEXT_RGB = (0.95, 0.1, 0.85)  # magenta: outside the generation ramps, distinct from every plan colour


def request_rgb(r):
    """SH-T2: one palette with the panel's «запрос» mode and the legend (``tree_nav.REQUEST_COLOURS``)."""
    from gigasplat.studio import tree_nav

    return tree_nav.request_colour(r)


def npz_points(path, plan, coll):
    """SH-T2: a scene without splats (his «тест 2»): the depth points (points.npz P, C, already in the plan's frame)
    as the builder's coloured triangles (constant angular size from the plan's centre, colour atlas for Solid /
    Texture), the way growth_tree_blend.run draws a scene's points."""
    from growth_tree_show import display_rotation, reframe_tree
    from round_result_blend import tri_mesh

    tree = json.loads(Path(plan["tree"]).read_text(encoding="utf-8"))
    R = display_rotation(tree, False, None)
    tree = reframe_tree(tree, R)
    _, _, right, up, _ = gb.tree_view(tree, plan["frustum_m"])
    with np.load(path) as z:
        P, C = z["P"].astype(np.float32), z["C"]
    if R is not None:
        P = (P @ np.asarray(R, np.float32).T).astype(np.float32)
    centre = np.mean([nd["position"] for nd in tree["nodes"]], axis=0)
    r = gb.point_radii(P, centre)
    ang = np.radians([90.0, 210.0, 330.0])
    offs = np.cos(ang)[:, None] * np.asarray(right)[None] + np.sin(ang)[:, None] * np.asarray(up)[None]
    pm = tri_mesh("Сцена точки", (P[:, None, :] + r[:, None, None] * offs[None]).astype(np.float32), C)
    pm.materials.append(gb.image_mat("Сцена точки", gb.colour_atlas(pm, C)))
    return bl.add_object("Сцена точки", pm, coll), len(P)


def set_rgb(mat, rgb):
    lin = (*bl.srgb_to_linear(np.asarray(rgb, float)).tolist(), 1.0)
    mat.diffuse_color = lin
    for nd in mat.node_tree.nodes:
        if nd.type == "EMISSION":
            nd.inputs["Color"].default_value = lin


def request_colours(meta, tree):
    """S22b: the Z14 plan coloured by request (request 1 orange, request 2 light blue, ...) instead of by generation;
    a view the export copy check dropped stays a grey skipped frustum, renamed «<id> отброшен (копия фото 57 %)».
    Returns {request: views} and the dropped ids."""
    per = {}
    for m in meta:
        r = m.get("request")
        if r is None:
            continue
        set_rgb(bpy.data.materials[m["mat"]], request_rgb(r))
        per[int(r)] = per.get(int(r), 0) + 1
    dropped = []
    for v in tree["views"]:
        if v.get("skipped") and v.get("skip_reason") == "copy":
            old, new = f"{v['id']} пропущен", f"{v['id']} отброшен ({v.get('copy_note') or 'копия'})"
            for o in list(bpy.data.objects):
                if o.name.startswith(old):
                    o.name = new + o.name[len(old):]
            dropped.append(v["id"])
    return per, dropped


def cards(meta, context, known_na):
    """SH3: every view's card text on its camera (``gs_card``, Object Properties › Custom Properties; the panel's
    card for the active plan says the same), with the export's request number. Context-only views (``context``
    ids) are renamed «опора #002 S1-…» (collection and objects), drawn in ``CONTEXT_RGB`` with a white number, and
    their card ends «опора (только контекст)». ``known_na``: the plan has no known share, the card leaves it out.
    Returns the number of context views."""
    from gigasplat.studio import tree_nav

    white = gb.colour_mat("белый", (1.0, 1.0, 1.0)) if "белый" not in bpy.data.materials else bpy.data.materials["белый"]
    lin = (*bl.srgb_to_linear(np.asarray(CONTEXT_RGB, float)).tolist(), 1.0)
    n = 0
    for m in meta:
        if known_na:
            m["known"] = None
        cam = bpy.data.objects[m["cam"]]
        card = tree_nav.caption(m)
        if m["id"] in context:
            card += f" · {CONTEXT} (только контекст)"
            tag = f"#{m['order']:03d} {m['id']}"
            mat = bpy.data.materials[m["mat"]]
            mat.diffuse_color = lin
            for nd in mat.node_tree.nodes:
                if nd.type == "EMISSION":
                    nd.inputs["Color"].default_value = lin
            mat.name = f"{CONTEXT} {tag} цвет"
            m["mat"] = mat.name
            bpy.data.objects[m["ink"]].data.materials[0] = white
            c = bpy.data.collections[tag]
            for o in c.objects:
                o.name = o.name.replace(tag, f"{CONTEXT} {tag}", 1)
            c.name = f"{CONTEXT} {tag}"
            m["cam"] = cam.name
            n += 1
        cam["gs_card"] = card
    return n


def build(args):
    from growth_tree_show import display_rotation, drop_cut_views, ply_to_tree_frame, reframe_tree

    bl.clear_scene()
    scene = bpy.context.scene
    scene.view_settings.view_transform, scene.view_settings.look = "Standard", "None"
    sc = bl.collection(gb.SCENE_C)
    Rp = np.asarray(args["ply_frame"], np.float32) @ ply_to_tree_frame().astype(np.float32)
    plans = args["plans"]
    if args.get("points_npz"):  # SH-T2: no splat, the depth points are the scene
        po, n_pts = npz_points(args["points_npz"], plans[0], sc)
    else:
        po = gb.splat_points("Сцена точки", args["ply"], Rp, sc)
        n_pts = len(po.data.attributes["position"].data)
    gb.scene_point_controls(po, scene)
    out = dict(points=n_pts, plans={})
    active = None
    walk = plans[0].get("style") == "walk"  # SH-T2b: the whole-path view of a walk plan
    his_pos, dh, theta = np.zeros((0, 3)), None, None
    if args.get("his"):
        dh, his_pos = his_numbers(args["his"]["frames"], plans[0]["frustum_m"])
    if walk:
        from gigasplat.studio import label_layout as ll

        if args.get("his"):  # his path from his photo (000) to his last frame lies along the screen's X
            path = [np.asarray(f["c2w"], float)[:3, 3] for f in args["his"]["frames"]]
        else:
            path = [nd["position"] for nd in json.loads(Path(plans[0]["tree"]).read_text("utf-8"))["nodes"]]
        theta = ll.path_theta(path)
    for i in list(range(1, len(plans))) + [0]:  # the active plan last: it keeps the standard names
        p = plans[i]
        tree_path = Path(p["tree"])
        tree = json.loads(tree_path.read_text(encoding="utf-8"))
        held = [v for v in tree["views"] if v.get("skipped") and v.get("skip_reason") == "copy"]
        drop_cut_views(tree)
        lost = {v["id"] for v in held} - {v["id"] for v in tree["views"]}  # S22b: copy drops whose node was cut
        tree["views"] += [v for v in held if v["id"] in lost]
        tree = reframe_tree(tree, display_rotation(tree, False, None))
        lost_views = [v for v in tree["views"] if v["id"] in lost]
        tree["views"] = [v for v in tree["views"] if v["id"] not in lost]
        d, yaw, _, _, view = gb.tree_view(tree, p["frustum_m"])
        before = snapshot()
        if i == 0 and p.get("colour") == "request":  # SH-T2: the window opens in the panel's «запрос» mode
            scene["gs_colour"] = "request"
        meta, cams, _, n_skip = gb.build_tree(scene, tree, tree_path.parent, d, yaw)
        n_ctx = cards(meta, set(p.get("context") or []), bool(p.get("known_na")))
        per_req, dropped = request_colours(meta, tree) if p.get("colour") == "request" else (None, None)
        if dropped is not None and lost_views:  # grey frusta named and labelled with the copy check's reason
            items = [(f"{v['id']} отброшен: {v.get('copy_note') or 'копия'}", v["c2w"], v["fov_h_deg"], v["w"], v["h"])
                     for v in lost_views]
            plain_frusta(f"{p['short']} · отброшены проверкой копий: {len(items)}", items, d, yaw, (0.55, 0.55, 0.55))
            dropped += [v["id"] for v in lost_views]
        gens = sorted({m["gen"] for m in meta if m.get("gen") is not None})
        reqs = sorted({m["request"] for m in meta if m.get("request") is not None})
        pos = np.array([nd["position"] for nd in tree["nodes"]], float)
        info = dict(views=len(meta), skipped=n_skip, generations=len(gens), requests=len(reqs), frustum_m=round(d, 3),
                    tree=str(tree_path), active=i == 0, short=p.get("short"), context=n_ctx,
                    lo=pos.min(0).tolist(), hi=pos.max(0).tolist(), per_request=per_req, copy_dropped=dropped)
        if i == 0:
            parent, _ = regroup(p["label"], (gb.TREE_C, gb.SKIP_C, gb.PRUNED_C))
            pos = np.array([nd["position"] for nd in tree["nodes"]], float)
            lo, hi = pos.min(0), pos.max(0)
            top = dict(centre=((lo + hi) / 2).tolist(), distance=float(1.4 * max(np.ptp(pos[:, :2], 0).max(), 4 * d)),
                       euler=[0.0, 0.0, 0.0])
            if walk:  # SH-T2b: labels apart, arrows; the top view along his path (start left), framed on its length
                info["walk_style"] = walk_style(scene, meta, tree, d, theta, his_pos[:, :2], 0.5 * dh if dh else 0.0)
                allp = np.vstack([pos, his_pos]) if len(his_pos) else pos
                ax = np.array([math.cos(theta), math.sin(theta)])
                along = allp[:, :2] @ ax
                perp = np.array([-ax[1], ax[0]])
                across = allp[:, :2] @ perp
                cxy = ax * (along.min() + along.max()) / 2 + perp * (across.min() + across.max()) / 2
                # the viewport (lens 50) shows 1.44 x the distance across; the panel's sidebar covers its right ~20 %:
                # the path fills ~75 % of the width, centred on the part left of the sidebar
                dist = float((np.ptp(along) + 4.0) / 1.08)
                cxy = cxy + 0.15 * dist * ax
                centre = [float(cxy[0]), float(cxy[1]), float((allp[:, 2].min() + allp[:, 2].max()) / 2)]
                top = dict(centre=centre, distance=dist, euler=[0.0, 0.0, theta])
            gb.set_slider(scene, tree, tree_path, meta, top, len(meta))
            scene.camera = cams[0]
            scene.render.resolution_x, scene.render.resolution_y = tree["views"][0]["w"], tree["views"][0]["h"]
            active = dict(d=d, yaw=yaw, top=top, lo=lo.tolist(), hi=hi.tolist())
        else:
            pre = f"{p['short']} · "
            parent, moved = regroup(p["label"], (gb.TREE_C, gb.SKIP_C, gb.PRUNED_C))
            rename_new(before, pre)
            parent.name = p["label"]
            free_from_slider(moved)
        parent[PLAN_KEY] = json.dumps(info)
        out["plans"][p["label"]] = info
    d, yaw = active["d"], active["yaw"]
    if args.get("dome"):
        out["dome_cut_z"] = dome_cut(po, active["hi"][2] + 3.0)
    for c in args.get("cams") or []:  # plain cameras (no tree): rub c2w in the PLY's raw frame -> display frame
        items = []
        for j, f in enumerate(c["frames"], 1):
            M = np.eye(4)
            M[:3, :3], M[:3, 3] = Rp @ np.asarray(f["R"], float), Rp @ np.asarray(f["p"], float)
            items.append((str(j), M, f["fov_h"], f["w"], f["h"]))
        coll = plain_frusta(c["label"], items, d, yaw, (0.95, 0.95, 0.95))
        coll[PLAN_KEY] = json.dumps(dict(views=len(items), generations=0, plain=True))
        out["plans"][c["label"]] = dict(views=len(items), plain=True)
    if args.get("his"):  # SH-T2: his cameras, one colour, numbers 000-010, the path line through their centres
        h = args["his"]
        items = [(f["name"], f["c2w"], f["fov_h"], f["w"], f["h"]) for f in h["frames"]]
        pts = [tuple(np.asarray(f["c2w"], float)[:3, 3].tolist()) for f in h["frames"]]
        coll = plain_frusta(h["label"], items, dh, theta if walk else yaw, h["rgb"])
        # SH-T2b: his numbers as screen-space marks, drawn by the panel's overlay facing the eye from any side; the
        # flat 3D numbers stay for renders but are hidden in the view (read edge-on from the side, smeared under a copy);
        # «p» = the place: a view-hidden object is out of the depsgraph, its matrix_world reads identity after load
        scene["gs_marks"] = json.dumps([dict(o=f"{h['label']} {f['name']} номер", v=f"{h['label']} {f['name']} рамка",
                                             t=f["name"], rgb=list(h["rgb"]), size=0.4 * dh, p=hp.tolist())
                                        for f, hp in zip(h["frames"], his_pos)],
                                       ensure_ascii=False)
        for f in h["frames"]:
            bpy.data.objects[f"{h['label']} {f['name']} номер"].hide_viewport = True
        gb.lines(f"{h['label']} линия", list(zip(pts[:-1], pts[1:])), 0.03 * dh,
                 gb.colour_mat(f"{h['label']} линия цвет", h["rgb"]), coll)
        coll[PLAN_KEY] = json.dumps(dict(views=len(items), generations=0, plain=True, frustum_m=round(dh, 3)))
        out["plans"][h["label"]] = dict(views=len(items), plain=True, frustum_m=round(dh, 3))
    if args.get("photo"):
        ph = args["photo"]
        coll = plain_frusta(ph["label"], [("фото", ph["c2w"], ph["fov_h"], 16, 9)], 2.0 * d, yaw, (1.0, 1.0, 1.0),
                            numbered=not walk)  # SH-T2b: the walk plan's own «фото» label marks it
        coll[PLAN_KEY] = json.dumps(dict(views=1, generations=0, plain=True))
        out["plans"][ph["label"]] = dict(views=1, plain=True)
    vl = bpy.context.view_layer
    for lc in vl.layer_collection.children:
        if lc.name in out["plans"] and not out["plans"][lc.name].get("active") and lc.name not in args.get("visible", []):
            lc.hide_viewport = True
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == "VIEW_3D":
                    gb.set_view(space, active["top"])
    for o in list(vl.objects.selected):
        o.select_set(False)
    bpy.ops.wm.save_as_mainfile(filepath=args["blend"], compress=True)
    out.update(blend=args["blend"], active=active)
    return out


def dome_cut(po, z_cut):
    """World Labs sphere world: from the saved top view the dome hides the valley. A Geometry Nodes modifier hides the
    splats above z_cut (world, 3 m over the highest station, as the top render's clip); the eye icon of the
    modifier brings the dome back."""
    bpy.context.view_layer.update()
    M = np.array(po.matrix_world)
    ng = bpy.data.node_groups.new("Срез купола", "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    n = ng.nodes
    gi, go = n.new("NodeGroupInput"), n.new("NodeGroupOutput")
    pos, dot, add, cmp, dele = (n.new(t) for t in ("GeometryNodeInputPosition", "ShaderNodeVectorMath", "ShaderNodeMath",
                                                    "FunctionNodeCompare", "GeometryNodeDeleteGeometry"))
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = M[2, :3].tolist()  # world z of a local point = row 2 of matrix_world
    add.operation = "ADD"
    add.inputs[1].default_value = float(M[2, 3])
    cmp.data_type, cmp.operation = "FLOAT", "GREATER_THAN"
    cmp.inputs[1].default_value = float(z_cut)
    dele.domain = "POINT"
    L = ng.links
    L.new(pos.outputs[0], dot.inputs[0])
    L.new(dot.outputs["Value"], add.inputs[0])
    L.new(add.outputs[0], cmp.inputs[0])
    L.new(gi.outputs[0], dele.inputs["Geometry"])
    L.new(cmp.outputs[0], dele.inputs["Selection"])
    L.new(dele.outputs[0], go.inputs[0])
    mod = po.modifiers.new(f"Срез купола выше {z_cut:.1f} м", "NODES")
    mod.node_group = ng
    return round(float(z_cut), 2)


def render_cam(name, M, ortho=None, fov=60.0, clip=(0.1, 5000.0)):
    cd = bpy.data.cameras.new(name)
    if ortho:
        cd.type, cd.ortho_scale = "ORTHO", ortho
    else:
        cd.sensor_fit, cd.sensor_width, cd.lens = "HORIZONTAL", 36.0, 18.0 / math.tan(math.radians(fov) / 2)
    cd.clip_start, cd.clip_end = clip
    ob = bpy.data.objects.new(name, cd)
    bpy.context.scene.collection.objects.link(ob)
    ob.matrix_world = M
    return ob


def check(args):
    bpy.ops.wm.open_mainfile(filepath=args["blend"])
    scene = bpy.context.scene
    scene.frame_set(scene.frame_current)
    pc = [o for o in scene.objects if o.type == "POINTCLOUD"]
    res = dict(points=sum(len(o.data.attributes["position"].data) for o in pc), plans={})
    vl = bpy.context.view_layer
    for lc in vl.layer_collection.children:
        c = lc.collection
        if PLAN_KEY not in c.keys():
            continue
        info = json.loads(c[PLAN_KEY])
        cams = sorted((o for o in c.all_objects if o.type == "CAMERA"), key=lambda o: o.name)
        ctx = [o for o in cams if CONTEXT in o.name]
        res["plans"][c.name] = dict(cameras=len(cams), generations=info.get("generations"), visible=not lc.hide_viewport,
                                    views=info.get("views"), requests=info.get("requests"), context=len(ctx),
                                    cards=[o.get("gs_card") for o in (cams[:1] + cams[-1:] + ctx[:1])])
    view = json.loads(scene["gs_view"])
    nodes = json.loads(scene["gs_nodes"])
    meta = json.loads(scene["gs_views"])
    res["step"], res["n"] = int(scene[gb.STEP]), int(scene["gs_n"])
    res["colour_mode"] = scene.get("gs_colour")  # SH-T2: «request» for t2 (the panel opens in it)
    res["colours"] = sorted({tuple(round(c, 3) for c in m["colors"]["request"]) for m in meta if "request" in
                             (m.get("colors") or {})})
    from gigasplat.studio import tree_nav

    res["captions"] = [tree_nav.caption(m) for m in meta[:3]]
    res["nodes_active"] = len(nodes)
    # cameras against the splats: share of splats within 3 m (XY) under the camera, height over the surface right
    # under it (90th percentile z of the splats under it within 1 m XY), per collection, display frame
    P = []
    for o in pc:
        a = np.empty(len(o.data.attributes["position"].data) * 3, np.float32)
        o.data.attributes["position"].data.foreach_get("vector", a)
        M4 = np.array(o.matrix_world)
        P.append(a.reshape(-1, 3) @ M4[:3, :3].T + M4[:3, 3])
    tri = bpy.data.objects.get("Сцена точки")
    if not pc and tri is not None and tri.type == "MESH":  # SH-T2: depth points as triangles, 3 corners per point
        a = np.empty(len(tri.data.vertices) * 3, np.float32)
        tri.data.vertices.foreach_get("co", a)
        M4 = np.array(tri.matrix_world)
        P.append(a.reshape(-1, 3, 3).mean(1) @ M4[:3, :3].T + M4[:3, 3])
        res["points"] = len(P[-1])
    P = np.concatenate(P)
    for lc in vl.layer_collection.children:
        if PLAN_KEY not in lc.collection.keys():
            continue
        share, h = [], []
        for o in (o for o in lc.collection.all_objects if o.type == "CAMERA"):
            p = np.array(o.matrix_world.translation)
            r = np.linalg.norm(P[:, :2] - p[:2], axis=1)
            near = P[r < 3.0]
            if len(near) < 20:
                continue
            share.append(float(np.mean(near[:, 2] < p[2])))
            under = P[(r < 1.0) & (P[:, 2] < p[2])]
            if len(under) >= 5:
                h.append(float(p[2] - np.percentile(under[:, 2], 90)))
        res["plans"][lc.collection.name]["ground"] = dict(
            cams=len(share), below_share_median=round(float(np.median(share)), 3) if share else None,
            height_m_p10_p50_p90=[round(float(x), 2) for x in np.percentile(h, [10, 50, 90])] if h else None)
    sh = scene.display.shading
    scene.render.engine = "BLENDER_WORKBENCH"
    sh.light, sh.color_type = "FLAT", "TEXTURE"
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 1600, 1000, 100
    d = float(args["d"])
    cams = proof_cams("SH1", args["lo"], args["hi"], d, args.get("dome"))
    # renders follow the eye icon (as the window shows it); a hidden plain set (His 65) gets its own oblique alone
    plans = [(lc, json.loads(lc.collection[PLAN_KEY])) for lc in vl.layer_collection.children
             if PLAN_KEY in lc.collection.keys()]
    hidden_plain = [lc for lc, info in plans if info.get("plain") and lc.hide_viewport]
    if hidden_plain:
        cams["plain"] = cams["oblique"]
    for k, cam in cams.items():
        for lc, info in plans:
            lc.collection.hide_render = (lc not in hidden_plain) if k == "plain" else lc.hide_viewport
        render(scene, cam, args["png_prefix"] + f"_{k}.png", res, f"png_{k}")
    # SH3: a hidden plan named in ``also`` (D-wide) alone, with the shown plain sets (the photo), framed on its stations
    for lab in args.get("also") or []:
        info = next(i for lc, i in plans if lc.collection.name == lab)
        slug = "".join(ch for ch in info["short"].lower() if ch.isalnum())
        for lc, i in plans:
            lc.collection.hide_render = not (lc.collection.name == lab or (i.get("plain") and not lc.hide_viewport))
        for k, cam in proof_cams(f"SH3 {slug}", info["lo"], info["hi"], d, args.get("dome")).items():
            render(scene, cam, args["png_prefix"] + f"_{slug}_{k}.png", res, f"png_{slug}_{k}")
    return res


def proof_cams(name, lo, hi, d, dome):
    """Top (orthographic, clipped 3 m over the highest station) and oblique (50° down) cameras over [lo, hi]."""
    lo, hi = np.array(lo), np.array(hi)
    c = (lo + hi) / 2
    ext = float(max(np.ptp([lo[0], hi[0]]), np.ptp([lo[1], hi[1]]) * 1.6))
    top = Matrix.Translation((float(c[0]), float(c[1]), float(hi[2] + 3.0)))
    cams = dict(top=render_cam(f"{name} сверху", top, ortho=1.15 * ext + 8 * d))
    pitch = math.radians(50.0)
    dist = 0.75 * max(ext, 10 * d) / math.tan(math.radians(30.0))
    fov = 60.0
    if dome:  # closed sphere world (World Labs): from outside the camera sees only the dome; stay inside,
        dist, fov = (hi[2] + 3.0 - c[2]) / math.cos(pitch), 90.0  # at the top render's clip height, wider lens
    R = Euler((pitch, 0.0, 0.0), "XYZ").to_matrix()
    look = np.array(R) @ np.array([0.0, 0.0, -1.0])
    M = R.to_4x4()
    M.translation = (c - look * dist).tolist()
    cams["oblique"] = render_cam(f"{name} наискось", M, fov=fov)
    return cams


def render(scene, cam, path, res, key):
    scene.camera = cam
    scene.render.filepath = str(Path(path))
    bpy.ops.render.render(write_still=True)
    res[key] = scene.render.filepath


def run(args: dict) -> dict:
    return build(args) if args.get("mode", "build") == "build" else check(args)


if __name__ == "__main__":
    bl.main(run)
