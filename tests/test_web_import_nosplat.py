"""light_prep.py on a walk without a splats run: the display plan holds the depth points only (splats_file null)."""
from __future__ import annotations

import json
import pathlib
import runpy
import sys

import numpy as np
from PIL import Image

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "web_import" / "light_prep.py"


def _walk(out: pathlib.Path):
    (out / "frames").mkdir(parents=True)
    h, w = 9, 16
    Image.fromarray(np.full((h, w, 3), 120, np.uint8)).save(out / "frames" / "000.jpg")
    Image.fromarray(np.full((h, w), 255, np.uint8)).save(out / "frames" / "000-confidence.png")
    (out / "frames" / "000-depth.exr").write_bytes(b"fake")
    cam = {"extrinsics": {"position": [0, 0, 0], "quaternion": [0, 0, 0, 1], "coordinateSystem": "rub"},
           "intrinsics": {"fx": 10.0, "fy": 10.0, "cx": 8.0, "cy": 4.5, "width": w, "height": h}}
    (out / "frames.json").write_text(json.dumps({"frames": [{"n": 0}], "splats": []}), encoding="utf-8")
    (out / "cameras.json").write_text(json.dumps({"frames": [{
        "camera": cam, "imageAsset": {"localPath": "frames/000.jpg"},
        "depth": {"depthAsset": {"localPath": "frames/000-depth.exr"},
                  "confidenceAsset": {"localPath": "frames/000-confidence.png"}}}]}), encoding="utf-8")
    return h, w


def test_light_prep_without_splats(tmp_path, monkeypatch):
    out = tmp_path / "web_t9"
    h, w = _walk(out)
    import gigasplat.geometry.exr as exr
    monkeypatch.setattr(exr, "read_depth", lambda p: np.full((h, w), 2.0, np.float32))
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--out", str(out)])
    try:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    except SystemExit as e:
        assert e.code in (0, None)
    plan = json.loads((out / "display_plan.json").read_text(encoding="utf-8"))
    assert plan["splats_file"] is None and plan["splats"] == 0
    assert [p["n"] for p in plan["per_frame"]] == [0] and plan["per_frame"][0]["points"] > 0
    assert (out / "analysis_np" / "000.npz").exists()
