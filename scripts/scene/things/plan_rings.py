#!/usr/bin/env python3
"""Cameras thing by thing: closed rings round every thing of a scene, on several heights, in small steps, request by request.

  python scripts/scene/things/plan_rings.py SCENE --things things --out rings [--credits 3000] [--only 4 14] [--best 8] [--least 8]

find_things.py has found the things, thing_trust.py has told which pictures of each show one drawing.
1. The first ring stands at the height of the visitor's eye, a camera every 15 degrees, all facing the thing; the next rings 22 degrees higher each, up to
   62 degrees, and one lower when the ground allows. A camera stands so far that the thing fills its frame; too tall a thing is cut into storeys. Where
   another thing stands in the way the camera comes nearer or goes farther; where no place is free there is no camera, and the table says so.
2. The first request of a thing closes the whole ring at once and takes every second place of the ring above it: front, sides and back are drawn together,
   not one after the other. The next requests close the ring of every higher storey (the head of a giant, seen from the street), then comes the rest.
3. Things come in the order of how badly they are known times how much of the visitor's view they fill. With --credits the plan holds only what you can
   pay: of all requests those that show most new sides for their price, in the order to send them.
Writes rings.jpg (from above and from the side: look at it), table.txt, rings.json and request-N-cameras.json, the ``targetCameras`` of request N.
growth/pick_context.py takes rings.json as --plan and things.npz as --model; it leaves the pictures at home that drew another thing.
Needs an NVIDIA card with torch and gsplat.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import shapes
from cubes import FONT, cams, card, frames, io, load, nearest_look, request_camera, seen, seen_through, torch

SEEN, FEWEST = 0.3, 5                                          # least share of the thing a camera must see past the others; a ring of fewer cameras is no ring
TRY = (1, 0.88, 1.14, 0.76, 1.3, 0.64)                         # distances tried, the best one first
SHOWN = 15                                                     # degrees: a side is shown when a picture looks at it from so near
AROUND = torch.nn.functional.normalize(torch.cartesian_prod(*[torch.tensor([-1.0, 0, 1])] * 3), dim=1)      # a place and 26 directions round it
GW = 128                                                       # pixels across of the coarse pictures the plan is made with


class Room:
    """What is known to be solid, what is known to be free, and what a camera would see."""

    def __init__(self, F, D, s, z, fov, width, height):
        self.s, self.A, self.lo, self.c = s, card(s["A"]), np.asarray(z["lo"], float), float(z["cube"])
        self.solid = card(self.lo + (np.argwhere(z["solid"]) + 0.5) * self.c)
        self.name = torch.tensor(z["name"][z["solid"]].astype(np.int64), device="cuda")
        self.floor, self.F, self.M, self.k = z["floor"], F, *cams(F)
        self.depth, self.D = D, card(D)
        self.w, self.h = GW, round(GW * height / width)
        self.f = GW / 2 / np.tan(np.radians(fov / 2))
        self.fill = shapes.FILL_W * self.w / 2 / self.f, shapes.FILL_H * self.h / 2 / self.f

    def ground(self, p):
        i = np.clip(((p[:2] - self.lo[:2]) / self.c).astype(int), 0, np.array(self.floor.shape) - 1)
        return float(self.floor[i[0], i[1]])

    def known_free(self, P):
        """Has any picture looked through these places, or was one taken there?"""
        X = card(P) @ self.A.T
        return (seen_through(X, self.M, self.k, self.D) | (torch.cdist(X, self.M[:, :3, 3]).amin(1) < self.s["step"])).cpu().numpy()

    def clear(self, P):
        """Is no surface nearer to these places than ``clear``? Asked are the cubes and, because these end 1.45 reach from the pictures, the pictures
        themselves: a far wall or roof stands where half of the pictures that look there put a surface, or three."""
        P, r = card(P), self.s["clear"]
        X = (P[:, None] + 0.7 * r * AROUND.to(P)).view(-1, 3) @ self.A.T
        z, u, v, inside = seen(X, self.M, self.k)
        a, b = inside.nonzero(as_tuple=True)
        e, z = self.D[a, v[a, b].long(), u[a, b].long()], z[a, b]
        hit, could = (torch.bincount(b[j], minlength=len(X)) for j in ((e > 0) & ((e - z).abs() < r / 2), (e <= 0) | (e > z - r / 2)))
        far = (hit >= (could / 2).ceil().clamp(1, 3)).view(len(P), -1).any(1)
        return (~far & (torch.cdist(P, self.solid).amin(1) >= r)).cpu().numpy()

    def view(self, p, q, only=None):
        """Depth of the solid cubes from p towards q in a coarse picture, and the cubes one sees in it."""
        x = (self.solid - card(p)) @ card(shapes.look_at(p, q))
        z = -x[:, 2]
        u, v = self.f * x[:, 0] / z + self.w / 2, -self.f * x[:, 1] / z + self.h / 2
        j = (z > 0.3 * self.s["clear"]) & (z < 1.8 * float(np.linalg.norm(q - p))) & (u >= 0) & (u < self.w) & (v >= 0) & (v < self.h)
        j = (j if only is None else j & only).nonzero()[:, 0]
        buf = torch.full((self.h * self.w,), 1e9, device="cuda")
        big = (0.6 * self.f * self.c / z[j]).clamp(0.5, 5)     # a cube covers so many pixels to each side
        for a in (-1, -0.33, 0.33, 1):
            for b in (-1, -0.33, 0.33, 1):
                uu, vv = (u[j] + a * big).long(), (v[j] + b * big).long()
                g = (uu >= 0) & (uu < self.w) & (vv >= 0) & (vv < self.h)
                buf.scatter_reduce_(0, vv[g] * self.w + uu[g], z[j][g], "amin")
        return buf, j[z[j] <= buf[v[j].long() * self.w + u[j].long()] + 2.5 * self.c]


def stand(room, t, part, az, el, mine):
    """The best free place at this side and height, or None."""
    s, q = room.s, np.array([t["at"][0], t["at"][1], (part[0] + part[1]) / 2])
    d = shapes.stand_off(t["wide"], part[1] - part[0], room.fill, s["reach"])
    P, best = [shapes.on_ring(q, d * f, az, el) for f in TRY], None
    for f, p, ok in zip(TRY, P, room.known_free(P) & room.clear(P)):
        if not ok or p[2] < room.ground(p) + s["clear"]:
            continue
        alone, see = (int(mine[room.view(p, q, only)[1]].sum()) for only in (mine, None))
        share = see / max(1, alone)
        worth = share * alone ** 0.5 * (1 - 0.8 * abs(f - 1))
        if share >= SEEN and (best is None or worth > best[0]):
            best = worth, p, q, share
        if share > 0.85:                                       # nothing in the way: the first distances are the best ones
            break
    return best and dict(pos=best[1], q=best[2], az=float(az), el=float(el), share=round(best[3], 2))


def looks(room, views, mine, n=250):
    """Places of the thing that visitors see from ``views``, the directions they look in, and how far away they are."""
    X, L, E, g = [], [], [], torch.Generator().manual_seed(0)
    for v in views:
        j = room.view(v["pos"], v["q"])[1]
        j = j[mine[j]]
        x = room.solid[j[torch.randperm(len(j), generator=g)[:n].to(j.device)]]
        e = x - card(v["pos"])
        X.append(x), L.append(torch.nn.functional.normalize(e, dim=1)), E.append(e.norm(dim=1))
    return torch.cat(X) @ room.A.T, torch.cat(L) @ room.A.T, torch.cat(E)


def pose(room, v):
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = room.s["A"] @ shapes.look_at(v["pos"], v["q"]), room.s["A"] @ v["pos"]
    return M


def shown(room, Q, F, D):
    """Degrees from every look to the nearest picture that shows its place."""
    return nearest_look(*Q, F, D, dict(tol=3 * room.c, close=room.s["close"])) if len(F) else torch.full_like(Q[2], 180.0)


def planned(room, views):
    """Planned views as if they were pictures with depth."""
    D = torch.stack([room.view(v["pos"], v["q"])[0].view(room.h, room.w) for v in views])
    return [dict(M=pose(room, v), k=[room.f, room.f, room.w / 2, room.h / 2]) for v in views], torch.where(D > 9e8, torch.zeros_like(D), D).cpu().numpy()


def rings(room, t, part, eye, mine, step, per):
    """Two lists of views for one storey: the closed first ring with the start of the ring above it, and all the rest."""
    s, q = room.s, (part[0] + part[1]) / 2
    d = shapes.stand_off(t["wide"], part[1] - part[0], room.fill, s["reach"])
    first, above, below = shapes.heights(eye, q, d)

    def ring(el, st, shift=0.0):
        return [v for v in (stand(room, t, part, (az + shift) % 360, el, mine) for az in np.arange(0, 360 - 1e-6, st)) if v]

    a = ring(first, step)
    upper = [ring(el, shapes.sides(el, step), step / 2 * (i % 2)) for i, el in enumerate(above)]
    lower = ring(below, 2 * step) if q + d * np.sin(np.radians(below)) > room.ground(np.array(t["at"])) + s["clear"] else []
    a = a + (upper[0][::2] if upper else [])[:max(0, per - len(a))]      # the first request already climbs
    return a, [v for r in upper for v in r if not any(v is w for w in a)] + lower


def plan(scene, things, out, only=None, step=shapes.STEP, best=8, least=0.0, per=32, fov=85.0, width=1280, height=720, credits=None):
    t0, things, out = time.time(), Path(things), Path(out)
    if 360 / step > per:
        io.die(f"a ring in steps of {step:g} degrees has more than {per} views and would be cut into two requests; the sides must be drawn together")
    out.mkdir(parents=True, exist_ok=True)
    T, z, s = load(things)
    trust = {int(n): v for n, v in io.read_json(things / "trust.json").items()} if (things / "trust.json").is_file() else {}
    F, D = frames(scene, {r for v in trust.values() for r in v["ring"]})
    for f in out.glob("request-*.json"):                       # of an older plan
        f.unlink()
    room = Room(F, D, s, z, fov, width, height)
    rows, groups = [], []

    def fills(t):                                              # how large the thing stands before a visitor on the walk
        return t["wide"] * (t["top"] - t["at"][2]) / max(t["aside"], 0.3 * s["reach"]) ** 2

    for t in sorted((t for t in T if not only or t["n"] in only), key=lambda t: -(100 + t["apart"]) * fills(t)):
        ahead = sorted((g[0] for g in groups), reverse=True)[:best]
        if not only and len(ahead) == best and (100 + t["apart"]) * fills(t) <= ahead[-1]:
            rows.append(dict(thing=t["n"], why="not looked at: even with no side shown it would come after the others", worth=-2.0))
            continue
        mine = room.name == t["n"]
        high = room.lo[2] + (shapes.tip(np.argwhere(z["name"] == t["n"]), (t["at"][2] - room.lo[2]) / room.c, (t["top"] - room.lo[2]) / room.c - 0.5) + 0.5) * room.c
        eye = s["path"][np.linalg.norm(s["path"][:, :2] - t["at"][:2], axis=1).argmin()][2]
        alien = set(trust.get(t["n"], {}).get("other", []))
        good = [i for i, f in enumerate(F) if f["file_path"] not in alien]
        close, rest, visitors = [], [], []
        for part in shapes.storeys(t["at"][2], high, t["wide"], room.fill, s["reach"]):
            a, b = rings(room, t, part, eye, mine, step, per)
            if len(a) >= FEWEST:
                close.append(a)
                rest += [b[i:i + per] for i in range(0, len(b), per)]
            first = shapes.heights(eye, (part[0] + part[1]) / 2, shapes.stand_off(t["wide"], part[1] - part[0], room.fill, s["reach"]))[0]
            visitors += [v for v in (stand(room, t, part, az, el, mine) for az in np.arange(step / 2, 360, 2 * step) for el in shapes.visits(first)) if v]
        asked = close + rest                                   # every storey gets its closed ring before any gets its second
        if not asked or not visitors:
            rows.append(dict(thing=t["n"], why="no free place round it", worth=-1.0))
            continue
        Q = looks(room, visitors, mine)
        was = now = shown(room, Q, [F[i] for i in good], D[good])
        use, course, new = [], [], []

        def share(x):
            return 100 * float((x <= SHOWN).float().mean())

        def by_height(x):                                      # the same for the lowest, the middle and the highest third of the thing
            return [round(share(x[third == i])) if bool((third == i).any()) else None for i in range(3)]

        third = ((Q[0] @ room.A[:, 2] - t["at"][2]) / max(t["top"] - t["at"][2], 1e-9) * 3).long().clamp(0, 2)

        for i, r in enumerate(asked):
            then = torch.minimum(now, shown(room, Q, *planned(room, r)))
            if share(then) - share(now) < least:               # a request that shows next to nothing new is not worth its price
                continue
            new.append(share(then) - share(now))
            now = then
            use.append(r)
            course.append(round(share(now), 1))
        closed = len([v for v in asked[0] if v["el"] == asked[0][0]["el"]]) * step / 360
        rows.append(dict(thing=t["n"], before=round(share(was), 1), after=course, thirds=[by_height(was), by_height(now)], contradict=t["apart"], views=[len(r) for r in use], closed=round(100 * min(1, closed)), worth=round((100 - share(was) + t["apart"]) * fills(t), 1)))
        print(f"thing {t['n']}: {share(was):.0f} % of its sides shown, {len(use)} requests; {time.time() - t0:.0f} s", flush=True)
        if use:
            groups.append((rows[-1]["worth"], t["n"], use, alien, fills(t), new))
    groups = sorted(groups, key=lambda g: -g[0])[:best]
    order = [(k, i) for k, g in enumerate(groups) for i in range(len(g[2]))]
    if credits is not None:
        order = shapes.buy(credits, [(g[4], g[5], [len(r) for r in g[2]]) for g in groups], io.FIRST, io.NEXT)
    chosen = [(groups[k][1], i, groups[k][2][i], groups[k][3]) for k, i in order]
    groups = [dict(thing=n, part=i, leave_out=sorted(alien), views=[dict(pos=v["pos"].round(6).tolist(), az=v["az"], el=round(v["el"], 1), share=v["share"], c2w_world=pose(room, v).round(7).tolist()) for v in r])
              for n, i, r, alien in chosen]
    (out / "rings.json").write_text(json.dumps(dict(fov=fov, width=width, height=height, A=s["A"].tolist(), reach=s["reach"], groups=groups)), encoding="utf-8")
    for n, g in enumerate(groups, 1):
        io.write_json(out / f"request-{n}-cameras.json", [request_camera(v["c2w_world"], fov, width, height) for v in g["views"]])
    rows.sort(key=lambda r: -r["worth"])
    io.write_json(out / "table.json", rows)
    text = ["thing   sides shown within 15 degrees: now -> after each request   lowest, middle, highest third: now -> after all   contradict   views   first ring closed"]
    for r in rows:
        mine = [str(i) for i, g in enumerate(groups, 1) if g["thing"] == r["thing"]]
        text.append(f"{r['thing']:5}   " + (r["why"] if "why" in r else f"{r['before']:3.0f} % -> {', '.join(f'{x:.0f}' for x in r['after']) or 'nothing worth a request'} %   {' -> '.join('/'.join('-' if x is None else str(x) for x in h) for h in r['thirds'])} %   {r['contradict']:3.0f} %   {r['views']}   {r['closed']} %"
                    + (f"   request {', '.join(mine)}" if mine else "")))
    (out / "table.txt").write_text("\n".join(text) + "\n", encoding="utf-8")
    if not T:
        print("no thing stands in this scene; scripts/scene/growth/plan_growth.py is enough")
        return rows, groups
    chart(out / "rings.jpg", room, groups)
    print("\n".join(text[:45]))
    cost = sum(io.FIRST + io.NEXT * (len(g["views"]) - 1) for g in groups)
    print(f"{len(groups)} requests, {sum(len(g['views']) for g in groups)} views, {cost} credits by the rate card{'' if credits is None else f' of {credits:g}'}; {time.time() - t0:.0f} s")
    print(f"look at {out / 'rings.jpg'}; next: python scripts/scene/growth/pick_context.py {scene} --model {things / 'things.npz'} --plan {out / 'rings.json'} --group 1")
    return rows, groups


def chart(path, room, groups, side=1100):
    """The rings from above and from the side, a number at each request. Grey the things, yellow the walk."""
    X, P = room.solid[room.name > 0].cpu().numpy(), np.array([v["pos"] for g in groups for v in g["views"]]).reshape(-1, 3)
    lo, hi = (f(np.concatenate([X, P, room.s["path"]]), 0) for f in (np.min, np.max))
    k, ims = side / max((hi - lo)[:2].max(), 1e-9), []
    for a, b in ((0, 1), (1, 2)):                              # right and on; on and up
        im = np.full((int((hi[b] - lo[b]) * k) + 41, int((hi[a] - lo[a]) * k) + 41, 3), 18, np.uint8)
        for i in range(max(1, int(room.c * k))):
            for j in range(max(1, int(room.c * k))):           # a cube is a small square
                im[((hi[b] - X[:, b]) * k + 20 + i).astype(int), ((X[:, a] - lo[a]) * k + 20 + j).astype(int)] = (85, 95, 85)
        im = Image.fromarray(im)
        dr = ImageDraw.Draw(im)
        dr.line([((p[a] - lo[a]) * k + 20, (hi[b] - p[b]) * k + 20) for p in room.s["path"]], fill=(255, 200, 60), width=3)
        for n, g in enumerate(groups, 1):
            colour = [(90, 200, 255), (255, 120, 200), (140, 255, 140), (255, 180, 90)][g["part"] % 4]
            for v in g["views"]:
                x, y, f = (v["pos"][a] - lo[a]) * k + 20, (hi[b] - v["pos"][b]) * k + 20, -room.s["A"].T @ np.array(v["c2w_world"])[:3, 2]
                dr.line([x, y, x + 14 * f[a], y - 14 * f[b]], fill=colour, width=2)
                dr.ellipse([x - 3, y - 3, x + 3, y + 3], fill=colour)
            v = g["views"][0]["pos"]
            dr.text(((v[a] - lo[a]) * k + 24, (hi[b] - v[b]) * k + 20 + 18 * g["part"]), f"R{n}", fill=colour, font=FONT, stroke_width=2, stroke_fill=(0, 0, 0))
        ims.append(np.asarray(im))
    full = np.full((sum(i.shape[0] for i in ims), max(i.shape[1] for i in ims), 3), 18, np.uint8)
    full[:ims[0].shape[0], :ims[0].shape[1]] = ims[0]
    full[ims[0].shape[0]:, :ims[1].shape[1]] = ims[1]
    Image.fromarray(full).save(path, quality=90)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--things", type=Path, required=True, help="the folder of find_things.py, with trust.json of thing_trust.py")
    ap.add_argument("--out", type=Path, required=True, help="folder for the plan")
    ap.add_argument("--only", type=int, nargs="*", help="numbers of things")
    ap.add_argument("--best", type=int, default=8, help="plan requests for so many things, the most wanted first (default 8); things that cannot be among them are not looked at")
    ap.add_argument("--credits", type=float, help="plan no more than these credits pay for: the requests that show most new sides for their price")
    ap.add_argument("--least", type=float, default=0.0, help="leave out a request that shows fewer new sides than so many points (default 0; 8 is a good number)")
    ap.add_argument("--step", type=float, default=shapes.STEP, help="degrees between two cameras of the first ring (default 15)")
    ap.add_argument("--per", type=int, default=32, help="most views of one request (default 32, what the service draws in one step)")
    ap.add_argument("--fov", type=float, default=85.0, help="degrees from side to side (default 85)")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    a = ap.parse_args(argv)
    plan(a.scene, a.things, a.out, a.only, a.step, a.best, a.least, a.per, a.fov, a.width, a.height, a.credits)
    return 0


if __name__ == "__main__":
    sys.exit(main())
