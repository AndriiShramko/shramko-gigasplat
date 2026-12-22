"""S16 C6 step 2: the 12 tree keys proven by simulated real input in a TEST window (never the maintainer's).

Builds the small generations fixture (``growth_tree_show.synth_v3_generations``: 14 views, 3 generations, 300
points) into ``<out>/tree/tree.blend``, starts a Studio window on it with ``--enable-event-simulate``, no bridge, and
the key driver ``growth_tree_c6_keys_blend.py`` (which presses the keys through ``window.event_simulate``, logs and
quits), waits for it (kills its own window after 240 s), then checks the log and writes ``<out>/summary.json``.

    python -m gigasplat.memguard --limit-gb 3 --min-free-gb 2 -- python -X utf8 scripts/proto/growth_tree_c6_keys.py work/c6
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "proto")]
import growth_tree_show as gts  # noqa: E402

from gigasplat.studio import launch  # noqa: E402

SAME = ("step", "active", "camera", "persp", "loc")


def check(log: dict) -> dict:
    errs, rows = [], []
    if log.get("error"):
        errs.append(log["error"].strip().splitlines()[-1])
    if (log.get("keymap_items"), log.get("keymap_items_removed"), log.get("keymap_items_back")) != (12, 0, 12):
        errs.append(f"keymap items {log.get('keymap_items')} / removed {log.get('keymap_items_removed')} / back "
                    f"{log.get('keymap_items_back')}")
    keys = log.get("keys", [])
    if len({r["key"] for r in keys}) != 12:
        errs.append(f"{len({r['key'] for r in keys})} distinct keys pressed, want 12")
    for r in keys:
        b, a = r["before"], r["after"]
        ok = (a["step"] == r["want_step"] and a["active"] == r["want_cam"] and a["selected"] == [r["want_cam"]]
              and (a["camera"] == r["want_cam"] and a["persp"] == "CAMERA" if r["look"] else a["persp"] != "CAMERA")
              and (a["step"], a["active"]) != (b["step"], b["active"]))
        rows.append(f"{'ok ' if ok else 'BAD'} {r['key']:<22} step {b['step']:>2} -> {a['step']:>2} (want "
                    f"{r['want_step']:>2}), active {a['active']} (want {r['want_cam']}), view {a['persp']}")
        if not ok:
            errs.append(f"{r['key']}: {rows[-1]}")
    neg = {}
    for name in ("no_keymap", "edit_mode"):
        moved = [r["key"] for r in log.get(name, []) if any(r["before"][k] != r["after"][k] for k in SAME)]
        neg[name] = dict(pressed=len(log.get(name, [])), changed=moved)
        if len(log.get(name, [])) != 12 or moved:
            errs.append(f"negative control {name}: pressed {len(log.get(name, []))}, changed {moved}")
    if log.get("edit_mode") and log["edit_mode"][0]["before"]["mode"] != "EDIT":
        errs.append(f"edit-mode control ran in mode {log['edit_mode'][0]['before']['mode']}")
    after = log.get("after") or [{}]
    moved_again = bool(after[0]) and after[0]["after"]["step"] != after[0]["before"]["step"]
    if not moved_again:
        errs.append("Alt+→ after the negative controls did not move")
    return dict(ok=not errs, errors=errs, keys=rows, negative=neg, moved_again=moved_again,
                after=after[0].get("after", {}).get("step"), shots=log.get("shots", []))


def main(out="work/c6") -> int:
    out = Path(out).resolve()
    if any("maintainer" in p.lower() for p in out.parts):
        raise SystemExit("refused: a maintainer's folder")
    out.mkdir(parents=True, exist_ok=True)
    for f in [*out.glob("c6_*.png"), out / "keys.json", out / "summary.json"]:
        f.unlink(missing_ok=True)
    path = gts.synth_v3_generations(out / "tree", n_points=300)
    gts.build_blend(path, max_points=300, scene_style="triangles", timeout_s=110)
    cmd, env = launch.studio_command(None, out / "studio", bridge=False, blend=path.parent / "tree.blend",
                                     event_simulate=True,
                                     pre_python=[ROOT / "scripts" / "proto" / "growth_tree_c6_keys_blend.py"])
    env["GIGASPLAT_C6_OUT"] = str(out)
    with open(out / "blender.log", "w", encoding="utf-8") as log:
        proc = subprocess.Popen(cmd, env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                cwd=str(ROOT))
        print(f"test window pid {proc.pid} (event simulate, no bridge)", flush=True)
        try:
            rc = proc.wait(timeout=240)
        except subprocess.TimeoutExpired:
            proc.kill()
            rc = "killed after 240 s"
    keys = out / "keys.json"
    res = check(json.loads(keys.read_text(encoding="utf-8"))) if keys.is_file() else dict(ok=False, errors=["no keys.json"])
    res.update(exit=rc, pid=proc.pid, closed=proc.poll() is not None, cmd_flags=[c for c in cmd if c.startswith("--")])
    (out / "summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(res.get("keys", [])))
    print(json.dumps({k: res.get(k) for k in ("ok", "errors", "negative", "moved_again", "exit", "closed", "shots")},
                     ensure_ascii=False))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
