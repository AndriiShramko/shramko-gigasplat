"""Generation strategies (spec §2, D16): plan requests → Atlas bodies → journaled tasks → accepted frames."""
from __future__ import annotations

from gigasplat.gen.anchored import AnchoredBatches
from gigasplat.gen.base import (ENHANCE_PROMPT, Frame, FrameStore, LimitError, PreflightError, Session, Strategy,
                                TaskFailed)
from gigasplat.gen.chisel import ChiselDepth
from gigasplat.gen.restyle import Restyle
from gigasplat.gen.rollout import LongRollout

STRATEGY_CLASSES = {"anchored-batches": AnchoredBatches, "long-rollout": LongRollout, "chisel-depth": ChiselDepth}


def for_scene(scene) -> Strategy:
    """The scene's strategy; restyle forces chisel-depth with the style prompt."""
    if scene.mode == "restyle":
        return Restyle(scene.restyle.style_prompt, scene.restyle.send_rgb, scene.inputs.style_image)
    return STRATEGY_CLASSES[scene.strategy]()


__all__ = ["AnchoredBatches", "ChiselDepth", "ENHANCE_PROMPT", "Frame", "FrameStore", "LimitError", "LongRollout",
           "PreflightError", "Restyle", "STRATEGY_CLASSES", "Session", "Strategy", "TaskFailed", "for_scene"]
