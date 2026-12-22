"""S15 B3 on the real tree, in this worktree's own Studio window (watchdog launch), on a copy of the planner lane's
tree folder so the maintainer's ``work/tree`` stays untouched:

    python -X utf8 scripts/proto/growth_tree_s15_proof_real.py <this repo> <growth-planner>/work/tree

1. copy tree.json, settings.json, points.npz, pose.json, plan.npz, the scene caches and views/ to work/tree_real_copy;
2. build tree.blend there (100k scene points), open it in the Studio window;
3. «Пересчитать план» with 120:* against the real planner (scripts/proto/growth_tree.py), wait, record time and counts;
4. back to the default schedule, replan, wait, record;
5. shots t6_panel.png (step 12) and t6_all_sphere.png (step N) after a slider drag 1 -> N -> 1; close the window.
Prints one ``SUMMARY {json}`` line at the end.
"""
import glob
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

REPO = Path(sys.argv[1]).resolve()
SRC = Path(sys.argv[2]).resolve()
sys.path[:0] = [str(REPO), str(REPO / "scripts" / "proto")]
os.chdir(REPO)
os.environ.pop("GIGASPLAT_TREE_PLANNER", None)  # the real planner

import growth_round1 as gr1  # noqa: E402
import growth_tree_show as gts  # noqa: E402
from gigasplat import memguard  # noqa: E402

GB = 2**30
TMP = os.environ.get("TEMP", "")
crash0 = {p: os.path.getmtime(p) for p in glob.glob(os.path.join(TMP, "*.crash.txt"))}
dst = REPO / "work" / "tree_real_copy"
if not (dst / "tree.json").is_file():
    dst.mkdir(parents=True, exist_ok=True)
    for name in ("tree.json", "settings.json", "points.npz", "pose.json", "plan.npz", "ident.json",
                 *[p.name for p in SRC.glob("scene_cache*.npz")]):
        if (SRC / name).is_file():
            shutil.copy2(SRC / name, dst / name)
    shutil.copytree(SRC / "views", dst / "views", dirs_exist_ok=True)
print("copied to", dst, flush=True)
for _ in range(120):
    if memguard.memory_status()["available"] >= 3.6 * GB:
        break
    time.sleep(5)
print("available before open", round(memguard.memory_status()["available"] / GB, 2), flush=True)
r = gts.build_blend(dst / "tree.json", max_points=100_000)
print("built", r["views"], "views,", r["skipped"], "skipped, frustum", r["frustum_m"], "points r", r["point_radius"],
      flush=True)
show = dst / "show"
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
        time.sleep(1.0)


threading.Thread(target=sample, daemon=True).start()
W = gts.STUDIO_WORK


def ex(code):
    if not memguard.process_alive(pid):
        raise SystemExit(f"window {pid} is gone; see {W / 'studio.log'}")
    out = gr1._bridge(W, "exec", "-", stdin=code, timeout=60).stdout.strip().splitlines()
    js = [ln for ln in out if ln.startswith("{")]
    return json.loads(js[-1]) if js else {"raw": out[-3:]}


def shot(name):
    time.sleep(2.5)
    gr1._bridge(W, "shot", str((show / name).resolve()), timeout=60)


HEAD = "import bpy, json\nfrom gigasplat.studio import growth_panel as gp\nscene = bpy.context.scene\n"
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
                  "times": j.times if j else {}, "n": int(scene["gs_n"]), "levels": scene["gs_levels"]}))
"""
results = {}


def replan(tag, t, m, limit_s=2700):
    t0 = time.time()
    print(tag, "start", ex(REPLAN.format(t=t, m=m)), flush=True)
    st = {}
    while time.time() - t0 < limit_s:
        st = ex(POLL)
        if st.get("state") in ("done", "error", None):
            break
        print(tag, round(time.time() - t0), st.get("progress", "")[:160], flush=True)
        time.sleep(15)
    st["wall_s"] = round(time.time() - t0)
    st["levels_gen_skip"] = json.loads(st.get("levels", "[]"))
    print(tag, "result", json.dumps(st, ensure_ascii=False), flush=True)
    results[tag] = st
    return st


replan("plan_120", 0, 0)
st = replan("plan_default", 1, 1)
n = int(st["n"])
ex(HEAD + "print(json.dumps(gp.set_step(12)))")
shot("t6_panel.png")
steps = list(range(1, n + 1)) + list(range(n - 1, 0, -1))
ex(HEAD + f"""seq = {steps}
state = {{"i": 0, "bad": [], "done": False}}
gp._JOB["drag"] = state
def tick():
    i = state["i"]
    if i >= len(seq):
        state["done"] = True
        return None
    rr = gp.set_step(seq[i])
    if rr["views_shown"] != seq[i]:
        state["bad"].append([seq[i], rr["views_shown"]])
    state["i"] = i + 1
    return 0.1
bpy.app.timers.register(tick, first_interval=0.1)
print(json.dumps({{"len": len(seq)}}))
""")
drag = {}
for _ in range(240):
    drag = ex(HEAD + "print(json.dumps(gp._JOB['drag']))")
    if drag.get("done"):
        break
    time.sleep(1.0)
ex(HEAD + f"print(json.dumps(gp.set_step({n})))")
shot("t6_all_sphere.png")
stop.set()
gr1.close_window(W)
crash1 = {p: os.path.getmtime(p) for p in glob.glob(os.path.join(TMP, "*.crash.txt"))}
log = (W / "studio.log").read_text(encoding="utf-8", errors="replace")
summary = {"pid": pid, "new_crash_files": [p for p, t in crash1.items() if crash0.get(p) != t],
           "peak_private_gb": round(mem["peak_private"] / GB, 2), "min_available_gb": round(mem["min_avail"] / GB, 2),
           "drag": {"steps": len(steps), "done": drag.get("done"), "bad": drag.get("bad")},
           "plans": {k: {x: v.get(x) for x in ("state", "progress", "times", "wall_s", "levels_gen_skip", "note")}
                     for k, v in results.items()},
           "tracebacks": log.count("Traceback"), "watchdog": [ln for ln in log.splitlines() if "[watchdog" in ln][-2:]}
print("SUMMARY", json.dumps(summary, ensure_ascii=False), flush=True)
