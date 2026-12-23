"""The scene draft: only what may go into the fusion goes in, once, and the paid path is asked for its own request."""
import json
import pathlib
import sys

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts" / "pilot"))
td = pytest.importorskip("t2_fuse_draft")

CAM = {"extrinsics": {"position": [0, 0, 0]}, "intrinsics": {}}


def bought(root, rows, depth=True):
    d = root / "t2_px" / "px_o1"
    (d / "real").mkdir(parents=True)
    fr = []
    for name, *_ in rows:
        r = dict(name=name, camera=CAM, image=f"{name}.jpg", confidence=f"{name}-c.png")
        if depth:
            r["depth"] = f"{name}.exr"
        for k in ("image", "depth", "confidence"):
            if k in r:
                (d / "real" / r[k]).write_bytes(b"x")
        fr.append(r)
    (d / "real" / "frames.json").write_text(json.dumps({"frames": fr}))
    (d / "verdict.json").write_text(json.dumps({"views": [dict(name=n, verdict=v, use_for_fusion=u, holdout=h) for n, v, u, h in rows]}))
    return d


ROWS = [("a", "pass", True, False), ("b", "warn", True, False), ("c", "fail", False, False), ("d", "unchecked", False, False),
        ("e", "pass", False, True), ("f", "pass", True, True)]


def test_only_accepted_views_that_are_no_holdout(tmp_path):
    got = td.accepted(bought(tmp_path, ROWS))
    assert [r["id"] for r in got] == ["px_o1/a", "px_o1/b"]
    body = td.body_of(got)
    assert body["refine"] is False and len(body["posedFrames"]) == 2 and td.check(body, got) == []
    assert all("maskAsset" not in f for f in body["posedFrames"]), "a mask on every frame or on none"


def test_an_accepted_view_without_depth_stops_the_build(tmp_path):
    with pytest.raises(SystemExit, match="no depth"):
        td.accepted(bought(tmp_path, ROWS, depth=False))


def test_the_body_check_sees_a_refined_run_a_frame_twice_and_a_missing_file(tmp_path):
    got = td.accepted(bought(tmp_path, ROWS))
    assert any("refine" in x for x in td.check({**td.body_of(got), "refine": True}, got))
    assert any("twice" in x for x in td.check(td.body_of(got + got[:1]), got + got[:1]))
    pathlib.Path(got[0]["image"]).unlink()
    assert any("missing" in x for x in td.check(td.body_of(got), got))
    assert any("not in" in x for x in td.check(td.body_of(got[:1]), got[:1]))


def test_every_folder_asks_for_its_own_request(tmp_path):
    keep, cmd = dict(td.p1.PAID), td.p1.command
    try:
        td.use(tmp_path / "t2_draft1")
        assert td.p1.PAID["draft"]["req_id"] == "t2-scene-t2_draft1" != keep["draft"]["req_id"]
        assert "--paid-send" in td.p1.command("draft", 500)
    finally:
        td.p1.PAID.update(keep)
        td.p1.command = cmd


def test_a_bought_folder_counts_once(tmp_path):
    s = tmp_path / "s.json"
    first = td.p1.ROOT / "work" / "pilot" / td.FIRST[0]
    s.write_text(json.dumps({"bought": [str(first), str(tmp_path / "new"), str(tmp_path / "new")]}))
    assert [f.name for f in td.folders(s)] == ["p1", "p2", "p3_o2", "new"]


def test_a_failed_view_goes_in_only_with_its_own_mask(tmp_path):
    d = bought(tmp_path, ROWS + [("g", "fail", False, True)])
    bad = td.accepted(d, failed=True)
    assert [(r["id"], r["kind"]) for r in bad] == [("px_o1/c", "masked")], "never a holdout"
    good = td.accepted(d)
    for r in good + bad:
        Image.new("RGB", (8, 4)).save(r["image"])
    (tmp_path / "masks").mkdir()
    bad[0]["mask"] = tmp_path / "masks" / "c.png"
    Image.new("L", (8, 4), 0).save(bad[0]["mask"])
    body = td.body_of(good + bad, tmp_path / "masks")
    assert td.check(body, good + bad) == []
    assert np.asarray(Image.open(body["posedFrames"][0]["maskAsset"]["assetId"][len(td.p1.LOCAL):])).min() == 255
    assert any("own mask" in x for x in td.check(td.body_of(good + bad), good + bad))
    del body["posedFrames"][0]["maskAsset"]
    assert any("every frame or on none" in x for x in td.check(body, good + bad))



def test_only_the_contradicted_part_of_a_view_is_cut():
    from test_unchecked import floor_view

    a, b = floor_view("a", (0, 2, 0), 0, -30), floor_view("b", (0.3, 2, 0), 0, -30)
    assert a.valid.mean() > 0.9 and b.valid.mean() > 0.9
    clean = td.contradicted(b, [a])
    assert clean.mean() < 0.05, "two views of one floor agree"
    near = b.depth.copy()
    near[60:110, 120:200] *= 0.5                      # something stands where the trusted frame sees the floor behind it
    b.depth[:] = near
    cut = td.contradicted(b, [a])
    assert cut[65:105, 125:195].mean() > 0.9 and cut.mean() < 0.35, (cut[65:105, 125:195].mean(), cut.mean())
    assert not td.contradicted(b, []).any()


def test_files_go_up_once_whatever_the_number_of_threads(tmp_path):
    from gigasplat.api.mock import MockAtlas

    files = [tmp_path / f"{i}.png" for i in range(12)]
    for i, f in enumerate(files):
        Image.new("L", (4, 4), i * 9).save(f)
    td.p1.jdump(tmp_path / "request.json", {"posedFrames": [{"imageAsset": td.p1.asset(f)} for f in files + files[:3]]})
    make = td.p1.mock_factory(MockAtlas())
    assert td.preupload(tmp_path, make) == 12 and td.preupload(tmp_path, make) == 0, "the second run finds them in the cache"
    lines = [json.loads(x) for x in (tmp_path / "assets.jsonl").read_text().splitlines()]
    assert len(lines) == 12 == len({x["sha256"] for x in lines})


def test_a_draft_takes_32_frames_that_show_the_most():
    assert td.FRAMES_MAX == 32
    S = np.zeros((5, 10), bool)
    S[0, :6], S[1, :6], S[2, 6:9], S[3, 9:], S[4, :2] = True, True, True, True, True
    assert td.choose(S, 3) == [0, 1, 2] or td.choose(S, 3) == [0, 2, 3] or td.choose(S, 3) == [1, 2, 3]
    assert set(td.choose(S, 4)) >= {2, 3} and len(set(td.choose(S, 4))) == 4
    assert td.choose(S, 9) == [0, 1, 2, 3, 4]
