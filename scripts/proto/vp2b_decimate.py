"""PROTOTYPE helper: a uniformly decimated copy of a draft world for planning runs that must fit a 16 GB laptop.

Uniform random choice (fixed seed), so densities, opacities and floater shares keep their proportions; the copy goes
to the ignored work/ folder and is never committed (it is the maintainer's world).

  python -X utf8 scripts/proto/vp2b_decimate.py <in.ply> work/splats1/splats-1_500k.ply --n 500000
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gigasplat.geometry.ply import read_ply, write_ply  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--n", type=int, default=500_000)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    s = read_ply(a.src)
    idx = np.sort(np.random.default_rng(a.seed).choice(len(s.pos), min(a.n, len(s.pos)), replace=False))
    Path(a.dst).parent.mkdir(parents=True, exist_ok=True)
    write_ply(a.dst, s.take(idx))
    print(f"{len(s.pos)} -> {len(idx)} splats: {a.dst}")


if __name__ == "__main__":
    main()
