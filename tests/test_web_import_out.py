"""Output folder of the web-import scripts: --out, WEB_IMPORT_OUT, positional, default work/web; name tag."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "web_import"
sys.path.insert(0, str(SCRIPTS))


@pytest.fixture()
def wi_out(monkeypatch):
    monkeypatch.delenv("WEB_IMPORT_OUT", raising=False)
    monkeypatch.delenv("WEB_IMPORT_TAG", raising=False)
    import wi_out as m
    return m


def test_out_dir_precedence(wi_out, monkeypatch):
    assert wi_out.out_dir(["x.py"]) == pathlib.Path("work/web")
    assert wi_out.out_dir(["x.py", "work/a"]) == pathlib.Path("work/a")
    assert wi_out.out_dir(["x.py", "--out", "work/b"]) == pathlib.Path("work/b")
    assert wi_out.out_dir(["x.py", "--out=work/c"]) == pathlib.Path("work/c")
    assert wi_out.out_dir(["blender", "-b", "--python", "s.py", "--", "work/d"]) == pathlib.Path("work/d")
    monkeypatch.setenv("WEB_IMPORT_OUT", "work/e")
    assert wi_out.out_dir(["x.py"]) == pathlib.Path("work/e")
    assert wi_out.out_dir(["x.py", "--out", "work/b"]) == pathlib.Path("work/b")


def test_tag(wi_out, monkeypatch):
    assert wi_out.tag(pathlib.Path("work/web")) == "web"
    assert wi_out.tag(pathlib.Path("work/web_t2")) == "t2"
    assert wi_out.tag(pathlib.Path("work/other")) == "other"
    monkeypatch.setenv("WEB_IMPORT_TAG", "x")
    assert wi_out.tag(pathlib.Path("work/web_t2")) == "x"


def _fake_walk(out: pathlib.Path):
    """Two operations (posed photo + one generate step) whose assets are already on disk: no network call."""
    (out / "ops").mkdir(parents=True)
    index = [{"id": "op0", "task": "images2PosedRGBD", "createdAtSecs": 1, "time": "t0"},
             {"id": "op1", "task": "atlasGenerate", "createdAtSecs": 2, "time": "t1"}]
    cam = {"intrinsics": {"width": 100, "fx": 50}}

    def frame(k):
        return {"camera": cam, "imageAsset": {"assetId": f"img{k}"},
                "depth": {"depthAsset": {"assetId": f"d{k}"}, "confidenceAsset": {"assetId": f"c{k}"}}}

    traces = {"op0": {"request": {"frames": [{"imageAsset": {"assetId": "srcA"}}]}, "response": {"frames": [frame(0)]}},
              "op1": {"request": {"contextFrames": [{"imageAsset": {"assetId": "img0"}}]},
                      "response": {"frames": [frame(1)]}}}
    (out / "index.json").write_text(json.dumps(index), encoding="utf-8")
    for k, t in traces.items():
        (out / "ops" / f"{k}.trace.json").write_text(json.dumps(t), encoding="utf-8")
    (out / "frames").mkdir()
    (out / "source").mkdir()
    for k in (0, 1):
        for name in (f"{k:03d}.jpg", f"{k:03d}-depth.exr", f"{k:03d}-confidence.png"):
            (out / "frames" / name).write_bytes(b"x")
    (out / "source" / "source_00_srcA.jpg").write_bytes(b"x")


@pytest.mark.skipif(sys.platform != "win32", reason="scripts/web_import reads the Windows registry: see tricks/WANTED.md")
@pytest.mark.parametrize("how", ["flag", "env"])
def test_download_writes_into_chosen_folder(tmp_path, how):
    out = tmp_path / "work" / "web_t2"
    _fake_walk(out)
    env = {k: v for k, v in os.environ.items() if k not in ("WEB_IMPORT_OUT", "WEB_IMPORT_TAG")}
    args = [sys.executable, "-X", "utf8", str(SCRIPTS / "download.py")]
    if how == "flag":
        args += ["--out", str(out)]
    else:
        env["WEB_IMPORT_OUT"] = str(out)
    r = subprocess.run(args, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    frames = json.loads((out / "frames.json").read_text(encoding="utf-8"))["frames"]
    assert [f["n"] for f in frames] == [0, 1] and frames[1]["ctx"] == [0]
    assert len(json.loads((out / "cameras.json").read_text(encoding="utf-8"))["frames"]) == 2
    assert not (tmp_path / "work" / "web").exists()
