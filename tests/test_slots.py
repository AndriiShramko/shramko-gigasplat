"""S4b slots (spec §6, Appendix B): chisel 4 per depth target, 1 per camera-only target and context; generate
targets + context flagged UNVERIFIED (U4)."""
import pytest

from gigasplat.plan.slots import chisel_max_slots, slots


def test_chisel_slots():
    assert slots("atlasChisel", targets=32).n == 128
    assert slots("atlasChisel", targets=30, context=8).n == 128 == chisel_max_slots()
    assert slots("atlasChisel", targets=1).n == 4
    assert slots("atlasChisel", targets_camera_only=5, context=3).n == 8
    assert slots("atlasChisel", targets=2, targets_camera_only=1, context=1).n == 10


def test_generate_and_frames_unverified():
    s = slots("atlasGenerate", targets=32, context=11)
    assert s.n == 43 and s.unverified
    assert slots("atlasGenerate", targets=10).n == 10
    for task in ("images2PosedRGBD", "atlasComposePrompt"):
        f = slots(task, frames=3)
        assert f.n == 3 and f.unverified
    assert slots("posedImages2Splats").n == 0
    assert not slots("atlasChisel", targets=1).unverified


def test_bad_input():
    with pytest.raises(KeyError):
        slots("atlasMystery", targets=1)
    with pytest.raises(ValueError):
        slots("atlasChisel", targets=-1)
