#!/usr/bin/env python3
"""Is a closed ring really one thing? The contradictions between its own pictures, by the angle between them.

  python scripts/scene/things/ring_by_angle.py SCENE --things things --ring 5:2,3 ...

A service that draws a ring in one request keeps neighbours alike, and still a leafy crown may change its shape little by little on the way round, until the
back is another crown than the front. A check of neighbours never sees that. Read a row from left to right: a solid thing contradicts itself by 0 to 3 %
at every angle, thin leaves by a few per cent more but the same at every angle; a row that climbs is a thing that drifts, and its finest parts will be soft.
Stone, trunks and arches usually hold. Needs an NVIDIA card with torch and gsplat.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

from cubes import card, cams, deepen, frames, io, load, numbers, skies
from shapes import LEAST
from thing_trust import pairs

APART = ((1, 20), (20, 40), (40, 75), (75, 110), (110, 145), (145, 181))


def by_angle(yes, no, az):
    """Share of the looks that contradict, for pairs of pictures so far apart round the thing."""
    g = np.abs((az[:, None] - az[None] + 180) % 360 - 180)
    return [float(no[j].sum() / max(1, (yes + no)[j].sum())) for j in ((g >= a) & (g < b) for a, b in APART)]


def run(scene, things, rings):
    T, z, s = load(things)
    F, D = frames(scene, set().union(*rings.values()))
    M, k = cams(F)
    deep, out = deepen(card(D), skies(scene, F, D)), {}
    for n, r in rings.items():
        t = next((t for t in T if t["n"] == n), None)
        if t is None:
            io.die(f"--ring {n}: there is no such thing in {things}")
        i = [i for i, f in enumerate(F) if f["request"] in r and not f["walk"]]
        see, yes, no = pairs([F[j] for j in i], D[i], M[i], k[i], deep[i], s, z, t, r, 1, LEAST // 3)
        if len(see) < 3:
            io.die(f"--ring {n}: only {len(see)} pictures of requests {sorted(r)} show this thing")
        p = np.array([F[i[j]]["M"][:3, 3] for j in see]) @ s["A"] - [*t["at"][:2], 0]
        out[n] = by_angle(yes, no, np.degrees(np.arctan2(p[:, 0], -p[:, 1])))
        print(f"thing {n}: {len(see)} of {len(i)} pictures; contradictions at 15, 30, 60, 90, 130, 165 degrees apart: " + " ".join(f"{100 * v:3.0f}" for v in out[n]) + " %"
              + ("   it drifts on the way round" if out[n][-1] > 0.1 + out[n][0] else ""))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--things", type=Path, required=True, help="the folder of find_things.py")
    ap.add_argument("--ring", nargs="+", required=True, metavar="THING:REQUESTS")
    a = ap.parse_args(argv)
    run(a.scene, a.things, dict(numbers(r) for r in a.ring))
    return 0


if __name__ == "__main__":
    sys.exit(main())
