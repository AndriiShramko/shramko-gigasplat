"""Slots per request (spec §6, Appendix B ``slots``): the unit unknown prices are charged by (40 credits per slot).

atlasChisel per the docs: 4 per target with depth or image, 1 per camera-only target, 1 per context frame, ≤ 128.
atlasGenerate ``targets + context`` (U4, flagged UNVERIFIED in the data). images2PosedRGBD and atlasComposePrompt:
1 per frame (UNVERIFIED). posedImages2Splats is priced per run and has no slots.
"""
from __future__ import annotations

from dataclasses import dataclass

from gigasplat.jobs.prices import api_data


@dataclass(frozen=True)
class SlotCount:
    n: int
    unverified: bool
    rule: str


def slots(task: str, *, targets: int = 0, targets_camera_only: int = 0, context: int = 0,
          frames: int = 0) -> SlotCount:
    """Slots of one request. ``targets`` are targets with depth or image (chisel) or plain targets (generate)."""
    rules = api_data()["slots"]
    if min(targets, targets_camera_only, context, frames) < 0:
        raise ValueError("counts must be ≥ 0")
    if task == "atlasChisel":
        rule = rules["atlasChisel"]
        n = (rule["target_with_depth_or_image"] * targets + rule["target_camera_only"] * targets_camera_only
             + rule["context"] * context)
        return SlotCount(int(n), bool(rule.get("unverified", False)), "chisel: 4/target with depth, 1/camera-only, "
                         "1/context")
    if task == "atlasGenerate":
        rule = rules["atlasGenerate"]
        if rule["formula"] != "targets+context":
            raise ValueError(f"unknown atlasGenerate slot formula {rule['formula']!r}")
        return SlotCount(int(targets + targets_camera_only + context), bool(rule.get("unverified", False)),
                         "generate: targets + context (U4)")
    if task in ("images2PosedRGBD", "atlasComposePrompt"):
        rule = rules[task]
        return SlotCount(int(rule["per_frame"] * frames), bool(rule.get("unverified", False)), f"{task}: per frame")
    if task == "posedImages2Splats":
        return SlotCount(0, False, "priced per run")
    raise KeyError(f"no slot rule for task {task!r}")


def chisel_max_slots() -> int:
    return int(api_data()["slots"]["atlasChisel"]["max"])
