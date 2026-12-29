"""Ten drawn frames of one scene, all but two of them blurred: the two sharp ones must be found and copied."""
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from trick import main, pick, sharpness


BLUR = [3, 2, 0, 2, 3, 2, 2, 2, 0.5, 3]          # the sharpest of the first five is number 2, of the last five number 8


def frame(blur: float) -> Image.Image:
    blocks = np.random.default_rng(1).integers(0, 255, (24, 32), dtype=np.uint8)
    return Image.fromarray(blocks).resize((320, 240), Image.Resampling.NEAREST).filter(ImageFilter.GaussianBlur(blur))


def test_more_blur_gives_a_lower_score():
    a, b, c = (sharpness(frame(r)) for r in (0, 1.5, 4))
    assert a > b > c


def test_the_sharp_frame_of_each_group_is_picked():
    assert pick([sharpness(frame(b)) for b in BLUR], every=5) == [2, 8]


def test_a_short_last_group_gives_one_frame_too():
    assert pick([1, 5, 2, 9, 1, 4, 7], every=3) == [1, 3, 6]


def test_the_chosen_files_are_copied_and_no_others():
    with tempfile.TemporaryDirectory() as d:
        frames, out = Path(d) / "frames", Path(d) / "sharp"
        frames.mkdir()
        for i, b in enumerate(BLUR):
            frame(b).save(frames / f"{i:03d}.png")
        assert main([str(frames), "--out", str(out), "--every", "5"]) == 0
        assert {f.name: f.read_bytes() for f in out.iterdir()} == {n: (frames / n).read_bytes() for n in ("002.png", "008.png")}
