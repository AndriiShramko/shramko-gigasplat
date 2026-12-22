"""Show a draft splat of «тест 2» in the open t2 window: its splat centres in their colours, in the frame of the walk.

    python -X utf8 scripts/proto/t2_show_draft.py --spz <draft.spz> [--max-points 700000]

Replaces the collection «черновой сплав», hides the depth points of the batches (they fill the same places) and saves the window.
Prints one JSON line.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import t2_draft as td  # noqa: E402
import t2_show_batch as sb  # noqa: E402

CODE = '''
import json, sys
from pathlib import Path
import numpy as np
ROOT = Path(r"{root}")
for p in (str(ROOT), str(ROOT / "scripts" / "proto")):
    if p not in sys.path:
        sys.path.insert(0, p)
import show_sh1_blend as s1
from gigasplat.blender import bl
NAME, OBJ = "черновой сплав", "Черновой сплав точки"
c = bpy.data.collections.get(NAME)
if c is not None:
    for ob in list(c.objects):
        me = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)
    bpy.data.collections.remove(c)
build = json.loads((ROOT / "work/show/t2/build.json").read_text(encoding="utf-8"))
plan = next(p for p in build["plans"].values() if p.get("active"))
dc = bl.collection(NAME)
hidden = []
for ob in bpy.data.objects:                       # the depth points of the batches: same places, drop out of the way
    if ob.type == "MESH" and "точки" in ob.name.lower() and not ob.hide_get():
        ob.hide_set(True); hidden.append(ob.name)
obj, n = s1.npz_points(r"{npz}", dict(tree=plan["tree"], frustum_m=plan["frustum_m"]), dc)
obj.name = obj.data.name = OBJ
obj.hide_set(False)
if {save}:
    bpy.ops.wm.save_mainfile()
Path(r"{out}").write_text(json.dumps(dict(points=int(n), hidden=hidden, blend=bpy.data.filepath,
    matrix_identity=bool(np.allclose(np.asarray(obj.matrix_world), np.eye(4)))), ensure_ascii=False), encoding="utf-8")
'''


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--spz", required=True)
    ap.add_argument("--max-points", type=int, default=700_000)
    a = ap.parse_args()
    from gigasplat.studio import client

    d = td.OUT / "draft_scene"
    d.mkdir(parents=True, exist_ok=True)
    G = td.load_draft(Path(a.spz))
    k = np.flatnonzero(G["opacity"] >= td.DISPLAY_MIN_OPACITY)
    if len(k) > a.max_points:
        k = np.sort(np.random.default_rng(0).choice(k, a.max_points, replace=False))
    np.savez_compressed(d / "window.npz", P=G["pos"][k].astype(np.float32), C=td.to_u8(G["rgb"][k]))
    session, started, mem = sb.roomy_window(sb.WORK, sb.BLEND)
    out = d / "window.json"
    out.unlink(missing_ok=True)
    r = client.exec_code(CODE.format(root=HERE.parents[1], npz=d / "window.npz", out=out, save=True), sb.WORK, 120.0)
    if r["status"] != "ok":
        raise SystemExit(f"the window: {r['status']}\n{r['output'][-1500:]}")
    print(json.dumps(dict(json.loads(out.read_text(encoding="utf-8")), splats=len(G["pos"]), pid=session["pid"], started=started,
                          memory=mem), ensure_ascii=False))


if __name__ == "__main__":
    main()
