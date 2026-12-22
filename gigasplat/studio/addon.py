"""Gigasplat Studio: the Blender sidebar tab "Gigasplat" (View3D > Sidebar, key N).

Six panels: Scene, World, Detail, Plan, Run, Export. Long actions (estimate, plan, run, export) run the CLI command
of the same name (``python -m gigasplat ...``) as a background process; a timer reads its output into the panel, so
Blender's window never waits. Scene-file edits run ``python -m gigasplat.studio.host`` (validated by the CLI's scene
loader). Blender-side drawing reuses ``gigasplat.blender`` (``bl.py``, ``build_preview.add_plan_objects``) and the
numpy splat readers. Paid runs: only "Run on World Labs", which needs a profile, a budget, the "accept unknown prices"
box, a finished estimate and a confirmation, and then calls ``gigasplat run --backend atlas`` (D19, D25).

Configuration: ``GIGASPLAT_PYTHON`` (the venv Python that has Gigasplat installed) and ``GIGASPLAT_REPO``, set by
``gigasplat studio``; an installed copy (``gigasplat studio --install-addon``) reads them from the JSON file next to it.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty

bl_info = {
    "name": "Gigasplat Studio",
    "author": "Andrii Shramko",
    "version": (0, 1, 0),
    "blender": (5, 3, 0),
    "location": "3D Viewport > Sidebar (N) > Gigasplat",
    "description": "Set up, estimate, plan, run and export Shramko Gigasplat scenes by clicking",
    "category": "3D View",
}

DETAIL_COLL, WORLD_COLL, PLAN_COLL = "Gigasplat detail", "Gigasplat world", "Gigasplat plan"
POINTS_GROUP, POINTS_MAT, COLOUR_ATTR = "Gigasplat splat points", "Gigasplat splat colour", "gs_rgb"
SH_C0 = 0.28209479177387814
SPAWN = subprocess.Popen  # tests replace it to prove that no paid command is started
JOBS: list = []
_PRESET_ITEMS: list = []


# ------------------------------------------------------------------------------------------------ configuration
def _sidecar() -> dict:
    p = Path(__file__).with_suffix(".json")
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


def config() -> dict:
    cfg = _sidecar()
    repo = os.environ.get("GIGASPLAT_REPO") or cfg.get("repo") or str(Path(__file__).resolve().parents[2])
    venv = Path(repo) / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    python = os.environ.get("GIGASPLAT_PYTHON") or cfg.get("python") or (str(venv) if venv.is_file() else "python")
    return {"python": python, "repo": repo}


def ensure_repo() -> str:
    repo = config()["repo"]
    if repo not in sys.path:
        sys.path.insert(0, repo)
    return repo


def _no_window() -> dict:
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def gigasplat_cmd(*args) -> list[str]:
    return [config()["python"], "-X", "utf8", "-m", "gigasplat", *[str(a) for a in args]]


class HostError(RuntimeError):
    pass


def host_call(op: str, **kwargs) -> dict:
    """One scene-file operation in the venv Python (about 1 s); raises ``HostError`` with its message."""
    fd, tmp = tempfile.mkstemp(prefix="gigasplat-host-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(kwargs, f)
    try:
        proc = subprocess.run([config()["python"], "-X", "utf8", "-m", "gigasplat.studio.host", op, tmp],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                              cwd=ensure_repo(), **_no_window())
    finally:
        os.unlink(tmp)
    lines = [ln for ln in proc.stdout.strip().splitlines() if ln.startswith("{")]
    if not lines:
        raise HostError(f"gigasplat host {op} gave no answer (exit {proc.returncode}): {proc.stderr.strip()[-400:]}")
    ans = json.loads(lines[-1])
    if not ans.get("ok"):
        raise HostError(ans.get("error", "unknown error"))
    return ans["result"]


# ------------------------------------------------------------------------------------------------ background jobs
class Job:
    """A CLI command in a background process; stdout kept whole, stderr lines are the progress."""

    def __init__(self, kind: str, cmd: list[str], scene_name: str, on_done=None, cwd=None):
        self.kind, self.cmd, self.scene_name, self.on_done = kind, cmd, scene_name, on_done
        self.out: list[str] = []
        self.err: list[str] = []
        self.t0 = time.time()
        self.finished = False
        self.returncode = None
        self.proc = SPAWN(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True,
                          encoding="utf-8", errors="replace", cwd=cwd or ensure_repo(), **_no_window())
        self.threads = [threading.Thread(target=self._read, args=(s, buf), daemon=True)
                        for s, buf in ((self.proc.stdout, self.out), (self.proc.stderr, self.err)) if s is not None]
        for t in self.threads:
            t.start()

    @staticmethod
    def _read(stream, buf):
        for line in stream:
            buf.append(line.rstrip("\n"))

    @property
    def stdout(self) -> str:
        return "\n".join(self.out)

    def progress(self) -> str:
        last = (self.err or self.out or ["started"])[-1]
        return f"{self.kind}: {last[:90]} ({time.time() - self.t0:.0f} s)"

    def poll(self) -> bool:
        if self.finished:
            return True
        if self.proc.poll() is None:
            return False
        for t in self.threads:
            t.join(timeout=5)
        self.finished, self.returncode = True, self.proc.returncode
        s = _settings_of(self.scene_name)
        if s is not None:
            s.progress = f"{self.kind}: done in {time.time() - self.t0:.0f} s (exit {self.returncode})"
        if self.on_done is not None:
            try:
                self.on_done(self)
            except Exception as e:  # noqa: BLE001 - shown in the panel, never raised into Blender's timer
                if s is not None:
                    s.message = f"{self.kind}: {type(e).__name__}: {e}"[:400]
        return True

    def stop(self) -> None:
        if not self.finished and self.proc.poll() is None:
            self.proc.terminate()


def busy() -> Job | None:
    return next((j for j in JOBS if not j.finished), None)


def start_job(kind: str, cmd: list[str], context, on_done=None) -> Job:
    job = Job(kind, cmd, context.scene.name, on_done)
    JOBS.append(job)
    context.scene.gigasplat.progress = job.progress()
    return job


def poll_jobs() -> bool:
    """Poll every job once; True while one is still running."""
    for j in list(JOBS):
        if j.poll():
            JOBS.remove(j)
        else:
            s = _settings_of(j.scene_name)
            if s is not None:
                s.progress = j.progress()
    return bool(JOBS)


def wait_all(timeout_s: float = 900.0) -> None:
    """Background Blender has no timers: tests and scripts call this to finish the jobs."""
    t0 = time.time()
    while poll_jobs():
        if time.time() - t0 > timeout_s:
            raise TimeoutError("gigasplat jobs still running")
        time.sleep(0.2)


def _tick():
    running = poll_jobs()
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()
    return 0.5 if running else 1.0


def _settings_of(scene_name: str):
    sc = bpy.data.scenes.get(scene_name)
    return sc.gigasplat if sc is not None else None


# ------------------------------------------------------------------------------------------------ geometry helpers
def _axes():
    ensure_repo()
    from gigasplat.blender import axes

    return axes


def _collection(name: str, clear: bool = False):
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(coll)
    if clear:
        _clear_collection(coll)
    return coll


def _clear_collection(coll) -> None:
    for child in list(coll.children):
        _clear_collection(child)
        bpy.data.collections.remove(child)
    for o in list(coll.objects):
        bpy.data.objects.remove(o, do_unlink=True)


def _r(v, nd: int = 4) -> list[float]:
    return [round(float(x), nd) + 0.0 for x in v]


def canon(p: dict) -> dict:
    """One primitive in the form the panel writes (Atlas frame, 4 decimals, no empty keys)."""
    out = {"kind": p["kind"], "name": p["name"], "gsd_min_mm": float(p["gsd_min_mm"]), "gsd_max_mm": float(p["gsd_max_mm"])}
    if p.get("viewer_zone") is not None:
        out["viewer_zone"] = bool(p["viewer_zone"])
    if p["kind"] == "point":
        out["at_m"] = _r(p["at_m"])
    elif p["kind"] == "path":
        out["points_m"] = [_r(q) for q in p["points_m"]]
        out["tiers"] = [{"side": t["side"], "from_m": float(t["from_m"]), "to_m": float(t["to_m"]),
                         "gsd_min_mm": float(t["gsd_min_mm"])} for t in p.get("tiers") or []]
    else:
        out["box_min_m"], out["box_max_m"] = _r(p["box_min_m"]), _r(p["box_max_m"])
    return out


def build_detail_objects(primitives: list[dict]) -> None:
    """Scene primitives → editable objects: point = sphere empty, path = poly curve, volume = cube empty."""
    import numpy as np

    ax = _axes()
    coll = _collection(DETAIL_COLL, clear=True)
    for p in primitives:
        if p["kind"] == "point":
            obj = bpy.data.objects.new(p["name"], None)
            obj.empty_display_type, obj.empty_display_size = "SPHERE", 0.5
            obj.location = ax.to_blender(p["at_m"]).tolist()
        elif p["kind"] == "path":
            cu = bpy.data.curves.new(p["name"], "CURVE")
            cu.dimensions = "3D"
            sp = cu.splines.new("POLY")
            pts = ax.to_blender(np.asarray(p["points_m"], dtype=np.float64))
            sp.points.add(len(pts) - 1)
            for k, q in enumerate(pts):
                sp.points[k].co = (*q.tolist(), 1.0)
            cu.bevel_depth = 0.15
            obj = bpy.data.objects.new(p["name"], cu)
            obj["tiers"] = json.dumps(p.get("tiers") or [])
        else:
            lo, hi = np.asarray(p["box_min_m"], float), np.asarray(p["box_max_m"], float)
            obj = bpy.data.objects.new(p["name"], None)
            obj.empty_display_type, obj.empty_display_size = "CUBE", 1.0
            obj.location = ax.to_blender((lo + hi) / 2).tolist()
            h = (hi - lo) / 2
            obj.scale = (h[0], h[2], h[1])
        obj["gigasplat_kind"] = p["kind"]
        obj["gsd_min_mm"], obj["gsd_max_mm"] = float(p["gsd_min_mm"]), float(p["gsd_max_mm"])
        if p.get("viewer_zone") is not None:
            obj["viewer_zone"] = bool(p["viewer_zone"])
        coll.objects.link(obj)


def _curve_points(obj) -> list[list[float]]:
    sp = obj.data.splines[0]
    pts = [p.co for p in sp.bezier_points] if sp.type == "BEZIER" else [p.co for p in sp.points]
    return [list(obj.matrix_world @ c.to_3d()) if len(c) == 4 else list(obj.matrix_world @ c) for c in pts]


def collect_primitives() -> list[dict]:
    """Objects of the detail collection → scene primitives (Atlas frame), in outliner order."""
    import numpy as np

    ax = _axes()
    bpy.context.view_layer.update()  # matrix_world of objects created or moved by script
    coll = bpy.data.collections.get(DETAIL_COLL)
    out = []
    for obj in (coll.objects if coll else []):
        kind = obj.get("gigasplat_kind")
        if kind not in ("point", "path", "volume"):
            continue
        p = {"kind": kind, "name": obj.name, "gsd_min_mm": obj["gsd_min_mm"], "gsd_max_mm": obj["gsd_max_mm"],
             "viewer_zone": obj.get("viewer_zone")}
        if kind == "point":
            p["at_m"] = ax.from_blender(list(obj.matrix_world.translation))
        elif kind == "path":
            if obj.type != "CURVE" or not obj.data.splines:
                continue
            p["points_m"] = ax.from_blender(np.asarray(_curve_points(obj))).tolist()
            p["tiers"] = json.loads(obj.get("tiers", "[]"))
        else:
            c = ax.from_blender(list(obj.matrix_world.translation))
            s = [abs(x) * obj.empty_display_size for x in obj.matrix_world.to_scale()]
            h = np.array([s[0], s[2], s[1]])
            p["box_min_m"], p["box_max_m"] = (c - h).tolist(), (c + h).tolist()
        out.append(canon(p))
    return out


def _state(s) -> str:
    return json.dumps({"primitives": collect_primitives(), "preset": s.preset, "uniform": bool(s.uniform)},
                      sort_keys=True)


def apply_scene_info(context, info: dict, defaults: bool = True) -> None:
    """Show a scene the host read; ``defaults`` resets the focus fields to the preset's range (open, create)."""
    s = context.scene.gigasplat
    s.scene_path, s.work_dir = info["path"], s.work_dir or info["work"]
    s.workdir = str(Path(s.work_dir) / info["project"] / info["name"])
    s.scene_label = f"{info['name']} (project {info['project']}, L0 {info['l0_source']})"
    s.preset_loaded = info["preset"]
    s.preset = info["preset"]
    s.uniform = bool(info["uniform"])
    s.display = info["display"]
    s.alpha = float(info["alpha"])
    pr = info["presets"].get(info["preset"], {}) if defaults else {}
    s.focus_finest_mm = float(pr.get("gsd_min_mm", s.focus_finest_mm))
    s.focus_falloff_mm = float(pr.get("gsd_max_mm", s.focus_falloff_mm))
    s.path_finest_mm = float(pr.get("gsd_min_mm", s.path_finest_mm))
    build_detail_objects(info["primitives"])
    s.loaded_state = _state(s)


def load_scene_file(context, path, work=None) -> dict:
    s = context.scene.gigasplat
    if work:
        s.work_dir = str(Path(work).resolve())
    info = host_call("read", path=str(path), work=s.work_dir or None)
    apply_scene_info(context, info)
    s.message = f"Opened {Path(info['path']).name}"
    return info


def sync_yaml(context, force: bool = False) -> bool:
    """Write objects, preset and the uniform toggle back to the scene YAML when they changed; True if written."""
    s = context.scene.gigasplat
    if not s.scene_path:
        raise HostError("open or create a scene first")
    if not force and _state(s) == s.loaded_state:
        return False
    info = host_call("write_detail", path=s.scene_path, primitives=collect_primitives(), preset=s.preset,
                     uniform=bool(s.uniform), work=s.work_dir or None)
    apply_scene_info(context, info, defaults=False)
    return True


def _points_group():
    ng = bpy.data.node_groups.get(POINTS_GROUP)
    if ng is not None:
        return ng
    mat = bpy.data.materials.new(POINTS_MAT)
    nt = mat.node_tree
    nt.nodes.clear()
    at = nt.nodes.new("ShaderNodeAttribute")
    at.attribute_name, at.attribute_type = COLOUR_ATTR, "GEOMETRY"
    em, out = nt.nodes.new("ShaderNodeEmission"), nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(at.outputs["Color"], em.inputs["Color"])
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    ng = bpy.data.node_groups.new(POINTS_GROUP, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    gi, go = ng.nodes.new("NodeGroupInput"), ng.nodes.new("NodeGroupOutput")
    size = ng.nodes.new("ShaderNodeValue")  # one size for every world object (a 5.3.1 modifier input is no ID prop)
    size.name = size.label = "Point size"
    size.outputs[0].default_value = 0.03
    m2p = ng.nodes.new("GeometryNodeMeshToPoints")
    sm = ng.nodes.new("GeometryNodeSetMaterial")
    sm.inputs["Material"].default_value = mat
    ng.links.new(gi.outputs["Geometry"], m2p.inputs["Mesh"])
    ng.links.new(size.outputs[0], m2p.inputs["Radius"])
    ng.links.new(m2p.outputs["Points"], sm.inputs["Geometry"])
    ng.links.new(sm.outputs["Geometry"], go.inputs["Geometry"])
    return ng


def set_point_size(radius: float) -> None:
    ng = bpy.data.node_groups.get(POINTS_GROUP)
    if ng is not None:
        ng.nodes["Point size"].outputs[0].default_value = float(radius)


def splat_display(name: str, pos, f_dc, coll, radius: float):
    """A mesh of splat centres (Atlas frame, object matrix to Blender) with the colour attribute ``gs_rgb``
    (linear, from clip(0.5 + C0·f_dc)), turned into coloured points by the geometry-nodes group."""
    import numpy as np

    ax = _axes()
    pos = np.ascontiguousarray(pos, dtype=np.float32)
    rgb = np.clip(0.5 + SH_C0 * np.asarray(f_dc, dtype=np.float64), 0.0, 1.0)
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    rgba = np.ones((len(pos), 4), np.float32)
    rgba[:, :3] = lin
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(pos))
    me.vertices.foreach_set("co", pos.ravel())
    a = me.attributes.new(COLOUR_ATTR, "FLOAT_COLOR", "POINT")
    a.data.foreach_set("color", rgba.ravel())
    me.update()
    obj = bpy.data.objects.new(name, me)
    coll.objects.link(obj)
    from mathutils import Matrix

    obj.matrix_world = Matrix(ax.A4.tolist())
    mod = obj.modifiers.new("Gigasplat points", "NODES")
    mod.node_group = _points_group()
    set_point_size(radius)
    return obj


def read_splat_file(path):
    ensure_repo()
    if str(path).lower().endswith(".spz"):
        from gigasplat.geometry.spz import read_spz

        return read_spz(path)
    from gigasplat.geometry.ply import read_ply

    return read_ply(path)


def show_world(context, which: str) -> list:
    """Read the L0 or master splats with Gigasplat's own PLY/SPZ readers and show them as coloured points."""
    import numpy as np

    s = context.scene.gigasplat
    res = host_call("world", path=s.scene_path, which=which, work=s.work_dir or None)
    coll = _collection(WORLD_COLL, clear=True)
    objs, n = [], 0
    for f in res["files"]:
        sp = read_splat_file(f)
        keep = np.arange(len(sp.pos))
        if s.max_points and len(keep) > s.max_points:
            keep = np.random.default_rng(0).choice(len(keep), s.max_points, replace=False)
        objs.append(splat_display(f"world {Path(f).stem}", sp.pos[keep], sp.f_dc[keep], coll, s.point_size))
        n += len(keep)
    coll.hide_viewport = coll.hide_render = not s.show_world
    s.world_info = f"{res['what']}: {n:,} points in {len(objs)} object(s)"
    return objs


def _update_point_size(self, context):
    set_point_size(self.point_size)
    coll = bpy.data.collections.get(WORLD_COLL)
    for obj in (coll.objects if coll else []):
        obj.update_tag()


def _update_show_world(self, context):
    coll = bpy.data.collections.get(WORLD_COLL)
    if coll is not None:
        coll.hide_viewport = coll.hide_render = not self.show_world


def _frame_all(context) -> None:
    if bpy.app.background:
        return
    for area in context.screen.areas if context.screen else []:
        if area.type == "VIEW_3D":
            region = next((r for r in area.regions if r.type == "WINDOW"), None)
            with context.temp_override(area=area, region=region):
                bpy.ops.view3d.view_all()


def _preset_items(self, context):
    """Preset names from ``gigasplat/presets`` (the CLI's folder) with their one-line description."""
    _PRESET_ITEMS.clear()
    d = Path(ensure_repo()) / "gigasplat" / "presets"
    for p in sorted(d.glob("*.yaml")):
        desc = next((ln.split(":", 1)[1].strip() for ln in p.read_text(encoding="utf-8").splitlines()
                     if ln.startswith("description:")), p.stem)
        _PRESET_ITEMS.append((p.stem, p.stem, desc))
    return _PRESET_ITEMS


# ------------------------------------------------------------------------------------------------ settings
class GigasplatSettings(bpy.types.PropertyGroup):
    scene_path: StringProperty(name="Scene file", subtype="FILE_PATH", description="The scene YAML this panel edits")
    work_dir: StringProperty(name="Work folder", subtype="DIR_PATH",
                             description="Where plans, frames and results go (default: 'work' next to the scene)")
    workdir: StringProperty(name="Scene work folder", description="work/<project>/<scene>, filled when a scene opens")
    scene_label: StringProperty(name="Scene", description="Name and project of the open scene")
    image_path: StringProperty(name="Image", subtype="FILE_PATH",
                               description="Your photo (PNG or JPEG): World Labs builds the first world (L0) from it")
    world_path: StringProperty(name="World (optional)", subtype="FILE_PATH",
                               description="A Gaussian-splat world you already have (PLY or SPZ); used as L0 instead "
                                           "of generating one")
    new_path: StringProperty(name="Save as", subtype="FILE_PATH",
                             description="File name of the new scene YAML (an existing file is never overwritten)")
    preset_loaded: StringProperty(name="Preset in file", description="Preset written in the scene YAML")
    preset: EnumProperty(name="Preset", items=_preset_items,
                         description="Kind of scene: decides display, detail range and camera overlap")
    display: StringProperty(name="Display", description="Display the detail is planned for")
    alpha: FloatProperty(name="Angle per pixel", description="Display angle per pixel (rad), sets the detail falloff")
    uniform: BoolProperty(name="Uniform (drone)", default=False,
                          description="Same detail everywhere, not finer near the viewer (display: uniform); for "
                                      "drone flights")
    focus_finest_mm: FloatProperty(name="Finest (mm)", default=2.0, min=0.1, soft_max=200.0,
                                   description="Detail at the focus point, millimetres per pixel (smaller = sharper)")
    focus_falloff_mm: FloatProperty(name="Falloff to (mm)", default=50.0, min=0.1, soft_max=1000.0,
                                    description="Coarsest detail the point asks for: detail grows from Finest by the "
                                                "display's angle per metre up to this value")
    path_finest_mm: FloatProperty(name="Path finest (mm)", default=2.0, min=0.1, soft_max=200.0,
                                  description="Detail along the selected curve, millimetres per pixel")
    tier_left_mm: FloatProperty(name="Left side (mm)", default=0.0, min=0.0, soft_max=200.0,
                                description="Finest detail on the left of the path (0 = same as the path)")
    tier_right_mm: FloatProperty(name="Right side (mm)", default=0.0, min=0.0, soft_max=200.0,
                                 description="Finest detail on the right of the path (0 = same as the path)")
    world_which: EnumProperty(name="Show", items=[("l0", "L0", "The first world the planner uses"),
                                                  ("master", "Result", "The merged master tiles of a run")],
                              description="Which splats to show")
    point_size: FloatProperty(name="Point size", default=0.03, min=0.001, soft_max=1.0, update=_update_point_size,
                              description="Radius of each shown splat point, in metres")
    show_world: BoolProperty(name="Show world", default=True, update=_update_show_world,
                             description="Show or hide the world points")
    max_points: IntProperty(name="Max points", default=3_000_000, min=1000,
                            description="Show at most this many splats (a random subset beyond it)")
    world_info: StringProperty(name="World", description="What is shown")
    est_json: StringProperty(name="Estimate", description="Last estimate summary (JSON)")
    plan_info: StringProperty(name="Plan", description="Last plan summary")
    atlas_profile: StringProperty(name="Profile", description="Profile name in ~/.gigasplat/profiles.toml (one paid "
                                                                "World Labs key)")
    atlas_budget: FloatProperty(name="Budget (credits)", default=0.0, min=0.0,
                                description="Hard credit cap of this project and profile over every run; 0 = not set")
    accept_unknown_prices: BoolProperty(name="Accept unknown prices", default=False,
                                        description="Some World Labs prices are unpublished (≥ marks); tick to run "
                                                    "with the upper bound the estimate shows")
    progress: StringProperty(name="Progress", description="The running or last background command")
    journal_total: StringProperty(name="Journal", description="Total of the request journal (estimated credits)")
    export_info: StringProperty(name="Export", description="Last exported file")
    message: StringProperty(name="Message", description="Last message or error")
    loaded_state: StringProperty(name="Loaded", description="Detail as last read from or written to the YAML")


# ------------------------------------------------------------------------------------------------ operators
def _fail(op, s, msg: str):
    s.message = msg
    op.report({"ERROR"}, msg)
    return {"CANCELLED"}


class GIGASPLAT_OT_scene_open(bpy.types.Operator):
    bl_idname, bl_label = "gigasplat.scene_open", "Open scene"
    bl_description = "Open a scene YAML and show its detail points, paths and volumes"
    filepath: StringProperty(subtype="FILE_PATH", options={"SKIP_SAVE"})
    filter_glob: StringProperty(default="*.yaml;*.yml", options={"HIDDEN"})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        s = context.scene.gigasplat
        try:
            load_scene_file(context, self.filepath or s.scene_path)
        except HostError as e:
            return _fail(self, s, f"Open: {e}")
        return {"FINISHED"}


class GIGASPLAT_OT_scene_new(bpy.types.Operator):
    bl_idname, bl_label = "gigasplat.scene_new", "Create scene"
    bl_description = "Create a scene YAML from the image and the optional world, with the chosen preset"

    def execute(self, context):
        s = context.scene.gigasplat
        if not s.new_path:
            return _fail(self, s, "Create: choose 'Save as' first")
        try:
            info = host_call("new", out=bpy.path.abspath(s.new_path), image=bpy.path.abspath(s.image_path) or None,
                             world=bpy.path.abspath(s.world_path) or None, preset=s.preset, work=s.work_dir or None)
            apply_scene_info(context, info)
        except HostError as e:
            return _fail(self, s, f"Create: {e}")
        s.message = f"Created {Path(info['path']).name}"
        return {"FINISHED"}


class GIGASPLAT_OT_scene_save(bpy.types.Operator):
    bl_idname, bl_label = "gigasplat.scene_save", "Save to YAML"
    bl_description = "Write moved or new detail objects, the preset and the uniform toggle back to the scene YAML"

    def execute(self, context):
        s = context.scene.gigasplat
        try:
            wrote = sync_yaml(context, force=True)
        except HostError as e:
            return _fail(self, s, f"Save: {e}")
        s.message = "Saved" if wrote else "Nothing changed"
        return {"FINISHED"}


class GIGASPLAT_OT_world_show(bpy.types.Operator):
    bl_idname, bl_label = "gigasplat.world_show", "Show world"
    bl_description = "Load the L0 or the result as coloured points (the splat colours)"

    def execute(self, context):
        s = context.scene.gigasplat
        try:
            show_world(context, s.world_which)
        except (HostError, OSError, ValueError) as e:
            return _fail(self, s, f"World: {e}")
        _frame_all(context)
        return {"FINISHED"}


def _unique_name(base: str) -> str:
    names = {o.name for o in bpy.data.objects}
    k = 1
    while f"{base}-{k}" in names:
        k += 1
    return f"{base}-{k}"


class GIGASPLAT_OT_add_focus(bpy.types.Operator):
    bl_idname, bl_label = "gigasplat.add_focus", "Add focus point at 3D cursor"
    bl_description = "Put a detail point where the 3D cursor is (click on the world with Shift+right mouse first)"

    def execute(self, context):
        s = context.scene.gigasplat
        if not s.scene_path:
            return _fail(self, s, "Open or create a scene first")
        if s.focus_finest_mm > s.focus_falloff_mm:
            return _fail(self, s, "Finest must be ≤ Falloff to")
        name = _unique_name("focus")
        p = {"kind": "point", "name": name, "gsd_min_mm": s.focus_finest_mm, "gsd_max_mm": s.focus_falloff_mm,
             "viewer_zone": False, "at_m": _axes().from_blender(list(context.scene.cursor.location)).tolist()}
        prims = collect_primitives() + [canon(p)]
        build_detail_objects(prims)
        try:
            sync_yaml(context)
        except HostError as e:
            bpy.data.objects.remove(bpy.data.objects[name], do_unlink=True)
            return _fail(self, s, f"Focus point: {e}")
        s.message = f"Added {name}"
        return {"FINISHED"}


class GIGASPLAT_OT_path_from_curve(bpy.types.Operator):
    bl_idname, bl_label = "gigasplat.path_from_curve", "Path from selected curve"
    bl_description = "Make the selected curve a detail path (e.g. a boat ride or a walk), with optional side tiers"

    def execute(self, context):
        import numpy as np

        s = context.scene.gigasplat
        obj = context.active_object
        if obj is None or obj.type != "CURVE" or not obj.data.splines:
            return _fail(self, s, "Select a curve first (Add > Curve > Path, then move its points)")
        if not s.scene_path:
            return _fail(self, s, "Open or create a scene first")
        pts = _axes().from_blender(np.asarray(_curve_points(obj)))
        length = float(np.sum(np.linalg.norm(np.diff(pts, axis=0), axis=1)))
        tiers = [{"side": side, "from_m": 0.0, "to_m": math.ceil(length) + 1.0, "gsd_min_mm": mm}
                 for side, mm in (("left", s.tier_left_mm), ("right", s.tier_right_mm)) if mm > 0]
        obj["gigasplat_kind"], obj["tiers"] = "path", json.dumps(tiers)
        obj["gsd_min_mm"], obj["gsd_max_mm"] = s.path_finest_mm, max(s.focus_falloff_mm, s.path_finest_mm,
                                                                    *[t["gsd_min_mm"] for t in tiers])
        coll = _collection(DETAIL_COLL)
        if coll not in obj.users_collection:
            coll.objects.link(obj)
        try:
            sync_yaml(context)
        except HostError as e:
            del obj["gigasplat_kind"]
            return _fail(self, s, f"Path: {e}")
        s.message = f"Path {obj.name}: {length:,.0f} m, {len(tiers)} side tier(s)"
        return {"FINISHED"}


class _JobOp:
    def _start(self, context, kind, cmd, on_done):
        s = context.scene.gigasplat
        if busy():
            return _fail(self, s, f"Wait: {busy().kind} is still running")
        try:
            sync_yaml(context)
        except HostError as e:
            return _fail(self, s, f"{kind}: {e}")
        start_job(kind, cmd, context, on_done)
        return {"FINISHED"}


def _scene_of(job):
    return bpy.data.scenes[job.scene_name].gigasplat


def _estimate_done(job):
    s = _scene_of(job)
    ensure_repo()
    from gigasplat.studio.summary import estimate_summary

    try:
        est = json.loads(job.stdout)
    except ValueError:
        s.message = f"Estimate failed (exit {job.returncode}): {(job.err or [''])[-1]}"
        return
    s.est_json = json.dumps(estimate_summary(est))
    s.message = "Estimate ready (free, nothing sent)"


class GIGASPLAT_OT_estimate(_JobOp, bpy.types.Operator):
    bl_idname, bl_label = "gigasplat.estimate", "Estimate"
    bl_description = "Free: count cameras, requests, chunks, splats and credits (runs `gigasplat estimate`)"

    def execute(self, context):
        s = context.scene.gigasplat
        return self._start(context, "estimate", gigasplat_cmd("estimate", s.scene_path, "--json"), _estimate_done)


def _plan_done(job):
    s = _scene_of(job)
    if job.returncode != 0:
        s.message = f"Plan failed: {(job.err or [''])[-1]}"
        return
    ensure_repo()
    from gigasplat.blender import bl, build_preview

    args, info = build_preview.preview_args(s.workdir)
    parent = _collection(PLAN_COLL, clear=True)
    n_samples, n_cams = build_preview.add_plan_objects(bl, args, parent)
    s.plan_info = (", ".join(f"{k.split()[-1]} {len(v)}" for k, v in n_cams.items()) + f" cameras; {n_samples:,} "
                   f"heat-map points ({info['lo']:.1f}-{info['hi']:.1f} mm), {int(info['unc'].sum()):,} uncovered")
    s.message = "Plan ready: camera collections and the detail heat map"


class GIGASPLAT_OT_plan(_JobOp, bpy.types.Operator):
    bl_idname, bl_label = "gigasplat.plan", "Plan"
    bl_description = "Free: plan cameras per level and show them with the detail heat map (runs `gigasplat plan`)"

    def execute(self, context):
        s = context.scene.gigasplat
        return self._start(context, "plan", gigasplat_cmd("plan", s.scene_path, "--work", s.work_dir), _plan_done)


def _journal_done(job):
    ensure_repo()
    from gigasplat.studio.summary import journal_total

    _scene_of(job).journal_total = journal_total(job.stdout)


def _run_done(job):
    s = _scene_of(job)
    tail = [ln for ln in job.out + job.err if ln.strip()]
    s.message = (tail[-1] if tail else f"exit {job.returncode}")[:300]
    JOBS.append(Job("journal", gigasplat_cmd("journal", "--work", s.work_dir), job.scene_name, _journal_done))


class GIGASPLAT_OT_run_mock(_JobOp, bpy.types.Operator):
    bl_idname, bl_label = "gigasplat.run_mock", "Run (mock, free)"
    bl_description = "Free: run the whole pipeline on the built-in fake World Labs server (no network, no money)"

    def execute(self, context):
        s = context.scene.gigasplat
        return self._start(context, "run mock", gigasplat_cmd("run", s.scene_path, "--backend", "mock", "--work",
                                                              s.work_dir), _run_done)


def atlas_refusal(s) -> str | None:
    """Why a paid run may not start yet; None when every guard is satisfied."""
    if not s.scene_path:
        return "Open or create a scene first"
    if not s.atlas_profile.strip():
        return "Profile: type your profile name from ~/.gigasplat/profiles.toml"
    if not (math.isfinite(s.atlas_budget) and s.atlas_budget > 0):
        return "Budget: set a credit cap above 0"
    if not s.accept_unknown_prices:
        return "Tick 'Accept unknown prices': some World Labs prices are unpublished"
    if not s.est_json:
        return "Press Estimate first: a paid run shows its estimate before it asks"
    return None


def atlas_command(s) -> list[str]:
    return gigasplat_cmd("run", s.scene_path, "--backend", "atlas", "--profile", s.atlas_profile.strip(), "--budget",
                         repr(float(s.atlas_budget)), "--accept-unknown-prices", "--work", s.work_dir)


class GIGASPLAT_OT_run_atlas(_JobOp, bpy.types.Operator):
    bl_idname, bl_label = "gigasplat.run_atlas", "Run on World Labs (paid)"
    bl_description = "Paid: runs on World Labs with your profile and budget; shows the estimate and asks first"
    confirm: BoolProperty(name="Yes, spend up to the budget", default=False, options={"SKIP_SAVE"},
                          description="Confirm the paid run")

    def invoke(self, context, event):
        s = context.scene.gigasplat
        why = atlas_refusal(s)
        if why:
            return _fail(self, s, f"Run on World Labs refused: {why}")
        return context.window_manager.invoke_props_dialog(self, width=460, title="Run on World Labs: costs credits")

    def draw(self, context):
        s = context.scene.gigasplat
        ensure_repo()
        from gigasplat.studio.summary import summary_lines

        col = self.layout.column()
        col.label(text=f"Profile {s.atlas_profile}, budget {s.atlas_budget:,.0f} credits (all runs of the project)")
        for line in summary_lines(json.loads(s.est_json)):
            col.label(text=line)
        col.prop(self, "confirm")

    def execute(self, context):
        s = context.scene.gigasplat
        why = atlas_refusal(s) or (None if self.confirm else "not confirmed")
        if why:
            return _fail(self, s, f"Run on World Labs refused: {why}")
        return self._start(context, "run World Labs", atlas_command(s), _run_done)


def _export_done(job):
    s = _scene_of(job)
    lines = [ln for ln in job.out + job.err if ln.strip()]
    s.export_info = (lines[-1] if lines else f"exit {job.returncode}")[:300]


class GIGASPLAT_OT_export(_JobOp, bpy.types.Operator):
    bl_idname, bl_label = "gigasplat.export", "Export"
    bl_description = "Export the result (runs `gigasplat export`)"
    fmt: EnumProperty(name="Format", items=[("ply", "PLY", "One PLY (INRIA layout), all tiles"),
                                            ("spz", "SPZ", "Compressed splats (Niantic SPZ)"),
                                            ("sog", "SOG", "PlayCanvas SOG (needs npm ci)"),
                                            ("rad", "RAD", "Spark RAD with levels of detail (needs Spark build-lod)")])

    @classmethod
    def description(cls, context, props):
        return {"ply": "Export one PLY of the whole result", "spz": "Export a compressed SPZ",
                "sog": "Export SOG for web viewers (needs npm ci)",
                "rad": "Export RAD with levels of detail (needs Spark build-lod)"}.get(props.fmt, cls.bl_description)

    def execute(self, context):
        s = context.scene.gigasplat
        return self._start(context, f"export {self.fmt}", gigasplat_cmd("export", s.workdir, "--to", self.fmt),
                           _export_done)


class GIGASPLAT_OT_stop(bpy.types.Operator):
    bl_idname, bl_label = "gigasplat.stop", "Stop"
    bl_description = "Stop the running command (a run resumes from its journal next time, nothing is paid twice)"

    def execute(self, context):
        job = busy()
        if job:
            job.stop()
        return {"FINISHED"}


def _bridge():
    ensure_repo()
    from gigasplat.studio import bridge

    return bridge


class GIGASPLAT_OT_bridge_toggle(bpy.types.Operator):
    bl_idname, bl_label = "gigasplat.bridge_toggle", "Agent bridge"
    bl_description = ("Let an AI agent on this computer drive this Blender window with Python (gigasplat blender "
                      "exec / shot / state) instead of the mouse; click again to stop it")

    def execute(self, context):
        b, s = _bridge(), context.scene.gigasplat
        if b.session() is not None:
            b.stop()
            s.message = "Agent bridge stopped"
        else:
            work = bpy.path.abspath(s.work_dir) if s.work_dir else str(Path(config()["repo"]) / "work")
            s.message = f"Agent bridge on: {b.start(work)['folder']}"
        return {"FINISHED"}


# ------------------------------------------------------------------------------------------------ panels
class _Panel:
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Gigasplat"


class GIGASPLAT_PT_scene(_Panel, bpy.types.Panel):
    bl_idname, bl_label, bl_order = "GIGASPLAT_PT_scene", "1 Scene", 0

    def draw(self, context):
        s, lay = context.scene.gigasplat, self.layout
        col = lay.column(align=True)
        col.operator("gigasplat.scene_open", icon="FILE_FOLDER")
        if s.scene_path:
            col.label(text=s.scene_label, icon="SCENE_DATA")
        box = lay.box()
        box.label(text="New scene from a photo")
        box.prop(s, "image_path")
        box.prop(s, "world_path")
        box.prop(s, "preset")
        box.prop(s, "new_path")
        box.operator("gigasplat.scene_new", icon="ADD")
        lay.prop(s, "work_dir")
        lay.operator("gigasplat.scene_save", icon="FILE_TICK")
        if s.message:
            lay.label(text=s.message, icon="INFO")
        on = "gigasplat.studio.bridge" in sys.modules and sys.modules["gigasplat.studio.bridge"].session()
        lay.operator("gigasplat.bridge_toggle", text="Stop agent bridge" if on else "Start agent bridge",
                     icon="CONSOLE", depress=bool(on))


class GIGASPLAT_PT_world(_Panel, bpy.types.Panel):
    bl_idname, bl_label, bl_order = "GIGASPLAT_PT_world", "2 World", 1

    def draw(self, context):
        s, lay = context.scene.gigasplat, self.layout
        lay.prop(s, "world_which", expand=True)
        lay.operator("gigasplat.world_show", icon="POINTCLOUD_DATA")
        lay.prop(s, "point_size", slider=True)
        lay.prop(s, "show_world")
        if s.world_info:
            lay.label(text=s.world_info)


class GIGASPLAT_PT_detail(_Panel, bpy.types.Panel):
    bl_idname, bl_label, bl_order = "GIGASPLAT_PT_detail", "3 Detail", 2

    def draw(self, context):
        s, lay = context.scene.gigasplat, self.layout
        lay.prop(s, "preset")
        lay.prop(s, "uniform")
        box = lay.box()
        box.label(text="Focus point")
        row = box.row(align=True)
        row.prop(s, "focus_finest_mm")
        row.prop(s, "focus_falloff_mm")
        if s.alpha > 0 and s.focus_falloff_mm > s.focus_finest_mm:
            reach = (s.focus_falloff_mm - s.focus_finest_mm) / (1000.0 * s.alpha)
            box.label(text=f"Reaches Falloff-to at {reach:,.0f} m from the point")
        box.operator("gigasplat.add_focus", icon="PIVOT_CURSOR")
        box = lay.box()
        box.label(text="Path")
        box.prop(s, "path_finest_mm")
        row = box.row(align=True)
        row.prop(s, "tier_left_mm")
        row.prop(s, "tier_right_mm")
        box.operator("gigasplat.path_from_curve", icon="CURVE_PATH")
        coll = bpy.data.collections.get(DETAIL_COLL)
        n = len([o for o in coll.objects if o.get("gigasplat_kind")]) if coll else 0
        lay.label(text=f"{n} detail object(s); move them, then Save to YAML")
        lay.operator("gigasplat.scene_save", icon="FILE_TICK")


class GIGASPLAT_PT_plan(_Panel, bpy.types.Panel):
    bl_idname, bl_label, bl_order = "GIGASPLAT_PT_plan", "4 Plan", 3

    def draw(self, context):
        s, lay = context.scene.gigasplat, self.layout
        row = lay.row(align=True)
        row.operator("gigasplat.estimate", icon="INFO")
        row.operator("gigasplat.plan", icon="CAMERA_DATA")
        if s.est_json:
            ensure_repo()
            from gigasplat.studio.summary import summary_lines

            col = lay.column(align=True)
            for line in summary_lines(json.loads(s.est_json)):
                col.label(text=line)
        if s.plan_info:
            lay.label(text=s.plan_info)


class GIGASPLAT_PT_run(_Panel, bpy.types.Panel):
    bl_idname, bl_label, bl_order = "GIGASPLAT_PT_run", "5 Run", 4

    def draw(self, context):
        s, lay = context.scene.gigasplat, self.layout
        lay.operator("gigasplat.run_mock", icon="PLAY")
        box = lay.box()
        box.label(text="World Labs (paid)", icon="FUND")
        box.prop(s, "atlas_profile")
        box.prop(s, "atlas_budget")
        box.prop(s, "accept_unknown_prices")
        sub = box.column()
        sub.enabled = atlas_refusal(s) is None
        sub.operator("gigasplat.run_atlas", icon="ERROR")
        why = atlas_refusal(s)
        if why:
            box.label(text=why)
        if busy():
            lay.operator("gigasplat.stop", icon="CANCEL")
        if s.progress:
            lay.label(text=s.progress, icon="TIME")
        if s.journal_total:
            lay.label(text=f"Journal: {s.journal_total}")


class GIGASPLAT_PT_export(_Panel, bpy.types.Panel):
    bl_idname, bl_label, bl_order = "GIGASPLAT_PT_export", "6 Export", 5

    def draw(self, context):
        s, lay = context.scene.gigasplat, self.layout
        row = lay.row(align=True)
        for fmt in ("ply", "spz", "sog", "rad"):
            row.operator("gigasplat.export", text=fmt.upper()).fmt = fmt
        if s.export_info:
            lay.label(text=s.export_info)


CLASSES = (GigasplatSettings, GIGASPLAT_OT_scene_open, GIGASPLAT_OT_scene_new, GIGASPLAT_OT_scene_save,
           GIGASPLAT_OT_world_show, GIGASPLAT_OT_add_focus, GIGASPLAT_OT_path_from_curve, GIGASPLAT_OT_estimate,
           GIGASPLAT_OT_plan, GIGASPLAT_OT_run_mock, GIGASPLAT_OT_run_atlas, GIGASPLAT_OT_export, GIGASPLAT_OT_stop,
           GIGASPLAT_OT_bridge_toggle, GIGASPLAT_PT_scene, GIGASPLAT_PT_world, GIGASPLAT_PT_detail, GIGASPLAT_PT_plan, GIGASPLAT_PT_run,
           GIGASPLAT_PT_export)
PANELS = [c for c in CLASSES if issubclass(c, bpy.types.Panel)]


def _growth_panel():
    """The growth-tree panel (first in the tab, shown only in a growth tree.blend); None if it cannot load."""
    try:
        from gigasplat.studio import growth_panel
    except Exception as e:  # noqa: BLE001 - the Studio tab must load without it
        print(f"gigasplat studio: growth panel not loaded: {e}")
        return None
    return growth_panel


def register():
    ensure_repo()
    gp = _growth_panel()
    if gp is not None:
        gp.register()
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.gigasplat = PointerProperty(type=GigasplatSettings)
    if not bpy.app.background and not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    for job in list(JOBS):
        job.stop()
    if "gigasplat.studio.bridge" in sys.modules:
        sys.modules["gigasplat.studio.bridge"].stop()
    del bpy.types.Scene.gigasplat
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    if "gigasplat.studio.growth_panel" in sys.modules:
        sys.modules["gigasplat.studio.growth_panel"].unregister()
