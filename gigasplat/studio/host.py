"""Scene-file operations of the Studio panel, run by the venv Python (Blender's Python has no pydantic or PyYAML).

    python -X utf8 -m gigasplat.studio.host <op> <args.json>

prints one JSON line ``{"ok": true, "result": ...}`` (exit 0) or ``{"ok": false, "error": "..."}`` (exit 1).
Every write is validated by ``scene_from_dict`` (the CLI's loader) first, so the panel never leaves an invalid YAML.
Coordinates are the Atlas frame of the scene YAML (Y-up, metres); the add-on converts from Blender (Z-up).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import yaml

OPS = ("read", "new", "write_detail", "world")


def _header(text: str) -> str:
    """The comment lines at the top of a YAML file (kept when the panel rewrites it)."""
    out = []
    for line in text.splitlines():
        if line.startswith("#"):
            out.append(line)
        else:
            break
    return "\n".join(out) + ("\n" if out else "")


def slug(text: str, default: str = "scene") -> str:
    s = re.sub(r"[^a-z0-9-]+", "-", str(text).lower()).strip("-")[:64]
    return s or default


def _workdir(scene, work: Path) -> Path:
    return Path(work) / scene.project / scene.name


def read(path, work=None) -> dict:
    """What the panel shows: names, preset, display, primitives (Atlas frame), world files, presets."""
    from gigasplat.detail.presets import load_preset, preset_names
    from gigasplat.scene import load_scene

    path = Path(path).resolve()
    spec = load_scene(path)
    work = Path(work) if work else path.parent / "work"
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    presets = {}
    for n in preset_names():
        p = load_preset(n)
        presets[n] = {"description": p.description, "display": p.display, "gsd_min_mm": p.gsd_min_mm,
                      "gsd_max_mm": p.gsd_max_mm, "primitive": p.primitive.kind}
    return {"path": str(path), "name": spec.name, "project": spec.project, "preset": spec.preset,
            "display": spec.display, "uniform": spec.display == "uniform", "alpha": spec.alpha,
            "metres_per_unit": spec.metres_per_unit, "base_gsd_mm": spec.detail.base_gsd_mm,
            "primitives": [p.model_dump(mode="json") for p in spec.detail.primitives],
            "raw_primitives": (raw.get("detail") or {}).get("primitives") or [],
            "l0_source": spec.l0.source, "image": str(spec.inputs.image) if spec.inputs.image else None,
            "work": str(Path(work).resolve()), "workdir": str(_workdir(spec, Path(work).resolve())),
            "presets": presets}


def new(out, image=None, world=None, preset="hero-object", name=None, project=None, work=None) -> dict:
    """A new scene YAML from an image and an optional world PLY/SPZ (the L0); refuses to overwrite a file."""
    from gigasplat.scene import scene_from_dict

    out = Path(out).resolve()
    if out.suffix.lower() not in (".yaml", ".yml"):
        out = out.with_suffix(".yaml")
    if out.exists():
        raise ValueError(f"{out} exists already: open it, or choose another file name")
    if image is None and world is None:
        raise ValueError("a new scene needs an image, a world PLY/SPZ, or both")
    data: dict = {"schema_version": 1, "name": slug(name or out.stem), "project": slug(project or out.stem),
                  "preset": preset, "prompt": ""}
    if image:
        data["inputs"] = {"image": str(Path(image).resolve())}
    if world:
        w = Path(world).resolve()
        if w.suffix.lower() not in (".ply", ".spz"):
            raise ValueError(f"world must be .ply or .spz, got {w.name}")
        data["l0"] = {"source": "ply", "ply": str(w)}
    else:
        data["l0"] = {"source": "generate"}
    data["detail"] = {"primitives": []}
    scene_from_dict(data, base_dir=out.parent)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("# Created by Gigasplat Studio. Coordinates: Atlas frame (Y-up, metres).\n"
                   + yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return read(out, work)


def write_detail(path, primitives, preset=None, uniform=None, work=None) -> dict:
    """Replace ``detail.primitives`` (and optionally ``preset``, ``display: uniform``) in the scene YAML.

    ``uniform`` True writes ``display: uniform`` (same detail everywhere, drone flights); False drops the key, so
    the preset's display applies again. Nothing is written when validation fails."""
    from gigasplat.scene import scene_from_dict

    path = Path(path).resolve()
    text = path.read_text(encoding="utf-8")
    data = yaml.safe_load(text) or {}
    if preset:
        data["preset"] = preset
    if uniform is True:
        data["display"] = "uniform"
    elif uniform is False and data.get("display") == "uniform":
        data.pop("display")
    data.setdefault("detail", {})
    data["detail"]["primitives"] = list(primitives)
    scene_from_dict(data, base_dir=path.parent)
    new_text = _header(text) + yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    if new_text != text:
        path.write_text(new_text, encoding="utf-8")
    return read(path, work)


def world(path, which="l0", work=None) -> dict:
    """Splat files to show: ``master`` = the merged tiles of a run; ``l0`` = the L0 the planner uses (the run's L0,
    the plan's, the scene's PLY/SPZ, or the synthetic canal written once to ``<workdir>/studio/l0_synthetic.ply``)."""
    from gigasplat.scene import load_l0_splats, load_scene
    from gigasplat.workdir import WorkdirError, l0_ply

    path = Path(path).resolve()
    spec = load_scene(path)
    work = Path(work).resolve() if work else path.parent / "work"
    wd = _workdir(spec, work)
    if which == "master":
        tiles = sorted(str(p) for p in (wd / "master" / "tiles").glob("*.ply"))
        if not tiles:
            raise ValueError(f"no master tiles in {wd / 'master' / 'tiles'}: run the scene first")
        return {"files": tiles, "what": "master"}
    try:
        return {"files": [str(l0_ply(wd))], "what": "L0 (work folder)"}
    except WorkdirError:
        pass
    src = spec.l0.ply if spec.l0.source == "ply" else spec.inputs.scan
    if src is not None:
        return {"files": [str(src)], "what": f"L0 ({Path(src).suffix[1:].upper()})"}
    if spec.l0.source == "synthetic":
        out = wd / "studio" / "l0_synthetic.ply"
        if not out.is_file():
            from gigasplat.geometry.ply import write_ply

            out.parent.mkdir(parents=True, exist_ok=True)
            write_ply(out, load_l0_splats(spec))
        return {"files": [str(out)], "what": "L0 (synthetic canal)"}
    raise ValueError("no L0 yet: this scene generates its L0 from the image on the first run")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2 or argv[0] not in OPS:
        print(json.dumps({"ok": False, "error": f"usage: python -m gigasplat.studio.host {'|'.join(OPS)} <args.json>"}))
        return 2
    try:
        args = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        result = globals()[argv[0]](**args)
    except Exception as e:  # noqa: BLE001 - every error goes back to the panel as text
        msg = str(e).strip().splitlines()
        print(json.dumps({"ok": False, "error": f"{type(e).__name__}: " + " ".join(msg)[:2000]}))
        return 1
    print(json.dumps({"ok": True, "result": result}, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
