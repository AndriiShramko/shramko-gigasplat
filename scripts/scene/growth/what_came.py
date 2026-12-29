#!/usr/bin/env python3
"""Which cameras brought good views, and what they had in common. Run it after every round of requests, before the next plan. Any scene, seconds to minutes.

  python scripts/scene/growth/what_came.py SCENE                                     all requests of the folder
  python scripts/scene/growth/what_came.py SCENE --only 5 6 7                        only these requests, for example the last round
  python scripts/scene/growth/what_came.py SCENE --bodies r1.json r2.json ...        the bodies that were sent, request 1 first: then "known" counts only the pictures that went along

SCENE is the folder of atlas_to_scene.py after vote.py has judged it. Every generated view came home in one of three ways:

  whole   votes.json trusts it: at most 12 % of it is outvoted. Only these count as cover, and only these go along with the next request
  part    not trusted, but no more than half of it is outvoted: it teaches with its mask on
  lost    the rest

"Whole" says that the older pictures do not contradict the view, not that it is beautiful: where nothing was known, nobody can object. So look at the pictures too.

The first table has a line for each request. The second one sorts all views by one property at a time, cuts them into three equal parts and says how many of each part came home whole:

  known      share of the view that a picture had shown before, from within 37 degrees and at most 1.5 times as far. "Shown" means looked at or looked through, not hidden there
  close      the same from within 15 degrees
  least      the least known view of its request
  quarrel    share of the view where the pictures before it contradict each other: some have a surface there, others look through
  angle      degrees from the look of the view to the nearest look of an earlier picture at the same spot (middle of the view)
  step       distance to the nearest earlier camera that shows a good part of the same, divided by the distance of the surface
  far        distance to the surface (middle of the view), a share of the scene's reach
  height     height of the camera over the middle one of the walk, a share of the reach
  up         degrees that the camera looks up (below 0: down)
  along      number of pictures that went along (with --bodies) or were there before
  order      number of the request

"tells" is the chance that a whole view has more of the property than one that is not whole: 50 % says nothing, 70 % and more (or 30 % and less) is a rule for the next plan. "inside"
asks the same only between views of one request, so that a place that was hard for another reason does not count. When the two disagree, two causes are mixed: do not make a rule of it.

--known LEAST  what the plan has to promise (default 0.5); says how many views below and above it came whole
--verdicts F   JSON of your own: name or file of a view -> "whole", "part" or "lost". It stands over votes.json, for this table only; vote.py --verdicts takes the same file and acts on it
--json F       all numbers of every view

The last lines are for the next plan: the share of whole views, in all and for the worst request. A forecast of the cover counts only that share. Needs numpy and Pillow, no graphics card.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scene_scale import io, measure, small_depths  # noqa: E402

WAYS = ("whole", "part", "lost")
SPOTS = 400                                                    # spots asked in every view
SIDE, CLOSE, TIMES = 37.0, 15.0, 1.5                           # degrees and times as far: what counts as shown before
SAME, FREE = 0.10, 0.15                                        # the depth of a picture agrees within the first share, and looks through a spot from the second one on
ASKED = ("known", "close", "least", "quarrel", "angle", "step", "far", "height", "up", "along", "order")
SHARES = ("known", "close", "least", "quarrel")


def spots(z, k, M, n=SPOTS):
    """World points of a view, evenly spread over the pixels whose depth is known."""
    v, u = np.nonzero(z > 0)
    if not len(v):
        return np.zeros((0, 3)), np.zeros(0)
    i = np.linspace(0, len(v) - 1, min(n, len(v))).astype(int)
    return io.lift(u[i], v[i], z[v[i], u[i]], k, M), z[v[i], u[i]]


def properties(z, k, M, before):
    """What was known of a view before it was drawn. ``before``: the earlier pictures, dictionaries with M, k and z (small depth)."""
    X, own = spots(z, k, M)
    if not len(X):
        return dict(known=0.0, close=0.0, quarrel=0.0, angle=180.0, step=np.nan, far=np.nan)
    eye = M[:3, 3]
    mine = X - eye
    dist = np.linalg.norm(mine, axis=1)
    best, on, off = np.full(len(X), 180.0), np.zeros(len(X)), np.zeros(len(X))
    near = np.inf
    for p in before:
        u, v, d = io.project(X, p["k"], p["M"])
        h, w = p["z"].shape
        at = (d > 0) & (u >= 0) & (u < w) & (v >= 0) & (v < h)
        if not at.any():
            continue
        s = np.zeros(len(X))
        s[at] = p["z"][v[at].astype(int), u[at].astype(int)]
        at &= (s > 0) & (s > (1 - SAME) * d)                    # not hidden from that picture
        if not at.any():
            continue
        other = X - p["M"][:3, 3]
        far = np.linalg.norm(other, axis=1)
        angle = np.degrees(np.arccos(np.clip((mine * other).sum(1) / np.maximum(dist * far, 1e-9), -1, 1)))
        at &= far <= TIMES * dist
        best = np.where(at, np.minimum(best, angle), best)
        at &= angle <= SIDE
        on += at & (s < (1 + SAME) * d)
        off += at & (s > (1 + FREE) * d)
        if at.mean() > 0.25:
            near = min(near, float(np.linalg.norm(p["M"][:3, 3] - eye)))
    middle = float(np.median(own))
    return dict(known=float((best <= SIDE).mean()), close=float((best <= CLOSE).mean()), quarrel=float((np.minimum(on, off) >= 0.25 * np.maximum(on + off, 1)).mean()),
                angle=float(np.median(best)), step=near / middle, far=middle)


def tells(x, good):
    """The chance that a good view has more of x than one that is not good; None when there are not both."""
    x, good = np.asarray(x, float), np.asarray(good, bool)
    ok = np.isfinite(x)
    a, b = x[ok & good], x[ok & ~good]
    if not len(a) or not len(b):
        return None
    return float(((a[:, None] > b[None]).mean() + (a[:, None] >= b[None]).mean()) / 2)


def inside(rows, key):
    """``tells`` between views of one request only, every pair counted once."""
    total = pairs = 0.0
    for q in {r["request"] for r in rows}:
        m = [r for r in rows if r["request"] == q]
        t = tells([r[key] for r in m], [r["way"] == "whole" for r in m])
        if t is not None:
            n = sum(r["way"] == "whole" for r in m) * sum(r["way"] != "whole" for r in m)
            total, pairs = total + t * n, pairs + n
    return total / pairs if pairs else None


def shares(rows):
    return [sum(r["way"] == w for r in rows) / max(len(rows), 1) for w in WAYS]


def thirds(rows, key):
    """The views in three equal parts by one property: (from, to, rows). One part when all are alike."""
    rows = sorted((r for r in rows if np.isfinite(r[key])), key=lambda r: r[key])
    if not rows or rows[0][key] == rows[-1][key]:
        return []
    cut = [round(len(rows) * i / 3) for i in range(4)]
    return [(p[0][key], p[-1][key], p) for p in (rows[a:b] for a, b in zip(cut, cut[1:])) if p]


def percent(x):
    return "  - " if x is None else f"{x:4.0%}"


def tell(rows, least=0.5, name=lambda q: str(q)):
    """Print the tables. ``rows``: one dictionary for each view with name, request, way and the properties of ASKED."""
    order = list(dict.fromkeys(r["request"] for r in rows))
    low = {q: min(r["known"] for r in rows if r["request"] == q) for q in order}
    for r in rows:
        r["least"] = low[r["request"]]
    print("request   views  whole part lost   known, least   close  quarrel  angle   step    far  height   up")
    for q in order:
        m = [r for r in rows if r["request"] == q]
        mid = {k: float(np.nanmedian([r[k] for r in m])) if np.isfinite([r[k] for r in m]).any() else np.nan for k in ASKED}
        a, b, c = shares(m)
        print(f"{name(q):9s} {len(m):5d}   {a:4.0%} {b:4.0%} {c:4.0%}   {mid['known']:4.0%}   {low[q]:4.0%}   {mid['close']:4.0%}    {mid['quarrel']:4.0%}  {mid['angle']:5.0f}  "
              f"{mid['step']:5.2f}  {mid['far']:5.2f}   {mid['height']:5.2f}  {mid['up']:3.0f}")
    good = [r["way"] == "whole" for r in rows]
    print("\nproperty   tells inside   the lowest, middle and highest third of the views: from .. to, whole / part / lost")
    for key in ASKED:
        parts = thirds(rows, key)
        if not parts:
            continue
        num = (lambda x: f"{x:.0%}") if key in SHARES else (lambda x: f"{x:.3g}")
        print(f"{key:9s}  {percent(tells([r[key] for r in rows], good))}  {percent(inside(rows, key))}   "
              + "  |  ".join(f"{num(a)} .. {num(b)}: " + " / ".join(f"{x:.0%}" for x in shares(p)) for a, b, p in parts))
    for word, m in ((f"under {least:.0%} known", [r for r in rows if r["known"] < least]), (f"{least:.0%} known and more", [r for r in rows if r["known"] >= least])):
        if m:
            print(f"{word}: {len(m)} views, " + ", ".join(f"{x:.0%} {w}" for x, w in zip(shares(m), WAYS)))
    each = {q: shares([r for r in rows if r["request"] == q])[0] for q in order}
    worst = min(each, key=each.get)
    print(f"\n{len(rows)} views: {shares(rows)[0]:.0%} came home whole, in the worst request ({name(worst)}) {each[worst]:.0%}. Count only this share in the next forecast, and the share of the "
          "same kind of place where you know it.")
    if each[worst] < 0.5 and len(order) > 1:
        print(f"Look at request {name(worst)} before you plan the next one beside it: is the place unknown, deep inside, or do the older pictures quarrel there?")
    return each


def way_of(v, own=None):
    """whole, part or lost, from a line of votes.json. ``own``: the person's or another judge's word, which counts more."""
    if own:
        if own not in WAYS:
            io.die(f"--verdicts: '{own}' is none of {', '.join(WAYS)}")
        return own
    if v.get("dropped"):                                       # vote.py --verdicts took it out of the training
        return "lost"
    return "whole" if v["trusted"] else "part" if v["outvoted"] <= 0.5 and v["asked"] else "lost"


def sent_along(body, F):
    """Numbers of the pictures of F that went along with a request, found by the place and the look of their cameras."""
    out = set()
    P = np.array([f["M"][:3, 3] for f in F])
    look = np.array([-f["M"][:3, 2] for f in F])
    size = np.ptp(P, axis=0).max() or 1.0
    for c in body.get("contextFrames", []):
        e = c["camera"]["extrinsics"]
        x, y, z, w = np.array(e["quaternion"], float) / np.linalg.norm(e["quaternion"])
        ahead = -np.array([2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)])
        d = np.linalg.norm(P - np.array(e["position"], float), axis=1) / size + (1 - look @ ahead)
        if d.min() < 1e-3:
            out.add(int(d.argmin()))
    return out


def run(scene, only=None, bodies=None, least=0.5, verdicts=None, out=None):
    scene = Path(scene)
    notes, votes = io.notes_of(scene), io.read_json(scene / "votes.json")
    held = scene / "transforms_kept_out.json"
    train = io.frames_of(scene)
    F = [train[g[0]] for g in io.groups(train, scene)] + (io.frames_of(scene, held.name) if held.is_file() and io.read_json(held)["frames"] else [])
    if (scene / "transforms_dropped.json").is_file():          # a view you took out was paid for and counts as lost
        gone = io.frames_of(scene, "transforms_dropped.json")
        F += [gone[g[0]] for g in io.groups(gone, scene)]
    about = {n["file"]: n for n in notes["frames"]}
    judged = {v["file"]: v for v in votes["views"]}
    own = io.read_json(verdicts) if verdicts else {}
    D, ks = small_depths(scene, F, notes.get("depth_step", io.DEPTH_STEP))
    F = [{**f, "k": k, "z": z, "walk": bool(judged.get(f["file_path"], {}).get("walk")), "request": about.get(f["file_path"], {}).get("request"),
          "name": about.get(f["file_path"], {}).get("name", f["file_path"])} for f, k, z in zip(F, ks, D)]
    for f in F:
        f["way"] = "whole" if f["walk"] else way_of(judged[f["file_path"]], own.get(f["name"]) or own.get(f["file_path"])) if f["file_path"] in judged else "part"
    s = measure(F, D)
    A = s["A"]
    level = float(np.median(s["path"][:, 2]))
    if bodies:
        bodies = [sent_along(io.read_json(b), F) for b in bodies]
    rows = []
    for f in F:
        q = f["request"]
        if f["walk"] or q is None or (only and q not in only):
            continue
        before = [g for i, g in enumerate(F) if (i in bodies[q - 1] if bodies and q <= len(bodies) else g["walk"] or (g["request"] or 0) < q and g["way"] == "whole")]
        p = properties(f["z"], f["k"], f["M"], before)
        p["far"] /= s["reach"]
        rows.append(dict(name=f["name"], request=q, way=f["way"], **p, height=float(f["M"][:3, 3] @ A[:, 2] - level) / s["reach"],
                         up=float(np.degrees(np.arcsin(np.clip(-f["M"][:3, 2] @ A[:, 2], -1, 1)))), along=len(before), order=q))
    if not rows:
        io.die("no generated view is in this folder: views.json names no request" + (f" of {only}" if only else ""))
    rows.sort(key=lambda r: r["request"])
    tell(rows, least)
    if out:
        io.write_json(out, dict(reach=s["reach"], rule=dict(degrees=SIDE, close=CLOSE, times_as_far=TIMES), views=[{k: None if v != v else v for k, v in r.items()} for r in rows]))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--only", type=int, nargs="+", metavar="REQUEST")
    ap.add_argument("--bodies", type=Path, nargs="+", metavar="JSON")
    ap.add_argument("--known", type=float, default=0.5, metavar="LEAST")
    ap.add_argument("--verdicts", type=Path, metavar="F")
    ap.add_argument("--json", type=Path, metavar="F")
    a = ap.parse_args(argv)
    run(a.scene, a.only, a.bodies, a.known, a.verdicts, a.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
