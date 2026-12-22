"""S16 C3 step 3: a v3 tree in this worktree's own Studio window (watchdog launch, 8 GB backstop), the live panel
proven: the schedule switched to ``120:*`` through the panel's fields (their update callbacks start the debounced
in-window plan), wait for the rebuild, record the panel's timing and numbers, full-window shots of the panel, from
above the whole tree and at eye height near the trunk; then close only this window. Usage (venv Python):

    python -X utf8 scripts/proto/growth_tree_c3_window.py <repo> <tree.blend> <show dir> [need GB]

Waits up to 5 min for ``need`` GB available (default 3.4: window + cached grid + plan; the watchdog asks the window
to save and quit below 1 GB). Prints one JSON line SUMMARY."""
import json
import math
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

REPO = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(REPO), str(REPO / "scripts" / "proto")]
import growth_round1 as gr1  # noqa: E402
import growth_tree_show as gts  # noqa: E402
from gigasplat import memguard  # noqa: E402

blend, show = Path(sys.argv[2]).resolve(), Path(sys.argv[3])
need = float(sys.argv[4]) if len(sys.argv) > 4 else 3.4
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
out["pid"] = pid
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
        print("SUMMARY", json.dumps(dict(out, gone=True, peak_private_gb=round(mem["peak"] / GB, 2),
                                         min_available_gb=round(mem["min_avail"] / GB, 2)), ensure_ascii=False))
        raise SystemExit(f"window {pid} is gone; see {W / 'studio.log'}")
    lines = gr1._bridge(W, "exec", "-", stdin=code, timeout=90).stdout.strip().splitlines()
    js = [ln for ln in lines if ln.startswith("{")]
    return json.loads(js[-1]) if js else {"raw": lines[-3:]}


def shot(name):
    gr1._bridge(W, "shot", str((show / name).resolve()), timeout=90)
    return (show / name).is_file()


HEAD = ("import bpy, json, math\nfrom mathutils import Matrix\nfrom gigasplat.studio import growth_panel as gp\n"
        "scene = bpy.context.scene\n")
STATE = HEAD + """lp = gp._LIVE['job']
print(json.dumps(dict(running=lp is not None, due=gp._LIVE['due'] is not None, error=gp._LIVE['error'],
                      timing=gp._LIVE['timing'], n=int(scene['gs_n']), tree=scene['gs_tree'],
                      numbers=gp.live_numbers(scene), fields=gp.fields(scene)), default=str))
"""
first = ex(HEAD + "po = bpy.data.objects.get('Сцена точки')\nprint(json.dumps(dict(file=bpy.data.filepath, "
                  "n=scene['gs_n'], scene=(po.type, len(po.data.attributes['position'].data)) if po else None)))")
out["open_s"] = round(time.perf_counter() - t0, 1)  # launch -> the window answers with the file loaded
out["first"] = first
ex(HEAD + f"print(json.dumps(gp.setup_window(step={int(first.get('n', 1))}), default=str))")
time.sleep(4.0)  # the first full draws
out["after_first_draw_gb"] = round(mem["peak"] / GB, 2)
out["before"] = ex(STATE)
out["shots"] = {"c3_panel_default.png": shot("c3_panel_default.png")}

# the schedule to 120:* in the panel: three field edits, as a person makes them
t_change = time.perf_counter()
ex(HEAD + "scene.gs_plan.trunk_levels = 0\nscene.gs_plan.mid_levels = 0\nscene.gs_plan.wide_fov = 120.0\n"
          "print(json.dumps(dict(due=gp._LIVE['due'] is not None)))")
states = []
st = {}
while time.perf_counter() - t_change < 240:
    time.sleep(1.0)
    st = ex(STATE)
    states.append((round(time.perf_counter() - t_change, 1), st.get("running"), st.get("due")))
    if not st.get("running") and not st.get("due") and (st.get("timing") or st.get("error")):
        if st.get("error") or (st["timing"] or {}).get("change_to_drawn_s") is not None:
            break
out["recount_wall_s"] = round(time.perf_counter() - t_change, 1)  # this script's view (1 s polling)
out["after"] = st
out["poll"] = states[:3] + states[-3:]
out["peak_after_recount_gb"] = round(mem["peak"] / GB, 2)
out["shots"]["c3_panel_120.png"] = shot("c3_panel_120.png")

# views from the new tree: above the whole tree, and at eye height near the trunk
tree = json.loads(Path(st.get("tree") or blend.parent / "tree.json").read_text(encoding="utf-8"))
N = np.array([n["position"] for n in tree["nodes"]], float)
n0 = tree["nodes"][0]
fwd = np.array(n0["forward"], float)
fwd[2] = 0.0
fwd /= np.linalg.norm(fwd)


def look(eye, target):
    b = np.asarray(eye, float) - np.asarray(target, float)
    b /= np.linalg.norm(b)
    rgt = np.cross(-b, [0.0, 0.0, 1.0])
    rgt /= np.linalg.norm(rgt)
    up = np.cross(b, rgt)
    M = np.eye(4)
    M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = rgt, -up if up[2] < 0 else up, b, eye
    M[:3, 1] = np.cross(M[:3, 2], M[:3, 0])
    return M.round(6).tolist()


centre = N.mean(0)
spread = float(np.linalg.norm(N[:, :2] - centre[:2], axis=1).max())
dist = 1.5 * spread + 6.0
pitch = math.radians(55.0)
above = centre - fwd * dist * math.cos(pitch) + np.array([0, 0, dist * math.sin(pitch)])
eye_pos = np.array(n0["position"], float) - fwd * 2.5  # 2.5 m behind the trunk node, at its height (1.6 m over ground)
views = {"above": dict(c2w=look(above, centre), fov=70.0),
         "eye": dict(c2w=look(eye_pos, eye_pos + fwd * 10.0), fov=75.0)}
out["views"] = {k: dict(eye=np.asarray(v["c2w"])[:3, 3].round(2).tolist(), fov=v["fov"]) for k, v in views.items()}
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
scene.update_tag()
print(json.dumps(dict(ok=True)))
"""
for name, key in (("c3_window_above.png", "above"), ("c3_window_eye.png", "eye")):
    ex(VIEW.format(c2w=views[key]["c2w"], fov=views[key]["fov"]))
    time.sleep(3.0)
    out["shots"][name] = shot(name)
out["peak_private_gb"] = round(mem["peak"] / GB, 2)
out["min_available_gb"] = round(mem["min_avail"] / GB, 2)
stop.set()
out["closed"] = gr1.close_window(W) == pid
print("SUMMARY", json.dumps(out, ensure_ascii=False, default=str))
