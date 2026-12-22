"""SH-T2b: the «тест 2» window readable at whole-path scale (no Blender).

The walk plan (walk-plan work/t2/plan_f: 85 views in 3 requests + his photo) strings its stations ~0.5 m apart along
one ~45 m path: the spacing rule gave 0.11 m frusta (invisible in the whole-path top view, only numbers showed) and the
«gen·k» labels piled on each other. Now: a frustum depth from the plan's extent, short labels «request·index» pushed
apart (his numbers are obstacles), and his numbers drawn facing the eye when their flat 3D number does not read."""
import json
import pathlib
import sys

import numpy as np
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts" / "proto"))
import show_sh1  # noqa: E402
from gigasplat.studio import label_layout as ll  # noqa: E402

PLAN_I = pathlib.Path("C:/dev/gigasplat-wt/walk-plan/work/t2/plan_i")
PLAN_F = pathlib.Path("C:/dev/gigasplat-wt/walk-plan/work/t2/plan_f")
need = pytest.mark.skipif(not (PLAN_F / "tree.json").exists() or not (show_sh1.WEB_T2 / "tree_his.json").exists(),
                          reason="walk-plan work/t2/plan_f or web-import work/web_t2 missing")


@pytest.fixture(scope="module")
def plan_f():
    old = show_sh1.T2_PLAN
    show_sh1.set_plan(PLAN_F)
    try:
        p = show_sh1.prepare("t2")[0]
    finally:
        show_sh1.set_plan(old)
    return p


@need
def test_walk_frusta_sized_for_the_path(plan_f):
    tree = plan_f["tree"]
    assert plan_f.get("style") == "walk"
    pos = np.array([nd["position"] for nd in tree["nodes"]], float)
    ext = np.ptp(pos[:, :2], 0).max()
    d = show_sh1.plan_frustum(tree, plan_f["style"])
    assert d >= 0.02 * ext and d >= 5 * show_sh1.frustum_for(tree)   # was 0.11 m on a 34 m path
    assert show_sh1.plan_frustum(tree, None) == show_sh1.frustum_for(tree)  # other plans unchanged


@need
def test_short_labels_apart_on_plan_f(plan_f):
    tree = plan_f["tree"]
    views = [v for v in tree["views"] if not v["skipped"]]
    d = show_sh1.plan_frustum(tree, "walk")
    frames = show_sh1.his_frames(show_sh1.scenes()["t2"]["his"]["path"])
    his_xy = np.array([np.asarray(f["c2w"], float)[:3, 3][:2] for f in frames])
    lay = ll.plan_labels(views, d, his_xy, 0.6, tree["photo_pose"]["c2w"])
    r, X, A = lay["r"], lay["xy"], lay["anchors"][:, :2]
    reqs = json.loads((PLAN_F / "requests.json").read_text(encoding="utf-8"))
    reqs = reqs["requests"] if isinstance(reqs, dict) else reqs
    assert len(views) == 1 + sum(len(q["views"]) for q in reqs)
    assert lay["texts"][0] == "0·1" and all(len(t) <= 4 for t in lay["texts"])  # N0-F: not the photo (below)
    assert sorted(t for t in lay["texts"] if t.startswith("3·")) == sorted(f"3·{k}" for k in range(1, 26))
    assert ll.min_gap(A, r) < 2.0          # at their own places the labels overlap
    assert ll.min_gap(X, r) >= 2.05        # pushed apart: no two discs touch
    dh = np.linalg.norm(X[:, None] - his_xy[None], axis=2)
    assert dh.min() >= r + 0.6 - 1e-6      # clear of his numbers
    moved = np.linalg.norm(X - A, axis=1)
    assert np.median(moved) <= 4 * r and moved.max() <= 25 * r  # still near their frusta (leader lines)
    assert sum(a is not None for a in lay["arrows"]) >= 0.9 * len(views)


def test_his_numbers_face_the_eye():
    assert ll.mark_px(4.0) == ll.MARK_MIN_PX     # far / whole-path view: still readable
    assert ll.mark_px(22.0) == 22.0              # close: grows with the 3D size
    assert ll.mark_px(400.0) == ll.MARK_MAX_PX   # very close: capped
    assert abs(ll.path_theta([[0, 0, 0], [0, 10, 0]]) - np.pi / 2) < 1e-9


def test_panel_draws_marks():
    src = (pathlib.Path(__file__).resolve().parents[1] / "gigasplat/studio/growth_panel.py").read_text(encoding="utf-8")
    blend = (pathlib.Path(__file__).resolve().parents[1] / "scripts/proto/show_sh1_blend.py").read_text(encoding="utf-8")
    assert "_draw_marks(ctx, scene, region, ui, blf)" in src and "ll.mark_px(" in src
    assert 'scene["gs_marks"]' in blend and "hide_viewport = True" in blend
    assert "p=hp.tolist()" in blend and 'Vector(mk["p"])' in src  # the place travels with the mark (hidden object)


@need
def test_photo_label_only_on_the_photo():
    """Lead 22.12 (maintainer: «повернутая фотография первого кадра или ещё одно фото?»): a view without a request is
    «фото» only when it IS the photo (same place and direction), never when it merely stands near it (plan_f's root
    view N0-F sat 2.18 m ahead and read as a second photo). Now on plan_i (SH-T2d), whose photo pose = his current
    000; its root view N0-F stands exactly at the photo."""
    old = show_sh1.T2_PLAN
    show_sh1.set_plan(PLAN_I)
    try:
        tree = show_sh1.prepare("t2")[0]["tree"]
        fr = show_sh1.his_frames(show_sh1.scenes()["t2"]["his"]["path"])
    finally:
        show_sh1.set_plan(old)
    photo = np.asarray(tree["photo_pose"]["c2w"], float)
    v0 = min((v for v in tree["views"] if not v["skipped"]), key=lambda v: v["order"])
    assert v0["id"] == "N0-F" and ll.at_photo(v0["c2w"], photo)
    assert ll.at_photo(fr[0]["c2w"], photo)                     # his 000 = the photo (position and direction)
    away = np.asarray(v0["c2w"], float).copy()
    away[:3, 3] += 2.18 * away[:3, 2] * -1                      # 2.18 m ahead, same direction (the old N0-F)
    assert not ll.at_photo(away, photo)
    assert ll.short_texts([(1, None, False), (2, 1), (3, None, True)]) == ["0·1", "1·1", "фото"]
    lay = ll.plan_labels([dict(v0, request=None)], 0.9, photo_c2w=photo)
    assert lay["texts"] == ["фото"]                             # a view at the photo keeps «фото»
    lay = ll.plan_labels([dict(v0, request=None, c2w=away.tolist())], 0.9, photo_c2w=photo)
    assert lay["texts"] == ["0·1"]                              # the same view 2.18 m away does not
