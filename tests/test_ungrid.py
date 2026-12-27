"""ungrid.py on a drawn wall: the woven grid goes, the cracks stay, a clean wall is not touched. Processor only, a few seconds."""
import sys
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")
pytest.importorskip("scipy")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "scene" / "clean"))
import ungrid  # noqa: E402

H, W = 360, 640


def wall():
    """grainy stone with a few dark cracks; -> picture, mask of the cracks"""
    rng = np.random.default_rng(3)
    stone = 125 + 22 * cv2.GaussianBlur(rng.standard_normal((H, W)).astype(np.float32), (0, 0), 1.0) / 0.28
    stone += 18 * cv2.GaussianBlur(rng.standard_normal((H, W)).astype(np.float32), (0, 0), 9) / 0.031
    cracks = np.zeros((H, W), np.uint8)
    for start in ((40, 30), (330, 60), (120, 250), (480, 200)):
        steps = np.column_stack([rng.integers(8, 30, 7), rng.integers(-18, 30, 7)])
        points = np.vstack([start, start + np.cumsum(steps, 0)])
        cv2.polylines(cracks, [points.astype(np.int32)], False, 255, 2)
    stone[cracks > 0] *= 0.35
    return np.dstack([np.clip(stone, 0, 255)] * 3).round().astype(np.uint8), cracks > 0


def woven(img):
    y, x = np.mgrid[0:H, 0:W]
    lines = sum(np.cos(2 * np.pi * (x * np.cos(t) + y * np.sin(t)) / 6.0) for t in np.deg2rad([20, 110]))
    return np.clip(img * (1 + 0.11 * lines[..., None]), 0, 255).round().astype(np.uint8)


def darkness(img, cracks):
    """how much darker the cracks are than the stone beside them"""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    beside = cv2.dilate(cracks.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool) & ~cracks
    return g[beside].mean() - g[cracks].mean()


def test_the_grid_goes_the_cracks_stay_and_a_clean_wall_is_copied(tmp_path, capsys):
    clean, cracks = wall()
    src, out = tmp_path / "in", tmp_path / "out"
    src.mkdir()
    cv2.imwrite(str(src / "clean.png"), clean)
    cv2.imwrite(str(src / "woven.png"), woven(clean))
    assert ungrid.main([str(src), "--out", str(out)]) == 0
    before, after = ungrid.weave(woven(clean))[0], ungrid.weave(cv2.imread(str(out / "woven.png")))[0]
    assert before > 10 and after < 3, (before, after)
    assert darkness(cv2.imread(str(out / "woven.png")), cracks) > 0.8 * darkness(clean, cracks)
    assert (out / "clean.png").read_bytes() == (src / "clean.png").read_bytes()
    assert "1 of 2 pictures cleaned" in capsys.readouterr().out
