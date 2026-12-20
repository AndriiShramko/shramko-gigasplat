"""``chisel-depth`` (spec §2): atlasChisel with ``returnDepth: true``, 1280×720 only. Each target carries a
``MaskedLinearDepthBufferAsset`` rendered from level l−1 (mask = valid depth, ``voxelSize`` omitted); context = ≤ 8
accepted frames as ``PosedRGBAsset`` (renders of level l−1 fill up). Slots: 4 per target with depth + 1 per context
frame ≤ 128, so ≤ 30 targets with 8 context frames."""
from __future__ import annotations

from gigasplat.api import convert
from gigasplat.api import models as M
from gigasplat.gen.base import ENHANCE_PROMPT, LimitError, Session, Strategy, posed_rgb
from gigasplat.jobs.prices import api_data
from gigasplat.plan.slots import chisel_max_slots, slots


class ChiselDepth(Strategy):
    name = "chisel-depth"
    task = "atlasChisel"

    def target_frame(self, session: Session, cam) -> M.AtlasChiselTargetFrameAsset:
        r = session.render_frame(cam)
        return M.AtlasChiselTargetFrameAsset(camera=convert.camera_to_pinhole(cam), depth=M.MaskedLinearDepthBufferAsset(
            depthAsset=M.TaskAsset(assetId=r.depth_asset), maskAsset=M.TaskAsset(assetId=r.mask_asset)))

    def prompt(self, session: Session) -> str:
        if not session.prompt:
            raise ValueError(f"{self.name}: atlasChisel needs a prompt (compose first or set the scene prompt)")
        return session.prompt

    def style_asset(self, session: Session) -> M.TaskAsset | None:
        return None

    def body(self, session: Session, targets, context) -> dict:
        return M.body(M.AtlasChiselRequest(
            targetFrames=[self.target_frame(session, c) for c in targets], prompt=self.prompt(session),
            enhancePrompt=ENHANCE_PROMPT, contextFrames=[posed_rgb(f) for f in context],
            styleReferenceImageAsset=self.style_asset(session), returnDepth=True,
            modelParameters=M.AtlasChiselModelParameters(seed=session.seed)))

    def counts(self, body: dict) -> tuple[int, int]:
        return len(body["targetFrames"]), len(body.get("contextFrames", []))

    def check_counts(self, n_t: int, n_c: int, with_data: int | None = None) -> None:
        with_data = n_t if with_data is None else with_data
        if n_t > self.limits.max_targets:
            raise LimitError(f"{self.name}: {n_t} targets > {self.limits.max_targets}")
        n = slots(self.task, targets=with_data, targets_camera_only=n_t - with_data, context=n_c).n
        if n > chisel_max_slots():
            raise LimitError(f"{self.name}: {n} slots > {chisel_max_slots()}")

    def preflight(self, targets, context) -> None:
        self.check_counts(len(targets), len(context))  # before the target depth renders

    def check(self, body: dict) -> None:
        n_t, n_c = self.counts(body)
        self.check_counts(n_t, n_c, sum(1 for t in body["targetFrames"] if t.get("depth") or t.get("imageAsset")))
        size = list(api_data()["limits"]["chisel_resolution"])
        for t in body["targetFrames"]:
            if [t["camera"]["intrinsics"]["width"], t["camera"]["intrinsics"]["height"]] != size:
                raise LimitError(f"{self.name}: only {size[0]}×{size[1]} targets")
