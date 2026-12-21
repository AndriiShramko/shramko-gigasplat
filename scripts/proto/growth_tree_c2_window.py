"""S15 C2 step 4: the real tree in this worktree's own Studio window (watchdog launch, like growth_round1.studio_open,
but the memory sampling starts at the launch so the file load is in the peak). Usage (venv Python):

    python -X utf8 scripts/proto/growth_tree_c2_window.py <repo> <tree.blend> <views.json> <show dir> [need GB]

Waits up to 5 min for ``need`` GB available (default 3.6: the window ~1.5-2 GB, the watchdog quits below 2 GB);
refuses to open otherwise. Then: open, time until the bridge answers, the slider at N, full-window shots at the
«eye» and «above» views of views.json (from tree_view_proof_blend.py) and «above» with the scene hidden, and closes
only its own window. Prints one JSON line SUMMARY."""
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

REPO = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(REPO), str(REPO / "scripts" / "proto")]
import growth_round1 as gr1  # noqa: E402
import growth_tree_show as gts  # noqa: E402
from gigasplat import memguard  # noqa: E402

blend, views, show = Path(sys.argv[2]).resolve(), json.loads(Path(sys.argv[3]).read_text(encoding="utf-8")), Path(sys.argv[4])
need = float(sys.argv[5]) if len(sys.argv) > 5 else 3.6
show.mkdir(parents=True, exist_ok=True)
W = gts.STUDIO_WORK
GB = 2 ** 30
out = {"blend": str(blend)}
gr1.close_window(W)  # only this worktree's own window (its bridge pointer is in W)
for _ in range(60):
    if memguard.memory_status()["available"] >= need * GB:
        break
    time.sleep(5)
avail = memguard.memory_status()["available"] / GB
out["available_before_gb"] = round(avail, 2)
if avail < need:
    print("SUMMARY", json.dumps(dict(out, opened=False, reason=f"only {avail:.2f} GB available, need {need} GB")))
    sys.exit(2)

t0 = time.perf_counter()
r = subprocess.run([sys.executable, "-m", "gigasplat", "studio", "--blend", str(blend), "--work", str(W)],
                   capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(REPO), timeout=120)
m = re.search(r"pid (\d+)", r.stdout)
if not m:
    raise SystemExit(f"Studio did not start: {r.stdout[-400:]} {r.stderr[-400:]}")
pid = int(m.group(1))
mem = {"peak": 0, "min_avail": 1 << 62}
stop = threading.Event()


def sample():
    while not stop.is_set():
        pb = memguard.process_private_bytes(pid)
        if pb is None:
            break
        mem["peak"] = max(mem["peak"], pb)
        mem["min_avail"] = min(mem["min_avail"], memguard.memory_status()["available"])
        time.sleep(0.25)


threading.Thread(target=sample, daemon=True).start()
cur = W / "bridge" / "current.json"
for _ in range(480):
    time.sleep(0.25)
    if not memguard.process_alive(pid):
        raise SystemExit(f"window {pid} exited while opening; see {W / 'studio.log'}")
    if cur.exists() and json.loads(cur.read_text(encoding="utf-8")).get("pid") == pid:
        break


def ex(code):
    if not memguard.process_alive(pid):
        raise SystemExit(f"window {pid} is gone; see {W / 'studio.log'}")
    lines = gr1._bridge(W, "exec", "-", stdin=code, timeout=90).stdout.strip().splitlines()
    js = [ln for ln in lines if ln.startswith("{")]
    return json.loads(js[-1]) if js else {"raw": lines[-3:]}


HEAD = "import bpy, json, math\nfrom mathutils import Matrix\nfrom gigasplat.studio import growth_panel as gp\nscene = bpy.context.scene\n"
first = ex(HEAD + "po = bpy.data.objects.get('Сцена точки')\nprint(json.dumps(dict(file=bpy.data.filepath, n=scene['gs_n'], "
                  "scene=(po.type, len(po.data.attributes['position'].data)) if po else None)))")
out["open_s"] = round(time.perf_counter() - t0, 1)  # launch -> the window answers with the file loaded
out["first"] = first
n = int(first.get("n", 1))
ex(HEAD + f"print(json.dumps(gp.setup_window(step={n})))")
time.sleep(3.0)  # the first full draws of 2M ellipsoids
out["after_first_draw_gb"] = round(mem["peak"] / GB, 2)
VIEW = HEAD + """M = Matrix({c2w})
for area in [a for w in bpy.context.window_manager.windows for a in w.screen.areas]:
    if area.type == 'VIEW_3D':
        sp = area.spaces.active
        sp.lens = 18.0 / math.tan(math.radians({fov}) / 2)  # the viewport's sensor is 36 mm wide
        sp.clip_start, sp.clip_end = 0.05, 5000.0
        r3 = sp.region_3d
        r3.view_perspective = 'PERSP'
        r3.view_distance = 3.0
        r3.view_rotation = M.to_quaternion()
        r3.view_location = M.translation - M.col[2].xyz * 3.0  # the eye at the view's position
scene['gs_show_scene'] = {show_scene}
scene.update_tag()
print(json.dumps(dict(ok=True)))
"""
shots = {}
for name, key, on in (("c2_window_eye.png", "eye", True), ("c2_window_above.png", "above", True),
                      ("c2_window_above_tree_only.png", "above", False)):
    v = views[key]
    ex(VIEW.format(c2w=v["c2w"], fov=v["fov"], show_scene=on))
    time.sleep(3.0)
    gr1._bridge(W, "shot", str((show / name).resolve()), timeout=90)
    shots[name] = (show / name).is_file()
ex(HEAD + "scene['gs_show_scene'] = True\nprint(json.dumps(dict(ok=True)))")
out["shots"] = shots
out["peak_private_gb"] = round(mem["peak"] / GB, 2)
out["min_available_gb"] = round(mem["min_avail"] / GB, 2)
stop.set()
out["closed"] = gr1.close_window(W) == pid
print("SUMMARY", json.dumps(out, ensure_ascii=False))
