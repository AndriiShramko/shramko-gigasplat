"""Restyle (spec §2, ``mode: restyle``, E9): chisel-depth on the scan. ``prompt`` = ``restyle.style_prompt`` (no compose
call), ``enhancePrompt: false``, ``styleReferenceImageAsset`` = ``inputs.style_image`` when set. Context = restyled
frames accepted in this run (earlier batches); RGB renders of the scan (no depth) fill up only with
``restyle.send_rgb`` (default false, E3 decides), so the first batch has no context by default."""
from __future__ import annotations

from pathlib import Path

from gigasplat.api import models as M
from gigasplat.gen.base import RENDER_PREFIX, Session, rgb_only
from gigasplat.gen.chisel import ChiselDepth


class Restyle(ChiselDepth):
    name = "chisel-depth"

    def __init__(self, style_prompt: str, send_rgb: bool = False, style_image=None):
        super().__init__()
        if not style_prompt:
            raise ValueError("restyle needs restyle.style_prompt")
        self.style_prompt, self.send_rgb = style_prompt, bool(send_rgb)
        self.style_image = Path(style_image) if style_image else None
        self._style_asset: str | None = None

    def prepare(self, session: Session) -> None:
        session.prompt = self.style_prompt  # also the recon prompt

    def style_asset(self, session: Session) -> M.TaskAsset | None:
        if self.style_image is None:
            return None
        if self._style_asset is None:
            self._style_asset = session.upload(self.style_image)
        return M.TaskAsset(assetId=self._style_asset)

    def context_frames(self, session, req, cameras):
        out = []
        for ref in req.context:
            if not ref.startswith(RENDER_PREFIX) and ref in session.frames:
                out.append(session.frames.get(ref))
            elif self.send_rgb:
                f = session.resolve(ref, cameras)
                if f is not None:
                    out.append(rgb_only(f))
        return out
