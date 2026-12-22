"""Failure rates PER PAIR of a checked request and the plan's prediction (P5-R): what the next batch is judged by.

A pair = a view of the request and another frame that gen_checks compared both ways ("checked": overlap >= 0.2 both ways).
Groups: the partner stood in the context of this request / it is an earlier accepted frame that did not / it is a view of
the same request (they are made together and do not see each other). One-sided pairs (gen_checks "geometry": they can fail a
frame, never accept it) and copies found outside the checked overlap are counted apart and never enter a rate.

``prediction.json`` (written by the planner next to requests.json BEFORE the send) is copied into the request's folder at
build. Its shape is the planner's: every number in it is printed with its path; the count that separates the two
explanations is the first whole number under a key that contains "separat" ({"separating_count": 9} or
{"separating": {"failed_pairs": 9, ...}}). It counts failed pairs with EARLIER frames (in the context or not) of the whole
batch. A prediction of another shape never stops ``after``: the paid result is written first, the text says what was not read.
"""
from __future__ import annotations

import hashlib
import json
import pathlib

GROUPS = ("in_context", "not_in_context", "same_request")
NAMES = dict(in_context="partner in the context", not_in_context="partner not in the context", same_request="same request")


def frame_id(name):
    """gen_checks frame name -> plan id: web_t2/000 -> photo, web_t2/003 -> his-003, real/04_N4-Y270P0 -> N4-Y270P0."""
    stem = name.rsplit("/", 1)[-1]
    if stem.isdigit():
        return "photo" if int(stem) == 0 else f"his-{int(stem):03d}"
    return stem.split("_", 1)[1]


def pair_rates(chk, context):
    """``chk``: report/gen_checks.json; ``context``: the plan ids of the request's context frames. -> {"checked": {group:
    [failed, pairs]}, "one_sided": the same, "copies": failing pairs outside both, "failed": [the failing pairs]}."""
    early, ctx = set(chk["earlier"]), set(context)
    out = dict(checked={k: [0, 0] for k in GROUPS}, one_sided={k: [0, 0] for k in GROUPS}, copies=0, failed=[])
    for p in chk["pairs"]:
        a_old, b_old = p["a"] in early, p["b"] in early
        bad = p["verdict"] == "fail"
        kind = "checked" if p["checked"] else "one_sided" if "geometry" in p else None
        if a_old and b_old or kind is None and not bad:
            continue
        view, partner = (p["b"], p["a"]) if a_old else (p["a"], p["b"])
        g = "same_request" if not (a_old or b_old) else "in_context" if frame_id(partner) in ctx else "not_in_context"
        if kind is None:
            out["copies"] += 1
        else:
            out[kind][g][0] += bad
            out[kind][g][1] += 1
        if bad:
            out["failed"].append(dict(view=frame_id(view), partner=frame_id(partner), group=g, kind=kind or "copy",
                                      detectors=[k for k, x in p["verdicts"].items() if x == "fail"]))
    return out


def add(rates):
    """The sum of several requests or operations."""
    out = dict(checked={k: [0, 0] for k in GROUPS}, one_sided={k: [0, 0] for k in GROUPS}, copies=0)
    for r in rates:
        out["copies"] += r["copies"]
        for kind in ("checked", "one_sided"):
            for k in GROUPS:
                out[kind][k] = [x + y for x, y in zip(out[kind][k], r[kind][k])]
    return out


def with_earlier(r):
    """[failed, checked] pairs with earlier frames, in the context or not: the number the prediction is about."""
    return [x + y for x, y in zip(r["checked"]["in_context"], r["checked"]["not_in_context"])]


def _share(k, n):
    return f"{k} of {n} fail" + (f" ({100 * k / n:.1f} %)" if n else "")


def rate_lines(r, what=""):
    head = f"pairs{f' ({what})' if what else ''}: "
    lines = [head + "; ".join(f"{NAMES[k]} {_share(*r['checked'][k])}" for k in GROUPS)]
    if any(r["one_sided"][k][1] for k in GROUPS) or r["copies"]:
        lines.append("  one-sided pairs (geometry only, in no rate): "
                     + "; ".join(f"{NAMES[k]} {_share(*r['one_sided'][k])}" for k in GROUPS)
                     + (f"; copies outside the checked overlap {r['copies']}" if r["copies"] else ""))
    return lines


# --------------------------------------------------------------------------------------------- the prediction
def sha(p):
    return hashlib.sha1(pathlib.Path(p).read_bytes()).hexdigest()[:12]


def leaves(x, path=""):
    if isinstance(x, dict):
        for k, v in x.items():
            yield from leaves(v, f"{path}.{k}" if path else str(k))
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from leaves(v, f"{path}[{i}]")
    else:
        yield path, x


def separating(pred):
    """-> (path, count) of the first whole number under a key with "separat", or None."""
    for path, v in leaves(pred):
        if "separat" in path.lower() and isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 1 and v == int(v):
            return path, int(v)
    return None


def against(pred_file, total, done, order):
    """The batch so far next to the prediction. ``total``: ``add`` of the checked operations ``done`` of ``order``.
    -> (what verdict.json keeps or None, lines to print); never raises on the file's contents."""
    pred_file = pathlib.Path(pred_file)
    if not pred_file.exists():
        return None, ["prediction: the plan has no prediction.json: the rates above stand alone"]
    k, n = with_earlier(total)
    rec = dict(file=str(pred_file), sha1=sha(pred_file), failed_pairs_with_earlier=k, pairs_with_earlier=n, operations=list(done),
               complete=len(done) == max(len(order), 1), separating_count=None)
    try:
        pred = json.loads(pred_file.read_text(encoding="utf-8"))
    except ValueError as e:
        return dict(rec, unread=str(e)), [f"prediction: {pred_file} is not readable JSON ({e}): compare by hand"]
    nums = [f"{p} {v:g}" for p, v in leaves(pred) if isinstance(v, (int, float)) and not isinstance(v, bool)]
    lines = [f"prediction {pred_file} (sha1 {rec['sha1']}): " + ("; ".join(nums[:24]) or "no numbers in it")
             + (f"; and {len(nums) - 24} more" if len(nums) > 24 else "")]
    so_far = "the whole batch" if rec["complete"] else f"operations {rec['operations']} of {list(order)}, the batch is not complete"
    sep = separating(pred)
    if sep is None:
        lines.append(f"  no separating count found in it: failed pairs with earlier frames {k} of {n} ({so_far}): compare by hand")
        return rec, lines
    rec.update(separating_count=sep[1], separating_key=sep[0],
               side="below" if k < sep[1] else "at" if k == sep[1] else "above")
    lines.append(f"  failed pairs with earlier frames {k} of {n} ({so_far}); the separating count is {sep[1]} ({sep[0]}): "
                 f"{rec['side']} it")
    return rec, lines
