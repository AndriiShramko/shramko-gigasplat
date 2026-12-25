#!/usr/bin/env python3
"""Did the last requests show what they were sent for? Run it after every paid request; it costs seconds.

  python scripts/scene/growth/check_gain.py SCENE growth [--groups 1]

SCENE is the scene folder made again with the new views and their votes, ``growth`` the folder of the plan they came from, --groups how many of its groups
have been drawn. The plan promised a share of the blind sides; this counts what the accepted pictures really answer within 15 degrees. Less than half of
the promise: exit code 3, do not pay for the next group. Then the plan waits for something that is not there, or that the service does not draw.
Needs an NVIDIA card with torch and gsplat.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

from blind_sides import nearest_look
from scene_scale import frames, io
from splat_depth import torch


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("growth", type=Path)
    ap.add_argument("--groups", type=int, default=1)
    a = ap.parse_args(argv)
    s, g, b = io.read_json(a.growth / "blind.json")["scale"], io.read_json(a.growth / "growth.json"), np.load(a.growth / "blind.npz")
    w = np.clip((b["ang"] - 10) / 20, 0, 1) * np.where(b["aside"] < 0.6 * s["reach"], 1.0, 0.5) / np.maximum(b["dist"], s["close"])      # as in plan_growth.py
    k = np.random.default_rng(0).choice(len(w), min(40_000, int((w > 0).sum())), replace=False, p=w / w.sum())
    X, look, dist, was = (torch.tensor(b[x][k], dtype=torch.float32, device="cuda") for x in ("X", "look", "dist", "ang"))
    now = torch.minimum(was, nearest_look(X, look, dist, *frames(a.scene), s))
    share = [100 * float((x < 15).float().mean()) for x in (was, now)]
    views = sum(len(x["views"]) for x in g["groups"][:a.groups])
    promise, real = 100 * (g["curve"][views - 1] - g["shown_before"]), share[1] - share[0]
    print(f"blind sides answered within 15 degrees: {share[0]:.1f} -> {share[1]:.1f} %; {views} views promised +{promise:.1f} points, +{real:.1f} came")
    if real < 0.5 * promise:
        print("STOP: less than half of the promise. Look at growth.jpg and at the pictures before you pay for another group.")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
