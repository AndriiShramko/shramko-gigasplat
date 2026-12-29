"""A stand-in for splat-transform, so that tests/test_level_files.py and tests/test_levels_card.py need no Node.js: it understands what make_levels.py asks and writes files
of the same form, with invented pictures in them. TOY_BREAK in the environment makes it write one of them wrong."""
import json
import os
import sys
import zipfile
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / "scripts/scene/levels")]
from gigasplat.geometry.ply import read_ply, write_ply  # noqa: E402

FILES = ["means_l.webp", "means_u.webp", "quats.webp", "scales.webp", "sh0.webp"]


def reach(paths, turn):
    """The lowest and the highest places of a scene, as a SOG file says them."""
    import level_files
    x = np.concatenate([read_ply(p).pos for p in paths]) @ level_files.turning([float(v) for v in turn.split(",")]).T
    return [(np.sign(v) * np.log1p(np.abs(v))).tolist() for v in (x.min(0), x.max(0))]


def unit(count, reach=((0, 0, 0), (0, 0, 0))):
    return {"meta.json": json.dumps({"version": 2, "count": count, "means": {"mins": reach[0], "maxs": reach[1], "files": FILES[:2]}, "quats": {"files": FILES[2:3]}, "scales": {"files": FILES[3:4]}, "sh0": {"files": FILES[4:]}}),
            **{f: f"{f} of {count} splats" for f in FILES}}


def streamed(counts, wrong="", reaches=None):
    """The files of an archive with levels, each level cut into two leaves of one unit: name -> text."""
    names = [f"{k}_0/meta.json" for k in range(len(counts))]
    leaf = lambda side: {"bound": {}, "lods": {str(k): {"file": k, "offset": side * (n // 2), "count": n - n // 2 if side else n // 2} for k, n in enumerate(counts)}}  # noqa: E731
    out = {"lod-meta.json": json.dumps({"version": 1, "count": sum(counts), "counts": counts, "lodLevels": len(counts), "filenames": names, "tree": {"bound": {}, "children": [leaf(0), leaf(1)]}})}
    for k, n in enumerate(counts):
        out |= {f"{k}_0/{f}": t for f, t in unit(n, *(reaches[k:k + 1] if reaches else ())).items()}
    if wrong == "unit":
        del out[names[-1]]
    return out


def main():
    x, inputs, counts, i = sys.argv[1:], [], [], 0
    if "--version" in x:
        print("splat-transform v3.8.0 (toy)", file=sys.stderr)  # as the real one does
        return
    turn, options = "0,0,0", {"--max-workers", "-g", "-l", "--lod-chunk-count", "--lod-chunk-extent", "--lod-chunk-min"}
    while i < len(x):
        if x[i] == "-r":
            turn, i = x[i + 1], i + 1
        elif x[i] in options:
            i += 1
        elif not x[i].startswith("-"):
            inputs.append(Path(x[i]))
        i += 1
    out, wrong = inputs.pop(), os.environ.get("TOY_BREAK", "")
    counts, shown = [len(read_ply(p)) for p in inputs], "0,0,0" if wrong == "lies" else turn
    if out.name == "lod-meta.json":
        for f, t in streamed(counts, wrong, [reach([p], shown) for p in inputs]).items():
            p = out.parent / f
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(t, encoding="utf-8")
    elif out.suffix == ".sog":
        with zipfile.ZipFile(out, "w") as z:
            for f, t in unit(counts[0] - (wrong == "sog"), reach(inputs, shown)).items():
                z.writestr(f, t)
    else:
        import level_files
        s = read_ply(inputs[0])
        s.pos = (s.pos @ level_files.turning([float(v) for v in turn.split(",")]).T).astype(np.float32)
        if wrong == "ply":
            s.f_dc = s.f_dc * 0.99
        write_ply(out, s)


if __name__ == "__main__":
    main()
