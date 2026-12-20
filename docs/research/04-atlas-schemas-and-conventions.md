# Atlas API: schemas and conventions (sourced)

Checked 2026-12-20. Base `https://api.atlas.worldlabs.ai/api/v2`, header `WLT-Api-Key`.
Labels: VERIFIED = doc/spec text, INFERRED = derived from types/examples, UNKNOWN = not published.

## 0. Machine-readable spec (found)

- OpenAPI 3.1 JSON, 84 schemas, title "Atlas Developer API" v2.0.0, served WITHOUT a key:
  `https://api.atlas.worldlabs.ai/api/v2/openapi.json` (HTTP 200, 133,680 bytes, fetched 2026-12-20).
- Saved verbatim: `docs/research/atlas-openapi.json`. All field names below come from it.
  `docs.atlas.worldlabs.ai/openapi.json` and `/api-reference/openapi.json` are 404.
- Doc index with `.md` twins of every page: `https://docs.atlas.worldlabs.ai/llms.txt`.
- Not read: `@worldlabsai/client` 0.8.0 types, `worldlabsai/skills` repo (GitHub API rate-limited), MCP server.
  The spec makes them redundant for field names; worked camera examples are in section 2.
- Spec marks some fields `x-wlt-docs-hidden` (still accepted): `refine`, `targetSplatCounts`, `debug`.
- Fields are camelCase; `coordinate_system` snake spelling is also accepted ("Both ... spellings are accepted").
- Task submit: `POST /tasks:<name>`, query `wait`, header `Idempotency-Key`; 201 or 422.

## 1. Schemas

### Common building blocks (spec `components.schemas`)
```json
TaskAsset         {"assetId": "asset_...", "url": "https://...", "base64": "..."}   // one of; response gives id+url
PinholeCamera     {"extrinsics": CoordinateFrame, "intrinsics": PinholeCameraIntrinsics}   // both required
PinholeCameraIntrinsics {"fx":0,"fy":0,"cx":0,"cy":0,"width":0,"height":0}  // pixels, all required, no distortion
CoordinateFrame   {"position":[x,y,z], "quaternion":[x,y,z,w], "coordinateSystem":"rub"|"rdf"}  // default "rub"
LinearDepthBufferAsset {"depthAsset": TaskAsset, "confidenceAsset": TaskAsset|null}
LogDepthBufferAsset    {"logDepthAsset": TaskAsset, "zMin": n, "zMax": n, "confidenceAsset": ...}
PosedRGBDAsset    {"imageAsset": TaskAsset, "camera": PinholeCamera, "depth": Linear|Log, "maskAsset": TaskAsset|null}
PosedRGBAsset     same, but "depth" optional
OrientedBoundingBox {"frame": CoordinateFrame, "halfExtents":[hx,hy,hz]}
```
- Pose naming VERIFIED: "`extrinsics` describe the camera-to-world pose" (cameras-and-posed-images.md). Field is `extrinsics`, not `pose`.
- `depth` type: `depthAsset` = "EXR of linear depth in world units" (spec LinearDepthBufferAsset). `logDepthAsset` = inverted log PNG, white = `zMin`, black = `zMax`.
- Mask: 8-bit grayscale PNG, value/255 = alpha, 1 = kept (spec PosedRGBDAsset.maskAsset).
- Asset ids appear as `asset_...` in task docs and `assets/your-image` in the camera guide. Use ids returned by the API.

### Asset upload flow (https://docs.atlas.worldlabs.ai/assets.md)
1. `POST /assets` body `{"asset":{"displayName":"room.png"}}` -> asset record with `id`, state CREATED. (Also: `{"asset":{"url":..}}` or `{"asset":{"base64":..}}` <10 MiB returns READY at once.)
2. `POST /assets/{id}:createUploadUrl` body `{"contentType":"image/png","contentLength":12345}` (<= 1 GiB) -> `{"uploadUrl","method","headers","expiresAt"}`.
3. `PUT` bytes to `uploadUrl` with returned `headers`; "Do not send `WLT-Api-Key`".
4. `POST /assets/{id}:completeUpload` body `{}` or `{"checksum":"crc32c:..","width":..,"height":..}` -> READY. Repeat is safe.
   VERIFIED. Multi-part typed assets: `type`+`parts[{role,contentType,contentLength,metadata}]`, then `:createUploadUrls`.

### images2PosedRGBD (https://docs.atlas.worldlabs.ai/images-to-posed-images.md)
Request: `{"frames":[{"imageAsset":TaskAsset}], "targetResolution":[1280,720]|null, "canonicalizeToFirstFrame":false, "refinePoses":false, "base64Outputs":false}`.
1 to 64 frames; a frame with camera/depth/mask is rejected. Sizes: 1280x720, 720x1280, 960x720, 528x704.
Response: `{"frames":[{"imageAsset","maskAsset","camera":PinholeCamera,"depth":LinearDepthBufferAsset,"centroidWorld":[x,y,z]}], "poseRefinementAccepted":bool|null}`.
Returned camera intrinsics describe the DEPTH grid, "not necessarily the intrinsics of `imageAsset`" unless `targetResolution` is set.

### atlasComposePrompt (https://docs.atlas.worldlabs.ai/compose-prompt.md)
Request: `{"frames":[{"imageAsset":TaskAsset} | {"caption":"<json string>"}], "prompt":"..."|null, "seed":42, "maxCharacters":4500}`; 1-32 frames, `maxCharacters` 249-4500.
Response: `{"enhancedPrompt":"...", "frames":[{caption per input, in order}]}`. Pass `enhancedPrompt` unchanged as atlasGenerate `prompt` with `enhancePrompt:false`.

### atlasGenerate (https://docs.atlas.worldlabs.ai/atlas-generate.md)
```json
{"contextFrames":[PosedRGBDAsset],  // >=1, depth REQUIRED, same width/height for all
 "targetCameras":[PinholeCamera],   // >=1, one size: 1280x720|960x720|528x704|720x1280
 "prompt":"scene description"|null, "enhancePrompt":true, "returnDepth":false,
 "modelParameters":{"seed":42,"numSteps":null}, "webhookUrl":null,
 "purgeContentOnOperationCompletion":null, "base64Outputs":false}
```
Response: `{"frames":[PosedRGBAsset in target order; depth present iff returnDepth], "promptUsed":"..", "requestId":".."}`.
Frames JPEG; depth float32 EXR (half-float EXR if answered at submission). Example output with URL: atlas-generate.md "Example completed output".

### atlasChisel (https://docs.atlas.worldlabs.ai/depth-guided-generation.md, spec AtlasChiselRequest)
`{"targetFrames":[{"camera":PinholeCamera(1280x720),"imageAsset"?,"maskAsset"?,"depth"?:MaskedLogDepth|MaskedLinearDepth}] (1-1440), "prompt":"required", "contextFrames":[PosedRGBAsset], "styleReferenceImageAsset":TaskAsset|null, "enhancePrompt":true, "voxelSize":n|null, "voxelGridOrientation":"world"|"gauge", "returnDepth":false, "modelParameters":{...}}`.
`MaskedLinearDepth = {depthAsset, maskAsset, confidenceAsset}`; `MaskedLogDepth = {logDepthAsset, zMin, zMax, maskAsset, confidenceAsset}`.
Response: same shape as atlasGenerate (`frames`, `promptUsed`, `requestId`). `voxelSize` uses "normalized scene units, not input distance units".

### posedImages2Splats (https://docs.atlas.worldlabs.ai/posed-images-to-splats.md)
```json
{"posedFrames":[PosedRGBDAsset],        // 2-512 refined, 2-32 if refine=false; one grid for all frames
 "refine":true,                          // hidden field; false = draft
 "regionOfInterest": OrientedBoundingBox | [OrientedBoundingBox x1..16] | null,
 "prompt":null, "enhancePrompt":true,
 "targetSplatCounts":[int]|null,         // hidden, max 3
 "webhookUrl":null, "purgeContentOnOperationCompletion":null}
```
Response: `{"refinedSplats":{"2000000":TaskAsset(.spz)}, "draftSplat":TaskAsset|null}` (draft: `refinedSplats` empty).
Depth in `posedFrames` may be only linear EXR (`depth.depthAsset`) per the guide.
ROI frame: `frame` has its own `coordinateSystem`; "the coordinate system the box is expressed in" (spec). `halfExtents` "in metres", "along the box's own axes", axis-aligned = identity quaternion. World frame = the cameras' world frame (INFERRED; spec does not say outright).

### Operations (https://docs.atlas.worldlabs.ai/operations.md)
- Get: `GET /operations/{id}` -> `{"id","ownerId","name","done","metadata","error":{code,message,details}|null,"expiresAtSecs","createdAtSecs","response"}`. `done:true` + `error` null = success.
- Wait: `POST /operations/{id}:wait` body `{"timeoutSecs":30}` (server cap 30 s; "can still be running"). `?wait=true` on submit: LB closes at 60 s (504).
- Cancel: `POST /operations/{id}:cancel` body `{"requestId":"<=36 chars","reason":"<=256"}`; "best-effort", keep polling.
All VERIFIED.

## 2. Camera convention
- Pose is camera-to-world: VERIFIED. "The pose is **camera-to-world**, not a view or world-to-camera transform." (cameras-and-posed-images.md)
- Quaternion order XYZW, unit length: VERIFIED (same page; spec "XYZW quaternion").
- `rub` = right, up, back, camera looks along -Z (OpenGL/Three.js/Blender camera); `rdf` = right, down, forward, looks along +Z (OpenCV): VERIFIED.
- Does the flag flip world axes? VERIFIED NO: it names "local camera axes" only. "Do not change only the string to convert a pose: the orientation basis must be converted too." World frame is separate: "Atlas's RUB world is Y-up" and "Blender is Z-up", so convert world poses (VERIFIED). Up axis = +Y (VERIFIED for RUB worlds). Whether an RDF-posed request is interpreted in a Y-up or Y-down world: UNKNOWN (docs only say all poses share one world frame; images2PosedRGBD output is "gravity-levelled", axis not stated, INFERRED Y-up: the atlasGenerate example output is `rub` at y = 1.6).
- Worked examples (URL cameras-and-posed-images.md): RDF camera at `[0,1.6,4]`, quaternion `[0,0,0,1]`, `coordinateSystem:"rdf"`, 1920x1080, fx=fy=1200, cx=960, cy=540. Turning 30 degrees right in a Y-up RUB world = quaternion `[0, -0.2588, 0, 0.9659]`. Doc advises: "Check the sign with one generated view".
- Editor camera: `fx = fy = height / (2 * tan(verticalFov / 2))`, `cx = width/2`, `cy = height/2`; HFOV `2*atan(width/(2*fx))` (80 deg for 1280 and fx 762).
- Intrinsics: pixels, origin top-left, +x right, +y down. Resize rule: `fx'=sx*fx`, `cx'=sx*cx - x0` after crop. Extra camera fields (distortion) -> HTTP 422.
- Unprojection (RUB): `((u-cx)/fx*z, -(v-cy)/fy*z, -z)` in camera axes. RDF analog (INFERRED): `((u-cx)/fx*z, (v-cy)/fy*z, z)`.

## 3. Depth
- Z-depth, not ray distance: VERIFIED. "distance along the camera's viewing axis, not along the ray through that pixel".
- Format: linear EXR in world units. images2PosedRGBD stores half-float (rel. error ~5e-4), atlasGenerate float32 (half if inline at submission, values >65504 become inf). Confidence = 8-bit PNG, value/255. Missing pixels `NaN`, confidence 0. Sky = 0/NaN/inf. VERIFIED.
- Three.js EXRLoader CPU rows are bottom-up: use `height-1-y`. VERIFIED.
- Alternative encoding (generate/chisel input): inverted log-depth PNG 8/16-bit with `zMin` (white) / `zMax` (black). VERIFIED.
- Scale rule: "If positions are measured in metres, registered linear depth is in metres." Units follow the camera positions. VERIFIED. Pure rotation (one camera centre) gives no scale and `returnDepth` is rejected (422).

## 4. Is images2PosedRGBD output metric?
UNKNOWN. Docs say only "world units" and that translated views are needed "when geometry or metric scale matters" (best-practices.md). No page states that estimated cameras are in metres. Treat as arbitrary-but-consistent scale; calibrate with a known distance. Only atlasTextToImage depth is called "metric single-view" in our earlier facts (not re-verified here).

## 5. Slot accounting
- atlasGenerate: no per-slot formula is published (UNKNOWN). Published: "with 8 context frames, about 1,500" targets, over limit -> 422 (atlas-generate.md); `returnDepth` in the same call needs <=11 context, <=32 targets, size not 720x1280; submission-time completion needs `wait=true`, `enhancePrompt:false`, <=16/<=16 (<=11/<=4 with `returnDepth`). Oversized requests "can still exceed the generation budget and be rejected". VERIFIED text, formula UNKNOWN.
- Beyond with-depth limits the documented route is automatic, not manual: "Other requests use a separate depth step" where context images and cameras anchor reconstruction (supplied context depth is NOT used), context aspect must equal target aspect, target principal point within 5% of centre, else 422. VERIFIED. No documented "run images2PosedRGBD on generated frames" route.
- atlasChisel (for comparison, VERIFIED depth-guided-generation.md): rollout budget 128 views per request; target with depth or image = 4 views, camera-only target = 1, context photo = 1; 32 depth targets = 128; larger request "is accepted, but its operation fails".

## 6. regionOfInterest and splat count
- Effect (spec text): "Oriented box to focus the reconstruction on ... Each box should enclose both the geometry of interest and the space it can be viewed from. The rest of the scene is still reconstructed from the frames." So it focuses, not crops/discards (VERIFIED). Whether it densifies the box is UNKNOWN; "focus" suggests more budget there (INFERRED). Up to 16 boxes.
- Splat count: spec says draft is "fit at 2,000,000 splats by default"; example output key `"2000000"` (posed-images-to-splats.md, "illustrative"). With refine the "recipe sets the one level it publishes". Per-run ~2M is therefore VERIFIED for draft, INFERRED for refined. `targetSplatCounts` is hidden and "accepted and ignored" with refinement.

## 7. Cost
- Splats: refined 5,000 credits ($5), draft 500 ($0.50), failed free (posed-images-to-splats.md). 1,000 credits = $1 (billing.md).
- atlasComposePrompt, `enhancePrompt`, atlasGenerate, atlasChisel, images2PosedRGBD: no price published. billing.md: "Prompt enhancement costs 20 credits ($0.02) a request" under "Studio tools" (web app), not stated for the API; rate card "can change ... shown in the platform". UNKNOWN for API.
