"""World Labs (Marble) PLY in OpenCV axes (x right, y DOWN, z forward) -> the Y-up frame Gigasplat plans in.

PROTOTYPE. Seen on splats-1.ply (20.12.2026): from the origin, the dense near ground lies at +y and the empty sky at
-y, so the export is y-down; Gigasplat reads PLY axes as stored (geometry/spz.py U8) and its planner assumes +Y up.
The fix is the 180 deg turn about X, diag(1, -1, -1): proper rotation, handedness kept, positions and splat
orientations turned together. Writes a NEW file; the source is only read.

    python -X utf8 scripts/proto/vp2_rdf_to_rub.py SRC.ply DST.ply
"""
import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gigasplat.geometry.ply import read_ply, write_ply  # noqa: E402
from gigasplat.geometry.splats import Splats  # noqa: E402


def rdf_to_rub(s: Splats) -> Splats:
    if s.sh_degree > 0:
        raise SystemExit(f"sh_degree {s.sh_degree}: view-dependent SH would need turning too (not done here)")
    w, x, y, z = s.quat.T
    quat = np.stack([-x, w, -z, y], 1)  # q_turn (0, 1, 0, 0) * q
    return Splats(s.pos * np.array([1, -1, -1], np.float32), s.log_scale, quat, s.logit_opacity, s.f_dc,
                  s.f_rest, s.sh_degree)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    a = ap.parse_args()
    if Path(a.src).resolve() == Path(a.dst).resolve():
        raise SystemExit("dst must differ from src")
    s = rdf_to_rub(read_ply(a.src))
    Path(a.dst).parent.mkdir(parents=True, exist_ok=True)
    write_ply(a.dst, s)
    p = s.pos
    near = np.hypot(p[:, 0], p[:, 2]) < 5
    h, e = np.histogram(p[near, 1], bins=48, range=(-6, 6))
    k = int(np.argmax(h * (e[:-1] < 0)))  # densest layer below the eye
    print(f"wrote {a.dst}: {len(p)} splats; ground below the origin at y = {0.5 * (e[k] + e[k + 1]):.2f} m "
          f"({h[k]} splats in that 0.25 m layer within 5 m)")


if __name__ == "__main__":
    main()
