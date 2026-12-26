"""scripts/scene/check_tools.py names what is missing and where to get it, and does not believe a package that can be imported but cannot draw."""
from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/scene"))
import check_tools as c  # noqa: E402


def program(folder, says, code=0):
    """A stand-in for Spirula that prints one line."""
    folder.mkdir()
    f = folder / ("spirula.bat" if os.name == "nt" else "spirula")
    f.write_text(f"@echo {says}\n@exit /b {code}\n" if os.name == "nt" else f"#!/bin/sh\necho '{says}'\nexit {code}\n")
    f.chmod(0o755)
    return f


@pytest.fixture
def bare(monkeypatch, tmp_path):
    monkeypatch.delenv("SPIRULA", raising=False)
    monkeypatch.setattr(c.shutil, "which", lambda name: None)


def test_no_trainer_gives_the_address_and_no_other_program(bare):
    for computer, (file, mb, sha) in c.FILES.items():
        ok, saw, todo = c.spirula(computer=computer)
        assert not ok and c.RELEASE + file in todo and f"{mb} MB" in todo and "yes" in todo and len(sha) == 64
    ok, _, todo = c.spirula(computer=("Darwin", "x86_64"))
    assert not ok and "http" not in todo and "train.md" in todo


def test_a_trainer_that_starts_is_enough(bare, tmp_path, monkeypatch):
    good = program(tmp_path / "a", c.VERSION + " (abc)")
    assert c.spirula(good)[0]
    monkeypatch.setenv("SPIRULA", str(good))
    assert c.spirula()[0]
    ok, saw, _ = c.spirula(program(tmp_path / "b", "2027.1.1"))
    assert ok and "trial" in saw
    assert not c.spirula(program(tmp_path / "c", "no graphics card", 3))[0]
    assert not c.spirula(tmp_path / "nowhere")[0]


def test_a_package_that_only_imports_is_missing(tmp_path, monkeypatch):
    for name, text in {"torch": "", "gsplat": "def rasterization(*a, **k): raise ImportError('csrc: no compiler')\n"}.items():
        (tmp_path / name).mkdir()
        (tmp_path / name / "__init__.py").write_text(text)
    (tmp_path / "torch/__init__.py").write_text("float32 = 0\nclass T:\n    def __getitem__(self, i): return self\ndef tensor(*a, **k): return T()\ndef eye(*a, **k): return T()\n")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    ok, saw, todo = c.draw()
    assert not ok and "no compiler" in saw and "3.10" in todo


def test_the_checksum(tmp_path, monkeypatch, capsys):
    f = tmp_path / "x.zip"
    f.write_bytes(b"spirula" * 1000)
    assert c.main(["--file", str(f)]) == 1 and "NOT" in capsys.readouterr().out
    monkeypatch.setitem(c.FILES, ("Windows", "x86_64"), ("x.zip", 1, hashlib.sha256(f.read_bytes()).hexdigest()))
    assert c.main(["--file", str(f)]) == 0
    assert c.main(["--file", str(tmp_path / "none.zip")]) == 1


def test_the_whole_answer(bare, monkeypatch, capsys):
    monkeypatch.setattr(c, "card", lambda: (True, "a card", ""))
    monkeypatch.setattr(c, "draw", lambda: (True, "draws", ""))
    monkeypatch.setattr(c, "package", lambda m: (True, "there", ""))
    assert c.main([]) == 1
    out = capsys.readouterr().out
    assert "MISSING  Spirula Studio" in out and "Do not take another program" in out
    monkeypatch.setattr(c, "spirula", lambda p: (True, c.VERSION, ""))
    assert c.main([]) == 0 and "All there" in capsys.readouterr().out
