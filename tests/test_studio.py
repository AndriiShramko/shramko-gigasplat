"""S11 Gigasplat Studio: scene-file operations (no Blender) and the add-on in a background Blender (``blender``).

One background Blender session per module runs the panel's operators (``tests/studio_session.py``); each test checks
its part of the session's result. The paid button is driven with the add-on's process starter replaced by a recorder,
and the session inherits the test guards' empty profiles file, so no request can leave the machine.
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import yaml
from typer.testing import CliRunner

from gigasplat.blender.axes import from_blender
from gigasplat.blender.run import find_blender
from gigasplat.cli import app
from gigasplat.examples.tilted_plane import tilted_plane
from gigasplat.geometry.ply import read_ply, write_ply
from gigasplat.studio import host
from gigasplat.studio.summary import estimate_summary, summary_lines

REPO = Path(__file__).resolve().parents[1]
BLENDER = find_blender()
needs_blender = pytest.mark.skipif(BLENDER is None, reason="no Blender: set GIGASPLAT_BLENDER or put blender on PATH")
RGB = (0.9, 0.35, 0.1)  # orange splats: a black or grey render cannot pass for them
CURSOR = [0.4, 1.9, 0.3]  # Blender frame (Z-up)
HERO = REPO / "examples" / "egypt-canal" / "hero-boat.yaml"


def run_session(tmp: Path, steps: list[str], scene: Path, extra: dict | None = None, wait: bool = True):
    args = {"steps": steps, "scene": str(scene), "work": str(tmp / "work"), "out_dir": str(tmp),
            "result_path": str(tmp / "session.json"), **(extra or {})}
    (tmp / "session.args.json").write_text(json.dumps(args), encoding="utf-8")
    cmd = [str(BLENDER), "-b", "--factory-startup", "--python-exit-code", "1", "--python",
           str(REPO / "tests" / "studio_session.py"), "--", str(tmp / "session.args.json")]
    env = dict(__import__("os").environ, GIGASPLAT_PYTHON=sys.executable, GIGASPLAT_REPO=str(REPO))
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                            errors="replace", env=env)
    if not wait:
        return proc
    return finish_session(proc, tmp)


def finish_session(proc, tmp: Path) -> dict:
    out, _ = proc.communicate(timeout=600)
    (tmp / "session.log").write_text(out, encoding="utf-8")
    assert proc.returncode == 0, out[-3000:]
    return json.loads((tmp / "session.json").read_text(encoding="utf-8"))


def plane_scene(tmp: Path) -> Path:
    write_ply(tmp / "plane.ply", tilted_plane(spacing=0.05, sigma=0.012, rgb=RGB))
    scene = tmp / "plane.yaml"
    scene.write_text("# plane test scene\nschema_version: 1\nname: plane\nproject: studio-test\npreset: hero-object\n"
                     "l0:\n  source: ply\n  ply: plane.ply\ndetail:\n  primitives: []\n", encoding="utf-8")
    return scene


# ------------------------------------------------------------------ no Blender
def test_host_new_and_write_detail(tmp_path):
    write_ply(tmp_path / "w.ply", tilted_plane(spacing=0.2))
    info = host.new(tmp_path / "My Photo.yaml", image=None, world=tmp_path / "w.ply", preset="hero-object")
    assert (info["name"], info["project"], info["l0_source"]) == ("my-photo", "my-photo", "ply")
    with pytest.raises(ValueError, match="exists already"):
        host.new(tmp_path / "My Photo.yaml", world=tmp_path / "w.ply")
    path = Path(info["path"])
    p = {"kind": "point", "name": "sign", "at_m": [1.0, 2.0, 3.0], "gsd_min_mm": 3.0, "gsd_max_mm": 20.0,
         "viewer_zone": False}
    info = host.write_detail(path, [p], preset="walkthrough", uniform=True)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert data["detail"]["primitives"] == [p] and data["preset"] == "walkthrough" and data["display"] == "uniform"
    assert path.read_text(encoding="utf-8").startswith("# Created by Gigasplat Studio")
    before = path.read_text(encoding="utf-8")
    with pytest.raises(ValueError):  # finest > base: the CLI's validation refuses, the file stays as it was
        host.write_detail(path, [dict(p, gsd_min_mm=500.0, gsd_max_mm=600.0)])
    assert path.read_text(encoding="utf-8") == before
    assert host.write_detail(path, [p], uniform=False)["display"] != "uniform"


def test_studio_print_command(tmp_path):
    if BLENDER is None:
        pytest.skip("no Blender")
    r = CliRunner().invoke(app, ["studio", str(HERO), "--work", str(tmp_path / "work"), "--print-command"])
    assert r.exit_code == 0, r.output
    assert "startup.py" in r.output and "--python" in r.output and " -b" not in r.output
    args = json.loads((tmp_path / "work" / "studio_startup.json").read_text(encoding="utf-8"))
    assert args["scene"] == str(HERO.resolve())
    # a hand-started Blender (blender --python startup.py -- <json>) finds this Python and repo in the JSON
    assert (args["python"], args["repo"], args["bridge"]) == (sys.executable, str(REPO), True)


# ------------------------------------------------------------------ background Blender
@pytest.fixture(scope="module")
def session(tmp_path_factory):
    if BLENDER is None:
        pytest.skip("no Blender: set GIGASPLAT_BLENDER or put blender on PATH")
    tmp = tmp_path_factory.mktemp("studio")
    scene = plane_scene(tmp)
    est = {"strategy": "anchored-batches", "cameras": 3, "requests": 2, "chunks": 1, "splats": 1e5,
           "credits_refined": 5080.0, "credits_auto": 5080.0, "price_known": False, "ge": "≥ ", "usd_refined": 5.08,
           "usd_auto": 5.08, "levels": 1, "levels_need_l0": False, "recon_quality": "refined"}
    res = run_session(tmp, ["register", "open", "focus", "world", "atlas", "panels", "bridge"], scene,
                      {"cursor": CURSOR, "finest_mm": 3.0, "falloff_mm": 20.0, "est_summary": est})
    return tmp, scene, res


@pytest.mark.blender
def test_addon_registers(session):
    _, _, res = session
    reg = res["register"]
    assert reg["scene_prop"] and all(reg["ops"].values()), reg
    assert all(ok and cat == "Gigasplat" for ok, cat in reg["panels"].values()), reg["panels"]
    assert reg["props_without_tooltip"] == []
    labels = [p["label"] for p in res["panels"]]
    assert labels == ["1 Scene", "2 World", "3 Detail", "4 Plan", "5 Run", "6 Export"]


@pytest.mark.blender
def test_add_focus_point_writes_yaml(session):
    _, scene, res = session
    assert res["focus"]["result"] == ["FINISHED"], res["focus"]
    prims = yaml.safe_load(scene.read_text(encoding="utf-8"))["detail"]["primitives"]
    assert [p["name"] for p in prims] == ["focus-1"]
    assert np.allclose(prims[0]["at_m"], from_blender(CURSOR), atol=1e-4)  # Blender (x, y, z) → YAML (x, z, −y)
    assert (prims[0]["gsd_min_mm"], prims[0]["gsd_max_mm"], prims[0]["viewer_zone"]) == (3.0, 20.0, False)
    assert scene.read_text(encoding="utf-8").startswith("# plane test scene")


@pytest.mark.blender
def test_run_on_world_labs_refuses_and_never_sends(session):
    tmp, _, res = session
    cases = {c["case"]: c for c in res["atlas"]["cases"]}
    for name in ("no budget", "no checkbox", "no profile", "not confirmed", "no estimate"):
        assert cases[name]["result"] == ["CANCELLED"] and cases[name]["spawned"] == 0, cases[name]
    assert "Budget" in cases["no budget"]["message"] and "Accept unknown prices" in cases["no checkbox"]["message"]
    ok = cases["all guards met"]
    assert ok["result"] == ["FINISHED"] and ok["spawned"] == 1
    runs = [c for c in res["atlas"]["commands"] if "run" in c]  # recorded, never started (then a journal read)
    assert len(runs) == 1
    cmd = runs[0]
    i = cmd.index("run")
    assert cmd[i + 2:i + 10] == ["--backend", "atlas", "--profile", "main", "--budget", "500.0",
                                 "--accept-unknown-prices", "--work"]
    assert not list((tmp / "work").rglob("journal.jsonl"))


@pytest.mark.blender
def test_world_display_coloured_points(session):
    tmp, _, res = session
    w = res["world"]
    assert w["result"] == ["FINISHED"] and len(w["objects"]) == 1, w
    assert "GeometryNodeMeshToPoints" in w["node_types"] and w["material_attr"] == ["gs_rgb"]
    sp = read_ply(tmp / "plane.ply")
    rgb = np.clip(0.5 + 0.28209479177387814 * sp.f_dc, 0, 1)
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    assert w["n_points"] == len(sp.pos) and np.allclose(w["colour_mean_linear"], lin.mean(axis=0), atol=1e-3)
    assert w["size_after_slider"] == pytest.approx(0.123)
    assert w["hidden_after_toggle"]
    assert w["render_lit_fraction"] > 0.05, w  # Cycles/EEVEE drew the points ...
    m = np.array(w["render_mean_lit"])  # ... in the splat colour (orange), not black or grey
    assert m[0] > 0.5 and m[0] > 1.5 * m[1] > 1.5 * m[2], m


# ------------------------------------------------------------------ agent bridge (tick by tick, S11b)
@pytest.mark.blender
def test_bridge_runs_requests_safely(session):
    _, _, res = session
    b = res["bridge"]
    ptr = b["pointer"]
    assert Path(ptr["folder"]).name == str(ptr["pid"]) and re.fullmatch(r"[0-9a-f]{16}", ptr["token"]), ptr
    assert b["ok"]["status"] == "ok" and b["ok"]["output"].startswith("42\n"), b["ok"]
    assert b["error"]["status"] == "error" and "ZeroDivisionError" in b["error"]["output"]
    for k in ("timeout", "timeout_except"):  # stopped at the 0.3 s limit, not by the script's 3 s backstop
        assert b[k]["status"] == "timeout" and b[k]["seconds"] < 1.5, (k, b[k])
    assert len(b["cap"]["output"]) < 20000 + 100 and b["cap"]["truncated"] == 50001 - 20000 \
        and "[output truncated: 30,001" in b["cap"]["output"], \
        {k: v for k, v in b["cap"].items() if k != "output"}
    assert b["stale"]["status"] == "refused" and "token" in b["stale"]["output"] and not b["stale_ran"]
    assert b["junk_left"]  # only <token>-<id>.py requests are touched
    assert b["shot_background"]["status"] == "error" and "background" in b["shot_background"]["output"]
    assert b["stop"]["status"] == "ok" and b["stop"]["output"] == "bye\n"  # answered, then stopped
    assert b["after_stop"] == {"session": None, "pointer": False, "tick": None}


@pytest.mark.blender
def test_bridge_state_views_splash(session):
    _, _, res = session
    b = res["bridge"]
    st = b["state"]
    assert st["gigasplat"]["scene_label"].startswith("plane") and st["bridge"]["pid"] == b["pointer"]["pid"]
    colls = {c["name"]: c["objects"] for c in st["collections"]}
    assert colls["Gigasplat detail"] == 1 and colls["Gigasplat world"] == 1, colls
    assert st["config"]["python"] == sys.executable
    focus, over = b["views"]["focus"], b["views"]["overview"]
    assert focus["objects"] == 1 and np.allclose(focus["centre"], CURSOR, atol=1e-3), focus  # the focus point only
    assert over["objects"] >= 2 and not np.allclose(over["centre"], CURSOR, atol=0.05), over
    assert b["views"]["camera:L1 test cam"] == {"view": "camera:L1 test cam", "camera": "L1 test cam"}
    assert b["view_state"]["perspective"] == "CAMERA" and b["view_state"]["camera"] == "L1 test cam"
    assert b["no_camera"]["status"] == "error" and "no camera object 'nope'" in b["no_camera"]["output"]
    sp = b["splash"]  # off during the session, back afterwards, preferences never marked changed
    assert sp["during"] is False and sp["after"] == sp["was"] and sp["dirty_during"] and sp["dirty_after"], sp


# ------------------------------------------------------------------ slow: the Egypt hero-boat
def _cli_numbers(text: str) -> dict:
    total = next(ln for ln in text.splitlines() if ln.startswith("total"))
    t = total.split()
    rec = re.search(r"refined (≥ )?([\d,]+) credits .*\| auto (≥ )?([\d,]+) credits", text)
    num = lambda s: int(s.replace(",", ""))  # noqa: E731
    return {"cameras": num(t[5]), "requests": num(t[6]), "chunks": num(t[8]), "splats": num(t[9]),
            "credits_refined": num(rec.group(2)), "credits_auto": num(rec.group(4)), "ge": bool(rec.group(1))}


@pytest.mark.slow
@pytest.mark.blender
def test_estimate_equals_cli_hero_boat(tmp_path):
    if BLENDER is None:
        pytest.skip("no Blender")
    scene = tmp_path / "hero-boat.yaml"
    shutil.copyfile(HERO, scene)
    proc = run_session(tmp_path, ["register", "open", "estimate"], scene, wait=False)
    r = CliRunner().invoke(app, ["estimate", str(HERO)])  # meanwhile: the CLI on the original file
    assert r.exit_code == 0, r.output
    res = finish_session(proc, tmp_path)
    s = res["estimate"]["summary"]
    cli = _cli_numbers(r.output)
    panel = {"cameras": s["cameras"], "requests": s["requests"], "chunks": s["chunks"], "splats": round(s["splats"]),
             "credits_refined": round(s["credits_refined"]), "credits_auto": round(s["credits_auto"]),
             "ge": s["ge"] == "≥ "}
    assert panel == cli, (panel, cli)
    lines = summary_lines(s)
    assert f"≥ {cli['credits_refined']:,}" in lines[3] and f"≥ {cli['credits_auto']:,}" in lines[4]
    assert scene.read_bytes() == HERO.read_bytes()  # an unchanged scene is not rewritten


@pytest.mark.slow
@pytest.mark.blender
def test_install_addon_into_temp_user_folder(tmp_path):
    if BLENDER is None:
        pytest.skip("no Blender")
    from gigasplat.studio.launch import install_addon

    env = dict(__import__("os").environ, BLENDER_USER_RESOURCES=str(tmp_path / "blender-user"))
    res = install_addon(env=env)
    assert Path(res["file"]).is_file() and str(tmp_path) in res["file"]
    check = ("import addon_utils, bpy; print('ENABLED', addon_utils.check('gigasplat_studio'), "
             "hasattr(bpy.types.Scene, 'gigasplat'))")
    out = subprocess.run([str(BLENDER), "-b", "--python-expr", check], capture_output=True, text=True, env=env,
                         encoding="utf-8", errors="replace", timeout=110).stdout
    assert "ENABLED (True, True) True" in out, out[-1500:]


def test_summary_matches_format_estimate_shape():
    est = {"blocks": [{"strategy": "s", "rows": [{"level": 0}, {"level": 1}], "total": {
        "cameras": 5, "requests": 2, "chunks": 1, "splats": 2.5e6, "credits_refined": 5040.0, "credits_auto": 4540.0,
        "price_known": True}}], "levels_need_l0": False, "credits_per_usd": 1000}
    s = estimate_summary(est)
    assert (s["ge"], s["levels"], s["usd_auto"]) == ("", 1, 4.54)
    assert summary_lines(s)[3] == "Credits refined 5,040 (5.04 USD)"
