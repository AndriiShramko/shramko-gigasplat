"""``master/manifest.json`` (spec §5 contracts) [A21, F10]: schema version 1, scene, frame, transform, units, tiles,
licence. ``transform`` maps internal (Atlas Y-up) coordinates to the export frame: identity for ``atlas``, the
Blender Z-up axes (``blender/axes.py``) for ``blender``. Licence of the outputs by backend and profile tier."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

SCHEMA_VERSION = 1
FRAMES = {"atlas": "atlas-yup", "blender": "blender-zup"}
CODE_LICENCE = "MIT"
OUTPUT_LICENCE = {
    "mock": "synthetic test data",
    "free": "World Labs ToS 2.3(a): World Labs owns outputs, non-commercial",
    "paid": "ToS 2.3(b): outputs owned by the customer",
    "local": "local reconstruction: no World Labs output",
}

_VEC3 = {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}
_ROW4 = {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}
SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "additionalProperties": False,
    "required": ["schema_version", "scene", "project", "frame", "transform", "units", "metres_per_unit",
                 "scale_unverified", "tiles", "licence", "backend"],
    "properties": {
        "schema_version": {"const": SCHEMA_VERSION},
        "scene": {"type": "string", "minLength": 1},
        "project": {"type": "string", "minLength": 1},
        "frame": {"enum": sorted(FRAMES.values())},
        "transform": {"type": "array", "items": _ROW4, "minItems": 4, "maxItems": 4},
        "units": {"const": "world"},
        "metres_per_unit": {"type": "number", "exclusiveMinimum": 0},
        "scale_unverified": {"type": "boolean"},
        "tiles": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["file", "chunk_id", "level", "bbox_min", "bbox_max", "count", "sh_degree", "sha256"],
            "properties": {
                "file": {"type": "string", "pattern": r"^tiles/L[0-9]+-C[0-9]{4}\.ply$"},
                "chunk_id": {"type": "string", "pattern": r"^L[0-9]+-C[0-9]{4}$"},
                "level": {"type": "integer", "minimum": 0},
                "bbox_min": _VEC3, "bbox_max": _VEC3,
                "count": {"type": "integer", "minimum": 1},
                "sh_degree": {"type": "integer", "minimum": 0, "maximum": 4},
                "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"}}}},
        "licence": {"type": "object", "additionalProperties": False, "required": ["code", "outputs"],
                    "properties": {"code": {"const": CODE_LICENCE}, "outputs": {"type": "string", "minLength": 1}}},
        "backend": {"enum": ["mock", "local", "atlas"]},
    },
}


def output_licence(backend: str, access_tier: str | None = None) -> str:
    if backend == "atlas":
        if access_tier not in ("free", "paid"):
            raise ValueError(f"atlas outputs need the profile tier free|paid, got {access_tier!r}")
        return OUTPUT_LICENCE[access_tier]
    return OUTPUT_LICENCE[backend]


def frame_transform(frame: str = "atlas") -> list[list[float]]:
    if frame == "atlas":
        return np.eye(4).tolist()
    if frame == "blender":
        from gigasplat.blender.axes import A4
        return np.asarray(A4, np.float64).tolist()
    raise ValueError(f"frame must be atlas or blender, got {frame!r}")


def build_manifest(scene, tiles, backend: str, access_tier: str | None = None, frame: str = "atlas") -> dict:
    """``tiles``: ``merge.master.TileStats`` (tiles with nothing kept are left out)."""
    return {
        "schema_version": SCHEMA_VERSION, "scene": scene.name, "project": scene.project, "frame": FRAMES[frame],
        "transform": frame_transform(frame), "units": "world", "metres_per_unit": float(scene.metres_per_unit),
        "scale_unverified": scene.scale_hint.factor is None and not scene.scale_hint.points,
        "tiles": [{"file": t.file, "chunk_id": t.chunk_id, "level": t.level, "bbox_min": t.bbox_min,
                   "bbox_max": t.bbox_max, "count": t.kept, "sh_degree": t.sh_degree, "sha256": t.sha256}
                  for t in tiles if t.file],
        "licence": {"code": CODE_LICENCE, "outputs": output_licence(backend, access_tier)},
        "backend": backend,  # a paid run refuses an input whose manifest names another backend (review B1)
    }


def validate(manifest: dict) -> None:
    from jsonschema import Draft202012Validator

    errors = sorted(Draft202012Validator(SCHEMA).iter_errors(manifest), key=lambda e: list(e.path))
    if errors:
        raise ValueError("manifest: " + "; ".join(f"{'/'.join(map(str, e.path))}: {e.message}" for e in errors[:5]))


def write_manifest(master_dir, manifest: dict) -> Path:
    validate(manifest)
    path = Path(master_dir) / "manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return path


def read_manifest(master_dir) -> dict:
    path = Path(master_dir) / "manifest.json"
    if not path.is_file():
        raise FileNotFoundError(f"{path} missing: run `gigasplat run <scene.yaml>` first")
    return json.loads(path.read_text(encoding="utf-8"))


def check_tiles(master_dir, manifest: dict) -> list[str]:
    """Tiles whose file is missing or whose sha256 differs from the manifest."""
    from gigasplat.merge.master import sha256_file

    bad = []
    for t in manifest["tiles"]:
        p = Path(master_dir) / t["file"]
        if not p.is_file() or sha256_file(p) != t["sha256"]:
            bad.append(t["file"])
    return bad
