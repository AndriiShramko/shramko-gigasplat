"""PROTOTYPE: elevation histograms of hero-boat, current plan vs v2 (docs/design/view-planning-v2.md), Russian labels.

Left: camera pitch (forward axis above or below the horizon), from the poses in work/show/data/hero-boat.npz
(scripts/proto/vp2_show_data.py). Right: angle between a view and the surface normal over every (sample, counting
view) pair, from the r3 prototype JSON (view_elev_from_normal_hist summed over levels).

  python -X utf8 scripts/proto/vp2_show_hist.py work/show/data/hero-boat.npz work/vp2/r3/hero-boat.json \
      work/show/05_hero-boat_elevation_hist.png
"""
import json
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402


def pitch(c2w):
    f = -np.asarray(c2w)[:, :3, 2]
    return np.degrees(np.arcsin(np.clip(f[:, 1], -1, 1)))


def main(npz, r3, out):
    d = np.load(npz)
    lv = [int(x) for x in d["levels"]]
    po = pitch(np.concatenate([d[f"L{k}_old"] for k in lv]))
    pv = pitch(np.concatenate([d[f"L{k}_v2_c2w"] for k in lv]))
    r = json.load(open(r3, encoding="utf-8"))
    keys = ["0-15", "15-30", "30-45", "45-60", "60-85"]
    eo = np.sum([[L["current"]["view_elev_from_normal_hist"][k] for k in keys] for L in r["levels"]], 0)
    ev = np.sum([[L["v2"]["view_elev_from_normal_hist"][k] for k in keys] for L in r["levels"]], 0)
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.6), dpi=110)
    edges = np.arange(-90, 31, 10)
    w = 4.2
    ho, _ = np.histogram(po, edges)
    hv, _ = np.histogram(pv, edges)
    x = edges[:-1] + 5
    ax[0].bar(x - w / 2, 100 * ho / len(po), w, color="#ff8a3d", label=f"сейчас (v1): {len(po)} камер")
    ax[0].bar(x + w / 2, 100 * hv / len(pv), w, color="#3d8bff", label=f"v2 (прототип r3): {len(pv)} камер")
    ax[0].set_xticks(edges)
    ax[0].set_xlabel("наклон камеры, ° (−90 = строго вниз, 0 = горизонт)")
    ax[0].set_ylabel("доля камер, %")
    ax[0].set_title("Куда смотрят камеры: наклон к горизонту")
    ax[0].legend()
    xi = np.arange(len(keys))
    ax[1].bar(xi - 0.2, 100 * eo / eo.sum(), 0.4, color="#ff8a3d", label="сейчас (v1)")
    ax[1].bar(xi + 0.2, 100 * ev / ev.sum(), 0.4, color="#3d8bff", label="v2 (прототип r3)")
    ax[1].set_xticks(xi, [k.replace("-", "–") + "°" for k in keys])
    ax[1].set_xlabel("угол между взглядом и нормалью поверхности (пары точка–камера)")
    ax[1].set_ylabel("доля пар, %")
    ax[1].set_title("Под каким углом каждая точка снята")
    ax[1].legend()
    for a in ax:
        a.grid(axis="y", alpha=0.3)
    fig.suptitle(f"hero-boat, уровни {lv[0]}–{lv[-1]}: вниз (≤ −60°) сейчас {np.mean(po <= -60):.0%}, "
                 f"v2 {np.mean(pv <= -60):.0%}; пары 45–60° от нормали сейчас {eo[3] / eo.sum():.0%}, "
                 f"v2 {ev[3] / ev.sum():.0%}")
    fig.tight_layout()
    fig.savefig(out)
    print(out, "pitch<=-60", round(float(np.mean(po <= -60)), 3), round(float(np.mean(pv <= -60)), 3),
          "45-60", round(float(eo[3] / eo.sum()), 3), round(float(ev[3] / ev.sum()), 3))


if __name__ == "__main__":
    main(*sys.argv[1:4])
