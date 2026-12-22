"""Lane walk-plan N3: what is bought and checked so far, for any list of batches, and the grid with its real depth.

``bought_now()``: the three known folders (``t2_run.BOUGHT_ALL``) plus what the loop lists in its state.json ("bought": folders in
the order they were sent), each with the tree.json it was made of. ``load()``: his grid + the real depth of every accepted, checked
view, folder by folder. What a folder writes into the grid is kept in work/t2/cache under a key made of the CONTENT it depends on
(his files, the code, every folder before it, its verdict, the depth and cameras of its accepted views), so a folder that did not
change is not computed again and one that did change, or stands behind a changed one, is.
"""
import hashlib
import json
import os
import sys
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "proto"))
import t2_run  # noqa: E402

LOOP_STATE = Path("C:/dev/gigasplat-wt/pilot-run/work/pilot/loop/state.json")
CACHE = t2_run.OUT / "cache"
KEEP = 40                       # files in the cache; the oldest go
_load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))


def _sha(*parts):
    h = hashlib.sha1()
    for x in parts:
        x = x if isinstance(x, bytes) else str(x).encode()
        h.update(len(x).to_bytes(8, "little") + x)
    return h.hexdigest()


def bought_now(state=None):
    """[(folder, its tree.json)] of everything bought and checked, in the order it was sent."""
    out = [(Path(d), Path(t)) for d, t in t2_run.BOUGHT_ALL]
    have, p = {d.resolve() for d, _ in out}, Path(state or LOOP_STATE)
    for d in (_load(p).get("bought") or []) if p.exists() else []:
        d = Path(d["folder"] if isinstance(d, dict) else d)
        if d.resolve() in have:
            continue
        have.add(d.resolve())
        if not (d / "verdict.json").exists() and not (d / "verdict_v2.json").exists():
            raise SystemExit(f"{d} is listed as bought but has no verdict: check it first")
        pl = _load(d / "plan.json")
        plan = Path(pl["plan"])
        if hashlib.sha1((plan / "requests.json").read_bytes()).hexdigest()[:12] != pl.get("plan_sha1"):
            raise SystemExit(f"{plan} is not the plan {d} was made of any more: every cycle needs a folder of its own")
        out.append((d, plan / "tree.json"))
    return out


def request_of(d):
    """(request number, hash of the plan) of a bought folder: the operations of one batch share both."""
    p = _load(Path(d) / "plan.json")
    return p["request"], p.get("plan_sha1")


def base_key():
    src = [ROOT / "gigasplat" / "plan" / f for f in ("walk_bought.py", "walk_plan.py", "tree_plan.py")] + [Path(t2_run.__file__)]
    his = [t2_run.T2 / f for f in ("grid_t2.npz", "grid_known.npz", "tree_his.json", "cameras.json")]
    return _sha(*(p.read_bytes() for p in src + his))


def folder_key(before, acc, d):
    """The key of the grid after a folder: the key before it and the bytes of what it writes (``acc``: its accepted views)."""
    real = Path(d) / "real"
    x = [before]
    for a in acc:
        x += [a["id"], json.dumps([a["c2w"], a["fov"]]), (real / a["depth"]).read_bytes(),
              (real / a["confidence"]).read_bytes() if a.get("confidence") and (real / a["confidence"]).exists() else b""]
    return _sha(*x)


def _put(cache, key, g, touched, rep):
    cache.mkdir(parents=True, exist_ok=True)
    i = np.unique(np.concatenate(touched)) if touched else np.zeros(0, np.int64)
    tmp = cache / f"tmp_{key}_{os.getpid()}.npz"              # the loop and its rehearsals use the same cache at the same time
    np.savez(tmp, i=i.astype(np.uint32), dist=g.dist[i], known=g.known_occ[i], rep=json.dumps(rep))
    try:
        tmp.replace(cache / f"grid_{key}.npz")
        for p in sorted(cache.glob("grid_*.npz"), key=lambda p: p.stat().st_mtime)[:-KEEP]:
            p.unlink(missing_ok=True)
    except OSError:                                           # somebody reads or removes it right now: the same content, or later
        tmp.unlink(missing_ok=True)


def _get(f, g):
    """Puts a kept folder into the grid -> its report, or None (not there, removed meanwhile, unreadable: compute it)."""
    try:
        with np.load(f) as z:
            i, dist, known, rep = z["i"], z["dist"], z["known"], json.loads(str(z["rep"]))
        f.touch()
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        return None
    g.dist[i], g.known_occ[i] = dist, known
    return rep


def load(pairs, frames=True, cache=CACHE, say=print):
    """-> namespace grid, his, fr, acc, ref, rep (as ``t2_run.load_bought_n`` with today's verdicts), real, src (the accepted frames
    with depth and their folder's number; empty without ``frames``), hits (per folder: from the cache or not)."""
    import t2_plan_k as pk
    from gigasplat.plan import walk_bought as wb
    t0 = time.time()
    g, his, _, fr = t2_run.load()
    key, acc, ref, hits = base_key(), [], [], []
    rep = {"requests": [], "accepted": [], "failed": [], "holdout": [], "unchecked": []}
    for q, (d, tree) in enumerate(pairs, 1):
        views = _load(tree)["views"]
        a, _ = wb.accepted_views(d, views, his["frame_fix"], compared=True)
        bad = wb.refused_views(d, views, compared=True)
        key = folder_key(key, a, d)
        f = Path(cache) / f"grid_{key}.npz"
        r = _get(f, g)
        hits.append(r is not None)
        if r is None:
            touched = []
            r = wb.add_depth(g, g.known_occ, a, wb.file_loader(Path(d) / "real"), touched=touched)
            _put(Path(cache), key, g, touched, r)
        acc += [dict(id=b["id"], c2w=b["c2w"], fov=b["fov"], request=q) for b in a]
        ref += [dict(b, request=q) for b in bad]
        rep["requests"].append(r)
        rep["accepted"] += [b["id"] for b in a]
        for w in ("failed", "holdout"):
            rep[w] += [b["id"] for b in bad if b["why"] == w]
        rep["unchecked"] += wb.unchecked_views(wb.read_verdict(d, compared=True))
    s = SimpleNamespace(grid=g, his=his, fr=fr, acc=acc, ref=ref, rep=rep, hits=hits, bought=list(pairs), key=key)
    s.real, s.src = pk.load_frames(s, pairs) if frames else ([], [])
    say(f"{len(pairs)} bought folders, {sum(hits)} from the cache; {len(acc)} accepted, {len(rep['failed'])} failed, "
        f"{len(rep['unchecked'])} unchecked, {len(rep['holdout'])} holdout; {time.time() - t0:.0f} s")
    return s
