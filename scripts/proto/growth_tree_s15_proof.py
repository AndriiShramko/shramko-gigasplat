"""S15 B2a + B3 Studio proof in this worktree's own window (watchdog launch): camera size shots 1 / 0.3 / 2 and a size
drag, «Пересчитать план» to 120:* (stub planner), slider 1 -> N -> 1, shots, replan back to the default and leave the
window open for the maintainer."""
import glob
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

REPO = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(REPO), str(REPO / "scripts" / "proto")]
os.chdir(REPO)
os.environ["GIGASPLAT_TREE_PLANNER"] = str(REPO / "scripts" / "proto" / "growth_tree_show.py")

import growth_round1 as gr1  # noqa: E402
import growth_tree_show as gts  # noqa: E402
from gigasplat import memguard  # noqa: E402

TMP = os.environ.get("TEMP", "")
crash0 = {p: os.path.getmtime(p) for p in glob.glob(os.path.join(TMP, "*.crash.txt"))}
tree_dir = REPO / "work" / "tree_synth_v2"
if tree_dir.exists():
    shutil.rmtree(tree_dir)
path = gts.synth(tree_dir)
tree0 = json.loads(path.read_text(encoding="utf-8"))
for _ in range(60):  # wait for room: the window needs ~1.5 GB and the watchdog quits below 2 GB available
    if memguard.memory_status()["available"] >= 3.6 * 2**30:
        break
    time.sleep(5)
print("available before open", round(memguard.memory_status()["available"] / 2**30, 2), flush=True)
r = gts.build_blend(path, max_points=50_000)
print("built", r["views"], "views,", r["skipped"], "skipped, frustum", r["frustum_m"], flush=True)
show = tree_dir / "show"
pid = gts.studio_show(r["blend"], r["n"], show)
mem = {"peak_private": 0, "min_avail": 1 << 62}
stop = threading.Event()


def sample():
    while not stop.is_set():
        pb = memguard.process_private_bytes(pid)
        if pb is None:
            break
        mem["peak_private"] = max(mem["peak_private"], pb)
        mem["min_avail"] = min(mem["min_avail"], memguard.memory_status()["available"])
        time.sleep(0.5)


threading.Thread(target=sample, daemon=True).start()
W = gts.STUDIO_WORK


def ex(code):
    if not memguard.process_alive(pid):
        raise SystemExit(f"window {pid} is gone; see {W / 'studio.log'}")
    out = gr1._bridge(W, "exec", "-", stdin=code, timeout=60).stdout.strip().splitlines()
    js = [ln for ln in out if ln.startswith("{")]
    return json.loads(js[-1]) if js else {"raw": out[-3:]}


def shot(name):
    time.sleep(2.0)
    gr1._bridge(W, "shot", str((show / name).resolve()), timeout=60)


HEAD = "import bpy, json\nfrom gigasplat.studio import growth_panel as gp\nscene = bpy.context.scene\n"
n0 = int(r["n"])
ex(HEAD + f"print(json.dumps(gp.set_step({n0})))")
for z, name in ((1.0, "t6b_size_default.png"), (0.3, "t6b_size_0.3.png"), (2.0, "t6b_size_2.png")):
    ex(HEAD + f"scene['gs_cam_size'] = {z}\nscene.update_tag()\nprint(json.dumps(gp.set_step({n0})))")
    shot(name)
TIMER = HEAD + """seq = {seq}
state = {{"i": 0, "bad": [], "done": False, "len": len(seq)}}
gp._JOB["{key}"] = state
def tick():
    i = state["i"]
    if i >= len(seq):
        state["done"] = True
        return None
    {body}
    state["i"] = i + 1
    return 0.12
bpy.app.timers.register(tick, first_interval=0.1)
print(json.dumps({{"len": len(seq)}}))
"""
sizes = [round(1.0 - 0.05 * k, 2) for k in range(20)] + [round(0.05 * k, 2) for k in range(1, 41)] + \
        [round(2.0 - 0.05 * k, 2) for k in range(1, 21)]
ex(TIMER.format(seq=sizes, key="size", body="scene['gs_cam_size'] = seq[i]\n    scene.update_tag()\n    gp._redraw()"))


def wait(key, limit=200):
    for _ in range(limit):
        d = ex(HEAD + f"print(json.dumps(gp._JOB['{key}']))")
        if d.get("done"):
            return d
        time.sleep(1.0)
    return d


print("size drag", wait("size"), flush=True)
ex(HEAD + "scene['gs_cam_size'] = 1.0\nscene.update_tag()")
REPLAN = HEAD + """pg = scene.gs_plan
pg.trunk_levels, pg.mid_levels, pg.wide_fov = {t}, {m}, 120.0
win = bpy.context.window_manager.windows[0]
area = next(a for a in win.screen.areas if a.type == "VIEW_3D")
region = next(r for r in area.regions if r.type == "WINDOW")
with bpy.context.temp_override(window=win, area=area, region=region):
    res = bpy.ops.gigasplat.tree_replan("INVOKE_DEFAULT")
print(json.dumps({{"op": list(res)}}))
"""
POLL = HEAD + """j = gp._JOB["job"]
print(json.dumps({"state": j.state if j else None, "progress": j.progress() if j else "", "note": gp._JOB["note"],
                  "n": int(scene["gs_n"]), "levels": scene["gs_levels"]}))
"""


def replan(t, m):
    print("replan", ex(REPLAN.format(t=t, m=m)), flush=True)
    st = {}
    for _ in range(120):
        st = ex(POLL)
        if st.get("state") in ("done", "error", None):
            break
        time.sleep(1.5)
    print("replan result", st, flush=True)
    return st


st120 = replan(0, 0)
ex(HEAD + "print(json.dumps(gp.set_step(12)))")
shot("t6_panel.png")
n = int(st120["n"])
steps = list(range(1, n + 1)) + list(range(n - 1, 0, -1))
ex(TIMER.format(seq=steps, key="drag", body="rr = gp.set_step(seq[i])\n    "
                "state['bad'] += [] if rr['views_shown'] == seq[i] else [[seq[i], rr['views_shown']]]"))
print("step drag", wait("drag"), flush=True)
ex(HEAD + f"print(json.dumps(gp.set_step({n})))")
shot("t6_all_sphere.png")
st_def = replan(1, 1)
ex(HEAD + f"print(json.dumps(gp.set_step({(int(st_def.get('n', 2)) + 1) // 2})))")
shot("t6c_left_open_default.png")
stop.set()
crash1 = {p: os.path.getmtime(p) for p in glob.glob(os.path.join(TMP, "*.crash.txt"))}
log = (W / "studio.log").read_text(encoding="utf-8", errors="replace")
summary = {"pid": pid, "alive_after": memguard.process_alive(pid),
           "new_crash_files": [p for p, t in crash1.items() if crash0.get(p) != t],
           "peak_private_gb": round(mem["peak_private"] / 2**30, 2), "min_available_gb": round(mem["min_avail"] / 2**30, 2),
           "views_default": tree0["n_generated"], "views_120": n, "tracebacks": log.count("Traceback"),
           "watchdog": [ln for ln in log.splitlines() if "[watchdog" in ln][-2:]}
print("SUMMARY", json.dumps(summary, ensure_ascii=False), flush=True)
