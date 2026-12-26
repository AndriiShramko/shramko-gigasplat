"""How many splats does this scene need? Train with more and more, measure, stop when more brings almost nothing.

Nobody has to name a number. The ladder doubles the cap (1, 2, 4, 8 million ...), scores every step with the same command and stops when
  * no score gets better by ``--gain`` (3 % of its value) per doubling: the scene is full, the step before is enough; or
  * the trainer itself did not use the cap (fewer than 90 % of the splats): at this picture size it found no place for more; or
  * the next step would not fit into the memory of this graphics card, while quality still grows: train in pieces and merge. The memory is measured on
    the steps already done and drawn on as a straight line. A card that is full does not fail, it moves data to the main memory and gets many times slower, so
    a step whose time per training step jumps also ends the ladder.

**Climb at the picture size of the real training.** The answer holds only for the size and the steps you climbed with: half-size pictures hold less detail. On our scene the
trainer stopped at 3.1 million with half-size pictures and went on past 4 million with full ones.

Your trainer and your scoring command are given as templates; {cap} is the number of splats, {name} the name of the step:

  python scripts/qa/splat_ladder.py --out work/ladder --start 1000000 --max 16000000 \\
      --train "spirula train 3dgs --disable-viewer 1 --data DIR --output-dir-prefix work/ladder --output-dir-name {name} --cap-max {cap} ..." \\
      --file "work/ladder/{name}/{name}.ply" --score "python my_score.py {name}" --lower lpips_walk lpips_kept --higher psnr_kept

The scoring command prints one line of JSON with the numbers, the last such line counts. Score pictures the scene was NOT trained on; the scores of trained pictures always grow.
Writes ladder.json (all steps and the verdict). A step that is already in it is not trained again. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shlex
import subprocess
import threading
import time
from pathlib import Path


def gpu():
    """(used, total) MiB of the first card, or None without nvidia-smi."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=20)
        return tuple(int(x) for x in r.stdout.splitlines()[0].split(","))
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def splats_in(path):
    """The number of splats a .ply says it holds, or None."""
    try:
        with open(path, "rb") as f:
            m = re.search(rb"element vertex +(\d+)", f.read(4096))
        return int(m[1]) if m else None
    except OSError:
        return None


def last_json(text):
    for line in reversed(text.splitlines()):
        if line.strip().startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    raise SystemExit("the scoring command printed no line of JSON:\n" + text[-800:])


def gains(a, b, lower, higher):
    """How much better step ``b`` is than ``a``, per doubling of the splats, as a share of the value of ``a``."""
    twice = math.log2(b["splats"] / a["splats"]) if b["splats"] > a["splats"] else 0
    if twice < 0.15:
        return {}
    g = {k: (a["scores"][k] - b["scores"][k]) / max(abs(a["scores"][k]), 1e-9) / twice for k in lower}
    g.update({k: (b["scores"][k] - a["scores"][k]) / max(abs(a["scores"][k]), 1e-9) / twice for k in higher})
    return {k: round(v, 4) for k, v in g.items()}


def memory_line(steps):
    """(fixed MiB, MiB per splat) through the measured steps; one step alone counts as fully per splat."""
    p = [(s["splats"], s["peak_mib"]) for s in steps if s.get("peak_mib")]
    if not p:
        return None
    if len(p) == 1 or p[-1][0] == p[0][0]:
        return 0.0, p[-1][1] / p[-1][0]
    mx, my = sum(x for x, _ in p) / len(p), sum(y for _, y in p) / len(p)
    k = sum((x - mx) * (y - my) for x, y in p) / sum((x - mx) ** 2 for x, _ in p)
    return my - k * mx, max(k, 0.0)


def verdict(steps, lower, higher, gain=0.03, total=None, share=0.9, most=None):
    """What to do after the steps done so far: dict(do = "go on" | "stop" | "pieces", splats, why)."""
    s = steps[-1]
    best = s
    if len(steps) > 1:
        g = gains(steps[-2], s, lower, higher)
        if s["splats"] < 0.9 * s["cap"]:
            return dict(do="stop", splats=s["splats"], why=f"the trainer used only {s['splats']:,} of {s['cap']:,}: it found no place for more at this picture size and number of steps")
        if not g or max(g.values()) < gain:
            best = steps[-2]
            return dict(do="stop", splats=best["splats"], why=f"the last doubling brought less than {gain:.0%} in every score: {g}")
        slow = (s["seconds"] / steps[-2]["seconds"]) / (s["splats"] / steps[-2]["splats"])
        if slow > 1.5:
            best = steps[-2]
            return dict(do="pieces", splats=best["splats"], why=f"{slow:.1f} times slower per splat than the step before: the card is full and swaps")
    line, nxt = memory_line(steps), 2 * s["cap"]
    if line and total and line[0] + line[1] * nxt > share * total:
        fits = int(max((share * total - line[0]) / line[1], 0)) if line[1] else nxt
        return dict(do="pieces", splats=s["splats"], fits=fits, pieces=max(2, math.ceil(nxt / max(fits * 0.8, 1))),
                    why=f"{nxt:,} splats would need about {line[0] + line[1] * nxt:,.0f} of {total:,} MiB; about {fits:,} fit. Quality still grows, so go on in pieces")
    if most and nxt > most:
        return dict(do="stop", splats=s["splats"], why=f"the next step is over --max {most:,}; quality still grew, so this is a limit of yours, not of the scene")
    return dict(do="go on", splats=s["splats"], why="quality still grows")


def run_step(a, cap):
    name = f"n{cap / 1e6:g}m".replace(".", "p")
    fill = lambda t: [x.replace("{cap}", str(cap)).replace("{name}", name) for x in shlex.split(t)]
    before, peak, stop = gpu(), [0], threading.Event()

    def watch():
        while not stop.wait(2):
            u = gpu()
            peak[0] = max(peak[0], u[0] if u else 0)

    w = threading.Thread(target=watch, daemon=True)
    w.start()
    t = time.time()
    with open(a.out / f"{name}.log", "w", encoding="utf-8", errors="replace") as log:
        code = subprocess.run(fill(a.train), stdout=log, stderr=subprocess.STDOUT).returncode
    seconds = time.time() - t
    stop.set()
    w.join()
    if code:
        raise SystemExit(f"{name}: the trainer ended with {code}, see {a.out / (name + '.log')}")
    f = a.file.replace("{cap}", str(cap)).replace("{name}", name)
    r = subprocess.run(fill(a.score), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise SystemExit(f"{name}: the scoring command ended with {r.returncode}\n{r.stderr[-800:]}")
    return dict(name=name, cap=cap, splats=splats_in(f) or cap, seconds=max(round(seconds), 1), peak_mib=peak[0] or None, others_mib=before[0] if before else None,
                scores=last_json(r.stdout))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--train", required=True)
    ap.add_argument("--score", required=True)
    ap.add_argument("--file", required=True, help="where the trainer puts the .ply of a step")
    ap.add_argument("--lower", nargs="*", default=[], help="scores where less is better")
    ap.add_argument("--higher", nargs="*", default=[], help="scores where more is better")
    ap.add_argument("--start", type=int, default=1_000_000)
    ap.add_argument("--max", type=int, default=32_000_000)
    ap.add_argument("--gain", type=float, default=0.03)
    ap.add_argument("--memory-share", type=float, default=0.9)
    a = ap.parse_args(argv)
    if not a.lower + a.higher:
        ap.error("name at least one score with --lower or --higher")
    a.out.mkdir(parents=True, exist_ok=True)
    book = a.out / "ladder.json"
    steps = json.loads(book.read_text(encoding="utf-8"))["steps"] if book.exists() else []
    total, cap = (gpu() or (0, None))[1], a.start
    done = {s["cap"]: s for s in steps}
    steps = []
    while True:
        steps.append(done.get(cap) or run_step(a, cap))
        v = verdict(steps, a.lower, a.higher, a.gain, total, a.memory_share, a.max)
        s = steps[-1]
        if len(steps) > 1:
            s["gain_per_doubling"] = gains(steps[-2], s, a.lower, a.higher)
        book.write_text(json.dumps(dict(steps=steps, verdict=v), indent=1), encoding="utf-8")
        print(f"{s['name']:>7}: {s['splats']:>11,} splats, {s['seconds']} s, {s['peak_mib']} MiB, {s['scores']}, gain {s.get('gain_per_doubling', '-')}", flush=True)
        if v["do"] != "go on":
            print(f"{v['do'].upper()}: {v['splats']:,} splats. {v['why']}")
            return v
        cap *= 2


if __name__ == "__main__":
    main()
