"""S5a (spec §5.2, Appendix C): every model is named like its OpenAPI schema, every field is a schema property, every
required property is a field; request models (and schemas with additionalProperties false) forbid extra keys; one
body per task validates against the OpenAPI request schema."""
import pytest

from gigasplat.api import convert
from gigasplat.api import models as M
from gigasplat.api.mock import component, schema_errors
from gigasplat.examples.synthetic_canal import input_camera
from gigasplat.jobs.prices import api_data, openapi

SCHEMAS = openapi()["components"]["schemas"]
APPENDIX_C = """CreateAssetRequest AssetCreate CreateAssetResponse CreateUploadUrlRequest CreateUploadUrlResponse
CompleteUploadRequest Asset CreateReadUrlResponse Images2PosedRGBDRequest FrameRGBAsset Images2PosedRGBDResponse
Images2PosedRGBDPerImageResult LinearDepthBufferAsset AtlasComposePromptRequest AtlasComposePromptImageInput
AtlasComposePromptResponse AtlasGenerateRequest PosedRGBDAsset PinholeCamera CoordinateFrame PinholeCameraIntrinsics
AtlasGenerateModelParameters AtlasGenerateResponse PosedRGBAsset AtlasChiselRequest AtlasChiselTargetFrameAsset
MaskedLinearDepthBufferAsset AtlasChiselModelParameters AtlasChiselResponse PosedImages2SplatsRequest
OrientedBoundingBox PosedImages2SplatsResponse TaskAsset Operation OperationError WaitOperationRequest
ListedOperationsResponse""".split()


def test_every_appendix_c_schema_has_a_model():
    names = {m.__name__ for m in M.all_models()}
    assert set(APPENDIX_C) <= names, set(APPENDIX_C) - names


@pytest.mark.parametrize("model", M.all_models(), ids=lambda m: m.__name__)
def test_model_matches_schema(model):
    assert model.__name__ in SCHEMAS
    schema = SCHEMAS[model.__name__]
    fields, props = set(model.model_fields), set(schema.get("properties", {}))
    assert fields <= props, f"{model.__name__}: not schema properties: {sorted(fields - props)}"
    missing = set(schema.get("required", [])) - fields
    assert not missing, f"{model.__name__}: required schema properties without a field: {sorted(missing)}"
    if schema.get("additionalProperties") is False or model.__name__.endswith("Request") \
            or model.__name__ == "AssetCreate":
        assert model.model_config.get("extra") == "forbid"


def test_task_models_match_the_data_file():
    eps = api_data()["endpoints"]
    for task, (req, resp) in M.TASKS.items():
        assert eps[task]["request_schema"] == req.__name__
        assert eps[task]["response_schema"] == resp.__name__ + "Operation"


def _bodies() -> dict:
    a = M.TaskAsset(assetId="asset_1")
    cam = convert.camera_to_pinhole(input_camera())
    depth = M.LinearDepthBufferAsset(depthAsset=a)
    rgbd = M.PosedRGBDAsset(imageAsset=a, camera=cam, depth=depth)
    roi = M.OrientedBoundingBox(frame=M.CoordinateFrame(position=(1, 2, 3), quaternion=(0, 0, 0, 1)),
                                halfExtents=(1, 1, 1))
    return {
        "CreateAssetRequest": M.CreateAssetRequest(asset=M.AssetCreate(displayName="a.png")),
        "CreateUploadUrlRequest": M.CreateUploadUrlRequest(contentType="image/png", contentLength=10),
        "CompleteUploadRequest": M.CompleteUploadRequest(width=16, height=9),
        "WaitOperationRequest": M.WaitOperationRequest(),
        "Images2PosedRGBDRequest": M.Images2PosedRGBDRequest(frames=[M.FrameRGBAsset(imageAsset=a)],
                                                             targetResolution=(1280, 720)),
        "AtlasComposePromptRequest": M.AtlasComposePromptRequest(
            frames=[M.AtlasComposePromptImageInput(imageAsset=a)], prompt="canal", seed=1),
        "AtlasGenerateRequest": M.AtlasGenerateRequest(
            contextFrames=[rgbd], targetCameras=[cam, cam], prompt="p",
            modelParameters=M.AtlasGenerateModelParameters(seed=3)),
        "AtlasChiselRequest": M.AtlasChiselRequest(
            targetFrames=[M.AtlasChiselTargetFrameAsset(camera=cam, depth=M.MaskedLinearDepthBufferAsset(
                depthAsset=a, maskAsset=a))], prompt="p",
            contextFrames=[M.PosedRGBAsset(imageAsset=a, camera=cam)], styleReferenceImageAsset=a),
        "PosedImages2SplatsRequest": M.PosedImages2SplatsRequest(posedFrames=[rgbd, rgbd], refine=False,
                                                                 regionOfInterest=roi, prompt="p"),
    }


REQUESTS = ["AtlasChiselRequest", "AtlasComposePromptRequest", "AtlasGenerateRequest", "CompleteUploadRequest",
            "CreateAssetRequest", "CreateUploadUrlRequest", "Images2PosedRGBDRequest", "PosedImages2SplatsRequest",
            "WaitOperationRequest"]


@pytest.mark.parametrize("name", REQUESTS)
def test_request_bodies_validate_against_openapi(name):
    body = M.body(_bodies()[name])
    assert schema_errors(component(name), body) == []
    if name.startswith(("AtlasGenerate", "AtlasChisel", "Posed")):
        assert body["enhancePrompt"] is False
