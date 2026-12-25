"""Ten drawn frames of one scene, all but two of them blurred: the two sharp ones must be found."""
import numpy as np
from PIL import Image, ImageFilter

from trick import pick, sharpness


def frame(blur: float) -> Image.Image:
    blocks = np.random.default_rng(1).integers(0, 255, (24, 32), dtype=np.uint8)
    return Image.fromarray(blocks).resize((320, 240), Image.Resampling.NEAREST).filter(ImageFilter.GaussianBlur(blur))


def test_more_blur_gives_a_lower_score():
    a, b, c = (sharpness(frame(r)) for r in (0, 1.5, 4))
    assert a > b > c


def test_the_sharp_frame_of_each_group_is_picked():
    blur = [3, 2, 0, 2, 3, 2, 2, 2, 0.5, 3]
    assert pick([sharpness(frame(b)) for b in blur], every=5) == [2, 8]


def test_a_short_last_group_gives_one_frame_too():
    assert pick([1, 5, 2, 9, 1, 4, 7], every=3) == [1, 3, 6]
