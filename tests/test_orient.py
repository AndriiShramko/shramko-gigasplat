"""Lead decision S4c 4: normals point to the empty side of the occupancy; when both sides are alike, to the nearest
L0 camera that sees the sample; seen by none, a mostly horizontal normal points up."""
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from gigasplat.examples.synthetic_canal import BANK_Y, input_camera, reduced_canal
from gigasplat.plan import pipeline
from gigasplat.scene import load_scene

ROOT = Path(__file__).resolve().parents[1]


def test_canal_bank_tops_face_up_with_the_camera_below():
    assert input_camera().centre[1] < BANK_Y  # every L0 centre is at y = 3 m, the bank tops at 4 m
    prep = pipeline.prepare(load_scene(ROOT / "examples" / "egypt-canal" / "hero-boat.yaml"), reduced_canal(40.0))
    pos, n = prep.proxy.pos, prep.proxy.normal
    bank = (np.abs(pos[:, 1] - BANK_Y) < 0.05) & (np.abs(pos[:, 2]) > 10.5)
    water = (np.abs(pos[:, 1]) < 0.05) & (np.abs(pos[:, 2]) < 9.5) & ((pos[:, 0] < 19.5) | (pos[:, 0] > 28.5))
    wall = (np.abs(np.abs(pos[:, 2]) - 10.0) < 0.05) & (pos[:, 1] > 0.5) & (pos[:, 1] < 3.5)
    assert bank.sum() > 3000 and water.sum() > 1000 and wall.sum() > 300
    # the sign is the subject; a cell shared with a tomb wall has a tilted mean normal (1 sample at x < 40)
    assert np.all(n[bank, 1] > 0) and np.mean(n[bank, 1] > 0.9) > 0.999  # was −Y: towards the L0 centres below
    assert np.all(n[water, 1] > 0)
    assert np.all(n[wall, 2] * np.sign(pos[wall, 2]) < 0)  # walls face the canal


def test_empty_side_rule():
    from gigasplat.plan.orient import orient_normals
    from gigasplat.plan.visibility import Occupancy
    from gigasplat.geometry.proxy import pack_keys

    v = 0.1
    pos = np.array([[0.05, 0.05, 0.05], [1.05, 0.05, 0.05], [2.05, 0.05, 0.05], [3.05, 0.05, 0.05]])
    normal = np.array([[0.0, -1.0, 0.0], [0.0, -1.0, 0.0], [0.0, -1.0, 0.0], [1.0, 0.0, 0.0]])
    # solid below sample 0, solid above sample 1, nothing around samples 2 and 3
    cells = [(0, j, 0) for j in (-3, -2, -1)] + [(10, j, 0) for j in (1, 2, 3)]
    occ = Occupancy(np.sort(pack_keys(np.array(cells))), v, np.zeros(3))
    proxy = SimpleNamespace(pos=pos, normal=normal.copy(), v=v)
    stats = orient_normals(proxy, occ)
    np.testing.assert_allclose(proxy.normal, [[0, 1, 0], [0, -1, 0], [0, 1, 0], [1, 0, 0]])
    assert stats == {"empty_side": 2, "camera": 0, "up": 1, "kept": 1, "flipped": 2}
