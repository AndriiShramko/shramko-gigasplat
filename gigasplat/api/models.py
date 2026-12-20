"""Atlas request and response models (spec §5.2, Appendix C).

Every class is named exactly like its schema in ``gigasplat/data/atlas-openapi.json`` and every field is a schema
property with the schema's camelCase name (``tests/test_openapi_names.py`` checks both, and that every ``required``
property is a field). Request models and every schema with ``additionalProperties: false`` forbid extra keys; the
response-only schemas that allow extra keys in the OpenAPI ignore them, so a live answer with fields we do not read
still parses. Bodies are sent with ``body(model)`` (JSON mode, ``None`` left out). Assets are always ``TaskAsset``.
"""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class _Forbid(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Ignore(BaseModel):
    model_config = ConfigDict(extra="ignore")


def body(model: BaseModel) -> dict:
    """The JSON body of a request model: lists for tuples, unset optionals (``None``) omitted."""
    return model.model_dump(mode="json", exclude_none=True)


# ---- shared (additionalProperties: false in the OpenAPI) ----

class TaskAsset(_Forbid):
    assetId: Optional[str] = None
    url: Optional[str] = None
    base64: Optional[str] = None


class CoordinateFrame(_Forbid):
    position: tuple[float, float, float]
    quaternion: tuple[float, float, float, float]  # x y z w
    coordinateSystem: Literal["rub", "rdf"] = "rub"


class PinholeCameraIntrinsics(_Forbid):
    fx: float
    fy: float
    cx: float
    cy: float
    width: int
    height: int


class PinholeCamera(_Forbid):
    extrinsics: CoordinateFrame  # camera-to-world pose
    intrinsics: PinholeCameraIntrinsics


class LinearDepthBufferAsset(_Forbid):
    depthAsset: TaskAsset  # EXR, linear depth in world units
    confidenceAsset: Optional[TaskAsset] = None


class MaskedLinearDepthBufferAsset(_Forbid):
    depthAsset: TaskAsset
    maskAsset: Optional[TaskAsset] = None
    confidenceAsset: Optional[TaskAsset] = None


class PosedRGBDAsset(_Forbid):
    imageAsset: TaskAsset
    camera: PinholeCamera
    depth: LinearDepthBufferAsset
    maskAsset: Optional[TaskAsset] = None


class PosedRGBAsset(_Forbid):
    imageAsset: TaskAsset
    camera: PinholeCamera
    depth: Optional[LinearDepthBufferAsset] = None
    maskAsset: Optional[TaskAsset] = None


class OrientedBoundingBox(_Forbid):
    frame: CoordinateFrame
    halfExtents: tuple[float, float, float]


# ---- assets ----

class AssetCreate(_Forbid):
    displayName: Optional[str] = Field(None, max_length=256)


class CreateAssetRequest(_Forbid):
    asset: AssetCreate


class CreateAssetResponse(_Ignore):
    id: str
    displayName: Optional[str] = None
    mimeType: str
    state: Optional[str] = None


class CreateUploadUrlRequest(_Forbid):
    contentType: str
    contentLength: int = Field(ge=0, le=1_073_741_824)


class CreateUploadUrlResponse(_Ignore):
    uploadUrl: str
    method: str
    expiresAt: str
    headers: dict[str, str] = Field(default_factory=dict)


class CompleteUploadRequest(_Forbid):
    width: Optional[int] = None
    height: Optional[int] = None


class Asset(_Ignore):
    id: str
    displayName: Optional[str] = None
    mimeType: str
    state: Optional[str] = None


class CreateReadUrlResponse(_Ignore):
    readUrl: str
    expiresAt: str


# ---- images2PosedRGBD ----

class FrameRGBAsset(_Forbid):
    imageAsset: TaskAsset


class Images2PosedRGBDRequest(_Forbid):
    frames: list[FrameRGBAsset] = Field(min_length=1, max_length=64)
    targetResolution: Optional[tuple[int, int]] = None  # [width, height]
    canonicalizeToFirstFrame: bool = False
    refinePoses: bool = False


class Images2PosedRGBDPerImageResult(_Forbid):
    imageAsset: TaskAsset
    camera: PinholeCamera
    depth: LinearDepthBufferAsset
    centroidWorld: tuple[float, float, float]
    maskAsset: Optional[TaskAsset] = None


class Images2PosedRGBDResponse(_Ignore):
    frames: list[Images2PosedRGBDPerImageResult]


# ---- atlasComposePrompt ----

class AtlasComposePromptImageInput(_Forbid):
    imageAsset: TaskAsset


class AtlasComposePromptRequest(_Forbid):
    frames: list[AtlasComposePromptImageInput] = Field(min_length=1, max_length=32)
    prompt: Optional[str] = None
    seed: Optional[int] = None


class AtlasComposePromptCaptionFrame(_Forbid):
    caption: str


class AtlasComposePromptResponse(_Ignore):
    enhancedPrompt: str
    frames: list[AtlasComposePromptCaptionFrame] = Field(default_factory=list)


# ---- atlasGenerate ----

class AtlasGenerateModelParameters(_Forbid):
    seed: Optional[int] = None


class AtlasGenerateRequest(_Forbid):
    contextFrames: list[PosedRGBDAsset] = Field(min_length=1)
    targetCameras: list[PinholeCamera] = Field(min_length=1)
    prompt: Optional[str] = None
    enhancePrompt: bool = False
    returnDepth: bool = True
    modelParameters: AtlasGenerateModelParameters = Field(default_factory=AtlasGenerateModelParameters)


class AtlasGenerateResponse(_Ignore):
    frames: Optional[list[PosedRGBAsset]] = None
    promptUsed: Optional[str] = None


# ---- atlasChisel ----

class AtlasChiselTargetFrameAsset(_Forbid):
    camera: PinholeCamera
    depth: Optional[MaskedLinearDepthBufferAsset] = None
    imageAsset: Optional[TaskAsset] = None
    maskAsset: Optional[TaskAsset] = None


class AtlasChiselModelParameters(_Forbid):
    seed: Optional[int] = None


class AtlasChiselRequest(_Forbid):
    targetFrames: list[AtlasChiselTargetFrameAsset] = Field(min_length=1)
    prompt: str = Field(min_length=1)
    enhancePrompt: bool = False
    contextFrames: list[PosedRGBAsset] = Field(default_factory=list)
    styleReferenceImageAsset: Optional[TaskAsset] = None
    returnDepth: bool = True
    modelParameters: AtlasChiselModelParameters = Field(default_factory=AtlasChiselModelParameters)


class AtlasChiselResponse(_Ignore):
    frames: Optional[list[PosedRGBAsset]] = None
    promptUsed: Optional[str] = None


# ---- posedImages2Splats ----

class PosedImages2SplatsRequest(_Forbid):
    posedFrames: list[PosedRGBDAsset] = Field(min_length=2, max_length=512)
    refine: bool = True  # hidden schema field; false = draft (billed as a draft)
    regionOfInterest: Optional[OrientedBoundingBox] = None
    prompt: Optional[str] = None
    enhancePrompt: bool = False


class PosedImages2SplatsResponse(_Ignore):
    refinedSplats: dict[str, TaskAsset] = Field(default_factory=dict)  # "<splat count>" -> SPZ
    draftSplat: Optional[TaskAsset] = None


# ---- operations ----

class WaitOperationRequest(_Forbid):
    timeoutSecs: int = Field(30, ge=1)


class OperationError(_Ignore):
    code: Optional[int] = None
    message: Optional[str] = None


class Operation(_Ignore):
    id: str
    ownerId: str
    done: bool
    name: str
    error: Optional[OperationError] = None
    response: Optional[dict[str, Any]] = None
    metadata: Optional[dict[str, Any]] = None


class ListedOperationsResponse(_Ignore):
    operations: list[dict[str, Any]]


# task name -> (request model, response model)
TASKS: dict[str, tuple[type[BaseModel], type[BaseModel]]] = {
    "images2PosedRGBD": (Images2PosedRGBDRequest, Images2PosedRGBDResponse),
    "atlasComposePrompt": (AtlasComposePromptRequest, AtlasComposePromptResponse),
    "atlasGenerate": (AtlasGenerateRequest, AtlasGenerateResponse),
    "atlasChisel": (AtlasChiselRequest, AtlasChiselResponse),
    "posedImages2Splats": (PosedImages2SplatsRequest, PosedImages2SplatsResponse),
}

def all_models() -> list[type[BaseModel]]:
    """Every schema model of this module (for the name check)."""
    return [v for v in globals().values()
            if isinstance(v, type) and issubclass(v, BaseModel) and v not in (_Forbid, _Ignore)
            and v.__module__ == __name__]
