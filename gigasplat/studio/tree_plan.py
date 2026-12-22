"""«Пересчитать план» of the panel «Рост деревом» (growth_panel.py), without bpy so it is testable outside Blender:
``settings.json`` beside the tree <-> the panel's fields, the planner's command lines, and a job that runs ``plan`` and
then ``render`` as subprocesses (one at a time, under ``gigasplat.memguard`` 3 GB / 2 GB free) and reports progress
from their log. The panel polls the job from a modal timer, rebuilds the frusta after ``plan`` and fills the pictures
in after ``render``.

The planner is ``scripts/proto/growth_tree.py`` (worker A, contract v2: ``plan --settings <file> --out <dir>`` writes
``<dir>/tree.json``). ``GIGASPLAT_TREE_PLANNER`` points the button at another script with the same CLI, e.g.
the synthetic stub ``scripts/proto/growth_tree_show.py``.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PLANNER_ENV = "GIGASPLAT_TREE_PLANNER"
DEFAULTS = {"fov_schedule": [["photo", 1], [90, 1], [120, None]], "overlap": 0.5, "row_overlap": 0.2,
            "skip_known": 0.9, "max_depth": 3, "max_nodes": 15, "max_views": 160, "render_w": 480, "render_h": 270}
PHOTO_FOV_SHOWN = 60.0  # what the trunk field shows while «фото» is on (the photo's own FOV is the planner's)
STEP_RU = {"plan": "план", "render": "картинки"}


def settings_path(tree_json) -> Path:
    return Path(tree_json).parent / "settings.json"


def load(path, tree_json=None) -> dict:
    """Defaults, updated from the tree's ``"settings"`` (contract v2) and then from ``settings.json`` (the single
    source, D5) when they exist. The planner's own defaults of the S16d keys it knows (``WAIT_FIELDS``) come first,
    so a field shown live is also a key of the settings and the panel's fields round-trip."""
    s = json.loads(json.dumps(DEFAULTS))
    pd = planner_defaults()
    s.update({k: pd[k] for k in WAIT_FIELDS if k in pd})
    if tree_json and Path(tree_json).is_file():
        s.update(json.loads(Path(tree_json).read_text(encoding="utf-8")).get("settings") or {})
    if path and Path(path).is_file():
        s.update(json.loads(Path(path).read_text(encoding="utf-8")))
    return s


def save(path, settings: dict) -> Path:
    path = Path(path)
    path.write_text(json.dumps(settings, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def _num(x):
    x = float(x)
    return int(x) if x.is_integer() else x


NO_LIMIT_VIEWS = 1_000_000  # «Бюджет видов» 0 = no limit: the planner needs a positive cap
CREDITS_PER_VIEW = 40       # World Labs credits per generated view


def to_fields(s: dict) -> dict:
    """The panel's fields from settings: trunk (photo or FOV, levels), middle (FOV, levels), wide (all deeper
    levels). A schedule with more than three entries keeps its first two and its last (``extra`` says so)."""
    sch = [list(e) for e in s["fov_schedule"]]
    finite, last = sch[:-1], sch[-1]
    mv = int(s.get("max_views") or 0)
    f = dict(trunk_photo=True, trunk_fov=PHOTO_FOV_SHOWN, trunk_levels=0, mid_fov=90.0, mid_levels=0,
             wide_fov=120.0, overlap_pct=round(100 * float(s["overlap"])), skip_pct=round(100 * float(s["skip_known"])),
             max_depth=int(s["max_depth"]), max_nodes=int(s["max_nodes"]), extra=max(0, len(finite) - 2),
             max_views=0 if mv >= NO_LIMIT_VIEWS else mv)
    if finite:
        fov, n = finite[0]
        f.update(trunk_photo=fov == "photo", trunk_fov=PHOTO_FOV_SHOWN if fov == "photo" else float(fov),
                 trunk_levels=int(n))
    if len(finite) > 1:
        fov, n = finite[1]
        f.update(mid_fov=PHOTO_FOV_SHOWN if fov == "photo" else float(fov), mid_levels=int(n))
    f["wide_fov"] = PHOTO_FOV_SHOWN if last[0] == "photo" else float(last[0])
    pd = planner_defaults()
    for k in WAIT_FIELDS:
        f[k] = _tier_value(k, s.get(k, pd.get(k, TIER_FALLBACK[k])))
    return f


def from_fields(f: dict, base: dict | None = None) -> dict:
    """Settings from the fields (``base`` keeps the keys the panel does not show: row overlap, view cap, size)."""
    s = json.loads(json.dumps(base or DEFAULTS))
    sch = []
    if int(f["trunk_levels"]) > 0:
        sch.append(["photo" if f["trunk_photo"] else _num(f["trunk_fov"]), int(f["trunk_levels"])])
    if int(f["mid_levels"]) > 0:
        sch.append([_num(f["mid_fov"]), int(f["mid_levels"])])
    sch.append([_num(f["wide_fov"]), None])
    s.update(fov_schedule=sch, overlap=round(float(f["overlap_pct"]) / 100.0, 4),
             skip_known=round(float(f["skip_pct"]) / 100.0, 4), max_depth=int(f["max_depth"]),
             max_nodes=int(f["max_nodes"]))
    if "max_views" in f:  # «Бюджет видов»: 0 = no limit
        s["max_views"] = int(f["max_views"]) or NO_LIMIT_VIEWS
    for k in WAIT_FIELDS:  # only keys the planner knows (or the file already has): a grey field writes nothing
        if k in f and (planner_has(k) or k in s):
            s[k] = _tier_value(k, f[k])
    return s


# C4 «Высота (ярусы)»: S16d H5 settings, shown under their own names. A key the planner's ``settings_defaults()``
# does not have yet is shown grey («ждёт планировщик») with TIER_FALLBACK and never written to settings.json.
TIER_FIELDS = ("tiers_up", "tier_dz_up", "tier_density_up", "tiers_down", "tier_dz_down", "tier_density_down", "ring_m")
# S16d H7, next to the photo row: «Узких кадров у ствола» (1 = the photo only), «Угол остальных у ствола»
TRUNK_FIELDS = ("trunk_narrow", "trunk_fill_fov")
# S16d H8–H10 in the plan box: «Камер в узле: мин / макс», «Усушка (убрать лишние)»
NODE_FIELDS = ("node_views_min", "node_views_max", "prune")
WAIT_FIELDS = TRUNK_FIELDS + NODE_FIELDS + TIER_FIELDS  # each grey until the planner's settings_defaults() has it
TIER_FALLBACK = {"tiers_up": 0, "tier_dz_up": 2.5, "tier_density_up": 0.5, "tiers_down": 0, "tier_dz_down": 2.5,
                 "tier_density_down": 0.5, "ring_m": 4.0, "trunk_narrow": 1, "trunk_fill_fov": 120.0,
                 "node_views_min": 1, "node_views_max": 12, "prune": False}
_INT_FIELDS = ("tiers_up", "tiers_down", "trunk_narrow", "node_views_min", "node_views_max")
_PD: dict = {}


def planner_defaults() -> dict:
    """The planner's ``gigasplat.plan.tree_plan.settings_defaults()`` (once per process; {} if it cannot import)."""
    if "d" not in _PD:
        try:
            from gigasplat.plan import tree_plan as P

            _PD["d"] = dict(P.settings_defaults())
        except Exception:  # noqa: BLE001 - no planner: every tier field waits for it
            _PD["d"] = {}
    return _PD["d"]


def planner_has(key: str) -> bool:
    return key in planner_defaults()


tier_available = planner_has


def _tier_value(key, x):
    return bool(x) if key == "prune" else int(x) if key in _INT_FIELDS else float(x)


def schedule_text(sch) -> str:
    """``photo:1,90:1,120:*`` (the planner's --fov-schedule notation)."""
    return ",".join(f"{fov}:{'*' if n is None else n}" for fov, n in sch)


def levels_line(levels) -> str:
    """«Видов: ствол 52, ветка 1 42, ветка 2 9 · пропущено 3» from [(level, generated, skipped)]."""
    if not levels:
        return "Видов: —"
    parts = [f"{'ствол' if lv == 0 else f'ветка {lv}'} {g}" for lv, g, _ in levels]
    skipped = sum(k for _, _, k in levels)
    return "Видов: " + ", ".join(parts) + (f" · пропущено {skipped}" if skipped else "")


def commands(settings_file, python=None, planner=None) -> list[tuple[str, list[str]]]:
    """[("plan", cmd), ("render", cmd)], each under the memory guard (3 GB, refuse below 2 GB free)."""
    py = python or os.environ.get("GIGASPLAT_PYTHON") or sys.executable
    script = planner or os.environ.get(PLANNER_ENV) or str(REPO / "scripts" / "proto" / "growth_tree.py")
    guard = [py, "-m", "gigasplat.memguard", "--limit-gb", "3", "--min-free-gb", "2", "--"]
    out = str(Path(settings_file).resolve().parent)
    # the planner's CLI (growth_tree_planner.add_commands): plan --settings F --out DIR; render --out DIR --force
    # (--force: a new plan reuses picture names, so old pictures must be redrawn)
    return [("plan", guard + [py, str(script), "plan", "--settings", str(settings_file), "--out", out]),
            ("render", guard + [py, str(script), "render", "--out", out, "--force"])]


class Job:
    """``plan`` then ``render``, one subprocess at a time, output appended to ``log``. ``poll()`` returns the step
    that just finished well (the panel rebuilds after "plan", fills pictures after "render"), then ``advance()``
    starts the next one. ``state``: idle, plan, render, done, error."""

    def __init__(self, settings_file, steps=None, log=None):
        self.settings = Path(settings_file).resolve()
        self.tree = self.settings.parent / "tree.json"
        self.steps = steps if steps is not None else commands(self.settings)
        self.log = Path(log) if log else self.settings.parent / "plan_job.log"
        self.i, self.proc, self.state, self.error = -1, None, "idle", None
        self.t0 = self.step_t0 = None
        self.times: dict = {}

    def start(self) -> "Job":
        self.t0 = time.time()
        self.log.write_text("", encoding="utf-8")
        self.advance()
        return self

    def advance(self) -> None:
        self.i += 1
        if self.i >= len(self.steps):
            self.state, self.proc = "done", None
            return
        name, cmd = self.steps[self.i]
        self.state, self.step_t0 = name, time.time()
        with open(self.log, "a", encoding="utf-8") as fh:
            fh.write(f"$ {name}: {' '.join(cmd)}\n")
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        env.pop("PYTHONHOME", None)  # started from Blender: its embedded Python must not leak into the venv's
        env.pop("PYTHONPATH", None)
        flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW: no console pops up over Blender
        with open(self.log, "ab") as fh:
            self.proc = subprocess.Popen(cmd, cwd=str(REPO), stdout=fh, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL, env=env, creationflags=flags)

    def poll(self) -> str | None:
        if self.proc is None or self.state not in STEP_RU:
            return None
        rc = self.proc.poll()
        if rc is None:
            return None
        name, self.proc = self.state, None
        self.times[name] = round(time.time() - self.step_t0, 1)
        if rc != 0:
            self.fail(f"{STEP_RU[name]}: выход {rc}. {self.tail(2)}")
            return None
        if name == "plan" and (not self.tree.is_file() or self.tree.stat().st_mtime < self.t0 - 1.0):
            self.fail(f"план не записал {self.tree} (планировщик пишет в другую папку?)")
            return None
        return name

    def fail(self, msg: str) -> None:
        self.cancel()
        self.state, self.error = "error", str(msg)[:600]

    def cancel(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.kill()
        self.proc = None

    @property
    def running(self) -> bool:
        return self.state in STEP_RU

    def tail(self, n=1) -> str:
        try:
            with open(self.log, "rb") as fh:
                fh.seek(0, 2)
                fh.seek(max(0, fh.tell() - 4096))
                lines = [ln.strip() for ln in fh.read().decode("utf-8", "replace").splitlines() if ln.strip()]
        except OSError:
            return ""
        return " | ".join(lines[-n:])[-240:]

    def progress(self) -> str:
        if self.running:
            return f"{STEP_RU[self.state]}: {time.time() - self.step_t0:.0f} с · {self.tail(1)}"
        if self.state == "done":
            return "готово: " + ", ".join(f"{STEP_RU[k]} {v:.0f} с" for k, v in self.times.items())
        return self.error or ""


# ------------------------------------------------------------------------- S16 live plan (tree.json v3 trees)
# «Пересчитать план» on a v3 tree: ``gigasplat.plan.tree_plan.plan`` in a background thread of the Blender process,
# the occupancy grid loaded once and kept (``cached_grid``), no subprocess. The panel debounces field changes by 1 s,
# polls ``LivePlan`` from a timer, and then rebuilds only the camera collections from the written tree.json.
_GRID: dict = {"path": None, "grid": None, "load_s": None}


def _proto_path():
    p = str(REPO / "scripts" / "proto")
    if p not in sys.path:
        sys.path.insert(0, p)


_V3: dict = {}


def is_v3(tree_json) -> bool:
    """tree.json is contract v3 (cached by path and mtime: the panel asks on every draw)."""
    try:
        p = Path(tree_json)
        key = (str(p), p.stat().st_mtime)
        if key not in _V3:
            _V3.clear()
            _V3[key] = json.loads(p.read_text(encoding="utf-8")).get("version") == 3
        return _V3[key]
    except (OSError, ValueError, TypeError):
        return False


def grid_file(tree_json, tree=None):
    _proto_path()
    import growth_tree_show as gts

    tree = tree if tree is not None else json.loads(Path(tree_json).read_text(encoding="utf-8"))
    return gts.find_grid(tree, tree_json)


def cached_grid(path):
    """The planner's grid, loaded once per path and kept for every later plan."""
    from gigasplat.plan import tree_plan as P

    if _GRID["path"] != str(path):
        _GRID.update(path=None, grid=None)
        t = time.perf_counter()
        _GRID.update(grid=P.load_grid(path), path=str(path), load_s=round(time.perf_counter() - t, 2))
    return _GRID["grid"]


def photo_pose(tree) -> dict | None:
    """The trunk's photo camera from a v3 tree (``photo.c2w`` in the corrected frame), as the planner CLI passes it
    (``growth_tree_s16.photo_pose_corrected``: position, heading of the view direction, the re-levelled pitch)."""
    from gigasplat.plan import tree_plan as P

    ph = tree.get("photo") or {}
    if not isinstance(ph, dict) or "c2w" not in ph:
        return None
    import numpy as np

    c2w = np.asarray(ph["c2w"], float)
    return {"position": c2w[:3, 3].tolist(), "heading": P.heading_of(-c2w[:3, 2]),
            "pitch": float(ph.get("pitch_relevelled", 0.0)), "hfov": float(ph.get("hfov", 60.0))}


def summary(tree) -> dict:
    """The panel's live numbers: nodes, views per level (generated, skipped), coverage, credits."""
    _proto_path()
    import growth_tree_show as gts

    from gigasplat.studio.tree_nav import tier_counts

    tree = dict(tree, views=list(tree["views"]))
    gts.drop_cut_views(tree)  # S16e: skipped views of budget-cut nodes are not in the tree's counts
    lv = gts.views_per_level(tree)
    n = int(tree["n_generated"])
    pruned = sum(bool(v.get("skipped")) and v.get("skip_reason") == "pruned" for v in tree["views"])
    return dict(nodes=len(tree["nodes"]), generated=n, skipped=sum(k for _, _, k in lv) - pruned, levels=lv,
                coverage=tree.get("coverage_total"), credits=CREDITS_PER_VIEW * n, stop=tree.get("stop_reason"),
                tiers=tier_counts(tree["nodes"]), pruned=pruned,
                relay=sum(bool(nd.get("relay")) for nd in tree["nodes"]))


def prune_line(s: dict) -> str | None:
    """«Видов до усушки 107 → после 103» when the plan pruned views (H10), else None."""
    if not s.get("pruned"):
        return None
    return f"Видов до усушки {s['generated'] + s['pruned']} → после {s['generated']}"


def summary_line(s: dict) -> str:
    cov = "—" if s.get("coverage") is None else f"{100 * float(s['coverage']):.1f} %"
    return (f"Узлов {s['nodes']} · видов {s['generated']} (пропущено {s['skipped']}) · покрытие {cov} · "
            f"кредиты {s['credits']}")


def levels_detail(levels, width: int = 6) -> list[str]:
    """«ур. 0: 39 / 13» per level (generated / skipped), a few per line."""
    cells = [f"{lv}: {g}/{k}" for lv, g, k in levels]
    return [" · ".join(cells[i:i + width]) for i in range(0, len(cells), width)]


class LivePlan:
    """One plan of a v3 tree in a background thread: ``tree_plan.plan(cached grid, settings, photo pose)``. The
    caller polls ``done``; ``write()`` (main thread) then writes tree.json (keeping the old tree's photo and grid,
    as the CLI does) and settings.json. ``error``: the reason (``UpAxisError`` text included) when it failed."""

    def __init__(self, tree_json, settings: dict):
        import threading

        self.tree_json = Path(tree_json).resolve()
        self.settings = dict(settings)
        self.old = json.loads(self.tree_json.read_text(encoding="utf-8"))
        self.tree = self.error = None
        self.t0 = self.t_end = None
        self.grid_s = self.plan_s = None
        self.thread = threading.Thread(target=self._run, name="gigasplat-live-plan", daemon=True)

    def start(self) -> "LivePlan":
        self.t0 = time.perf_counter()
        self.thread.start()
        return self

    def _run(self):
        from gigasplat.plan import tree_plan as P

        try:
            gf = grid_file(self.tree_json, self.old)
            if gf is None:
                raise FileNotFoundError(f"no occupancy grid for {self.tree_json} (grid key "
                                        f"{(self.old.get('grid') or {}).get('key')})")
            t = time.perf_counter()
            grid = cached_grid(gf)
            self.grid_s = round(time.perf_counter() - t, 2)
            t = time.perf_counter()
            tree = P.plan(grid, self.settings, photo_pose(self.old))
            self.plan_s = round(time.perf_counter() - t, 2)
            tree["photo"] = self.old.get("photo")
            tree["grid"] = dict(self.old.get("grid") or {}, path=str(gf))
            if self.old.get("ply"):
                tree["ply"] = self.old["ply"]
            self.tree = tree
        except P.UpAxisError as e:
            self.error = f"ось «вверх» не прошла проверку, план не построен: {e}"
        except Exception as e:  # noqa: BLE001 - shown in the panel, never a crash of the window
            self.error = f"{type(e).__name__}: {e}"
        self.t_end = time.perf_counter()

    @property
    def done(self) -> bool:
        return self.t_end is not None

    @property
    def seconds(self) -> float:
        return round((self.t_end or time.perf_counter()) - self.t0, 2) if self.t0 else 0.0

    def write(self) -> Path:
        tmp = self.tree_json.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.tree, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.tree_json)
        save(settings_path(self.tree_json), self.tree["settings"])
        return self.tree_json


def live_plan_blocking(tree_json, settings, timeout_s=600.0) -> LivePlan:
    """Run ``LivePlan`` to the end without Blender (tests, timing)."""
    lp = LivePlan(tree_json, settings).start()
    lp.thread.join(timeout_s)
    return lp


def run_blocking(job: Job, on_step=None, timeout_s=600.0) -> Job:
    """Drive ``job`` to the end without Blender (tests, scripts): ``on_step(name)`` after each finished step."""
    job.start()
    end = time.time() + timeout_s
    while job.running and time.time() < end:
        done = job.poll()
        if done:
            if on_step:
                on_step(done)
            job.advance()
        time.sleep(0.1)
    if job.running:
        job.fail(f"не закончилось за {timeout_s:.0f} с")
    return job
