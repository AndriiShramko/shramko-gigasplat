"""``anchored-batches`` (spec §2, default until E1): atlasGenerate with ``returnDepth: true``, ≤ 32 targets, context =
the posed input + ≤ 10 accepted frames nearest the batch centroid (renders of level l−1 fill up, U10), ≤ 11 in all,
never 720×1280, ≥ 2 camera centres per request (a single centre is rejected with depth). The L0 batches use the same
body (context = posed input + ≤ 10 frames of batch 1, chosen by the L0 plan)."""
from __future__ import annotations

from gigasplat.api import convert
from gigasplat.api import models as M
from gigasplat.gen.base import ENHANCE_PROMPT, LimitError, Session, Strategy, centre_count, posed_rgbd
from gigasplat.jobs.prices import api_data


class AnchoredBatches(Strategy):
    name = "anchored-batches"
    task = "atlasGenerate"

    def context_frames(self, session, req, cameras):
        return [f for f in super().context_frames(session, req, cameras) if f.depth_asset]  # PosedRGBDAsset

    def body(self, session: Session, targets, context) -> dict:
        return M.body(M.AtlasGenerateRequest(
            contextFrames=[posed_rgbd(f) for f in context], targetCameras=[convert.camera_to_pinhole(c) for c in targets],
            prompt=session.prompt or None, enhancePrompt=ENHANCE_PROMPT, returnDepth=True,
            modelParameters=M.AtlasGenerateModelParameters(seed=session.seed)))

    def counts(self, body: dict) -> tuple[int, int]:
        return len(body["targetCameras"]), len(body["contextFrames"])

    def check_generate(self, body: dict) -> None:
        """Rules of every atlasGenerate with depth: ≥ 1 context frame, ≥ 2 target centres."""
        if not body["contextFrames"]:
            raise LimitError(f"{self.name}: no context frame")
        if centre_count(body["targetCameras"]) < 2:
            raise LimitError(f"{self.name}: returnDepth needs ≥ 2 camera centres per request")

    def check(self, body: dict) -> None:
        lim = api_data()["limits"]
        n_t, n_c = self.counts(body)
        if n_t > lim["generate_depth_max_targets"]:
            raise LimitError(f"{self.name}: {n_t} targets > {lim['generate_depth_max_targets']}")
        if n_c > lim["generate_depth_max_context"]:
            raise LimitError(f"{self.name}: {n_c} context frames > {lim['generate_depth_max_context']}")
        bad = list(lim["generate_depth_forbidden_resolution"])
        if any([c["intrinsics"]["width"], c["intrinsics"]["height"]] == bad for c in body["targetCameras"]):
            raise LimitError(f"{self.name}: {bad[0]}×{bad[1]} is rejected with returnDepth")
        self.check_generate(body)
