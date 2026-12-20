"""Agent bridge inside Blender: an agent drives the open Blender window with Python, never with the mouse (D27).

A ``bpy.app.timers`` timer (every 0.25 s) runs the requests ``<work>/bridge/<pid>/in/<token>-<id>.py`` inside the
window, under a context override of the first 3D viewport (operators that need a view3d region work as if clicked),
and writes ``out/<token>-<id>.json`` (protocol in ``client.py``). Started by ``gigasplat studio`` (``startup.py``)
and, in an installed add-on, only by the panel's "Start agent bridge" (off by default).

Safety: requests are read only from this session's own ``in/`` folder (regular files, no links), named with this
session's token (a stale client holding an old pointer is refused, nothing runs); the bridge folder must be on a
local disk; each request has a time limit (a trace check stops Python code, not one long C operator) and its output
is capped. The bridge runs what a local agent sends with the user's rights, like a terminal does: nothing listens on
a network port.

Scripts see ``bpy``, ``bridge`` (this module), ``shot``, ``view``, ``state``, ``win``, ``area``, ``region``,
``space``, ``rv3d``. Background Blender has no timers: ``serve()`` runs the same loop in the foreground.
"""
from __future__ import annotations

import atexit
import contextlib
import io
import json
import math
import os
import re
import secrets
import shutil
import sys
import time
import traceback
from pathlib import Path

import bpy

from gigasplat.studio import client as proto

INTERVAL_S, DEFAULT_LIMIT_S, MAX_LIMIT_S, OUTPUT_CAP = 0.25, 60.0, 600.0, 200_000
DETAIL_COLL, TAB = "Gigasplat detail", "Gigasplat"  # = addon.DETAIL_COLL and the panels' bl_category
SAFE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_S: dict | None = None
_STATE = {"beat": 0.0, "in_script": False, "atexit": False}


class BridgeTimeout(BaseException):
    """Raised inside a request at its time limit (BaseException: a script's ``except Exception`` cannot eat it)."""


class _Capped(io.TextIOBase):
    """stdout/stderr of a request: keeps the first ``cap`` characters and counts the rest."""

    def __init__(self, cap: int):
        self.cap, self.parts, self.n, self.dropped = cap, [], 0, 0

    def writable(self):
        return True

    def write(self, s):
        room = self.cap - self.n
        if room > 0:
            self.parts.append(s[:room])
            self.n += min(len(s), room)
        self.dropped += max(0, len(s) - max(room, 0))
        return len(s)

    def getvalue(self) -> str:
        return "".join(self.parts)


# ------------------------------------------------------------------------------------------------ session
def session() -> dict | None:
    return _S


def _is_network(p: Path) -> bool:
    s = str(p)
    return s.startswith(("\\\\", "//"))


def start(work, limit_s: float = DEFAULT_LIMIT_S, cap: int = OUTPUT_CAP, timer: bool = True) -> dict:
    """Open this Blender's bridge folder ``<work>/bridge/<pid>/`` with a new token and point ``current.json`` at it."""
    global _S
    if _S is not None:
        return _S
    root = proto.bridge_root(work)
    if _is_network(root):
        raise ValueError(f"the agent bridge works only on a local folder, not {root}")
    _prune(root)
    folder = root / str(os.getpid())
    for sub in ("in", "out"):
        d = folder / sub
        d.mkdir(parents=True, exist_ok=True)
        for f in d.iterdir():  # a reused pid: requests and answers of the old window go
            if f.is_file() or f.is_symlink():
                f.unlink()
    _S = {"pid": os.getpid(), "folder": str(folder), "root": str(root), "token": secrets.token_hex(8),
          "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "limit_s": float(limit_s), "cap": int(cap),
          "blender": bpy.app.version_string}
    _beat(force=True)
    ptr = root / proto.POINTER
    tmp = ptr.with_suffix(".tmp")
    tmp.write_text(json.dumps({k: _S[k] for k in ("pid", "folder", "token", "started", "limit_s", "blender")}),
                   encoding="utf-8")
    os.replace(tmp, ptr)
    if timer and not bpy.app.timers.is_registered(tick):
        bpy.app.timers.register(tick, first_interval=INTERVAL_S, persistent=True)
    if not _STATE["atexit"]:
        atexit.register(stop)
        _STATE["atexit"] = True
    return _S


def stop() -> None:
    """End the session: no timer, no pointer, no heartbeat (answers already written stay for their clients). Called
    from inside a request, it ends after that request's answer."""
    global _S
    if _S is None:
        return
    if _STATE["in_script"]:
        _S["stopping"] = True
        return
    if bpy.app.timers.is_registered(tick):
        bpy.app.timers.unregister(tick)
    ptr = Path(_S["root"]) / proto.POINTER
    try:
        cur = json.loads(ptr.read_text(encoding="utf-8"))
        if (cur.get("pid"), cur.get("token")) == (_S["pid"], _S["token"]):
            ptr.unlink()
    except (OSError, ValueError):
        pass
    folder = Path(_S["folder"])
    (folder / proto.HEARTBEAT).unlink(missing_ok=True)
    for f in (folder / "in").glob("*"):
        f.unlink(missing_ok=True)
    _S = None


def _prune(root: Path, max_age_s: float = 3600.0) -> None:
    """Folders of sessions that stopped beating an hour ago (crashed windows) go."""
    if not root.is_dir():
        return
    for d in root.iterdir():
        if not d.is_dir() or not d.name.isdigit() or d.name == str(os.getpid()):
            continue
        hb = d / proto.HEARTBEAT
        try:
            age = time.time() - float(hb.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            age = time.time() - d.stat().st_mtime
        if age > max_age_s:
            shutil.rmtree(d, ignore_errors=True)


def _beat(force: bool = False) -> None:
    now = time.time()
    if _S is not None and (force or now - _STATE["beat"] >= 1.0):
        (Path(_S["folder"]) / proto.HEARTBEAT).write_text(f"{now:.3f}", encoding="utf-8")
        _STATE["beat"] = now


# ------------------------------------------------------------------------------------------------ requests
def tick():
    """One timer step: run every waiting request of this session; returns the next interval (None = stop)."""
    if _S is None:
        return None
    _beat()
    inbox = Path(_S["folder"]) / "in"
    try:
        files = sorted(f for f in inbox.iterdir() if f.suffix == ".py")
    except OSError:
        return INTERVAL_S
    for f in files:
        _handle(f, inbox)
        if _S is not None and _S.get("stopping"):
            stop()
        if _S is None:
            return None
    return INTERVAL_S


def _answer(stem: str, data: dict) -> None:
    out = Path(_S["folder"]) / "out"
    tmp = out / (stem + ".json.tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, out / (stem + ".json"))


def _handle(f: Path, inbox: Path) -> None:
    stem = f.stem
    m = proto.NAME_RE.match(stem)
    why = None
    if f.is_symlink() or not f.is_file() or f.resolve().parent != inbox.resolve():
        why = "not a plain file in the bridge folder"
    elif m is None or m.group(1) != _S["token"]:
        why = "token of another session (stale pointer): read current.json again"
    if why is not None:
        f.unlink(missing_ok=True)
        if SAFE_NAME.match(stem):
            _answer(stem, {"status": "refused", "output": f"refused, nothing ran: {why}\n", "seconds": 0.0,
                           "truncated": 0})
        return
    code = f.read_text(encoding="utf-8")
    f.unlink()  # first: a request that crashes Blender is not run again by the next window
    _answer(stem, run_code(code, str(f.name)))


def _limit_of(code: str) -> float:
    first = code.split("\n", 1)[0]
    m = proto.LIMIT_RE.match(first)
    limit = float(m.group(1)) if m else (_S or {}).get("limit_s", DEFAULT_LIMIT_S)
    return max(0.05, min(limit, MAX_LIMIT_S))


def run_code(code: str, name: str = "<bridge>") -> dict:
    """Run one request under the 3D-view override with its time limit and output cap; never raises."""
    limit, cap = _limit_of(code), (_S or {}).get("cap", OUTPUT_CAP)
    buf = _Capped(cap)
    win, area, region = _view3d()
    space = area.spaces.active if area is not None else None
    g = {"__name__": "__bridge__", "bpy": bpy, "bridge": sys.modules[__name__], "shot": shot, "view": view,
         "state": state, "win": win, "area": area, "region": region, "space": space,
         "rv3d": getattr(space, "region_3d", None)}
    deadline = time.monotonic() + limit

    def trace(frame, event, arg):
        if time.monotonic() > deadline:
            raise BridgeTimeout
        return trace

    status, t0, old = "ok", time.monotonic(), sys.gettrace()
    _STATE["in_script"] = True
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf), _override():
            sys.settrace(trace)
            try:
                exec(compile(code, name, "exec"), g)
            finally:
                sys.settrace(old)
    except BridgeTimeout:
        status = "timeout"
        buf.write(f"\n[timeout] stopped after {limit:g} s (first line '# limit_s: N' sets up to {MAX_LIMIT_S:g})\n")
    except BaseException:  # noqa: BLE001 - SystemExit of a script must not end Blender
        status = "error"
        buf.write(traceback.format_exc(limit=-8))
    finally:
        _STATE["in_script"] = False
    out = buf.getvalue()
    if buf.dropped:
        out += f"\n[output truncated: {buf.dropped:,} more characters]\n"
    return {"status": status, "output": out, "seconds": round(time.monotonic() - t0, 3), "truncated": buf.dropped}


def serve(seconds: float = 600.0, poll_s: float = 0.05) -> None:
    """Foreground loop for background Blender (which has no timers): tick until ``stop()`` or ``seconds`` pass."""
    t_end = time.monotonic() + seconds
    while _S is not None and time.monotonic() < t_end:
        tick()
        time.sleep(poll_s)


# ------------------------------------------------------------------------------------------------ window helpers
def _view3d():
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas if win.screen else []:
            if area.type == "VIEW_3D":
                return win, area, next((r for r in area.regions if r.type == "WINDOW"), None)
    return None, None, None


@contextlib.contextmanager
def _override():
    win, area, region = _view3d()
    kw = {k: v for k, v in (("window", win), ("area", area), ("region", region)) if v is not None}
    with bpy.context.temp_override(**kw):
        yield


def open_sidebar_tab(category: str = TAB) -> bool:
    """Show the sidebar of every 3D view and switch it to the tab ``category``; True when a sidebar shows it."""
    ok = False
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas if win.screen else []:
            if area.type != "VIEW_3D":
                continue
            area.spaces.active.show_region_ui = True
            for region in area.regions:
                if region.type == "UI":
                    try:
                        region.active_panel_category = category
                    except (TypeError, ValueError, AttributeError):
                        continue
                    ok = ok or region.active_panel_category == category
            area.tag_redraw()
    return ok


def open_sidebar_tab_soon(tries: int = 40) -> None:
    """The tab list exists after the sidebar's first draw: retry from a timer until the tab shows."""
    left = [tries]

    def again():
        left[0] -= 1
        return None if open_sidebar_tab() or left[0] <= 0 else 0.25

    bpy.app.timers.register(again, first_interval=0.2)


def splash_off_for_this_session():
    """No splash in this window without changing the saved preferences: the old value comes back (and the
    preferences are not marked changed) one second after start, when Blender has decided about the splash."""
    prefs = bpy.context.preferences
    was = prefs.view.show_splash
    dirty = prefs.is_dirty
    prefs.view.show_splash = False
    prefs.is_dirty = dirty

    def restore():
        d = prefs.is_dirty
        prefs.view.show_splash = was
        prefs.is_dirty = d
        return None

    if not bpy.app.background:
        bpy.app.timers.register(restore, first_interval=1.0)
    return restore


# ------------------------------------------------------------------------------------------------ views
def _corners(obj):
    import mathutils

    if obj.type == "EMPTY":
        r = obj.empty_display_size
        local = [(x, y, z) for x in (-r, r) for y in (-r, r) for z in (-r, r)]
    else:
        local = [tuple(c) for c in obj.bound_box]
    return [obj.matrix_world @ mathutils.Vector(c) for c in local]


def view_objects(name: str) -> list:
    if name == "overview":
        return [o for o in bpy.context.view_layer.objects if o.visible_get()]
    if name == "focus":
        coll = bpy.data.collections.get(DETAIL_COLL)
        return [o for o in (coll.all_objects if coll else []) if o.get("gigasplat_kind")]
    raise ValueError(name)


def frame(objs, lens_mm: float = 50.0, aspect: float = 16 / 9, min_radius: float = 1.0):
    """(centre, distance) that fits the objects' bounds in a 36 mm-sensor view of ``lens_mm`` and ``aspect``."""
    pts = [p for o in objs for p in _corners(o)]
    lo = [min(p[i] for p in pts) for i in range(3)]
    hi = [max(p[i] for p in pts) for i in range(3)]
    centre = [(a + b) / 2 for a, b in zip(lo, hi)]
    radius = max(math.dist(lo, hi) / 2, min_radius)
    half = math.atan(18.0 / lens_mm * (1.0 if aspect <= 1 else 1.0 / aspect))
    return centre, radius / math.sin(half)


def view(name: str, space=None, rv3d=None, aspect: float | None = None) -> dict:
    """Set the 3D view to ``overview`` (every visible object), ``focus`` (the detail objects) or ``camera:<name>``
    (through that camera, e.g. a planned one; the scene's own camera is not changed)."""
    proto.check_view(name)
    if space is None:
        _, area, region = _view3d()
        if area is None:
            raise RuntimeError("no 3D viewport in this Blender")
        space = area.spaces.active
        rv3d = space.region_3d
        aspect = aspect or (region.width / max(region.height, 1) if region is not None else 16 / 9)
    if name.startswith("camera:"):
        cam = bpy.data.objects.get(name[7:])
        if cam is None or cam.type != "CAMERA":
            some = [o.name for o in bpy.data.objects if o.type == "CAMERA"][:5]
            raise ValueError(f"no camera object {name[7:]!r} (cameras: {some}{' ...' if len(some) == 5 else ''})")
        space.use_local_camera = True
        space.camera = cam
        rv3d.view_perspective = "CAMERA"
        rv3d.view_camera_zoom, rv3d.view_camera_offset = 0.0, (0.0, 0.0)
        return {"view": name, "camera": cam.name}
    objs = view_objects(name)
    if not objs:
        what = "detail objects: open a scene with focus points or paths" if name == "focus" else "visible objects"
        raise ValueError(f"view {name}: no {what}")
    bpy.context.view_layer.update()
    centre, dist = frame(objs, space.lens, aspect or 16 / 9)
    if rv3d.view_perspective == "CAMERA":
        rv3d.view_perspective = "PERSP"
    rv3d.view_location = centre
    rv3d.view_distance = dist
    return {"view": name, "objects": len(objs), "centre": [round(c, 3) for c in centre], "distance": round(dist, 3)}


def shot(path, view: str | None = None, area: bool = False) -> dict:  # noqa: A002 - view() is the function above
    """PNG of the whole Blender window (``area=True``: only the 3D view) after applying the named view."""
    info = globals()["view"](view) if view else None
    win, ar, reg = _view3d()
    if bpy.app.background or win is None:
        raise RuntimeError("screenshots need Blender's window; this Blender runs in the background")
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    with bpy.context.temp_override(window=win, area=ar, region=reg):
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)  # the new view is drawn before the capture
        if area:
            bpy.ops.screen.screenshot_area(filepath=str(path))
        else:
            bpy.ops.screen.screenshot(filepath=str(path))
    return {"path": str(path), "bytes": path.stat().st_size, "view": info}


# ------------------------------------------------------------------------------------------------ state
def state() -> dict:
    """What an agent needs to know without a screenshot: scene, panel message, estimate, plan, collections, view."""
    sc = bpy.context.scene
    out = {"blender": bpy.app.version_string, "file": bpy.data.filepath or None, "scene": sc.name,
           "bridge": {k: _S[k] for k in ("pid", "started")} if _S else None}
    s = getattr(sc, "gigasplat", None)
    if s is not None:
        out["gigasplat"] = {k: getattr(s, k) for k in ("scene_path", "scene_label", "workdir", "work_dir", "preset",
                                                       "message", "progress", "world_info", "plan_info",
                                                       "export_info", "journal_total")}
        if s.est_json:
            from gigasplat.studio.summary import summary_lines

            out["estimate"] = summary_lines(json.loads(s.est_json))
        mod = sys.modules.get("gigasplat_studio") or sys.modules.get("gigasplat.studio.addon")
        if mod is not None:
            out["config"] = mod.config()
    out["collections"] = [{"name": c.name, "objects": len(c.all_objects), "hidden": c.hide_viewport}
                          for c in bpy.data.collections]
    _, area, _ = _view3d()
    if area is not None:
        sp = area.spaces.active
        rv = sp.region_3d
        ui = next((r for r in area.regions if r.type == "UI"), None)
        out["view"] = {"perspective": rv.view_perspective, "location": [round(v, 3) for v in rv.view_location],
                       "distance": round(rv.view_distance, 3),
                       "camera": sp.camera.name if sp.use_local_camera and sp.camera else None,
                       "sidebar": sp.show_region_ui, "tab": getattr(ui, "active_panel_category", None)}
    return out
