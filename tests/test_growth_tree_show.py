"""Growth tree in Blender (scripts/proto/growth_tree_show.py, growth_tree_blend.py): the synthetic tree follows contract
v2 (full-sphere layout per node, docs/wip/growth-tree-360.md) and v1 trees stay valid, the validator rejects broken
files, and the order slider shows exactly ``step`` views plus the skipped views due by then in a headless Blender."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import numpy as np
import pytest

PROTO = Path(__file__).resolve().parents[1] / "scripts" / "proto"
sys.path.insert(0, str(PROTO))
import growth_tree_show as gts  # noqa: E402

ALL_120 = {"fov_schedule": [[120, None]]}


@pytest.fixture(scope="module")
def synth_tree(tmp_path_factory):
    path = gts.synth(tmp_path_factory.mktemp("tree") / "t", n_points=5000)
    return path, json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def tree_120(tmp_path_factory):
    path = gts.synth(tmp_path_factory.mktemp("tree120") / "t", n_points=5000, settings=ALL_120)
    return path, json.loads(path.read_text(encoding="utf-8"))


def _gen(tree):
    return sorted((v for v in tree["views"] if not v["skipped"]), key=lambda v: v["order"])


def test_synth_follows_contract_v2(synth_tree):
    path, tree = synth_tree
    assert gts.validate(tree, path.parent) == []
    assert tree["version"] == 2 and tree["settings"]["fov_schedule"] == [["photo", 1], [90, 1], [120, None]]
    gen = _gen(tree)
    assert tree["n_generated"] == len(gen) and gen[0]["id"] == "N0-F" and gen[0]["fov_h_deg"] == gts.PHOTO_FOV
    assert [n["fov_h_deg"] for n in tree["nodes"]] == [gts.PHOTO_FOV, 90.0, 90.0, 120.0]  # photo:1, 90:1, 120:*
    assert all(n["coverage"] == 1.0 for n in tree["nodes"])
    for nid in ("N1", "N2", "N3"):
        ring = [v["dir"] for v in tree["views"] if v["node"] == nid and v["pitch_deg"] == 0]
        assert ring[0] == "F" and ring[-1] == "B", ring  # D2: F first, straight back last on the ring
    skipped = [v for v in tree["views"] if v["skipped"]]
    assert {v["id"] for v in skipped} >= {"N1-B", "N2-B"}
    assert all(v["order"] is None and v["image"] is None and v["color"] == [0.55, 0.55, 0.55] and v["skip_reason"]
               for v in skipped)
    assert not any(v["skipped"] for v in tree["views"] if v["node"] == "N0")  # the trunk never skips
    with np.load(path.parent / "points.npz") as z:
        assert z["P"].shape == (5000, 3) and z["C"].dtype == np.uint8


def test_schedule_120_everywhere(tree_120):
    """``120:*``: every generated view is 120 deg except the photo, and every node holds the planner's 120 deg layout
    (D1 ``sphere_layout``: 6 ring views + 2 up + 2 down, since 6 + U + D leaves a gap at 16:9)."""
    path, tree = tree_120
    assert gts.validate(tree, path.parent) == []
    gen = _gen(tree)
    assert gen[0]["fov_h_deg"] == gts.PHOTO_FOV and all(v["fov_h_deg"] == 120.0 for v in gen[1:])
    for n in tree["nodes"]:
        assert sum(v["node"] == n["id"] for v in tree["views"]) == len(gts.planner().sphere_layout(120.0)), n["id"]
    assert gts.views_per_level(tree)[0] == (0, len(gts.planner().sphere_layout(120.0)), 0)


def test_skip_known_1_generates_everything(tmp_path):
    path = gts.synth_plan(tmp_path / "t", {"skip_known": 1.0}, n_points=2000, log=lambda *_: None)
    tree = json.loads(path.read_text(encoding="utf-8"))
    assert not any(v["skipped"] for v in tree["views"])
    assert gts.validate(tree, path.parent, allow_missing_images=True) == []
    assert gts.validate(tree, path.parent), "before render the pictures are missing: the full check must say so"


def test_skipped_view_appears_with_next_picture_of_its_node(synth_tree):
    _, tree = synth_tree
    steps = gts.skip_steps(tree)
    for v in (v for v in tree["views"] if v["skipped"]):
        vs = [w for w in tree["views"] if w["node"] == v["node"]]
        later = [w["order"] for w in vs[vs.index(v) + 1:] if not w["skipped"]]
        assert steps[v["id"]] == (later[0] if later else max(w["order"] for w in vs if not w["skipped"])), v["id"]
    assert gts.skip_label({"skip_reason": "known 93 %"}) == "уже известно 93 %"
    assert gts.skip_label({"skip_reason": "empty (sky)"}) == "пусто (небо)"


def _as_v1(tree):
    """The same tree written by a v1 planner: no v2 fields, only v1 view names, orders renumbered."""
    t = copy.deepcopy(tree)
    t["version"] = 1
    t.pop("settings")
    for n in t["nodes"]:
        for k in ("level", "fov_h_deg", "coverage"):
            n.pop(k)
    keep = [v for v in t["views"] if gts.DIR_RE.match(v["dir"])]
    k = 0
    for v in keep:
        for key in ("level", "yaw_deg", "pitch_deg", "skip_reason", "covers"):
            v.pop(key)
        if not v["skipped"]:
            k += 1
            v["order"] = k
    t["views"], t["n_generated"] = keep, k
    return t


def test_v1_tree_still_valid(synth_tree):
    path, tree = synth_tree
    assert gts.validate(_as_v1(tree), path.parent) == []


def _broken(tree, how):
    t = copy.deepcopy(tree)
    views = {v["id"]: v for v in t["views"]}
    if how == "duplicate order":
        views["N0-R1"]["order"] = views["N0-F"]["order"]
    elif how == "skipped with order":
        views["N1-B"]["order"] = 999
    elif how == "bad c2w":
        views["N1-F"]["c2w"][0][0] = 2.0
    elif how == "unknown parent":
        t["nodes"][1]["parent"] = "N9"
    elif how == "n_generated":
        t["n_generated"] += 1
    elif how == "version":
        t["version"] = 3
    elif how == "missing image":
        views["N2-U"]["image"] = "views/nothing.png"
    elif how == "colour out of range":
        views["N0-L1"]["color"] = [1.2, 0, 0]
    elif how == "v2 no settings":
        del t["settings"]
    elif how == "v2 reason on a generated view":
        views["N0-R1"]["skip_reason"] = "known 95 %"
    elif how == "v2 level is not depth":
        t["nodes"][2]["level"] = 5
    elif how == "v2 pitch out of range":
        views["N1-U"]["pitch_deg"] = 120.0
    return t


@pytest.mark.parametrize("how", ["duplicate order", "skipped with order", "bad c2w", "unknown parent", "n_generated",
                                 "version", "missing image", "colour out of range", "v2 no settings",
                                 "v2 reason on a generated view", "v2 level is not depth", "v2 pitch out of range"])
def test_validator_rejects_broken_tree(synth_tree, how):
    path, tree = synth_tree
    errs = gts.validate(_broken(tree, how), path.parent)
    assert errs, f"a tree with '{how}' passed the validator"


def test_slider_shows_step_views_in_blender(tree_120):
    """Headless Blender: build tree.blend, reopen it, and at step 1, mid and N exactly that many view collections are
    visible (depsgraph, hide_viewport and visible_get agree), only view #step is highlighted, a node's branch shows
    with its first view, and the skipped views (grey, not hidden) show from their step on."""
    from gigasplat.blender.run import find_blender

    if find_blender() is None:
        pytest.skip("no Blender")
    path, tree = tree_120
    n = tree["n_generated"]
    mid = (n + 1) // 2
    r = gts.build_blend(path, check_steps=[1, mid, n], timeout_s=110, scene_style="triangles")
    chk = r["check"]
    assert chk["simple"] and chk["drivers"] > 0, "drivers must be simple expressions (no Python auto-run needed)"
    assert chk["preview"] == [480, 270], "the panel's large picture: a custom preview saved in the file"
    assert chk["skipped_hidden"] is False, "skipped views are shown (S15), not hidden"
    first_orders = {}
    for v in _gen(tree):
        first_orders.setdefault(v["node"], v["order"])
    steps = gts.skip_steps(tree)
    assert steps and r["skipped"] == len(steps)
    for k in (1, mid, n):
        got = chk[str(k)]
        assert got["views_dg"] == got["views_hide"] == got["views_visible_get"] == k, (k, got)
        assert got["newest"] == [k], (k, got)
        shown_nodes = sum(o <= k for o in first_orders.values())
        assert got["branch"] == shown_nodes + (shown_nodes - 1), (k, got)  # spheres + lines to non-root nodes
        assert got["skipped"] == sum(s <= k for s in steps.values()), (k, got)
    pts = chk["points"]  # scene points: constant angular size from the tree, own slider and toggle
    assert pts["angle_deg_median"] == pytest.approx(0.25, rel=0.02) and pts["angle_deg_spread"] < 0.01, pts
    assert 0.003 - 1e-6 <= pts["rad_range"][0] and pts["rad_range"][1] <= 0.3 + 1e-6, pts
    for z in ("0.3", "4.0"):
        assert pts[z]["ratio"] == pytest.approx(float(z), rel=1e-3) and pts[z]["centre_moved"] < 1e-5, pts
    assert pts["hidden_when_off"] and pts["shown_when_on"], pts
    for z, got in chk["cam_size"].items():  # «Размер камер»: picture and depth scale about the apex, apex stays
        assert got["width_ratio"] == pytest.approx(float(z), rel=1e-3), (z, got)
        assert got["depth_ratio"] == pytest.approx(float(z), rel=1e-3), (z, got)
        assert got["apex_moved"] < 1e-5, (z, got)
    nodes = {n["id"]: n for n in tree["nodes"]}
    shortest = min(float(np.linalg.norm(np.subtract(n["position"], nodes[n["parent"]]["position"])))
                   for n in tree["nodes"] if n["parent"])
    assert r["frustum_m"] == pytest.approx(min(max(0.08 * shortest, 0.02), 0.2), abs=1e-3)


def test_plan_fields_round_trip():
    from gigasplat.studio import tree_plan as tp

    s = tp.load(None)
    f = tp.to_fields(s)
    assert (f["trunk_photo"], f["trunk_levels"], f["mid_fov"], f["mid_levels"], f["wide_fov"]) == (True, 1, 90, 1, 120)
    assert tp.from_fields(f, s) == s
    f.update(trunk_levels=0, mid_levels=0, wide_fov=120.0, skip_pct=100)
    s120 = tp.from_fields(f, s)
    assert s120["fov_schedule"] == [[120, None]] and s120["skip_known"] == 1.0
    assert tp.schedule_text(s["fov_schedule"]) == "photo:1,90:1,120:*" and tp.schedule_text(s120["fov_schedule"]) == "120:*"
    assert tp.to_fields(s120)["trunk_levels"] == 0 and tp.to_fields(s120)["wide_fov"] == 120.0
    assert tp.levels_line([(0, 52, 0), (1, 42, 2)]) == "Видов: ствол 52, ветка 1 42 · пропущено 2"


def test_replan_job_runs_plan_then_render(tmp_path):
    """The button's job with the synthetic stub planner: plan writes tree.json v2 from settings.json, render the
    pictures; a planner that fails ends in the error state with its message, not an exception."""
    from gigasplat.studio import tree_plan as tp

    sp = tp.save(tmp_path / "settings.json", tp.from_fields(dict(tp.to_fields(tp.load(None)), trunk_levels=0,
                                                                 mid_levels=0, wide_fov=120.0)))
    seen = []
    job = tp.run_blocking(tp.Job(sp, steps=tp.commands(sp, python=sys.executable, planner=PROTO / "growth_tree_show.py")),
                          on_step=lambda s: seen.append((s, (tmp_path / "tree.json").is_file())), timeout_s=120)
    assert job.state == "done" and seen == [("plan", True), ("render", True)], (job.state, job.error, job.tail(5))
    tree = json.loads((tmp_path / "tree.json").read_text(encoding="utf-8"))
    assert gts.validate(tree, tmp_path) == [] and tree["settings"]["fov_schedule"] == [[120, None]]
    bad = tp.run_blocking(tp.Job(sp, steps=tp.commands(sp, python=sys.executable, planner=tmp_path / "none.py")))
    assert bad.state == "error" and "план" in bad.error


def test_panel_replan_rebuilds_tree_in_blender(tmp_path):
    """Headless Blender, as the button does it: fields 120:* saved to settings.json, plan, rebuild in the open file
    (frusta), render, pictures filled in; the slider then shows all N views of the new tree."""
    from gigasplat.blender.run import find_blender, run_script

    if find_blender() is None:
        pytest.skip("no Blender")
    path = gts.synth(tmp_path / "t", n_points=5000)
    r0 = gts.build_blend(path, timeout_s=110, scene_style="triangles")
    r = run_script(Path(__file__).parent / "blender_replan_check.py",
                   dict(blend=r0["blend"], python=sys.executable, planner=str(PROTO / "growth_tree_show.py")),
                   tmp_path / "logs", timeout_s=170, tag="replan")
    tree = json.loads(path.read_text(encoding="utf-8"))
    n = tree["n_generated"]
    assert r["state"] == "done" and r["steps"] == ["plan", "render"], r
    assert r["fields_before"]["trunk_photo"] and r["fields_before"]["mid_fov"] == 90.0
    assert tree["settings"]["fov_schedule"] == [[120, None]] and r["fields_after"]["trunk_levels"] == 0
    assert r["n_before"] == r0["views"] != r["n_after"] == n and r["step"] == n
    assert r["visible_at_n"] == n and r["filled"] == n, r
    assert r["skipped_objs"] == sum(v["skipped"] for v in tree["views"])


def test_flip_up_reframes_tree(synth_tree):
    """--flip-up (until tree.json v3 carries "up"): a half turn about X for nodes and cameras; v3 "up" goes to +Z."""
    path, tree = synth_tree
    t = gts.reframe_tree(tree, gts.display_rotation(tree, flip_up=True))
    assert gts.validate(t, path.parent) == []  # c2w still orthonormal and right-handed
    for a, b in zip(tree["nodes"], t["nodes"]):
        x, y, z = a["position"]
        assert b["position"] == pytest.approx([x, -y, -z], abs=1e-6)
    assert gts.display_rotation(tree) is None
    v3 = dict(tree, up=[0.0, 0.0, -1.0])
    assert np.allclose(gts.display_rotation(v3), np.diag([1.0, -1.0, -1.0]))
    assert gts.display_rotation(v3, flip_up=True) is None  # the switch flips whatever the tree says
    assert np.allclose(gts.up_rotation([0.0, 1.0, 0.0]) @ [0.0, 1.0, 0.0], [0.0, 0.0, 1.0])


def test_flip_up_in_blender(tree_120):
    from gigasplat.blender.run import find_blender

    if find_blender() is None:
        pytest.skip("no Blender")
    path, tree = tree_120
    n = tree["n_generated"]
    a = gts.build_blend(path, check_steps=[n], timeout_s=110, scene_style="triangles")["check"]
    b = gts.build_blend(path, check_steps=[n], timeout_s=110, flip_up=True, gate=False,
                        scene_style="triangles")["check"]  # upside down
    assert a["nodes_pos"].keys() == b["nodes_pos"].keys() and len(a["nodes_pos"]) == len(tree["nodes"])
    for k, (x, y, z) in a["nodes_pos"].items():
        assert b["nodes_pos"][k] == pytest.approx([x, -y, -z], abs=1e-3), k
    assert abs(a["points_z_mean"]) > 0.05 and b["points_z_mean"] == pytest.approx(-a["points_z_mean"], abs=1e-2)
    assert b[str(n)]["views_dg"] == n


def test_blend_refuses_broken_tree(synth_tree, tmp_path):
    path, tree = synth_tree
    bad = tmp_path / "tree.json"
    bad.write_text(json.dumps(_broken(tree, "duplicate order")), encoding="utf-8")
    with pytest.raises(SystemExit, match="not a valid tree.json"):
        gts.build_blend(bad)


def _upside_down(tmp_path):
    """The synth tree stored upside down (as the S15 v2 real tree was): points, nodes and cameras turned about X."""
    path = gts.synth(tmp_path / "t", n_points=20000)
    tree = json.loads(path.read_text(encoding="utf-8"))
    F = np.diag([1.0, -1.0, -1.0])
    path.write_text(json.dumps(gts.reframe_tree(tree, F)), encoding="utf-8")
    with np.load(path.parent / tree["points"]) as z:
        P, C = z["P"], z["C"]
    np.savez(path.parent / tree["points"], P=(P @ F.T).astype(np.float32), C=C)
    return path, json.loads(path.read_text(encoding="utf-8"))


def test_up_gate_refuses_upside_down_tree_and_passes_with_up(tmp_path):
    """S16 gate on load: no up -> not opened, show/side_slice.png with the reason; up given (argument, or the
    planner's up.json beside tree.json) -> the gate passes and the tree is shown in the corrected frame."""
    from gigasplat.blender.run import find_blender
    from gigasplat.plan.tree_plan import UpAxisError

    path, tree = _upside_down(tmp_path)
    with pytest.raises(UpAxisError, match="failed check_up"):
        gts.build_blend(path, timeout_s=110, scene_style="triangles")
    assert (path.parent / "show" / gts.SIDE_SLICE).stat().st_size > 10_000
    assert not (path.parent / "tree.blend").exists()
    (path.parent / "up.json").write_text(json.dumps({"detect": {"up": [0.0, 0.0, -1.0]}}), encoding="utf-8")
    up, src = gts.resolve_up(tree, path)
    assert up == [0.0, 0.0, -1.0] and src.endswith("up.json")
    g = gts.up_gate(tree, path, gts.display_rotation(tree, False, up), src)
    assert g["ok"] and g["up"] == [0.0, 0.0, -1.0] and g["node_warnings"] == []
    (path.parent / "up.json").unlink()
    if find_blender() is None:
        pytest.skip("no Blender")
    r = gts.build_blend(path, check_steps=[1], timeout_s=110, up="0,0,-1", scene_style="triangles")
    assert r["up"]["ok"] and r["up"]["source"] == "argument"
    orig = gts.synth(tmp_path / "plain", n_points=20000)
    a = gts.build_blend(orig, check_steps=[1], timeout_s=110, scene_style="triangles")["check"]
    for k, xyz in a["nodes_pos"].items():  # shown in the corrected frame = as the tree was before it was turned
        assert r["check"]["nodes_pos"][k] == pytest.approx(xyz, abs=1e-3), k


V3_UP = [0.015448, 0.098987, -0.994969]  # the real S16 up (old frame): frame_fix is nearly a half turn about X


def _as_v3(tmp_path, n_points=20000):
    """The synth tree as the S16 planner writes it: v3 in the corrected frame (nodes, c2w and points.npz as stored),
    ``up``/``frame_fix`` of the old frame, photo as a dict, no ``ply`` key, no pictures yet (plan before render)."""
    from gigasplat.plan.tree_plan import frame_fix_from_up

    path = gts.synth(tmp_path / "v3", n_points=n_points)
    tree = json.loads(path.read_text(encoding="utf-8"))
    tree.update(version=3, up=V3_UP, frame_fix=frame_fix_from_up(V3_UP).tolist(),
                photo={"file": tree["photo"], "hfov": 60.0})
    del tree["ply"]
    for v in tree["views"]:
        if v["image"]:
            (path.parent / v["image"]).unlink()
    path.write_text(json.dumps(tree), encoding="utf-8")
    return path, tree


def test_v3_tree_read_in_corrected_frame(tmp_path):
    """S16 v3: valid without pictures, cameras not turned (display rotation none), the PLY gets frame_fix, the gate
    runs with +Z on the corrected points, --up is refused, every node is checked against the points."""
    from gigasplat.plan.tree_plan import frame_fix_from_up

    path, tree = _as_v3(tmp_path)
    assert gts.validate(tree, path.parent, allow_missing_images=True) == []
    assert gts.display_rotation(tree) is None
    assert np.allclose(gts.ply_frame(tree), frame_fix_from_up(V3_UP)[:3, :3])
    with pytest.raises(ValueError, match="corrected frame"):
        gts.resolve_up(tree, path, "0,0,1")
    up, src = gts.resolve_up(tree, path)
    g = gts.up_gate(tree, path, gts.display_rotation(tree, False, up), src)
    assert g["ok"] and g["up"] == [0.0, 0.0, 1.0]
    nc = gts.node_check(tree, path)
    assert nc["nodes"] == len(tree["nodes"]) and nc["points"] == 20000 and "splats_near_zero" in nc


def test_v3_wave_plan_budget_cut_views_dropped(tmp_path):
    """S16e wave plan: the view budget cuts whole nodes from ``nodes`` but leaves their skipped views (order null).
    The display drops them (load_tree, panel numbers); a generated view of a missing node is still an error."""
    from gigasplat.studio import tree_plan as tp

    path, tree = _as_v3(tmp_path)
    before = tp.summary(tree)
    src = [v for v in tree["views"] if not v["skipped"]][:3]
    cut = [dict(v, id=f"N99-{v['dir']}", node="N99", skipped=True, skip_reason="budget", order=None, image=None)
           for v in src]
    path.write_text(json.dumps(dict(tree, views=tree["views"] + cut)), encoding="utf-8")
    loaded = gts.load_tree(path, allow_missing_images=True)
    assert len(loaded["views"]) == len(tree["views"]) and not {v["node"] for v in loaded["views"]} - {
        n["id"] for n in tree["nodes"]}
    assert tp.summary(dict(tree, views=tree["views"] + cut)) == before
    bad = dict(tree, views=tree["views"] + [dict(cut[0], skipped=False, order=999, image=src[0]["image"])])
    path.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(SystemExit, match="N99"):
        gts.load_tree(path, allow_missing_images=True)


def test_v3_tree_in_blender_cameras_as_stored_ply_turned(tmp_path):
    from gigasplat.blender.run import find_blender
    from gigasplat.geometry.ply import write_ply
    from gigasplat.geometry.splats import Splats

    if find_blender() is None:
        pytest.skip("no Blender")
    path, tree = _as_v3(tmp_path)
    tree["ply"] = str(tmp_path / "four.ply")
    write_ply(tree["ply"], Splats(np.eye(4, 3, dtype=np.float32), np.full((4, 3), -1.0, np.float32),
                                  np.tile([1, 0, 0, 0], (4, 1)).astype(np.float32), np.full(4, 6.0, np.float32),
                                  np.zeros((4, 3), np.float32), np.zeros((4, 0), np.float32)))
    path.write_text(json.dumps(tree), encoding="utf-8")
    r = gts.build_blend(path, check_steps=[1], timeout_s=110)
    c = r["check"]
    assert r["scene_style"] == "points" and r["up"]["ok"] and r["up"]["up"] == [0.0, 0.0, 1.0]
    for nd in tree["nodes"]:  # nodes as stored
        assert c["nodes_pos"][f"узел {nd['id']}"] == pytest.approx(nd["position"], abs=1e-3), nd["id"]
    assert np.allclose(c["cam1_c2w"], _gen(tree)[0]["c2w"], atol=1e-4)  # camera #1 as stored
    want = np.asarray(tree["frame_fix"])[:3, :3] @ gts.ply_to_tree_frame()
    assert np.allclose(np.asarray(c["points_matrix"])[:3, :3], want, atol=1e-4)  # only the PLY is turned
    assert c["placeholders"] == tree["n_generated"] and c["preview"] is not None
    assert c["1"]["views_dg"] == 1


def _room_v3(tmp_path):
    """A small real v3 plan: the S16 test room (tests/test_tree_plan_s16.py) through ``tree_plan.plan``, its grid
    saved beside the tree, the photo camera as the CLI stores it, points.npz = room + sky."""
    import test_tree_plan_s16 as s16
    from gigasplat.plan import tree_plan as P

    d = tmp_path / "room"
    d.mkdir()
    pts = s16.room_points()
    grid = s16.make_grid(pts)
    tree = P.plan(grid, dict(s16.ROOM_S, max_nodes=6), s16.PHOTO)
    P.save_grid(grid, d / "grid_room.npz")
    c2w = np.eye(4)
    c2w[:3, :3] = [[0, 0, -1], [-1, 0, 0], [0, 1, 0]]  # heading 0 (+X), level
    c2w[:3, 3] = s16.PHOTO["position"]
    tree["photo"] = {"c2w": c2w.tolist(), "hfov": 60.0, "pitch_relevelled": 0.0}
    tree["grid"] = {"path": str(d / "grid_room.npz"), "key": "room"}
    allp = np.concatenate([pts, s16.sky_points()]).astype(np.float32)
    np.savez(d / "points.npz", P=allp, C=np.full(allp.shape, 180, np.uint8))
    (d / "tree.json").write_text(json.dumps(tree), encoding="utf-8")
    (d / "settings.json").write_text(json.dumps(tree["settings"]), encoding="utf-8")
    return d / "tree.json", tree


def test_live_plan_in_blender_thread_debounced(tmp_path):
    """S16 live panel on a v3 tree: field edits recount 1 s after the last one with ``tree_plan.plan`` in a thread of
    the Blender process (no subprocess job), only the camera collections are rebuilt, the budget reaches the
    planner's settings, the button does the same, and an UpAxisError shows its reason while the tree stays."""
    from gigasplat.blender.run import find_blender, run_script
    from gigasplat.studio import tree_plan as tp

    if find_blender() is None:
        pytest.skip("no Blender")
    path, tree0 = _room_v3(tmp_path)
    r0 = gts.build_blend(path, timeout_s=110, scene_style="triangles")
    assert r0["nodes_check"]["grid"] and r0["nodes_check"]["inside_occupied"] == 0
    r = run_script(Path(__file__).parent / "blender_live_check.py", dict(blend=r0["blend"]), tmp_path / "logs",
                   timeout_s=300, tag="live")
    assert r["due_after_load"] is None and r["debounce_s"] == pytest.approx(1.0, abs=0.1)
    assert r["error"] == "" and r["timing"]["plan_s"] > 0 and r["timing"]["rebuild_s"] > 0, r
    assert r["scene_kept"] and not r["subprocess_job"] and not r["button_subprocess"] and r["button_due"]
    assert r["budget_passed"] == 3
    assert "test reason" in r["up_error"] and "вверх" in r["up_error"] and r["n_kept"]
    tree = json.loads(path.read_text(encoding="utf-8"))  # the button's plan (120:*, no budget) is the last one written
    assert tree["settings"]["fov_schedule"] == [[120, None]] and tree["settings"]["max_views"] == tp.NO_LIMIT_VIEWS
    assert r["n_button"] == tree["n_generated"] and r["settings_max_views"] == tp.NO_LIMIT_VIEWS
    assert r["n_after"] == r["shown_at_n"] == r["step"] == r["numbers_after"]["generated"]
    assert r["numbers_after"]["credits"] == 40 * r["n_after"]
    assert r["numbers_before"]["generated"] == tree0["n_generated"]


def test_points_scene_without_ply_is_an_error_not_triangles(tmp_path):
    """The maintainer got an unreadable triangle scene when a v3 tree without "ply" quietly fell back to triangles."""
    path, tree = _as_v3(tmp_path)
    tree.pop("ply", None)
    tree["grid"] = {"path": "", "key": "nonexistent"}
    path.write_text(json.dumps(tree), encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="needs the splat PLY"):
        gts.build_blend(path, scene_style="points", timeout_s=30)
