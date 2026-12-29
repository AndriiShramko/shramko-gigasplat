#!/usr/bin/env python3
"""All frames vote on every view of a scene: which pixels to train on, and which views to trust.

  python scripts/scene/vote.py scene [--walk "images/00*.jpg" ...] [--verdicts words.json]

scene/ holds transforms.json (cameras of Nerfstudio), pictures, and depth as 16-bit PNG or .npy, 0 = not known. The folder that atlas_to_scene.py
writes fits; any posed pictures with depth in one common scale do. Every known pixel of a view is a point on a surface. All other frames that can
see the place are asked about it:
  yes      the frame has a surface there, within 10 % of the distance, in a like colour
  no       it looks through the place by more than 15 %, or shows that surface in another colour
  nothing  something stands before the place, or the frame does not know the depth there. Unknown is never taken for sky.
A word counts 1 / distance^2; the person's own frames (the walk) count four times. Pixels with more no than yes are outvoted.
So an object that only one view has is found. A view that lacks an object is not: the others see something before that place and say nothing.

--walk     patterns of the person's own frames. Not needed after atlas_to_scene.py, which wrote them into views.json.
--verdicts your own word after you have looked at the pictures, a JSON {"r3_07": "lost", "r5_02": "whole"}: name of a view (views.json), REQUEST/NAME when several
           requests use the name (3/frames_07_image), or its file. It stands over the vote:
             lost    a view that looks bad: it leaves the training (transforms.json), has no voice and goes along with no request. Its entry waits in transforms_dropped.json
             part    it teaches with its mask on, but is not trusted
             whole   it is trusted, whatever older pictures say; its mask stays
           Keep the file outside the scene folder and give it every time, for a new folder too: names of views stay the same. Without it all are back.
Writes into scene/: masks/ (white = use, black = outvoted; the walk is all white), mask_path in transforms.json, points3d.ply without outvoted points
(only when atlas_to_scene.py made it), and votes.json: for each view its shares, trusted or not, and the reason. A view is trusted when at most 12 % of
its surface is outvoted and at least 30 % confirmed. Use trusted views as context of the next request; train on all views with their masks.
Kept-out views (transforms_kept_out.json) are judged too, but do not vote. Runs again on the same folder without harm. Needs numpy and Pillow.
"""
from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from fnmatch import fnmatch
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scene_io as io  # noqa: E402

FREE, SAME, COLOUR, WALK = 0.15, 0.10, 0.20, 4.0
MOST_OUTVOTED, LEAST_CONFIRMED = 0.12, 0.30
WORDS = ("whole", "part", "lost")


class Views:
    """All frames small and in memory: about 1 MB for a frame 320 pixels wide."""

    def __init__(self, scene, frames, step, width, workers=4):
        self.F = frames

        def load(f):
            w, h, k = io.small(f, width)
            d = f.get("depth_file_path")
            z = io.pick(io.read_depth(scene / d, step), w, h) if d else np.zeros((h, w), np.float32)
            rgb = np.asarray(Image.fromarray(io.picture(scene / f["file_path"], w, h)).filter(ImageFilter.BoxBlur(1)))   # a pixel of play for the colour
            return z, rgb, k.astype(np.float32), *io.around(z)

        with ThreadPoolExecutor(workers) as pool:
            self.z, self.rgb, self.k, self.near, self.far = map(list, zip(*pool.map(load, frames)))
        self.M = [f["M"] for f in frames]
        self.P = np.array([M[:3, 3] for M in self.M])
        known = [z[z > 0] for z in self.z]
        middle = [np.median(z) for z in known if len(z)]
        if not middle:
            io.die("no frame has a depth; without depth nothing can be compared")
        self.close = (0.1 * float(np.median(middle))) ** 2      # nearer than a tenth of the usual depth a word does not grow any more

    def points(self, i, every=1):
        z = self.z[i][every // 2::every, every // 2::every]
        v, u = np.nonzero(z)
        d = z[v, u]
        v, u = v * every + every // 2, u * every + every // 2
        return v, u, io.lift(u, v, d, self.k[i], self.M[i]).astype(np.float32)

    def witnesses(self, i, voters, always, most):
        """The voters that look at something of frame i: the nearest ``most``, and the walk."""
        X = self.points(i, 12)[2]
        if not len(X):
            return []
        sees = []
        for t in voters:
            if t != i:
                u, v, d = io.project(X, self.k[t], self.M[t])
                h, w = self.z[t].shape
                if ((d > 0) & (u >= 0) & (u < w) & (v >= 0) & (v < h)).any():
                    sees.append(t)
        sees.sort(key=lambda t: (t not in always, np.linalg.norm(self.P[t] - self.P[i])))
        return sees[:max(most, sum(t in always for t in sees))]

    def weight(self, X, t, walk):
        return (WALK if t in walk else 1.0) / np.maximum(((X - self.P[t].astype(np.float32)) ** 2).sum(1), self.close)

    def judge(self, i, voters, walk, most=150):
        """(outvoted pixels, confirmed pixels, number of frames asked) of frame i."""
        v, u, X = self.points(i)
        bad, good = np.zeros(self.z[i].shape, bool), np.zeros(self.z[i].shape, bool)
        if not len(X):
            return bad, good, 0
        col = self.rgb[i][v, u].astype(np.int16)
        no, others = np.zeros(len(X), np.float32), np.zeros(len(X), np.float32)
        asked = self.witnesses(i, voters, walk, most)
        for t in asked:
            a, b, d = io.project(X, self.k[t], self.M[t])
            h, w = self.z[t].shape
            j = np.flatnonzero((d > 1e-3) & (a >= 1) & (a < w - 1) & (b >= 1) & (b < h - 1))
            at = b[j].astype(np.int32) * w + a[j].astype(np.int32)
            far = self.far[t].ravel()[at]
            k = far > 0
            j, at, far = j[k], at[k], far[k]
            near, d = self.near[t].ravel()[at], d[j]
            same = (near < d * (1 + SAME)) & (far > d * (1 - SAME))
            like = np.abs(self.rgb[t].reshape(-1, 3)[at] - col[j]).sum(1) <= COLOUR * 3 * 255
            word = self.weight(X[j], t, walk)
            no[j] += word * ((near > d * (1 + FREE)) | (same & ~like))
            others[j] += word * (same & like)
        yes = others + self.weight(X, i, walk)                  # the frame itself says yes
        bad[v, u], good[v, u] = no > yes, (yes >= no) & (others > 0)
        return bad, good, len(asked)


def grow(bad, n):
    return np.asarray(Image.fromarray(bad).convert("L").filter(ImageFilter.MaxFilter(2 * n + 1))) > 0 if n else bad


def bring_back(scene):
    """What an earlier run took out of the training stands in transforms.json again, each entry at its old place."""
    f = scene / "transforms_dropped.json"
    if f.is_file():
        gone, top = io.read_json(f), io.read_json(scene / "transforms.json")
        for i, e in sorted(zip(gone["at"], gone["frames"]), key=lambda x: x[0]):
            top["frames"].insert(i, e)
        io.write_json(scene / "transforms.json", top)
        f.unlink()


def words(path, F, about, walk):
    """number of a view -> the person's or the agent's word on it."""
    said, out = io.read_json(path) if path else {}, {}
    of = {}
    for i, f in enumerate(F):
        note = about.get(f["file_path"], {})
        for key in {f["file_path"], *([note["name"], f"{note.get('request', 0)}/{note['name']}"] if note.get("name") else [])}:
            of.setdefault(key, []).append(i)
    for name, word in said.items():
        if word not in WORDS:
            io.die(f"--verdicts: '{word}' is none of {', '.join(WORDS)}")
        if name not in of:
            io.die(f"--verdicts: no view has the name {name}; the names stand in views.json")
        if len(of[name]) > 1:
            io.die(f"--verdicts: {len(of[name])} views have the name {name}; say REQUEST/NAME, for example {about[F[of[name][0]]['file_path']].get('request', 0)}/{name}")
        if of[name][0] in walk:
            io.die(f"--verdicts: {name} is the person's own frame; make the folder without it when it is bad")
        out[of[name][0]] = word
    return out


def verdict(outvoted, confirmed, known, asked, most_outvoted, least_confirmed):
    if known == 0:
        return False, "no depth is known, so nothing can be compared"
    if asked == 0:
        return False, "no other frame looks at the same place"
    if outvoted > most_outvoted:
        return False, f"{outvoted:.0%} of its surface is outvoted, at most {most_outvoted:.0%} is allowed"
    if confirmed < least_confirmed:
        return False, f"only {confirmed:.0%} of its surface is confirmed, {least_confirmed:.0%} is needed: too few others look there"
    return True, f"{confirmed:.0%} confirmed, {outvoted:.0%} outvoted"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--walk", nargs="+", default=[], metavar="PATTERN", help="pictures that are the person's own, as in file_path; * is allowed")
    ap.add_argument("--width", type=int, default=320, help="the votes are taken on pictures this wide (default 320)")
    ap.add_argument("--ask", type=int, default=150, help="ask so many nearest frames about a view, the walk always (default 150)")
    ap.add_argument("--max-outvoted", type=float, default=MOST_OUTVOTED, help="for a trusted view (default 0.12)")
    ap.add_argument("--min-confirmed", type=float, default=LEAST_CONFIRMED, help="for a trusted view (default 0.30)")
    ap.add_argument("--grow", type=int, default=1, help="black areas grow by so many small pixels (default 1)")
    ap.add_argument("--depth-step", type=float, help="scene units per step of a 16-bit depth (default: from views.json, else 0.0025)")
    ap.add_argument("--verdicts", type=Path, metavar="JSON", help="your own word on single views: whole, part or lost")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args(argv)
    t0, notes = time.time(), io.notes_of(a.scene)
    bring_back(a.scene)
    train = io.frames_of(a.scene)
    kept_out = a.scene / "transforms_kept_out.json"
    held = io.frames_of(a.scene, kept_out.name) if kept_out.is_file() and io.read_json(kept_out)["frames"] else []
    about = {n["file"]: n for n in notes["frames"]}
    repeats = io.groups(train, a.scene)
    F = [train[g[0]] for g in repeats] + held                  # a picture that is in several times has one voice
    n = len(repeats)
    walk = {i for i, f in enumerate(F) if about.get(f["file_path"], {}).get("walk") or any(fnmatch(f["file_path"], p) for p in a.walk)}
    lost = [p for p in a.walk if not any(fnmatch(f["file_path"], p) for f in F)]
    if lost:
        io.die(f"--walk {lost[0]}: no file_path in transforms.json is like this; the first one is {F[0]['file_path']}")
    own = words(a.verdicts, F, about, walk)
    gone = {i for i, w in own.items() if w == "lost" and i < n}
    voters = [i for i in range(n) if i not in gone]
    step = a.depth_step or notes.get("depth_step", io.DEPTH_STEP)
    V = Views(a.scene, F, step, a.width, a.workers)
    print(f"{len(voters)} frames vote, {len(walk)} of them the walk; {len(held)} kept-out views are only judged ({time.time() - t0:.0f} s to read)", flush=True)

    with ThreadPoolExecutor(a.workers) as pool:
        votes = list(pool.map(lambda i: V.judge(i, voters, walk, a.ask), range(len(F))))
    (a.scene / "masks").mkdir(exist_ok=True)
    rows, xyz, rgb = [], [], []
    for i, (f, (bad, good, asked)) in enumerate(zip(F, votes)):
        z = V.z[i]
        known = int((z > 0).sum())
        out, yes = (float(x.sum() / known) if known else 0.0 for x in (bad, good))
        ok, why = (True, "the person's own frame") if i in walk else verdict(out, yes, known, asked, a.max_outvoted, a.min_confirmed)
        if i in own:
            ok, why = own[i] == "whole", f"your word: {own[i]}"
        note = about.get(f["file_path"], {})
        rows.append(dict(file=f["file_path"], **{k: note[k] for k in ("name", "request") if k in note}, walk=i in walk, kept_out=i >= n, trusted=ok, reason=why,
                         outvoted=round(out, 3), confirmed=round(yes, 3), not_known=round(1 - known / z.size, 3), asked=asked))
        if i in gone:
            rows[-1]["dropped"] = True
        if i >= n or i in gone:
            continue
        mask = np.ones(z.shape, bool) if i in walk else ~grow(bad, a.grow)
        rows[-1]["masked"] = round(1 - float(mask.mean()), 3)
        for j in repeats[i]:
            train[j]["mask_path"] = f"masks/{Path(train[j]['file_path']).stem}.png"
            Image.fromarray(mask).convert("L").resize((int(f["w"]), int(f["h"])), Image.NEAREST).save(a.scene / train[j]["mask_path"], compress_level=1)
        keep = (z > 0) & mask
        keep[1::2], keep[:, 1::2] = False, False
        v, u = np.nonzero(keep)
        xyz.append(io.lift(u, v, z[v, u], V.k[i], V.M[i]).astype(np.float32))
        rgb.append(V.rgb[i][v, u])
    if notes.get("made_by") == "atlas_to_scene.py":
        io.write_points(a.scene / "points3d.ply", *io.thin_out(np.concatenate(xyz), np.concatenate(rgb), notes.get("points", 600_000)))
    top = io.read_json(a.scene / "transforms.json")
    for f, g in zip(top["frames"], train):
        if "mask_path" in g:
            f["mask_path"] = g["mask_path"]
    if out := sorted(j for i in gone for j in repeats[i]):
        io.write_json(a.scene / "transforms_dropped.json", {"at": out, "frames": [top["frames"][j] for j in out]})
        top["frames"] = [f for j, f in enumerate(top["frames"]) if j not in set(out)]
        print(f"{len(gone)} views left the training by your word: {', '.join(about.get(F[i]['file_path'], {}).get('name', F[i]['file_path']) for i in sorted(gone))}")
    io.write_json(a.scene / "transforms.json", top)
    judged = [r for r in rows if not r["walk"]]
    io.write_json(a.scene / "votes.json", dict(
        rule=dict(looks_through=FREE, same_place=SAME, other_colour=COLOUR, walk_counts=WALK, most_outvoted=a.max_outvoted, least_confirmed=a.min_confirmed, width=a.width, ask=a.ask),
        trusted=[r["file"] for r in judged if r["trusted"]], not_trusted=[r["file"] for r in judged if not r["trusted"]], views=rows))
    for q in sorted({r.get("request", 0) for r in judged}):
        m = [r for r in judged if r.get("request", 0) == q]
        print(f"{f'request {q}' if q else 'views'}: {sum(r['trusted'] for r in m)} of {len(m)} trusted; outvoted {np.mean([r['outvoted'] for r in m]):.1%}, "
              f"confirmed {np.mean([r['confirmed'] for r in m]):.0%}, depth not known {np.mean([r['not_known'] for r in m]):.0%} on average")
    for r in sorted((r for r in judged if not r["trusted"]), key=lambda r: -r["outvoted"])[:8]:
        print(f"  not trusted: {r['file']} {r.get('name', '')}: {r['reason']}")
    if walk and (w := np.mean([rows[i]["outvoted"] for i in walk])) > 0.2:
        print(f"NOTE {w:.0%} of the walk's own surface is outvoted by the views; look whether the walk and the requests share one world")
    print(f"masks/ and votes.json written; {time.time() - t0:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
