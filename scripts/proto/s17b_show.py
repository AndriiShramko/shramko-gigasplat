"""S17b step 4: pictures of a mould plan from data (matplotlib, no Blender).

  python scripts/proto/s17b_show.py <plan dir with tree.json> <grid.npz>

Writes <plan dir>/show/:
- s17b_top.png: top view, stations coloured by band, each station labelled with its views' order numbers; red lines
  join stations that see each other closer than r(D) (the R3 pairs), the trunk is a black star;
- s17b_side.png: side view (distance from the trunk in XY against height), stations coloured by height layer;
- s17b_vps.png: views-per-station histogram per layer.
Prints the R3 pairs (position, bands, first order numbers) so the text can name them."""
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


def main():
    out = Path(sys.argv[1])
    t = json.loads((out / "tree.json").read_text(encoding="utf-8"))
    g = tp.load_grid(sys.argv[2])
    S = t["settings"]
    gen = sorted((v for v in t["views"] if v["order"]), key=lambda v: v["order"])
    orders = {}
    for v in gen:
        orders.setdefault(v["node"], []).append(v["order"])
    nodes = [n for n in t["nodes"] if n["id"] in orders]
    P = np.array([n["position"] for n in nodes])
    ring = np.array([n["ring"] for n in nodes])
    tier = np.array([n["tier"] for n in nodes])
    trunk = next(n for n in nodes if n["parent"] is None)
    p0 = np.array(trunk["position"])
    show = out / "show"
    show.mkdir(parents=True, exist_ok=True)
    # R3 pairs: stations that see each other closer than r(D)
    hag = P[:, 2] - g.walk_at(P)
    r = pg.spacing(pg.station_depth(g, P, hag, S["cam_height"], S["max_dist"]), [n["fov_h_deg"] for n in nodes])
    d = np.linalg.norm(P[:, None] - P[None], axis=2)
    I, J = np.nonzero(np.triu(d < 0.5 * (r[:, None] + r[None]), 1))
    vis = los_free(g, P[I], P[J]) if len(I) else np.zeros(0, bool)
    I, J = I[vis], J[vis]

    fig, ax = plt.subplots(figsize=(16, 15), dpi=110)
    cmap = plt.get_cmap("turbo")
    top = max(1, int(ring.max()))
    for i, j in zip(I, J):
        ax.plot(P[[i, j], 0], P[[i, j], 1], "-", color="red", lw=1.2, alpha=0.7, zorder=1)
    sc = ax.scatter(P[:, 0], P[:, 1], c=ring, cmap=cmap, vmin=0, vmax=top, s=28 + 14 * (tier.clip(0) + 1),
                    marker="o", edgecolors="k", linewidths=0.3, zorder=2)
    ax.scatter([p0[0]], [p0[1]], marker="*", s=400, c="k", zorder=3)
    for n, p in zip(nodes, P):
        ax.annotate(",".join(str(o) for o in orders[n["id"]]), (p[0], p[1]), xytext=(3, 3),
                    textcoords="offset points", fontsize=6, zorder=4)
    plt.colorbar(sc, ax=ax, shrink=0.6, label="band (ring)")
    ax.set_aspect("equal")
    ax.set_xlabel("x, m")
    ax.set_ylabel("y, m")
    ax.set_title(f"{out.name}: {len(gen)} views at {len(nodes)} stations, top view; colour = band, size = layer, "
                 f"label = view order; red = visible pair closer than r(D) ({len(I)})")
    fig.tight_layout()
    fig.savefig(show / "s17b_top.png")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(16, 6), dpi=110)
    rad = np.hypot(P[:, 0] - p0[0], P[:, 1] - p0[1])
    for k in sorted(set(tier.tolist())):
        m = tier == k
        ax.scatter(rad[m], hag[m], s=22, label=f"layer {k}: {int(m.sum())} stations", zorder=2)
    ax.set_xlabel("XY distance from the trunk, m")
    ax.set_ylabel("height over the walkable ground, m")
    ax.set_title(f"{out.name}: side view, stations by height layer")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(show / "s17b_side.png")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 5), dpi=110)
    vps = {k: Counter(len(orders[n["id"]]) for n, tk in zip(nodes, tier) if tk == k and n is not trunk)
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
    ax.set_xlabel("views per station (trunk excluded: %d views)" % len(orders[trunk["id"]]))
    ax.set_ylabel("stations")
    ax.set_title(f"{out.name}: views per station")
    ax.legend()
    fig.tight_layout()
    fig.savefig(show / "s17b_vps.png")
    plt.close(fig)

    print(f"wrote {show}/s17b_top.png, s17b_side.png, s17b_vps.png; R3 pairs {len(I)}")
    for i, j in zip(I, J):
        print(f"  pair {nodes[i]['id']}-{nodes[j]['id']} at ({P[i, 0]:.0f}, {P[i, 1]:.0f}) dist {d[i, j]:.1f} m "
              f"r {r[i]:.1f}/{r[j]:.1f} bands {ring[i]}/{ring[j]} layers {tier[i]}/{tier[j]} "
              f"orders {orders[nodes[i]['id']][0]}/{orders[nodes[j]['id']][0]}")


if __name__ == "__main__":
    sys.exit(main())
