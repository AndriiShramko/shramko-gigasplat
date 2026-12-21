"""S18d X2: X1 (tree_requirements.evenness_cv, the R7 evenness measure) on the reference trees.

  venv, PYTHONPATH = this worktree:
  python -X utf8 scripts/proto/s18_evenness.py [--out work/s18/evenness.json]
Trees: his 65 on mexica (the calibration's web65 tree, his frames as stations), ours S18c on mexica
(work/s18/mexica_b65), the rejected S16w b120 on splats-1 (read-only maintainer copy). Prints one JSON line."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "proto"))

import growth_tree_s16 as gs                           # noqa: E402
import s18_run                                         # noqa: E402
from gigasplat.plan import tree_requirements as tr    # noqa: E402

SPLATS1_GRID = ROOT / "work" / "tree" / "grid_e3841e927e63.npz"
S16W = Path(r"C:\dev\gigasplat-wt\growth-tree-360-blend\work\maintainer\tree_s16w_b120\tree.json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "work" / "s18" / "evenness.json"))
    a = ap.parse_args()
    mex, his, _ = s18_run.mexica()
    ours = json.loads((ROOT / "work" / "s18" / "mexica_b65" / "tree.json").read_text(encoding="utf-8"))
    s16w = json.loads(S16W.read_text(encoding="utf-8"))
    sp1 = gs.load_plan_grid(str(SPLATS1_GRID))
    res = {"his65_mexica": tr.tree_evenness(his, mex), "ours_s18c_mexica_b65": tr.tree_evenness(ours, mex),
           "rejected_s16w_splats1": tr.tree_evenness(s16w, sp1)}
    h = res["his65_mexica"]["x1_cv"]
    lim = round(h * 1.15, 2)
    res["x2"] = {"his_x1": h, "limit": lim, "rejected_x1": res["rejected_s16w_splats1"]["x1_cv"],
                 "limit_fails_rejected": res["rejected_s16w_splats1"]["x1_cv"] > lim,
                 "ours_passes": res["ours_s18c_mexica_b65"]["x1_cv"] <= lim}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res), flush=True)


if __name__ == "__main__":
    main()
