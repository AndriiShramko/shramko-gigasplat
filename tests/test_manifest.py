"""S7 manifest (spec §5 contracts): JSON schema, tile sha256, licence by backend and profile tier (code MIT, outputs
never MIT), frame transform."""
import json

import numpy as np
import pytest
from jsonschema import Draft202012Validator

from gigasplat.geometry.ply import write_ply
from gigasplat.geometry.splats import Splats
from gigasplat.merge.manifest import (OUTPUT_LICENCE, SCHEMA, build_manifest, check_tiles, output_licence, validate,
                                      write_manifest)
from gigasplat.merge.master import L0_CHUNK, ChunkInput, merge_master, scene_region, sha256_file
from gigasplat.scene import scene_from_dict

SCENE = {"name": "s", "project": "p", "preset": "hero-object", "l0": {"source": "synthetic"},
         "detail": {"primitives": [{"kind": "point", "name": "x", "at_m": [1, 0, 0], "viewer_zone": False}]}}


@pytest.fixture(scope="module")
def master(tmp_path_factory):
    d = tmp_path_factory.mktemp("man")
    rng = np.random.default_rng(0)
    n = 400
    write_ply(d / "l0.ply", Splats.from_linear(rng.uniform(0, 1, (n, 3)), np.full((n, 3), 0.01),
                                               np.tile([1.0, 0, 0, 0], (n, 1)), 0.5, np.full((n, 3), 0.5)))
    stats = merge_master([ChunkInput(L0_CHUNK, 0, scene_region(d / "l0.ply"), d / "l0.ply")], d / "master")
    return d / "master", stats, scene_from_dict(SCENE)


def test_schema_and_sha256(master):
    mdir, stats, scene = master
    man = build_manifest(scene, stats, "mock")
    Draft202012Validator.check_schema(SCHEMA)
    path = write_manifest(mdir, man)
    back = json.loads(path.read_text(encoding="utf-8"))
    assert back["schema_version"] == 1 and back["frame"] == "atlas-yup" and back["units"] == "world"
    assert back["transform"] == np.eye(4).tolist() and back["scale_unverified"] is True
    t = back["tiles"][0]
    assert (t["file"], t["chunk_id"], t["level"], t["count"]) == ("tiles/L0-C0000.ply", L0_CHUNK, 0, 400)
    assert t["sha256"] == sha256_file(mdir / t["file"]) and check_tiles(mdir, back) == []
    for bad in ({**man, "extra": 1}, {**man, "units": "metres"}, {**man, "tiles": [{**t, "sha256": "x"}]}):
        with pytest.raises(ValueError):
            validate(bad)
    (mdir / t["file"]).write_bytes((mdir / t["file"]).read_bytes() + b"\0")
    assert check_tiles(mdir, back) == [t["file"]]


def test_licence_by_tier(master):
    _, stats, scene = master
    assert build_manifest(scene, stats, "mock")["licence"] == {"code": "MIT", "outputs": "synthetic test data"}
    free = build_manifest(scene, stats, "atlas", "free")["licence"]["outputs"]
    paid = build_manifest(scene, stats, "atlas", "paid")["licence"]["outputs"]
    assert free.startswith("World Labs ToS 2.3(a)") and "non-commercial" in free
    assert paid.startswith("ToS 2.3(b)") and "customer" in paid
    for out in (free, paid, output_licence("mock")):
        assert "MIT" not in out
    with pytest.raises(ValueError):
        output_licence("atlas", None)
    assert set(OUTPUT_LICENCE) == {"mock", "free", "paid", "local"}


def test_blender_frame_transform(master):
    _, stats, scene = master
    man = build_manifest(scene, stats, "mock", frame="blender")
    validate(man)
    m = np.array(man["transform"])
    assert man["frame"] == "blender-zup" and np.allclose(m @ [0, 1, 0, 1], [0, 0, 1, 1])  # +Y up → +Z up
    assert np.allclose(m @ [0, 0, 1, 1], [0, -1, 0, 1])
