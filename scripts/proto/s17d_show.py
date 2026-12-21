"""S17d F5: pictures of a mould plan by generation (matplotlib, no Blender; based on s17b_show.py).

  python scripts/proto/s17d_show.py <plan dir with tree.json> <grid.npz>

Writes <plan dir>/show/:
- s17d_top.png: top view, stations coloured by generation (node ``gen``), each labelled with its views' gen.k; red
  lines join stations that see each other closer than r = the mean b(D) and differ by more than one generation (the
  R3 failures), thin grey lines the visible pairs closer than r that keep R3; the trunk is a black star;
- s17d_side.png: side view (XY distance from the trunk against height over the walkable ground), colour =
  generation, marker = height layer;
- s17d_vps.png: views-per-station histogram per layer.
Prints the R3 failures (position, generations, distance, layers) so the text can name them."""
import json
import sys
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from gigasplat.plan import photogrammetry as pg  # noqa: E402
from gigasplat.plan import tree_plan as tp  # noqa: E402
from gigasplat.plan.tree_order import los_free  # noqa: E402

MARK = {-1: "v", 0: "o", 1: "s", 2: "D", 3: "^", 4: "p", 5: "h"}


def main():
    out = Path(sys.argv[1])
    t = json.loads((out / "tree.json").read_text(encoding="utf-8"))
    g = tp.load_grid(sys.argv[2])
    S = t["settings"]
    gen = sorted((v for v in t["views"] if v["order"]), key=lambda v: v["order"])
    labels = {}
    for v in gen:
        labels.setdefault(v["node"], []).append(f"{v['gen']}\u00b7{v['gen_k']}")
    nodes = [n for n in t["nodes"] if n["id"] in labels]
    P = np.array([n["position"] for n in nodes])
    tier = np.array([n["tier"] for n in nodes])
    ng = np.array([int(n["gen"]) for n in nodes])
    trunk = next(n for n in nodes if n["parent"] is None)
    p0 = np.array(trunk["position"])
    show = out / "show"
    show.mkdir(parents=True, exist_ok=True)
    hag = P[:, 2] - g.walk_at(P)
    r = pg.spacing(pg.station_depth(g, P, hag, S["cam_height"], S["max_dist"]), [n["fov_h_deg"] for n in nodes])
    d = np.linalg.norm(P[:, None] - P[None], axis=2)
    I, J = np.nonzero(np.triu(d < 0.5 * (r[:, None] + r[None]), 1))
    vis = los_free(g, P[I], P[J]) if len(I) else np.zeros(0, bool)
    I, J = I[vis], J[vis]
    bad = np.abs(ng[I] - ng[J]) > 1
    cmap = plt.get_cmap("turbo")
    top = max(2, int(ng.max()))

    fig, ax = plt.subplots(figsize=(16, 15), dpi=110)
    for i, j, b in zip(I, J, bad):
        ax.plot(P[[i, j], 0], P[[i, j], 1], "-", color="red" if b else "0.6", lw=1.6 if b else 0.6,
                alpha=0.9 if b else 0.5, zorder=1)
    sc = None
    for k in sorted(set(tier.tolist())):
        m = tier == k
        sc = ax.scatter(P[m, 0], P[m, 1], c=ng[m], cmap=cmap, vmin=1, vmax=top, s=40, marker=MARK.get(k, "o"),
                        edgecolors="k", linewidths=0.3, zorder=2, label=f"layer {k}: {int(m.sum())}")
    ax.scatter([p0[0]], [p0[1]], marker="*", s=400, c="k", zorder=3)
    for n, p in zip(nodes, P):
        ax.annotate(",".join(labels[n["id"]]), (p[0], p[1]), xytext=(3, 3), textcoords="offset points", fontsize=6,
                    zorder=4)
    plt.colorbar(sc, ax=ax, shrink=0.6, label="generation")
    ax.legend(loc="upper right", fontsize=8)
    ax.set_aspect("equal")
    ax.set_xlabel("x, m")
    ax.set_ylabel("y, m")
    ax.set_title(f"{out.name}: {len(gen)} views at {len(nodes)} stations, {top} generations; colour = generation, "
                 f"marker = layer, label = gen\u00b7k; red = visible pair closer than r more than 1 generation apart "
                 f"({int(bad.sum())}), grey = within 1 ({int((~bad).sum())})", fontsize=9)
    fig.tight_layout()
    fig.savefig(show / "s17d_top.png")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(16, 6), dpi=110)
    rad = np.hypot(P[:, 0] - p0[0], P[:, 1] - p0[1])
    for k in sorted(set(tier.tolist())):
        m = tier == k
        sc = ax.scatter(rad[m], hag[m], c=ng[m], cmap=cmap, vmin=1, vmax=top, s=26, marker=MARK.get(k, "o"),
                        edgecolors="k", linewidths=0.3, label=f"layer {k}: {int(m.sum())} stations", zorder=2)
    plt.colorbar(sc, ax=ax, label="generation")
    ax.set_xlabel("XY distance from the trunk, m")
    ax.set_ylabel("height over the walkable ground, m")
    ax.set_title(f"{out.name}: side view, colour = generation, marker = height layer")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(show / "s17d_side.png")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 5), dpi=110)
    vps = {k: Counter(len(labels[n["id"]]) for n, tk in zip(nodes, tier) if tk == k and n is not trunk)
           for k in sorted(set(tier.tolist()))}
    xs = np.arange(1, 1 + max(max(c) for c in vps.values() if c))
    bottom = np.zeros(len(xs))
    for k, c in vps.items():
        h = np.array([c.get(x, 0) for x in xs])
        ax.bar(xs, h, bottom=bottom, label=f"layer {k}")
        bottom += h
    for x, b in zip(xs, bottom):
        ax.text(x, b, str(int(b)), ha="center", va="bottom")
    ax.set_xticks(xs)
    ax.set_xlabel("views per station (trunk excluded: %d views)" % len(labels[trunk["id"]]))
    ax.set_ylabel("stations")
    ax.set_title(f"{out.name}: views per station")
    ax.legend()
    fig.tight_layout()
    fig.savefig(show / "s17d_vps.png")
    plt.close(fig)

    print(f"wrote {show}/s17d_top.png, s17d_side.png, s17d_vps.png; visible pairs < r {len(I)}, "
          f"more than 1 generation apart {int(bad.sum())}")
    for i, j in zip(I[bad], J[bad]):
        print(f"  R3 {nodes[i]['id']}-{nodes[j]['id']} at ({P[i, 0]:.0f}, {P[i, 1]:.0f}, {P[i, 2]:.1f}) / "
              f"({P[j, 0]:.0f}, {P[j, 1]:.0f}, {P[j, 2]:.1f}) dist {d[i, j]:.1f} m r {r[i]:.1f}/{r[j]:.1f} "
              f"gens {ng[i]}/{ng[j]} layers {tier[i]}/{tier[j]} labels {labels[nodes[i]['id']][0]}/"
              f"{labels[nodes[j]['id']][0]}")


if __name__ == "__main__":
    sys.exit(main())
