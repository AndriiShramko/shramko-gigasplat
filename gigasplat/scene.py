"""SceneSpec (spec Appendix A): preset YAML, then the scene YAML on top (dicts deep-merged, lists replaced), then
validation with pydantic 2, ``extra="forbid"`` everywhere. Relative paths resolve against the scene file's folder;
``${NAME}`` in a path is the environment variable NAME (unset = error)."""
from __future__ import annotations

import copy
import os
import re
from pathlib import Path
from typing import Annotated, Literal, Optional, Union

import yaml
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from gigasplat import units
from gigasplat.detail.presets import DISPLAY_ALPHA, Display, PRESET_DIR, load_preset
from gigasplat.jobs.prices import api_data

NAME = r"^[a-z0-9-]{1,64}$"
Vec3 = tuple[float, float, float]
ATLAS_BACKEND_ERROR = "use --backend atlas on the CLI"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _box_ok(lo, hi, what: str) -> None:
    if not all(a < b for a, b in zip(lo, hi)):
        raise ValueError(f"{what}: box_min_m {list(lo)} must be < box_max_m {list(hi)} on every axis")


class Inputs(_Strict):
    image: Optional[Path] = None
    scan: Optional[Path] = None
    style_image: Optional[Path] = None

    @model_validator(mode="after")
    def _suffixes(self) -> "Inputs":
        if self.scan is not None and self.scan.suffix.lower() not in (".ply", ".spz"):
            raise ValueError(f"inputs.scan must be .ply or .spz, got {self.scan.name}")
        if self.style_image is not None and self.style_image.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            raise ValueError(f"inputs.style_image must be PNG or JPEG, got {self.style_image.name}")
        return self


class L0(_Strict):
    source: Literal["generate", "synthetic", "ply"] = "generate"
    ply: Optional[Path] = None
    quality: Literal["draft", "refined"] = "draft"


class ScaleHint(_Strict):
    factor: Optional[float] = Field(None, gt=0)
    points: Optional[tuple[Vec3, Vec3]] = None
    length_m: Optional[float] = Field(None, gt=0)

    @model_validator(mode="after")
    def _check(self) -> "ScaleHint":
        if self.factor is not None and (self.points is not None or self.length_m is not None):
            raise ValueError("scale_hint.factor is exclusive with scale_hint.points/length_m")
        if (self.points is None) != (self.length_m is None):
            raise ValueError("scale_hint.points and scale_hint.length_m go together")
        if self.points is not None and self.points[0] == self.points[1]:
            raise ValueError("scale_hint.points must be distinct")
        return self

    @property
    def metres_per_unit(self) -> float:
        """Metres per world unit: factor, else from the two points, else 1.0 (UNVERIFIED U1)."""
        if self.factor is not None:
            return self.factor
        if self.points is not None:
            return units.factor_from_points(self.points[0], self.points[1], self.length_m)
        return 1.0


class _Prim(_Strict):
    name: str = Field(min_length=1)
    gsd_min_mm: float = Field(gt=0)
    gsd_max_mm: float = Field(gt=0)
    # lead S4c: a viewer zone keeps its fine detail only on samples visible from its eye-height probes;
    # None = by kind (path and point yes, volume no). A hero point that marks an object sets it false.
    viewer_zone: Optional[bool] = None

    @property
    def is_viewer_zone(self) -> bool:
        return self.kind in ("path", "point") if self.viewer_zone is None else bool(self.viewer_zone)

    @model_validator(mode="after")
    def _minmax(self):
        if self.gsd_min_mm > self.gsd_max_mm:
            raise ValueError(f"primitive {self.name}: gsd_min_mm {self.gsd_min_mm} > gsd_max_mm {self.gsd_max_mm}")
        return self


class PointPrim(_Prim):
    kind: Literal["point"]
    at_m: Vec3


class Tier(_Strict):
    side: Literal["left", "right", "both"]
    from_m: float = Field(ge=0)
    to_m: float
    gsd_min_mm: float = Field(gt=0)

    @model_validator(mode="after")
    def _range(self) -> "Tier":
        if not self.from_m < self.to_m:
            raise ValueError(f"tier: from_m {self.from_m} must be < to_m {self.to_m}")
        return self


class PathPrim(_Prim):
    kind: Literal["path"]
    points_m: list[Vec3] = Field(min_length=2)
    tiers: list[Tier] = []

    @model_validator(mode="after")
    def _tiers(self) -> "PathPrim":
        for t in self.tiers:
            if t.gsd_min_mm > self.gsd_max_mm:
                raise ValueError(f"path {self.name}: tier gsd_min_mm {t.gsd_min_mm} > gsd_max_mm {self.gsd_max_mm}")
        return self


class VolumePrim(_Prim):
    kind: Literal["volume"]
    box_min_m: Vec3
    box_max_m: Vec3

    @model_validator(mode="after")
    def _box(self) -> "VolumePrim":
        _box_ok(self.box_min_m, self.box_max_m, f"volume {self.name}")
        if self.viewer_zone:
            raise ValueError(f"volume {self.name}: only path and point primitives can be viewer zones")
        return self


Primitive = Annotated[Union[PointPrim, PathPrim, VolumePrim], Field(discriminator="kind")]


class Detail(_Strict):
    base_gsd_mm: float = Field(gt=0)
    primitives: list[Primitive] = []


class KeepOut(_Strict):
    box_min_m: Vec3
    box_max_m: Vec3

    @model_validator(mode="after")
    def _box(self) -> "KeepOut":
        _box_ok(self.box_min_m, self.box_max_m, "keep_out")
        return self


class CameraSpec(_Strict):
    hfov_deg: float = Field(60.0, ge=40, le=90)
    width: Optional[int] = None
    height: Optional[int] = None

    @model_validator(mode="after")
    def _size(self) -> "CameraSpec":
        limits = api_data()["limits"]
        w, h = limits["default_resolution"]
        self.width = w if self.width is None else self.width
        self.height = h if self.height is None else self.height
        if [self.width, self.height] not in limits["resolutions"]:
            raise ValueError(f"camera {self.width}x{self.height} not in data limits.resolutions {limits['resolutions']}")
        return self


class Plan(_Strict):
    overlap: float = Field(ge=0.1, le=0.9)
    min_views: int = Field(ge=1, le=8)
    side_angle_deg: float = Field(ge=0, le=45)
    max_levels: int = Field(6, ge=1, le=8)
    camera_y_range_m: Optional[tuple[float, float]] = None

    @model_validator(mode="after")
    def _range(self) -> "Plan":
        if self.camera_y_range_m is not None and not self.camera_y_range_m[0] < self.camera_y_range_m[1]:
            raise ValueError("plan.camera_y_range_m: min must be < max")
        return self


class Caps(_Strict):
    max_splats: Optional[int] = Field(None, gt=0)
    max_credits: Optional[int] = Field(None, gt=0)


class Viewer(_Strict):
    eye_height_m: float = Field(1.6, ge=0)  # viewer-zone probes sit this high above the zone (lead S4c)


class Recon(_Strict):
    # lead S4c: auto = draft for a chunk with ≤ the draft frame limit whose region a finer level refines again
    # (draft vs refined output quality UNVERIFIED until E2); the spec key ``chunk_quality`` is still accepted
    quality: Literal["refined", "draft", "auto"] = Field("refined",
                                                       validation_alias=AliasChoices("quality", "chunk_quality"))

    @property
    def chunk_quality(self) -> str:
        return self.quality


class Restyle(_Strict):
    send_rgb: bool = False
    style_prompt: str = ""


class Mock(_Strict):
    splats_per_run: int = Field(200000, gt=0)
    polls_until_done: int = Field(1, gt=0)
    density_per_m2: float = Field(20.0, gt=0)


class SceneSpec(_Strict):
    schema_version: Literal[1] = 1
    name: str = Field(pattern=NAME)
    project: str = Field(pattern=NAME)
    mode: Literal["enhance", "restyle"] = "enhance"
    inputs: Inputs = Inputs()
    prompt: str = Field("", max_length=4000)
    preset: str
    l0: L0 = L0()
    scale_hint: ScaleHint = ScaleHint()
    display: Display
    detail: Detail
    water_plane_y_m: Optional[float] = None
    keep_out: list[KeepOut] = []
    camera: CameraSpec = CameraSpec()
    plan: Plan
    caps: Caps = Caps()
    strategy: Literal["anchored-batches", "long-rollout", "chisel-depth"] = "anchored-batches"
    recon: Recon = Recon()
    viewer: Viewer = Viewer()
    restyle: Restyle = Restyle()
    backend: Literal["mock", "local"] = "mock"
    seed: int = Field(42, ge=0)
    mock: Mock = Mock()

    @field_validator("backend", mode="before")
    @classmethod
    def _no_atlas(cls, v):
        if v == "atlas":
            raise ValueError(ATLAS_BACKEND_ERROR)
        return v

    @field_validator("preset")
    @classmethod
    def _preset_exists(cls, v: str, info: ValidationInfo) -> str:
        d = Path((info.context or {}).get("presets_dir") or PRESET_DIR)
        if not (d / f"{v}.yaml").is_file():
            raise ValueError(f"preset {v!r} is not a file in {d}")
        return v

    @model_validator(mode="after")
    def _cross(self, info: ValidationInfo) -> "SceneSpec":
        base = (info.context or {}).get("base_dir")
        if base is not None:
            base = Path(base)
            for obj, key in ((self.inputs, "image"), (self.inputs, "scan"), (self.inputs, "style_image"),
                             (self.l0, "ply")):
                p = getattr(obj, key)
                if p is not None and not p.is_absolute():
                    setattr(obj, key, (base / p).resolve())
        names = [p.name for p in self.detail.primitives]
        if len(names) != len(set(names)):
            raise ValueError(f"detail.primitives names must be unique: {names}")
        for p in self.detail.primitives:
            if self.detail.base_gsd_mm < p.gsd_min_mm:
                raise ValueError(f"detail.base_gsd_mm {self.detail.base_gsd_mm} < gsd_min_mm of {p.name}")
        if self.l0.source == "generate" and self.inputs.image is None:
            raise ValueError("inputs.image is required when l0.source = generate")
        if self.l0.source == "ply" and (self.l0.ply is None or not Path(self.l0.ply).is_file()):
            raise ValueError(f"l0.source = ply needs an existing l0.ply, got {self.l0.ply}")
        if self.mode == "restyle":
            if self.inputs.scan is None:
                raise ValueError("mode restyle needs inputs.scan")
            if not self.restyle.style_prompt:
                raise ValueError("mode restyle needs restyle.style_prompt")
            self.strategy = "chisel-depth"  # restyle forces chisel (Appendix A)
        return self

    @property
    def metres_per_unit(self) -> float:
        return self.scale_hint.metres_per_unit

    @property
    def alpha(self) -> float:
        """Display angular resolution in rad per pixel (spec §4.2)."""
        return DISPLAY_ALPHA[self.display]

    @property
    def g_min_scene_mm(self) -> float:
        """Smallest GSD the field can take: base and every primitive or tier minimum."""
        lows = [self.detail.base_gsd_mm]
        for p in self.detail.primitives:
            lows += [p.gsd_min_mm] + [t.gsd_min_mm for t in getattr(p, "tiers", [])]
        return min(lows)


def deep_merge(base: dict, over: dict) -> dict:
    """``over`` on top of ``base``: dicts merge recursively, anything else (lists included) is replaced."""
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


ENV_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
PATH_KEYS = (("inputs", "image"), ("inputs", "scan"), ("inputs", "style_image"), ("l0", "ply"))


def expand_env(value: str, where: str) -> str:
    """``${NAME}`` in a scene path → the environment variable's value (E1: a public scene names a private file
    through a variable, so no user folder lands in git). An unset or empty variable is an error, never ''."""
    def sub(m: re.Match) -> str:
        v = os.environ.get(m.group(1), "")
        if not v:
            raise ValueError(f"{where}: environment variable {m.group(1)} is not set (the scene names its file "
                             f"through it; see the comment at the top of the scene YAML)")
        return v
    return ENV_REF.sub(sub, value)


def expand_paths(data: dict) -> dict:
    """Copy of the raw scene dict with ``${NAME}`` expanded in the path keys (``PATH_KEYS``)."""
    out = copy.deepcopy(data)
    for sect, key in PATH_KEYS:
        d = out.get(sect)
        if isinstance(d, dict) and isinstance(d.get(key), str):
            d[key] = expand_env(d[key], f"{sect}.{key}")
    return out


def scene_from_dict(data: dict, base_dir: Path | None = None, presets_dir: Path | None = None) -> SceneSpec:
    if not isinstance(data, dict) or "preset" not in data:
        raise ValueError("scene: 'preset' is required")
    data = expand_paths(data)
    preset = load_preset(str(data["preset"]), presets_dir)
    merged = deep_merge(preset.scene_defaults(), data)
    for prim in (merged.get("detail") or {}).get("primitives") or []:
        if isinstance(prim, dict):
            prim.setdefault("gsd_min_mm", preset.gsd_min_mm)
            prim.setdefault("gsd_max_mm", preset.gsd_max_mm)
    ctx = {"base_dir": base_dir, "presets_dir": presets_dir}
    return SceneSpec.model_validate(merged, context=ctx)


def load_scene(path, presets_dir: Path | None = None) -> SceneSpec:
    path = Path(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return scene_from_dict(data, base_dir=path.resolve().parent, presets_dir=presets_dir)


def load_l0_splats(scene: SceneSpec):
    """L0 splats when they exist without an API call: the synthetic canal (§4.1, density ``mock.density_per_m2``,
    seed 0), ``l0.ply``, or ``inputs.scan``; else None (a ``generate`` L0 needs the API first)."""
    if scene.l0.source == "synthetic":
        from gigasplat.examples.synthetic_canal import make_canal
        return make_canal(scene.mock.density_per_m2, seed=0)
    path = scene.l0.ply if scene.l0.source == "ply" else scene.inputs.scan
    if path is None:
        return None
    if Path(path).suffix.lower() == ".spz":
        from gigasplat.geometry.spz import read_spz
        return read_spz(path)
    from gigasplat.geometry.ply import read_ply
    return read_ply(path)
