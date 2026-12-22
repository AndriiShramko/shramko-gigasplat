"""S17: R1-R12 table of a tree.json, or spacing / pitch stats of a web world's cameras.json.

  python -X utf8 scripts/proto/s17_requirements.py tree <tree.json> [--grid G.npz] [--out rep.json] [--panel F ...]
  python -X utf8 scripts/proto/s17_requirements.py web <cameras.json>
"""
import argparse
import json
import math
import sys
import time

import numpy as np

from gigasplat.plan import tree_plan as tp
from gigasplat.plan import tree_requirements as tr


def quat_xyzw(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["tree", "web"])
    ap.add_argument("path")
    ap.add_argument("--grid")
    ap.add_argument("--out")
    ap.add_argument("--panel", nargs="*")
    a = ap.parse_args()
    if a.mode == "web":
        fr = json.load(open(a.path, encoding="utf-8"))["frames"]
        P = np.array([f["camera"]["extrinsics"]["position"] for f in fr], np.float64)
        F = np.array([quat_xyzw(f["camera"]["extrinsics"]["quaternion"]) @ [0, 0, -1.0] for f in fr])
        fx = fr[0]["camera"]["intrinsics"]["fx"]
        w = fr[0]["camera"]["intrinsics"]["width"]
        st = tr.camera_set_stats(P, F, [0, 1.0, 0])
        st["hfov_deg"] = round(math.degrees(2 * math.atan(w / 2 / fx)), 1)
        print(json.dumps(st, indent=1))
        return
    t0 = time.perf_counter()
    tree = json.load(open(a.path, encoding="utf-8"))
    g = tp.load_grid(a.grid or tree["grid"]["path"])
    t1 = time.perf_counter()
    panel = None
    if a.panel:
        panel = "\n".join(open(p, encoding="utf-8").read() for p in a.panel)
    rep = tr.check_requirements(tree, g, panel_src=panel)
    print(f"grid load {t1 - t0:.1f} s, check {rep['check_s']} s; failed: {rep['failed']}")
    print(tr.table(rep))
    print(json.dumps(rep["measures"]))
    if a.out:
        json.dump(rep, open(a.out, "w", encoding="utf-8"), indent=1, default=str)


if __name__ == "__main__":
    sys.exit(main())
