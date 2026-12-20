"""Detail presets (spec §4.2): one YAML file per preset in ``gigasplat/presets/``, every key explicit.

A preset gives the scene its defaults: ``display``, ``mode``, ``detail.base_gsd_mm`` (= ``gsd_max_mm``), ``plan``
overlap / min_views / side_angle_deg, ``viewer.eye_height_m``, and the ``gsd_min_mm``/``gsd_max_mm`` of primitives that do not set them.
``primitive`` is guidance only (which primitive to place and at what height); scenes hold absolute coordinates.
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

PRESET_DIR = Path(__file__).resolve().parents[1] / "presets"

# α in rad per pixel by display (spec §4.2); the field grows by 1000·α mm per metre of distance.
DISPLAY_ALPHA = {"quest3": 0.00070, "hmd35": 0.00050, "monitor1080": 0.00083, "monitor4k": 0.00041, "uniform": 0.0}
Display = Literal["quest3", "hmd35", "monitor1080", "monitor4k", "uniform"]


class PrimitiveGuide(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["point", "path", "volume"]
    reference: Literal["object", "ground", "water", "room"]
    height_m: Optional[tuple[float, float]]  # [low, high] above the reference; null = on the object itself
    note: str


class PresetViewer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # lead S5a: 0 when the preset's path is drawn AT eye height (boat-ride, walkthrough), 1.6 when zones lie on the
    # ground or water; probes sit this high above the zone (detail/viewer.py), so no eye height is counted twice.
    eye_height_m: float = Field(ge=0)


class Preset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=r"^[a-z0-9-]{1,64}$")
    description: str
    display: Display
    mode: Literal["enhance", "restyle"]
    gsd_min_mm: float = Field(gt=0)
    gsd_max_mm: float = Field(gt=0)
    primitive: PrimitiveGuide
    overlap: float = Field(ge=0.1, le=0.9)
    min_views: int = Field(ge=1, le=8)
    side_angle_deg: float = Field(ge=0, le=45)
    viewer: PresetViewer

    @model_validator(mode="after")
    def _check(self) -> "Preset":
        if self.gsd_min_mm > self.gsd_max_mm:
            raise ValueError(f"preset {self.name}: gsd_min_mm {self.gsd_min_mm} > gsd_max_mm {self.gsd_max_mm}")
        return self

    def scene_defaults(self) -> dict:
        """The dict the scene YAML is deep-merged onto (Appendix A)."""
        return {"mode": self.mode, "display": self.display, "detail": {"base_gsd_mm": self.gsd_max_mm},
                "plan": {"overlap": self.overlap, "min_views": self.min_views, "side_angle_deg": self.side_angle_deg},
                "viewer": {"eye_height_m": self.viewer.eye_height_m}}


def preset_names(directory: Path | None = None) -> list[str]:
    return sorted(p.stem for p in Path(directory or PRESET_DIR).glob("*.yaml"))


def load_preset(name: str, directory: Path | None = None) -> Preset:
    d = Path(directory or PRESET_DIR)
    path = d / f"{name}.yaml"
    if not path.is_file():
        raise ValueError(f"unknown preset {name!r}; available: {', '.join(preset_names(d))}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    preset = Preset.model_validate(data)
    if preset.name != name:
        raise ValueError(f"preset file {path.name} declares name {preset.name!r}")
    return preset
