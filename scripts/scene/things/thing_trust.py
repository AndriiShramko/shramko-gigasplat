#!/usr/bin/env python3
"""Which pictures of a thing show one and the same thing, and which show another one?

  python scripts/scene/things/thing_trust.py SCENE --things things [--only 1 2] [--limit 0.1] [--ring 5:2,3 ...]

Two requests that draw the front and the back of a tree invent two trees; each picture is good, together they train to mush. Every pair of pictures that
see a thing is compared over its cubes: where one puts a surface, does the other look through? The outline is shared even by the front and the back. The
group starts from the person's own pictures (when they do not see the thing: from the picture the others agree with most) and takes in the picture that
contradicts it least, as long as that is under the limit. The others drew another thing: they do not go along with a request for it, and one_drawing.py
closes them at this place before the training.
--ring     a thing that has its closed ring: THING:REQUEST,REQUEST with the numbers of views.json. The group starts from these pictures, and they count even
           when vote.py did not trust them: older pictures of another drawing outvote a new ring. A picture that contradicts its own ring is left out.
Writes trust.json into the folder of the things: thing -> trusted pictures, others, and from which sides (degrees round the thing) they were taken.
Needs an NVIDIA card with torch and gsplat.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

from cubes import FAR, cams, card, compare, cube_of, deepen, frames, io, load, numbers, places, skies, torch
from one_drawing import volume
from shapes import FARTHEST, LEAST, LIMIT, one_world

FEW = 0.6                                                      # share of a ring that must be measured before a verdict


def pairs(F, D, M, k, deep, s, z, t, ring=(), every=2, least=LEAST):
    """Who sees the thing, and yes[i, j], no[i, j]: looks of picture i at it that picture j confirms, and those it looks through."""
    far = 1.3 * (FARTHEST * s["reach"] + t["wide"] / 4) + t["wide"] / 2      # its ring may stand a little farther away than others are asked from
    own = [i for i, f in enumerate(F) if f["request"] in ring and not f["walk"]]
    N, A, L = torch.tensor(volume(t, z, F, D, own, s), device="cuda"), card(s["A"]), card(z["lo"])      # the ring shows sides nobody knew when the things were found
    X = {}
    for i in range(len(F)):
        x = places(F[i], D[i], max(far, FAR * s["reach"]) if F[i]["request"] in ring else FAR * s["reach"], every)
        j, q = cube_of(x, A, L, float(z["cube"]), N.shape)
        x = x[j][N[q[:, 0], q[:, 1], q[:, 2]]]
        if len(x) >= least:
            X[i] = x
    J = torch.tensor(list(X), device="cuda", dtype=torch.long)
    yes, no = np.zeros((len(X), len(X)), np.float32), np.zeros((len(X), len(X)), np.float32)
    for a, x in enumerate(X.values()):
        g, _, agree, through = compare(x, M[J], k[J], deep[J], s)
        yes[a], no[a] = (torch.bincount(g[y], minlength=len(X)).cpu().numpy() for y in (agree, through))
    return list(X), yes, no


def run(scene, things, only=None, limit=LIMIT, rings=None):
    t0, rings = time.time(), rings or {}
    T, z, s = load(things)
    F, D = frames(scene, set().union(*rings.values()))
    M, k = cams(F)
    deep, out = deepen(card(D), skies(scene, F, D)), {}
    lost = [n for n in rings if n not in {t["n"] for t in T}]
    if lost:
        io.die(f"--ring {lost[0]}: there is no such thing in {things}")
    for t in T:
        if only and t["n"] not in only:
            continue
        see, yes, no = pairs(F, D, M, k, deep, s, z, t, rings.get(t["n"], ()))
        ring, least = {i for i, f in enumerate(F) if f["request"] in rings.get(t["n"], ()) and not f["walk"]}, LEAST
        if len(ring & set(see)) < FEW * len(ring):             # a small thing: too few looks on every second pixel. That is "not measured", not "it contradicts"
            least = LEAST // 3
            see, yes, no = pairs(F, D, M, k, deep, s, z, t, rings[t["n"]], 1, least)
            print(f"  thing {t['n']} is small in its pictures: measured on every pixel, {len(ring & set(see))} of {len(ring)} pictures of its ring see it")
        ring = [i for i, j in enumerate(see) if F[j]["request"] in rings.get(t["n"], ()) and not F[j]["walk"]]
        if t["n"] in rings and not ring:
            io.die(f"--ring {t['n']}: no picture of requests {sorted(rings[t['n']])} shows this thing")
        if len(see) < 2:
            continue
        walk = [i for i, j in enumerate(see) if F[j]["walk"] and yes[i, i] + 1 >= least]
        seed = walk or [int((yes + yes.T).sum(1).argmax())]
        if ring:                                               # those that agree with the rest of the ring
            a, b = (x[np.ix_(ring, ring)] * (1 - np.eye(len(ring))) for x in (yes, no))
            a, b = (a + a.T).sum(1), (b + b.T).sum(1)
            seed = [i for i, y, n in zip(ring, a, b) if n <= limit * (y + n)] or [ring[int((a - b).argmax())]]
        take, _ = one_world(yes, no, seed, limit, least)
        p = np.array([F[j]["M"][:3, 3] for j in see]) @ s["A"] - [*t["at"][:2], 0]
        round_it = np.degrees(np.arctan2(p[:, 0], -p[:, 1])) % 360 // 15 * 15
        cover = [sorted({int(g) for g in round_it[j]}) for j in (take, ~take)]
        among, every = (float(no[np.ix_(j, j)].sum() / max(1, (yes + no)[np.ix_(j, j)].sum())) for j in (take, take | True))
        out[t["n"]] = dict(trusted=[F[see[i]]["file_path"] for i in np.nonzero(take)[0]], other=[F[see[i]]["file_path"] for i in np.nonzero(~take)[0]], ring=sorted(rings.get(t["n"], ())),
                           walk=len(walk), contradict=round(every, 4), contradict_trusted=round(among, 4), sides=cover[0], other_sides=cover[1])
        print(f"thing {t['n']}: seen by {len(see)}, {len(walk)} of the walk; {100 * every:.1f} % of all looks contradict; {int(take.sum())} show one thing, {100 * among:.1f} % among them;"
              f" they stand on {len(cover[0]) * 15} degrees round it, the others would add {len(set(cover[1]) - set(cover[0])) * 15}")
        if ring:
            x = yes[np.ix_(ring, ring)].sum(), no[np.ix_(ring, ring)].sum()
            print(f"  its ring: {len(ring)} pictures, {100 * x[1] / max(1, x[0] + x[1]):.1f} % of what they share contradicts; {sum(not take[i] for i in ring)} of them left out")
    (Path(things) / "trust.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"written: {Path(things) / 'trust.json'}; {time.time() - t0:.0f} s")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--things", type=Path, required=True, help="the folder of find_things.py")
    ap.add_argument("--only", type=int, nargs="*", help="numbers of things; trust.json then holds only these")
    ap.add_argument("--limit", type=float, default=LIMIT, help="share of looks that may contradict (default 0.1)")
    ap.add_argument("--ring", nargs="*", default=[], metavar="THING:REQUESTS")
    a = ap.parse_args(argv)
    run(a.scene, a.things, a.only, a.limit, dict(numbers(r) for r in a.ring))
    return 0


if __name__ == "__main__":
    sys.exit(main())
