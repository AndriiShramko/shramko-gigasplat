#!/usr/bin/env python3
"""A flight of the camera through a finished scene: is there air on the whole way, the settings file for the SuperSplat viewer, a sheet of pictures, a film.

  python scripts/scene/flight/fly.py check    NAME.ply route.json
  python scripts/scene/flight/fly.py settings route.json --out settings.json
  python scripts/scene/flight/fly.py sheet    NAME.ply route.json --out sheet.jpg
  python scripts/scene/flight/fly.py film     NAME.ply route.json --wide flight.mp4 --upright flight-upright.mp4

route.json   {"seconds": 40, "soft": 1.5, "knots": [[second, [x, y, z] of the camera, [x, y, z] it looks at, angle], ...]}
             The places are in the world the viewer shows, +y is up. The angle is the one from top to bottom of a 16:9 picture, in degrees. "soft" may be left out.

NAME.ply     the file that is handed over (scripts/scene/levels/), the one you upload. The viewer shows it turned by half a circle round z, so this program turns it the same way.
--as-is      the file is not to be turned: it lies already as the viewer shows it, +y up. That is the scene as it came out of the training, when +y was up there.

check and settings need numpy only. sheet and film need an NVIDIA card with gsplat, film also ffmpeg. check ends with code 1 when the camera comes too near to something or the scene seems
to be turned the wrong way, 2 is a wrong file or option. README.md beside this file tells how to plan a route.
"""
from __future__ import annotations

import argparse
import collections
import heapq
import math
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "levels"))
import level_files as files  # noqa: E402
from gigasplat.geometry.ply import raw_records, read_header  # noqa: E402

io = files.io
SOLID = 0.2                                                    # a splat more solid than this is a thing one can bump into
SHARE = 1 / 20                                                 # of the distance from the middle within which half of the scene lies: the air wanted when nobody says how much
LOOK_FOR = 4                                                   # times the wanted air: how far to each side free air is looked for
WIDE = 16 / 9                                                  # the picture the angle of a route belongs to
RATE = 30                                                      # frames a second in the settings; its times are whole frames
SECONDS, KEYS, ANGLE, NAME = (0.1, 600), 1000, (10, 120), 120  # what the viewer's own check of a settings file allows; the last is the letters of a name
AT_ONCE = 250_000
SIDES = {"right": (1, 0), "left": (-1, 0), "up": (0, 1), "down": (0, -1), "right and up": (1, 1), "left and up": (-1, 1), "right and down": (1, -1), "left and down": (-1, -1)}
erf = np.vectorize(math.erf, otypes=[float])


# --- the route -----------------------------------------------------------------------------------------------------
class Route:
    """The camera at any moment. Straight pieces between the knots, rounded by a bell-shaped window ``soft`` seconds wide: nothing jerks, and nothing swings beyond a knot."""

    def __init__(self, path):
        d = io.read_json(path)
        wrong = lambda what: io.die(f"{path}: {what}")  # noqa: E731
        if not isinstance(d, dict) or not {"seconds", "knots"} <= set(d) <= {"seconds", "soft", "knots"}:
            wrong('wanted is {"seconds": number, "soft": number (may be left out), "knots": [...]} and no other word')
        number = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)  # noqa: E731
        place = lambda x: isinstance(x, list) and len(x) == 3 and all(map(number, x))  # noqa: E731
        if not number(d["seconds"]) or not SECONDS[0] <= d["seconds"] <= SECONDS[1]:
            wrong(f"seconds is {d['seconds']!r}; wanted is a number from {SECONDS[0]} to {SECONDS[1]}")
        if not isinstance(d["knots"], list) or len(d["knots"]) < 2:
            wrong("wanted are two knots at least")
        for i, k in enumerate(d["knots"], 1):
            if not (isinstance(k, list) and len(k) == 4 and number(k[0]) and place(k[1]) and place(k[2]) and number(k[3])):
                wrong(f"knot {i} is not [second, [x, y, z] of the camera, [x, y, z] it looks at, angle]")
            if not 0 <= k[0] <= d["seconds"] or (i > 1 and k[0] <= d["knots"][i - 2][0]):
                wrong(f"knot {i} is at second {k[0]}; the seconds must grow from knot to knot, from 0 to {d['seconds']} at most")
            if not 1 <= k[3] <= 150:
                wrong(f"knot {i} has the angle {k[3]}; wanted are degrees from top to bottom of the picture, 1 to 150")
        self.seconds = float(d["seconds"])
        self.when = np.array([k[0] for k in d["knots"]], float)
        self.what = np.array([[*k[1], *k[2], k[3]] for k in d["knots"]], float)
        self.soft = d.get("soft", 0.4 * float(np.median(np.diff(self.when))))
        if not number(self.soft) or self.soft <= 0:
            wrong(f"soft is {self.soft!r}; wanted is a number of seconds over 0")
        slopes = np.diff(self.what, axis=0) / np.diff(self.when)[:, None]
        self.bends = np.diff(np.vstack([np.zeros(7), slopes, np.zeros(7)]), axis=0)
        t = self.moments(20)
        eye, look, _ = self.at(t)
        far = np.linalg.norm(look - eye, axis=1)
        if far.min() <= 1e-3 * np.median(far):
            wrong(f"at second {t[far.argmin()]:.1f} the camera stands in the point it looks at")
        steep = np.abs(look - eye)[:, 1] / far
        if steep.max() > math.cos(math.radians(2)):
            wrong(f"at second {t[steep.argmax()]:.1f} the camera looks straight up or down; there the picture would spin. Stay 2 degrees away from it")

    def moments(self, a_second):
        return np.linspace(0, self.seconds, math.ceil(self.seconds * a_second) + 1)

    def at(self, t):
        """Camera, the point it looks at, and the angle, at each of the moments ``t``. The window is worked out exactly, not sampled."""
        z = (np.atleast_1d(np.asarray(t, float))[:, None] - self.when) / self.soft
        v = self.what[0] + self.soft * (z * 0.5 * (1 + erf(z / math.sqrt(2))) + np.exp(-z * z / 2) / math.sqrt(2 * math.pi)) @ self.bends
        return v[:, :3], v[:, 3:6], v[:, 6]


def axes(eye, look):
    """Right, up and ahead of cameras with a level horizon."""
    ahead = (look - eye) / np.linalg.norm(look - eye, axis=-1, keepdims=True)
    right = np.cross(ahead, [0.0, 1.0, 0.0])
    right /= np.linalg.norm(right, axis=-1, keepdims=True)
    return right, np.cross(right, ahead), ahead


# --- the air round the way, numpy only -----------------------------------------------------------------------------
def look_into(path):
    try:
        return read_header(path)
    except FileNotFoundError:
        io.die(f"{path} does not exist")
    except ValueError as e:
        io.die(f"{e}. Wanted is a plain PLY; splat-transform makes one of a .spz, .sog or compressed .ply")


def solid(path, as_is):
    """Where the solid splats are, in the world the viewer shows. Read in pieces, so that a scene larger than the memory passes."""
    look_into(path)
    rec, out = raw_records(path), []
    for i in range(0, len(rec), AT_ONCE):
        r = rec[i:i + AT_ONCE]
        r = r[r["opacity"] > math.log(SOLID / (1 - SOLID))]
        x = np.stack([r[k] for k in "xyz"], 1).astype(np.float32)
        out.append(x[np.isfinite(x).all(1)])
    X = np.concatenate(out) if out else np.zeros((0, 3), np.float32)
    if not len(X):
        io.die(f"{path} has no splat more solid than {SOLID}")
    return X if as_is else X * np.diag(files.SHOWN).astype(np.float32)


def nearest(X, P):
    """For every place of ``P`` the nearest point of ``X``: how far, and which. Exact. A thin sample of ``X`` says first how far one has to look at all."""
    P = np.asarray(P, np.float32)
    far, who = np.full(len(P), np.inf), np.zeros(len(P), int)

    def closer(places, some):
        d = np.linalg.norm(X[some][None] - P[places, None], axis=2)
        k = d.argmin(1)
        d = d[np.arange(len(d)), k]
        better = d < far[places]
        far[places[better]], who[places[better]] = d[better], some[k[better]]

    groups = np.array_split(np.arange(len(P)), math.ceil(len(P) / 16))      # neighbours in time are neighbours in the scene
    thin = np.arange(0, len(X), max(1, len(X) // 20_000))
    for g in groups:
        closer(g, thin)
    for i in range(0, len(X), AT_ONCE):
        x = X[i:i + AT_ONCE]
        here = np.flatnonzero(((x >= P.min(0) - far.max()) & (x <= P.max(0) + far.max())).all(1))
        x = x[here]
        for g in groups:
            r = far[g].max()
            some = np.flatnonzero(((x >= P[g].min(0) - r) & (x <= P[g].max(0) + r)).all(1))
            if len(some):
                closer(g, here[some] + i)
    return far, who


def way_out(X, places, sides, want):
    """The shortest step after which every one of ``places``, each moved to its own side, has ``want`` of air round it. None when there is none near, or when the step would lead
    through something. Every point forbids a piece of the line it is near to; the answer is the first place outside all pieces."""
    pieces, wall = [], np.inf
    for p, side in zip(places, sides):
        v = X - p
        along = v @ side
        off = np.maximum((v * v).sum(1) - along * along, 0)    # squared distance from the line
        near = off < want * want
        half = np.sqrt(want * want - off[near])
        pieces.append(np.stack([along[near] - half, along[near] + half], 1))
        wall = min(wall, along[(along > 0) & (off < (want / 8) ** 2)].min(initial=np.inf))
    lo, hi = np.concatenate(pieces).T
    lo, hi = lo[hi > 0], hi[hi > 0]
    order = np.argsort(lo)
    end = np.maximum.accumulate(np.concatenate([[0.0], hi[order]]))         # as far as the pieces reach without a gap
    gap = np.flatnonzero(lo[order] > end[:-1])
    step = float(end[gap[0]] if len(gap) else end[-1])
    return step if step <= LOOK_FOR * want and step < wall else None


def stretches(low):
    """The first and last place of every row of True."""
    edge = np.flatnonzero(np.diff(np.concatenate([[0], low.astype(int), [0]])))
    return list(zip(edge[::2], edge[1::2] - 1))


def wanted_air(X, clear):
    half = files.middle(X)[1]
    return (clear, "--clear") if clear else (SHARE * half, f"a twentieth of {half:.3g}, the distance from the middle within which half of the solid splats lie; --clear sets another")


def lies_otherwise(route, X):
    """The points a camera looks at are mostly on things. True when they would be so only with the scene turned the other way."""
    looks = route.what[:, 3:6]
    here, there = (float(np.median(nearest(X, p)[0])) for p in (looks, looks @ files.SHOWN))
    return there < here / 2


def check(a):
    route, X = Route(a.route), solid(a.scene, a.as_is)
    want, why = wanted_air(X, a.clear)
    print(f"{read_header(a.scene).count:,} splats, {len(X):,} of them more solid than {SOLID}. Air wanted round the camera: {want:.3g} ({why})")
    unsure = lies_otherwise(route, X)
    if unsure:
        print(f"warning: the points the camera looks at lie far from every splat, and nearer to some if the scene is turned. Is this the other kind of file? Try {'without' if a.as_is else 'with'} --as-is. "
              "If not, put these points on things of the scene")

    t = route.moments(20)
    eye, look, _ = route.at(t)
    ahead, dt = axes(eye, look)[2], t[1] - t[0]
    fast = np.linalg.norm(np.diff(eye, axis=0), axis=1) / dt
    turn = np.degrees(2 * np.arcsin(np.minimum(np.linalg.norm(np.diff(ahead, axis=0), axis=1) / 2, 1))) / dt
    print(f"speed: {np.median(fast):.3g} units a second in the middle, {fast.max():.3g} at most (second {t[fast.argmax()]:.1f}), {fast[0]:.3g} at the start, {fast[-1]:.3g} at the end")
    print(f"turning: {np.median(turn):.3g} degrees a second in the middle, {turn.max():.3g} at most (second {t[turn.argmax()]:.1f})")

    t = route.moments(max(4, 2 * fast.max() / want))           # every quarter second; closer when half of the wanted air is flown faster, so that no pole slips through
    eye, look, _ = route.at(t)
    air, who = nearest(X, eye)
    worst = air.argmin()
    print(f"nearest to anything: {air[worst]:.3g} at second {t[worst]:.1f} ({len(t)} moments looked at)")
    bad = sorted(stretches(air < want), key=lambda s: air[s[0]:s[1] + 1].min())
    for s in bad[:a.most]:
        tell(route, X, t, eye, look, air, who, want, *s)
    if len(bad) > a.most:
        print(f"... and {len(bad) - a.most} more places that are less near")
    print("NOT CLEAR" if bad else "NOT SURE: see the warning, this may be the wrong scene" if unsure else "CLEAR")
    return 1 if bad or unsure else 0


def tell(route, X, t, eye, look, air, who, want, first, last):
    """What is too near between two moments, on which side, and where the air is."""
    w = first + int(air[first:last + 1].argmin())
    right, up = axes(eye, look)[0], np.array([0.0, 1.0, 0.0])
    v = X[who[w]] - eye[w]
    parts = [(v @ right[w], "to the right", "to the left"), (v[1], "above", "below"), (v @ np.cross(up, right[w]), "ahead", "behind")]
    parts = [f"{abs(x):.3g} {a if x > 0 else b}" for x, a, b in sorted(parts, key=lambda p: -abs(p[0])) if abs(x) > 0.1 * air[w]]
    print(f"TOO NEAR from second {t[first]:.1f} to {t[last]:.1f}: {air[w]:.3g} at second {t[w]:.1f}. The thing is {', '.join(parts)} of the camera")
    for places, name in ((np.unique(np.append(np.linspace(first, last, 12).astype(int), w)), "for the whole stretch"), (np.array([w]), f"at second {t[w]:.1f} alone")):
        reach = (LOOK_FOR + 1) * want
        near = X[((X >= eye[places].min(0) - reach) & (X <= eye[places].max(0) + reach)).all(1)].astype(float)
        ways = {}
        for side, (r, u) in SIDES.items():
            along = (r * right[places] + u * up) / math.hypot(r, u)
            step = way_out(near, eye[places], along, want)
            if step is not None:
                ways[side] = (step * 1.005, along[places == w][0])
        if ways:
            break
    if not ways:
        print(f"  no free air within {LOOK_FOR * want:.3g} to any side: take another way, or less air with --clear")
        return
    order = sorted(ways, key=lambda s: ways[s][0])
    print(f"  free air {name}: " + ", ".join(f"{ways[s][0]:.3g} {s}" for s in order))
    if none := [s for s in list(SIDES)[:4] if s not in ways]:
        print(f"  none within {LOOK_FOR * want:.3g}, or only through something: {', '.join(none)}")
    k = np.unique(np.clip([np.searchsorted(route.when, t[first], "right") - 1, np.searchsorted(route.when, t[last])], 0, len(route.when) - 1))
    step = ways[order[0]][0] * ways[order[0]][1]
    print(f"  add at least [{', '.join(f'{x + 0.0:.3g}' for x in step)}] to the camera of the knots from second {route.when[k[0]]:g} to {route.when[k[-1]]:g}, then check again")


# --- the settings file of the viewer -------------------------------------------------------------------------------
def longer_side(angle):
    """From the angle top to bottom of a 16:9 picture to the angle of its longer side, which the viewer wants."""
    return 2 * np.degrees(np.arctan(np.tan(np.radians(angle) / 2) * WIDE))


def halfway(T, V):
    """Where the viewer is halfway between two keys: its own curve, smoothness 1."""
    lean = np.vstack([V[1] - V[0], V[2:] - V[:-2], V[-1] - V[-2]]) / np.concatenate([[T[1] - T[0]], T[2:] - T[:-2], [T[-1] - T[-2]]])[:, None]
    return (V[1:] + V[:-1]) / 2 + np.diff(T)[:, None] * (lean[:-1] - lean[1:]) / 8


def settings_of(route, name, loop, background):
    """The settings, version 2 of the viewer: one key a second and one at the end."""
    last = max(3, round(route.seconds * RATE))
    frames = [*range(0, last, RATE), last]
    eye, look, angle = route.at(np.minimum(np.array(frames) / RATE, route.seconds))
    angle = longer_side(angle)
    if angle.min() < ANGLE[0] or angle.max() > ANGLE[1]:
        lo, hi = (math.degrees(2 * math.atan(math.tan(math.radians(x) / 2) / WIDE)) for x in ANGLE)
        io.die(f"the viewer takes {ANGLE[0]} to {ANGLE[1]} degrees over the longer side, that is {lo:.1f} to {hi:.1f} in a route; this one gives {angle.min():.1f} to {angle.max():.1f} over the longer side")
    assert len(frames) <= KEYS
    plain = lambda v: [float(f"{x:.7g}") for x in np.ravel(v)]  # noqa: E731
    return {
        "version": 2, "tonemapping": "linear", "highPrecisionRendering": False, "background": {"color": background},
        "postEffectSettings": {
            "sharpness": {"enabled": False, "amount": 0}, "bloom": {"enabled": False, "intensity": 0.1, "blurLevel": 2},
            "grading": {"enabled": False, "brightness": 1, "contrast": 1, "saturation": 1, "tint": [1, 1, 1]},
            "vignette": {"enabled": False, "intensity": 0.5, "inner": 0.3, "outer": 0.75, "curvature": 1}, "fringing": {"enabled": False, "intensity": 0.5}},
        "animTracks": [{"name": name, "duration": last / RATE, "frameRate": RATE, "loopMode": loop, "interpolation": "spline", "smoothness": 1,
                        "keyframes": {"times": frames, "values": {"position": plain(eye), "target": plain(look), "fov": plain(angle)}}}],
        "cameras": [{"initial": {"position": plain(eye[-1]), "target": plain(look[-1]), "fov": plain(angle[-1:])[0]}}],
        "annotations": [], "startMode": "animTrack"}


def settings(a):
    route = Route(a.route)
    if len(a.name) > NAME:
        io.die(f"--name has {len(a.name)} letters; the viewer takes {NAME}")
    s = settings_of(route, a.name, a.loop, a.background)
    io.write_json(a.out, s)
    track = s["animTracks"][0]
    T = np.array(track["keyframes"]["times"]) / RATE
    fov = track["keyframes"]["values"]["fov"]
    off = np.linalg.norm(halfway(T, np.reshape(track["keyframes"]["values"]["position"], (-1, 3))) - route.at((T[1:] + T[:-1]) / 2)[0], axis=1).max()
    print(f"{a.out}: {len(T)} keys, {track['duration']:g} seconds, {min(fov):.1f} to {max(fov):.1f} degrees over the longer side. Halfway between two keys the viewer is at most {off:.2g} units beside the route")
    print("An import of this file in Studio replaces all settings of the scene, notes and effects too: import first, then set the rest there")
    return 0


# --- the pictures, with a card -------------------------------------------------------------------------------------
def splats_of(r, as_is, rest):
    """Records of the file as arrays for the drawing: places, turns (w x y z), sizes, solidity, colours. Half a circle round z also turns the splats and, when a scene has them, the
    colours that change with the direction: every part of odd order changes its sign."""
    col = lambda *names: np.stack([r[k] for k in names], 1).astype(np.float32)  # noqa: E731
    x, q = col("x", "y", "z"), col("rot_0", "rot_1", "rot_2", "rot_3")
    c = col("f_dc_0", "f_dc_1", "f_dc_2")[:, None]
    if rest:
        more = col(*[f"f_rest_{i}" for i in range(rest)]).reshape(len(r), 3, -1).transpose(0, 2, 1)
        if not as_is:
            degree = math.isqrt(rest // 3 + 1) - 1
            more = more * np.array([(-1) ** m for n in range(1, degree + 1) for m in range(-n, n + 1)], np.float32)[None, :, None]
        c = np.concatenate([c, more], 1)
    else:
        c = np.maximum(c[:, 0] * 0.28209479177387814 + 0.5, 0)
    if not as_is:
        x, q = x * np.diag(files.SHOWN).astype(np.float32), np.stack([-q[:, 3], -q[:, 2], q[:, 1], q[:, 0]], 1)
    return x, q, np.exp(col("scale_0", "scale_1", "scale_2")), 1 / (1 + np.exp(-r["opacity"].astype(np.float32))), c


def view_of(eye, look):
    """World to camera as gsplat wants it: right, down, ahead."""
    right, up, ahead = axes(eye, look)
    V = np.eye(4)
    V[:3, :3] = np.stack([right, -up, ahead])
    V[:3, 3] = -V[:3, :3] @ eye
    return V


def behind(colour, solid_part, back):
    """The colour behind the scene, laid in where the scene is not solid. Not left to gsplat: with ``packed`` its 1.5.3 stops at any background."""
    return colour + (1 - solid_part) * back


class Card:
    """The scene on the graphics card, and one picture of it."""

    def __init__(self, path, as_is, near, background):
        try:
            import torch
            from gsplat import rasterization
        except ImportError as e:
            io.die(f"{e}. sheet and film draw with torch and gsplat; python scripts/scene/check_tools.py says where to get them. check and settings run without")
        if not torch.cuda.is_available():
            io.die("no NVIDIA card is seen by torch. sheet and film need one; check and settings run without")
        self.torch, self.paint, self.near = torch, rasterization, near
        rest, rec = look_into(path).n_rest, raw_records(path)
        self.degree = math.isqrt(rest // 3 + 1) - 1 if rest else None
        parts = [[torch.from_numpy(np.ascontiguousarray(v)).cuda() for v in splats_of(rec[i:i + AT_ONCE], as_is, rest)] for i in range(0, len(rec), AT_ONCE)]
        self.scene = [torch.cat(p) for p in zip(*parts)]
        del parts
        torch.cuda.empty_cache()                               # the pieces of the loading
        torch.cuda.reset_peak_memory_stats()
        self.back = torch.tensor(background, dtype=torch.float32, device="cuda")

    def draw(self, eye, look, angle, w, h):
        """One picture, h x w x 3 bytes. ``angle`` is the one from top to bottom."""
        t = self.torch
        f = h / 2 / math.tan(math.radians(angle) / 2)
        lens = t.tensor([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]], dtype=t.float32, device="cuda")
        if t.cuda.memory_reserved() > 2 * t.cuda.max_memory_allocated():       # torch keeps scraps of every picture; a full card pages them out and a film takes ten times as long
            t.cuda.empty_cache()
        with t.no_grad():
            colour, solid_part, _ = self.paint(*self.scene, t.tensor(view_of(eye, look), dtype=t.float32, device="cuda")[None], lens[None], w, h, sh_degree=self.degree, near_plane=self.near, far_plane=1e10,
                                               packed=True)
            return (behind(colour[0], solid_part[0], self.back).clamp(0, 1) * 255 + 0.5).byte().contiguous().cpu().numpy()


def upright_angle(angle, more):
    return 2 * np.degrees(np.arctan(np.tan(np.radians(angle) / 2) * more))


def sheet(a):
    from PIL import Image, ImageDraw
    route, X = Route(a.route), solid(a.scene, a.as_is)
    want = wanted_air(X, a.clear)[0]
    first, last = a.start, route.seconds if a.end is None else a.end
    if not 0 <= first < last <= route.seconds or a.count < 2:
        io.die(f"wanted are two pictures at least, from a second to a later one, within 0 to {route.seconds:g}")
    t = np.linspace(first, last, a.count)
    eye, look, angle = route.at(t)
    air = nearest(X, eye)[0]
    w, h, across = (360, 640, 8) if a.upright else (640, 360, 4)
    angle = upright_angle(angle, a.upright_more) if a.upright else angle
    card = Card(a.scene, a.as_is, want / 20, a.background)
    page = Image.new("RGB", (w * min(across, a.count), h * math.ceil(a.count / across)))
    for i in range(a.count):
        im = Image.fromarray(card.draw(eye[i], look[i], float(angle[i]), w, h))
        d = ImageDraw.Draw(im)
        text = f"{t[i]:.1f} s   air {air[i]:.3g}" + ("   TOO NEAR" if air[i] < want else "")
        d.rectangle((0, 0, d.textlength(text) + 12, 18), fill=(170, 0, 0) if air[i] < want else (0, 0, 0))
        d.text((6, 3), text, fill=(255, 255, 255))
        page.paste(im, (i % across * w, i // across * h))
    page.save(a.out, quality=88)
    print(f"{a.out}: {a.count} pictures from second {first:g} to {last:g}, {int((air < want).sum())} of them too near (under {want:.3g})")
    return 0


def find_ffmpeg(name=None):
    """The command that starts ffmpeg: the one that was named, the one on the PATH, or the one the package imageio_ffmpeg brings."""
    if found := shutil.which(name or "ffmpeg"):
        return [found]
    if name:
        io.die(f"--ffmpeg {name}: there is no such program")
    try:
        import imageio_ffmpeg
        return [imageio_ffmpeg.get_ffmpeg_exe()]
    except (ImportError, RuntimeError):
        io.die("ffmpeg is missing. Name it with --ffmpeg, put it on the PATH, or: pip install imageio-ffmpeg")


def encoder_of(ffmpeg):
    """h264_nvenc when this ffmpeg has it and the card takes it (one tiny film tells), else libx264."""
    try_it = [*ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=size=256x256:rate=10:duration=0.5", "-pix_fmt", "yuv420p", "-c:v", "h264_nvenc", "-f", "null", "-"]
    return "h264_nvenc" if subprocess.run(try_it, capture_output=True, stdin=subprocess.DEVNULL).returncode == 0 else "libx264"


class Film:
    """One file that grows picture by picture. It gets its name when ffmpeg ended well."""

    def __init__(self, path, w, h, rate, ffmpeg, encoder, quality):
        self.path, self.part, self.w, self.h, self.rate, self.n = Path(path), Path(path).with_suffix(".part" + Path(path).suffix), w, h, rate, 0
        how = ["-preset", "p5", "-rc", "vbr", "-cq", str(quality), "-b:v", "0", "-maxrate", "160M", "-bufsize", "320M"] if encoder == "h264_nvenc" else ["-preset", "slow", "-crf", str(quality)]
        self.run = subprocess.Popen([*ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(rate), "-i", "-",
                                     "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", encoder, *how,
                                     "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart", str(self.part)], stdin=subprocess.PIPE)
        self.hand, self.queue = ThreadPoolExecutor(1), collections.deque()

    def add(self, picture):
        """Hands a picture over; waits only when six are in the queue."""
        self.queue.append(self.hand.submit(self.run.stdin.write, picture.tobytes()))
        self.n += 1
        if len(self.queue) > 6:
            self.queue.popleft().result()

    def close(self):
        """True when the file is whole."""
        whole = True
        try:
            while self.queue:
                self.queue.popleft().result()
            self.run.stdin.close()
        except OSError:                                        # ffmpeg went away; it said why
            whole = False
        self.hand.shutdown()
        if self.run.wait() or not whole or not self.part.is_file() or not self.part.stat().st_size:
            self.part.unlink(missing_ok=True)
            return False
        os.replace(self.part, self.path)
        return True


def film(a):
    route = Route(a.route)
    kinds = [k for k in ((a.wide, a.wide_size, a.wide_rate, None), (a.upright, a.upright_size, a.upright_rate, a.upright_more)) if k[0]]
    if not kinds:
        io.die("name a film: --wide FILE.mp4, --upright FILE.mp4, or both")
    if len({Path(k[0]).resolve() for k in kinds}) < len(kinds):
        io.die("the two films need two names")
    ffmpeg = find_ffmpeg(a.ffmpeg)
    encoder = encoder_of(ffmpeg) if a.encoder == "auto" else a.encoder
    card = Card(a.scene, a.as_is, wanted_air(solid(a.scene, a.as_is), None)[0] / 20, a.background)
    films, ways, moments = [], [], []
    for n, (path, (w, h), rate, more) in enumerate(kinds):
        t = np.arange(round(route.seconds * rate) + 1) / rate
        eye, look, angle = route.at(np.minimum(t, route.seconds))
        ways.append((eye, look, angle if more is None else upright_angle(angle, more)))
        moments.append([(x, n, i) for i, x in enumerate(t)])
        films.append(Film(path, w, h, rate, ffmpeg, encoder, a.quality))
    total, begun, broke = sum(map(len, moments)), time.time(), False
    try:
        for done, (_, n, i) in enumerate(heapq.merge(*moments), 1):         # one pass: each film gets its picture when its moment comes
            eye, look, angle = ways[n]
            films[n].add(card.draw(eye[i], look[i], float(angle[i]), films[n].w, films[n].h))
            if done % max(1, total // 10) == 0:
                print(f"{done} of {total} pictures, {time.time() - begun:.0f} s", flush=True)
    except OSError:
        broke = True
    good = [f.close() for f in films]
    for f, ok in zip(films, good):
        print(f"{f.path}: {f.n} pictures of {f.w} x {f.h}, {f.rate} a second, {encoder}" if ok and not broke else f"{f.path}: ffmpeg ({encoder}) stopped; its message is above")
    return 0 if all(good) and not broke else 1


# --- the command ---------------------------------------------------------------------------------------------------
def size_of(text):
    w, h = (int(x) for x in text.lower().split("x"))
    if min(w, h) < 16 or w % 2 or h % 2:
        raise ValueError
    return w, h


def colour_of(text):
    c = [float(x) for x in text.split(",")]
    if len(c) != 3 or not all(0 <= x <= 1 for x in c):
        raise ValueError
    return c


def over_zero(text):
    x = float(text)
    if not 0 < x < math.inf:
        raise ValueError
    return x


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    word = p.add_subparsers(dest="word", required=True)
    make = {k: word.add_parser(k, help=h) for k, h in (("check", "is there air round the camera on the whole way; no card"), ("settings", "the settings file for the SuperSplat viewer; no card"),
                                                       ("sheet", "pictures from the way on one page; card"), ("film", "the film, wide and upright; card"))}
    for k, q in make.items():
        if k != "settings":
            q.add_argument("scene", type=Path, help="the plain PLY of the finished scene")
            q.add_argument("--as-is", action="store_true", help="do not turn the file: +y is up in it already")
        q.add_argument("route", type=Path, help="the route, JSON")
        if k in ("check", "sheet"):
            q.add_argument("--clear", type=over_zero, help="the air wanted round the camera, in units of the scene")
        if k != "check":
            q.add_argument("--background", type=colour_of, default=[0.0, 0.0, 0.0], help="colour behind the scene, R,G,B from 0 to 1 (black)")
        if k in ("sheet", "film"):
            q.add_argument("--upright-more", type=over_zero, default=1.25, help="how much more an upright picture shows from top to bottom than a wide one (1.25)")
    make["check"].add_argument("--most", type=int, default=6, help="how many places that are too near are told in full, the worst first (6)")
    s = make["settings"]
    s.add_argument("--out", type=Path, required=True)
    s.add_argument("--name", default="Flight", help="name of the flight in the file")
    s.add_argument("--loop", choices=("none", "repeat", "pingpong"), default="none", help="what comes after the end: stand still, begin anew, or fly back")
    s = make["sheet"]
    s.add_argument("--out", type=Path, required=True)
    s.add_argument("--count", type=int, default=24)
    s.add_argument("--from", dest="start", type=float, default=0.0, help="first second")
    s.add_argument("--to", dest="end", type=float, help="last second")
    s.add_argument("--upright", action="store_true", help="pictures as in the upright film")
    s = make["film"]
    for k, size, rate in (("wide", "3840x2160", 60), ("upright", "1080x1920", 30)):
        s.add_argument(f"--{k}", type=Path, help=f"file of the {k} film")
        s.add_argument(f"--{k}-size", type=size_of, default=size_of(size), help=f"width x height, even numbers ({size})")
        s.add_argument(f"--{k}-rate", type=int, choices=range(1, 241), metavar="N", default=rate, help=f"pictures a second ({rate})")
    s.add_argument("--quality", type=int, default=17, help="of the encoder: less is better and larger (17)")
    s.add_argument("--encoder", choices=("auto", "h264_nvenc", "libx264"), default="auto", help="auto takes the card when it can")
    s.add_argument("--ffmpeg", help="the program, when it is not on the PATH")
    a = p.parse_args(argv)
    for k in ("out", "wide", "upright"):
        if isinstance(v := getattr(a, k, None), Path) and not v.parent.is_dir():
            io.die(f"the folder {v.parent} does not exist")
    return {"check": check, "settings": settings, "sheet": sheet, "film": film}[a.word](a)


if __name__ == "__main__":
    sys.exit(main())
