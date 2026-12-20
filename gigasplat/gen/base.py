"""Generation strategies, shared part (spec §2 Strategies and L0 steps 1, 2, 4; Appendix C bodies).

A strategy turns one plan ``Request`` (``plan/batching.py``: target camera ids, context frame ids) into its Atlas body,
checks the body against the strategy limits locally (``LimitError``, nothing POSTed), runs it through the
write-ahead journal (``AtlasClient.run_task``: budget guard, ``Idempotency-Key``) and accepts every frame of a
succeeded operation into the session's ``FrameStore`` (response frame i = target i; images and depth downloaded, so
the journal keys hash file bytes, never account asset ids).

Context ids resolve as: an accepted frame → its image (+ depth) assets; ``render:<camera id>`` → an RGB + depth render
of level l−1 at that camera (numpy, uploaded with a valid-depth mask; U10); a planned frame that was never accepted
(its batch failed) → the render at its camera, or dropped when there is no level l−1 (L0); the price is recomputed
from the body as sent. A frame that comes back without
depth gets the depth of our level l−1 render (``depth_source = "numpy"``, spec long-rollout rule, used by every
strategy). Every body sends ``enhancePrompt: false`` and the composed prompt: ``compose`` runs one
``atlasComposePrompt`` per project and prompt (same body = same journal key, a second scene reuses the answer).
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from gigasplat.api import convert
from gigasplat.api import models as M
from gigasplat.api.assets import LocalAsset
from gigasplat.api.client import AtlasClient, TaskResult
from gigasplat.geometry.camera import Camera
from gigasplat.geometry.render import render_scaled, write_frame
from gigasplat.jobs.budget import BudgetGuard
from gigasplat.jobs.journal import Journal, TaskRequest
from gigasplat.jobs.prices import api_data
from gigasplat.plan.batching import INPUT_FRAME, Request, price_request, strategy_limits

ENHANCE_PROMPT = False  # every request sends enhancePrompt: false (the prompt is composed once, spec §2 L0 step 2)
RENDER_PREFIX = "render:"


class LimitError(ValueError):
    """A body breaks a strategy or API limit; refused locally, nothing is POSTed or journaled."""


class PreflightError(ValueError):
    """A request the API would reject (long-rollout geometry); refused locally, nothing is POSTed or journaled."""


class TaskFailed(RuntimeError):
    def __init__(self, line: dict):
        super().__init__(f"{line['task']} {line['request_id']}: {line['state']} ({line.get('error_code')})")
        self.line = line


@dataclass
class Frame:
    id: str
    camera: Camera
    image_asset: str | None
    depth_asset: str | None
    rgb_path: Path | None = None
    depth_path: Path | None = None
    mask_asset: str | None = None  # renders: 255 where the depth is valid
    source: str = "atlas"  # atlas | numpy (a render of level l−1)
    depth_source: str | None = None  # atlas | numpy (fallback render) | None (no depth)

    def to_json(self) -> dict:
        return {"id": self.id, "image_asset": self.image_asset, "depth_asset": self.depth_asset,
                "rgb_path": str(self.rgb_path) if self.rgb_path else None,
                "depth_path": str(self.depth_path) if self.depth_path else None, "source": self.source,
                "depth_source": self.depth_source}


class FrameStore:
    """Accepted frames by camera id, in acceptance order."""

    def __init__(self):
        self.frames: dict[str, Frame] = {}

    def add(self, frame: Frame) -> None:
        self.frames[frame.id] = frame

    def get(self, frame_id: str) -> Frame | None:
        return self.frames.get(frame_id)

    def __contains__(self, frame_id: str) -> bool:
        return frame_id in self.frames

    def __len__(self) -> int:
        return len(self.frames)

    def ids(self) -> list[str]:
        return list(self.frames)


def _image_suffix(head: bytes) -> str:
    if head.startswith(b"\x89PNG"):
        return ".png"
    if head.startswith(b"\xff\xd8"):
        return ".jpg"
    if head[:4] == b"RIFF":
        return ".webp"
    return ".img"


@dataclass
class Session:
    """One scene's run state for the strategies: client, journal, budget guard, prompt, accepted frames, renders."""

    client: AtlasClient
    journal: Journal
    guard: BudgetGuard
    project: str
    scene: str
    work: Path  # frames/, renders/, splats/ go below
    seed: int = 42
    prompt: str = ""
    previous: object = None  # Splats of level l−1 (render context, chisel depth, depth fallback)
    render_downscale: int = 1
    retry_failed: bool = False
    step_scope: str | None = None  # journal step scope: ``L0@<l0_hash>`` or ``<scene>@<scene_hash>`` (review M1)
    frames: FrameStore = field(default_factory=FrameStore)
    renders: dict = field(default_factory=dict)  # camera id -> Frame rendered from ``previous``
    centroid: tuple | None = None  # images2PosedRGBD centroidWorld

    def __post_init__(self):
        self.work = Path(self.work)

    # ---- journaled task ----

    def run(self, request_id: str, task: str, level: int, body: dict, *, n_targets: int = 1, n_context: int = 0,
            return_depth: bool = False, refine: bool = True) -> TaskResult:
        """Price the body as sent (spec §6), journal it and run it; returns the task result (failed lines too)."""
        priced = price_request(Request(request_id, task, level, targets=[{}] * n_targets, context=[None] * n_context,
                                       return_depth=return_depth), self.client.backend, refine=refine)
        req = TaskRequest(project=self.project, scene=self.scene, level=level, request_id=request_id, task=task,
                          body=body, credits_est=priced.credits_est, price_known=priced.price_known,
                          profile=self.client.profile, backend=self.client.backend,
                          asset_hashes=dict(self.client.asset_hashes),
                          step=f"{self.step_scope or self.scene}/L{level}/{request_id}")
        return self.client.run_task(self.journal, req, self.guard, retry_failed=self.retry_failed)

    def upload(self, path) -> str:
        return self.client.upload(LocalAsset.from_path(path))

    # ---- L0 steps 1 and 2 ----

    def pose_input(self, image_path) -> Frame:
        """images2PosedRGBD at ``default_resolution`` → the posed input frame ``L0-00000`` (camera, depth)."""
        aid = self.upload(image_path)
        body = M.body(M.Images2PosedRGBDRequest(frames=[M.FrameRGBAsset(imageAsset=M.TaskAsset(assetId=aid))],
                                                targetResolution=tuple(api_data()["limits"]["default_resolution"])))
        res = self.run("L0-I0000", "images2PosedRGBD", 0, body)
        if not res.succeeded:
            raise TaskFailed(res.line)
        r = res.response().frames[0]
        depth_path = self.client.download(r.depth.depthAsset, self.work / "frames" / "depth" / f"{INPUT_FRAME}.exr")
        frame = Frame(INPUT_FRAME, convert.pinhole_to_camera(r.camera, INPUT_FRAME, 0), aid,
                      r.depth.depthAsset.assetId, Path(image_path), depth_path, depth_source="atlas")
        self.frames.add(frame)
        self.centroid = tuple(r.centroidWorld)
        return frame

    def compose(self, image_asset: str, prompt: str) -> str:
        """atlasComposePrompt (image + scene prompt, no seed) → ``self.prompt``; one POST per project and prompt."""
        body = M.body(M.AtlasComposePromptRequest(
            frames=[M.AtlasComposePromptImageInput(imageAsset=M.TaskAsset(assetId=image_asset))], prompt=prompt or None))
        res = self.run("L0-P0000", "atlasComposePrompt", 0, body)
        if not res.succeeded:
            raise TaskFailed(res.line)
        self.prompt = res.response().enhancedPrompt
        return self.prompt

    # ---- frames ----

    def render_frame(self, camera: Camera) -> Frame:
        """RGB + depth (+ valid-depth mask) render of level l−1 at ``camera``, uploaded; cached per camera id."""
        if camera.id in self.renders:
            return self.renders[camera.id]
        if self.previous is None:
            raise ValueError(f"no level l−1 splats to render {camera.id}")
        rgb, depth = render_scaled(self.previous, camera, self.render_downscale)
        out = self.work / "renders"
        rf = write_frame(rgb, depth, out, camera.id, "numpy")
        mask_path = out / "mask" / f"{camera.id}.png"
        mask_path.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(np.where(np.isfinite(depth), 255, 0).astype(np.uint8), "L").save(mask_path)
        frame = Frame(camera.id, camera, self.upload(rf.rgb_path), self.upload(rf.depth_path), rf.rgb_path,
                      rf.depth_path, self.upload(mask_path), "numpy", "numpy")
        self.renders[camera.id] = frame
        return frame

    def resolve(self, ref: str, cameras: dict) -> Frame | None:
        """Accepted frame; ``render:<id>`` or a planned frame that was never accepted (its batch failed) → the render
        of level l−1 at that camera; None when there is nothing to render (L0 before any splats)."""
        if ref.startswith(RENDER_PREFIX):
            return self.render_frame(cameras[ref[len(RENDER_PREFIX):]])
        f = self.frames.get(ref)
        if f is None and self.previous is not None and ref in cameras:
            return self.render_frame(cameras[ref])
        return f

    def accept(self, req: Request, result: TaskResult, cameras: dict) -> list[Frame]:
        """Every frame of a succeeded generation: response frame i = target i; image and depth downloaded."""
        frames = result.response().frames or []
        ids = [t["camera_id"] for t in req.targets]
        if len(frames) != len(ids):
            raise ValueError(f"{req.id}: {len(frames)} frames for {len(ids)} targets")
        out = []
        for cid, fr in zip(ids, frames):
            cam = cameras[cid]
            tmp = self.client.download(fr.imageAsset, self.work / "frames" / "rgb" / f"{cid}.download")
            with open(tmp, "rb") as f:
                rgb_path = tmp.with_suffix(_image_suffix(f.read(8)))
            tmp.replace(rgb_path)
            if fr.depth is not None:
                depth_asset, depth_source = fr.depth.depthAsset.assetId, "atlas"
                depth_path = self.client.download(fr.depth.depthAsset, self.work / "frames" / "depth" / f"{cid}.exr")
            elif self.previous is not None:
                r = self.render_frame(cam)
                depth_asset, depth_path, depth_source = r.depth_asset, r.depth_path, "numpy"
            else:
                depth_asset = depth_path = depth_source = None
            frame = Frame(cid, cam, fr.imageAsset.assetId, depth_asset, rgb_path, depth_path, source="atlas",
                          depth_source=depth_source)
            self.frames.add(frame)
            out.append(frame)
        return out

    # ---- L0 step 4 and per-chunk recon ----

    def recon(self, request_id: str, level: int, frame_ids, *, roi: dict | None = None,
              refine: bool = True) -> Path | None:
        """posedImages2Splats on the accepted frames with depth among ``frame_ids`` → SPZ under ``splats/``."""
        frames = [f for f in (self.frames.get(i) for i in frame_ids) if f is not None and f.depth_asset]
        lo, hi = api_data()["limits"]["recon_frames_refined" if refine else "recon_frames_draft"]
        if not lo <= len(frames) <= hi:
            raise LimitError(f"{request_id}: {len(frames)} frames, {'refined' if refine else 'draft'} takes {lo}–{hi}")
        body = M.body(M.PosedImages2SplatsRequest(
            posedFrames=[posed_rgbd(f) for f in frames], refine=refine,
            regionOfInterest=None if roi is None else M.OrientedBoundingBox.model_validate(roi),
            prompt=self.prompt or None, enhancePrompt=ENHANCE_PROMPT))
        res = self.run(request_id, "posedImages2Splats", level, body, n_targets=len(frames), refine=refine)
        if not res.succeeded:
            return None
        r = res.response()
        if refine:
            if not r.refinedSplats:
                raise ValueError(f"{request_id}: no refinedSplats in the response")
            asset = r.refinedSplats[max(r.refinedSplats, key=lambda k: int(k) if k.isdigit() else -1)]
        else:
            asset = r.draftSplat
        return self.client.download(asset, self.work / "splats" / f"{request_id}.spz")


def posed_rgbd(f: Frame) -> M.PosedRGBDAsset:
    return M.PosedRGBDAsset(imageAsset=M.TaskAsset(assetId=f.image_asset), camera=convert.camera_to_pinhole(f.camera),
                            depth=M.LinearDepthBufferAsset(depthAsset=M.TaskAsset(assetId=f.depth_asset)))


def posed_rgb(f: Frame) -> M.PosedRGBAsset:
    depth = M.LinearDepthBufferAsset(depthAsset=M.TaskAsset(assetId=f.depth_asset)) if f.depth_asset else None
    return M.PosedRGBAsset(imageAsset=M.TaskAsset(assetId=f.image_asset), camera=convert.camera_to_pinhole(f.camera),
                           depth=depth)


def rgb_only(f: Frame) -> Frame:
    return dataclasses.replace(f, depth_asset=None, depth_path=None, depth_source=None)


def centre_count(pinholes: list[dict]) -> int:
    return len({tuple(round(float(x), 9) for x in p["extrinsics"]["position"]) for p in pinholes})


class Strategy:
    """One generation strategy: ``run_request`` = targets and context → preflight → body → limits → journal →
    accepted frames. ``run_level`` runs a level's requests in plan (Morton) order, one at a time."""

    name = ""
    task = ""

    def __init__(self):
        self.limits = strategy_limits(self.name)

    def prepare(self, session: Session) -> None:
        """Called before each request (restyle sets the style prompt)."""

    def context_frames(self, session: Session, req: Request, cameras: dict) -> list[Frame]:
        out = []
        for ref in req.context:
            f = session.resolve(ref, cameras)
            if f is not None:
                out.append(f)
        return out

    def preflight(self, targets: list[Camera], context: list[Frame]) -> None:
        """Local refusal of requests the API would reject; default none."""

    def body(self, session: Session, targets: list[Camera], context: list[Frame]) -> dict:
        raise NotImplementedError

    def check(self, body: dict) -> None:
        raise NotImplementedError

    def counts(self, body: dict) -> tuple[int, int]:
        raise NotImplementedError

    def run_request(self, session: Session, req: Request, cameras: dict) -> list[Frame]:
        self.prepare(session)
        targets = [cameras[t["camera_id"]] for t in req.targets]
        context = self.context_frames(session, req, cameras)
        self.preflight(targets, context)
        body = self.body(session, targets, context)
        self.check(body)
        n_t, n_c = self.counts(body)
        res = session.run(req.id, self.task, req.level, body, n_targets=n_t, n_context=n_c, return_depth=True)
        if not res.succeeded:
            return []
        return session.accept(req, res, cameras)

    def run_level(self, session: Session, requests, cameras) -> list[Frame]:
        cams = cameras if isinstance(cameras, dict) else {c.id: c for c in cameras}
        out = []
        for req in requests:
            out += self.run_request(session, req, cams)
        return out
