"""S16 C4 window proof: a synthetic v3 tree with height tiers (``growth_tree_show.synth_v3_tiers``, scene as 20k
triangles) in this lane's own Studio window (watchdog launch, its own work dir ``work/studio_c4``, so only this
window can be closed by it). Through the bridge: the panel (colour switch, key help, «Высота (ярусы)» after
scrolling the sidebar), the three colour modes from the overview, then the keys as their operators (the window's
user keymap must carry the 12 add-on items) with a shot after each; then close only this window. Usage (venv Python):

    python -X utf8 scripts/proto/growth_tree_c4_window.py <repo> [out dir, default work/c4] [need GB, default 1.6]

Prints one JSON line SUMMARY."""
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

out_dir = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else REPO / "work" / "c4"
need = float(sys.argv[3]) if len(sys.argv) > 3 else 1.6
show = out_dir / "show"
show.mkdir(parents=True, exist_ok=True)
W = REPO / "work" / "studio_c4"
GB = 2 ** 30
out = {}

gr1.close_window(W)  # only a window whose bridge pointer is in this lane's own work dir
tree_json = gts.synth_v3_tiers(out_dir / "tree_tiers", n_points=20_000)
b = gts.build_blend(tree_json, max_points=20_000, scene_style="triangles", timeout_s=180)
blend = Path(b["blend"])
out.update(blend=str(blend), views=b["views"], skipped=b["skipped"])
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
        print("SUMMARY", json.dumps(dict(out, gone=True), ensure_ascii=False, default=str))
        raise SystemExit(f"window {pid} is gone; see {W / 'studio.log'}")
    lines = gr1._bridge(W, "exec", "-", stdin=code, timeout=90).stdout.strip().splitlines()
    js = [ln for ln in lines if ln.startswith("{")]
    return json.loads(js[-1]) if js else {"raw": lines[-5:]}


def shot(name):
    time.sleep(1.5)  # let the window draw
    gr1._bridge(W, "shot", str((show / name).resolve()), timeout=90)
    return (show / name).is_file()


HEAD = ("import bpy, json\nfrom gigasplat.studio import growth_panel as gp\nscene = bpy.context.scene\n"
        "win = bpy.context.window_manager.windows[0]\n"
        "area = next(a for a in win.screen.areas if a.type == 'VIEW_3D')\n"
        "reg = {r.type: r for r in area.regions}\n")
SCROLL = """with bpy.context.temp_override(window=win, area=area, region=reg['UI']):
    for _ in range({n}):
        bpy.ops.view2d.scroll_{way}(page=True)
print(json.dumps(dict(ok=True)))
"""
NAV = """with bpy.context.temp_override(window=win, area=area, region=reg['WINDOW']):
    res = bpy.ops.gigasplat.tree_nav(action='{action}', look={look})
r3 = area.spaces.active.region_3d
act = bpy.context.view_layer.objects.active
print(json.dumps(dict(result=sorted(res), step=int(scene['gs_step']), active=act.name if act else None,
                      persp=r3.view_perspective, camera=scene.camera.name if scene.camera else None,
                      loc=[round(x, 3) for x in r3.view_location], dist=round(r3.view_distance, 3))))
"""
first = ex(HEAD + "print(json.dumps(dict(file=bpy.data.filepath, n=scene['gs_n'])))")
out["open_s"] = round(time.perf_counter() - t0, 1)
n = int(first.get("n", 1))
out["setup"] = ex(HEAD + f"print(json.dumps(gp.setup_window(step={n}), default=str))")
time.sleep(4.0)
kc = HEAD + """wm = bpy.context.window_manager
def count(kc):
    km = kc.keymaps.get('3D View') if kc else None
    return sum(k.idname == 'gigasplat.tree_nav' and k.active for k in km.keymap_items) if km else 0
print(json.dumps(dict(addon=count(wm.keyconfigs.addon), user=count(wm.keyconfigs.user),
                      colour=scene.gs_colour_mode, numbers=gp.live_numbers(scene))))
"""
out["keymap"] = ex(kc)
out["shots"] = {"c4_panel_order.png": shot("c4_panel_order.png")}
for page in (1, 2, 3):  # the plan box and «Высота (ярусы)» sit between the tree panels and Studio's own
    ex(HEAD + SCROLL.format(n=1, way="down"))
    out["shots"][f"c4_panel_page{page}.png"] = shot(f"c4_panel_page{page}.png")
ex(HEAD + SCROLL.format(n=6, way="up"))
for mode in ("tier", "level"):
    ex(HEAD + f"scene.gs_colour_mode = '{mode}'\nprint(json.dumps(dict(mode=scene['gs_colour'])))")
    out["shots"][f"c4_colour_{mode}.png"] = shot(f"c4_colour_{mode}.png")
ex(HEAD + "scene.gs_colour_mode = 'order'\nprint(json.dumps(dict(ok=True)))")

out["nav"] = []
for action, look, name in (("trunk", False, "c4_key_home.png"), ("next", False, None), ("next", False, None),
                           ("child", False, "c4_key_child.png"), ("parent", False, None),
                           ("last", False, "c4_key_end.png"), ("parent", False, "c4_key_parent.png"),
                           ("prev", True, "c4_key_look.png")):
    res = ex(HEAD + NAV.format(action=action, look=look))
    res.update(action=action, look=look)
    if name:
        res["shot"] = name
        out["shots"][name] = shot(name)
    out["nav"].append(res)
out["peak_private_gb"] = round(mem["peak"] / GB, 2)
out["min_available_gb"] = round(mem["min_avail"] / GB, 2)
stop.set()
out["closed"] = gr1.close_window(W) == pid
print("SUMMARY", json.dumps(out, ensure_ascii=False, default=str))
