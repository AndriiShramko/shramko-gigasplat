"""walk-plan's ``t2_ops_context.py`` for the loop: the same command, but it also knows what the loop bought.

``t2_run.BOUGHT_ALL`` of walk-plan names the three batches of 22.12.2026 by hand; the runner refuses a context file that misses a
bought folder. Here the folders of the loop's state.json ("bought", its path in GIGASPLAT_T2_LOOP_STATE) are added, each with the
tree.json of the plan it was built from. ``--pilot DIR`` (rehearsals): the hand-named folders are taken from that copy of work/pilot.
Every other argument goes to ``t2_ops_context.py``. Run with walk-plan as the working folder.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

WALK = Path(os.environ.get("GS_WALK_PLAN", "C:/dev/gigasplat-wt/walk-plan"))


def same(p):
    return os.path.normcase(str(Path(p).resolve()))


def bought_all(base, state_file, real_pilot, pilot=None):
    """-> the (folder, tree.json) pairs of ``base``, moved into ``pilot`` when it is given, and then the loop's own."""
    move = lambda d: Path(pilot) / Path(d).resolve().relative_to(Path(real_pilot).resolve()) if pilot else Path(d)  # noqa: E731
    out = [(move(d), tree) for d, tree in base]
    f = Path(state_file) if state_file else None
    for d in json.loads(f.read_text(encoding="utf-8"))["bought"] if f and f.exists() else []:
        if same(d) not in {same(x) for x, _ in out}:
            plan = json.loads((Path(d) / "plan.json").read_text(encoding="utf-8"))["plan"]
            out.append((Path(d), Path(plan) / "tree.json"))
    return tuple(out)


def main(argv):
    pilot = None
    if "--pilot" in argv:
        i = argv.index("--pilot")
        pilot, argv = argv[i + 1], argv[:i] + argv[i + 2:]
    sys.path.insert(0, str(WALK / "scripts" / "proto"))
    import t2_ops_context as oc

    state = os.environ.get("GIGASPLAT_T2_LOOP_STATE")
    oc.t2_run.BOUGHT_ALL = bought_all(oc.t2_run.BOUGHT_ALL, state, oc.PILOT, pilot)
    if state and "--state" in Path(oc.__file__).read_text(encoding="utf-8"):     # since N3 it reads a state.json itself: this loop's
        argv = [*argv, "--state", state]
    oc.main(argv)


if __name__ == "__main__":
    main(sys.argv[1:])
