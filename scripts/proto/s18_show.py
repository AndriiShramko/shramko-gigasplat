"""S18b step 4: pictures of a viewer-objective plan (matplotlib, no Blender; from s17d_show.py).

  system python, PYTHONPATH = this worktree:
  python scripts/proto/s18_show.py <plan dir with tree.json> <grid.npz>

Writes <plan dir>/show/:
- s18_top.png: top view, stations coloured by generation (node ``gen``), each labelled with its views' gen.k; the
  viewer zone (M1, from ``tree["viewer"]["zone"]["trunk"]``) outlined in green; red lines join stations that see each
  other closer than r (the mean b(D)) and differ by more than one generation (the R3 failures), thin grey lines the
  visible pairs closer than r within one generation; the trunk is a black star;
- s18_side.png: side view (XY distance from the trunk against height over the ground the plan stood on: the zone
  where defined, else the walk map), colour = generation, marker = height layer;
- s18_vps.png: views-per-station histogram per layer.
Prints the R3 failures (position, generations, distance, layers, height over the ground)."""
import copy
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
from gigasplat.plan import viewer_cover as vc  # noqa: E402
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
    src = ((t.get("viewer") or {}).get("zone") or {}).get("trunk") or trunk["position"]
    Z, zst = vc.viewer_zone(g, src)
    drop = (((t.get("viewer") or {}).get("zone") or {}).get("z13c") or {}).get("drop_ij") or []
    if drop:                                                # S21 Z13c: the planner's unreachable zone cells
        Z[tuple(np.asarray(drop).T)] = np.nan
        zst["area_m2"] = round(float(np.isfinite(Z).sum()) * g.vox ** 2, 1)
    gw = copy.copy(g)
    gw.walk = np.where(np.isfinite(Z), Z, g.walk).astype(g.walk.dtype)
    show = out / "show"
    show.mkdir(parents=True, exist_ok=True)
    hag = P[:, 2] - gw.walk_at(P)
    in_zone = np.isfinite(Z[tuple(np.clip(g.ijk(P)[:, :2], 0, np.array(Z.shape) - 1).T)])
    # S18c: r is R3 / R7's b (height over the original walk map), the gap is on R3's phases (trunk phase = 1, W3)
    r = pg.spacing(pg.station_depth(g, P, P[:, 2] - g.walk_at(P), S["cam_height"], S["max_dist"]),
                   [n["fov_h_deg"] for n in nodes])
    d = np.linalg.norm(P[:, None] - P[None], axis=2)
    I, J = np.nonzero(np.triu(d < 0.5 * (r[:, None] + r[None]), 1))
    vis = los_free(g, P[I], P[J]) if len(I) else np.zeros(0, bool)
    I, J = I[vis], J[vis]
    from gigasplat.plan.tree_requirements import phase_of, trunk_phase_gens
    ph = phase_of(ng, trunk_phase_gens(t))
    bad = np.abs(ph[I] - ph[J]) > 1
    cmap = plt.get_cmap("turbo")
    top = max(2, int(ng.max()))

    fig, ax = plt.subplots(figsize=(16, 15), dpi=110)
    X = g.origin[0] + (np.arange(Z.shape[0]) + 0.5) * g.vox
    Y = g.origin[1] + (np.arange(Z.shape[1]) + 0.5) * g.vox
    ax.contour(X, Y, np.isfinite(Z).T.astype(float), levels=[0.5], colors="green", linewidths=1.2, zorder=0)
    ax.plot([], [], "-", color="green", label=f"viewer zone {zst['area_m2']:.0f} m2")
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
                 f"marker = layer, label = gen\u00b7k; green = viewer zone; red = visible pair closer than r more than 1 "
                 f"generation apart ({int(bad.sum())}), grey = within 1 ({int((~bad).sum())})", fontsize=9)
    fig.tight_layout()
    fig.savefig(show / "s18_top.png")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(16, 6), dpi=110)
    rad = np.hypot(P[:, 0] - p0[0], P[:, 1] - p0[1])
    for k in sorted(set(tier.tolist())):
        m = tier == k
        sc = ax.scatter(rad[m], hag[m], c=ng[m], cmap=cmap, vmin=1, vmax=top, s=26, marker=MARK.get(k, "o"),
                        edgecolors="k", linewidths=0.3, label=f"layer {k}: {int(m.sum())} stations", zorder=2)
    plt.colorbar(sc, ax=ax, label="generation")
    ax.set_xlabel("XY distance from the trunk, m")
    ax.set_ylabel("height over the ground (zone where defined), m")
    ax.set_title(f"{out.name}: side view, colour = generation, marker = height layer; "
                 f"{int(in_zone.sum())} of {len(P)} stations over the viewer zone")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(show / "s18_side.png")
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
    fig.savefig(show / "s18_vps.png")
    plt.close(fig)

    print(f"wrote {show}/s18_top.png, s18_side.png, s18_vps.png; zone {zst['area_m2']} m2, stations over it "
          f"{int(in_zone.sum())}/{len(P)}; height over ground median {np.nanmedian(hag):.1f} m, max {np.nanmax(hag):.1f} m; "
          f"visible pairs < r {len(I)}, more than 1 generation apart {int(bad.sum())}")
    for i, j in zip(I[bad], J[bad]):
        print(f"  R3 {nodes[i]['id']}-{nodes[j]['id']} at ({P[i, 0]:.0f}, {P[i, 1]:.0f}, {P[i, 2]:.1f}) / "
              f"({P[j, 0]:.0f}, {P[j, 1]:.0f}, {P[j, 2]:.1f}) dist {d[i, j]:.1f} m r {r[i]:.1f}/{r[j]:.1f} "
              f"gens {ng[i]}/{ng[j]} layers {tier[i]}/{tier[j]} hag {hag[i]:.1f}/{hag[j]:.1f}")


if __name__ == "__main__":
    sys.exit(main())
