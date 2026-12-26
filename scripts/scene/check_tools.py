"""Is everything here that the tested way needs? Run it before the first step, before anything is paid for.

  python scripts/scene/check_tools.py                        what is here, what is missing, where to get it
  python scripts/scene/check_tools.py --spirula FOLDER/spirula   Spirula Studio lies unpacked in a folder of its own
  python scripts/scene/check_tools.py --file DOWNLOAD        is the downloaded Spirula the file its makers published?

It starts Spirula once, asks torch for the card and draws one splat with gsplat: a package that can be imported may still not be able to draw.
It installs and downloads nothing. What is missing is installed after the person said yes, and never replaced by another program that happens to be here:
the settings, the scripts and the checks of this project were made for these ones.
Exit code 0: all there. 1: something is missing, or the file is not the published one. Needs only Python.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import os
import platform
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

VERSION = "2026.12.15"                                         # of Spirula Studio, the one our settings were tried with
RELEASE = f"https://github.com/harry7557558/spirula-studio/releases/download/v{VERSION}/"
FILES = {                                                      # system, processor: file, MB, sha256 as the release page shows it
    ("Windows", "x86_64"): (f"spirula-{VERSION}-windows-vulkan-x86_64.zip", 89, "b349c697a4e3e460318e24e69e614f0625b1d21263136c69094ee14020ae6e23"),
    ("Linux", "x86_64"): (f"spirula-{VERSION}-ubuntu-vulkan-x86_64.zip", 83, "92e8f7a8f4cc8d4a143a9e2f3e7a8f3b8910dc24c0f41dbccb84c926a820f9b5"),
    ("Linux", "arm64"): (f"spirula-{VERSION}-ubuntu-vulkan-arm64.zip", 81, "bb8bf4afa01a60f2c2ce64c23edf87e5996b30ea845397c17ca81de9967bf433"),
    ("Darwin", "arm64"): (f"spirula-{VERSION}-macos-vulkan-arm64.dmg", 89, "6f165a5beed0ea0953b79c91d5d5334cac082eb8d01ba439aed328c4d324de1d"),
}
PACKAGES = {"numpy": ("numpy", "every script"), "PIL": ("pillow", "every script"), "scipy": ("scipy", "one_light.py, the sky"), "OpenEXR": ("openexr", "the depth of generated views"),
            "transformers": ("transformers", "mark_surfaces.py")}
CARD = "import torch; assert torch.cuda.is_available(), 'torch finds no NVIDIA card'; print(torch.__version__, 'on', torch.cuda.get_device_name(0))"
DRAW = """
import torch
from gsplat import rasterization
c = lambda *x: torch.tensor([x], dtype=torch.float32, device="cuda")
K = torch.tensor([[[32.0, 0, 16], [0, 32, 16], [0, 0, 1]]], device="cuda")
a = rasterization(c(0, 0, 2), c(1, 0, 0, 0), c(.5, .5, .5), torch.tensor([.99], device="cuda"), c(1, 1, 1), torch.eye(4, device="cuda")[None], K, 32, 32)[1]
assert a[0, 16, 16, 0] > .5, "gsplat draws nothing"
print("draws")
"""
WHEELS = """gsplat has ready-made files for Python 3.10 with torch 2.4 only; with any other Python it needs a C++ compiler and the CUDA toolkit. So make a Python 3.10 environment and in it:
pip install torch==2.4.1 --index-url https://download.pytorch.org/whl/cu124
pip install "gsplat==1.5.3+pt24cu124" numpy pillow scipy openexr packaging --extra-index-url https://docs.gsplat.studio/whl/pt24cu124
About 3 GB to download."""


def last_line(text):
    return next((x.strip() for x in reversed((text or "").splitlines()) if x.strip()), "no answer")


def ask(command, seconds):
    """Runs a program: did it work, and the last line of what it said."""
    try:
        r = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=seconds, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return False, f"no answer in {seconds} seconds"
    except OSError as e:
        return False, str(e)
    return r.returncode == 0, last_line(r.stdout if r.returncode == 0 else r.stderr or r.stdout)


def here(system=None, machine=None):
    m = (machine or platform.machine()).lower()
    return system or platform.system(), {"amd64": "x86_64", "aarch64": "arm64"}.get(m, m)


def spirula(path=None, computer=None):
    """(fine, what we saw, what to do)"""
    path = path or os.environ.get("SPIRULA") or shutil.which("spirula")
    file = FILES.get(computer or here())
    if not file:
        get = f"The makers have no ready file for this computer ({' '.join(computer or here())}). Tell the person, then choose with them: section (b) and (c) of skills/splat-scene/references/train.md."
    else:
        get = (f"Ask the person for a yes to this download, then: {RELEASE}{file[0]} ({file[1]} MB). Check it with --file, unpack it into a folder of its own. It is one program, nothing is installed. "
               "Then run this again with --spirula and its place.")
    if not path:
        return False, "not found", get
    ok, said = ask([str(path), "--version"], 60)
    if not ok:
        return False, f"{path} does not start: {said}", get
    if VERSION not in said:
        return True, f"{said}. Our settings were tried with {VERSION}: run the small trial first and read its messages", ""
    return True, said, ""


def package(module):
    pip, use = PACKAGES[module]
    return (True, f"for {use}", "") if importlib.util.find_spec(module) else (False, f"not installed; needed for {use}", f"pip install {pip}")


def card():
    ok, said = ask([sys.executable, "-c", CARD], 120)
    return ok, said, "" if ok else ("The steps marked \"card\" in scripts/scene/README.md need an NVIDIA card and torch with CUDA (https://pytorch.org/get-started/locally/). "
                                    "Spirula itself trains on cards of AMD, Intel and Apple as well. No such card here: say so, and leave those steps out by name.")


def draw():
    ok, said = ask([sys.executable, "-c", DRAW], 300)
    return ok, said, "" if ok else WHEELS


def published(file):
    """Is this file one of the release? Its name does not matter, its content does."""
    h = hashlib.sha256()
    with open(file, "rb") as f:
        while part := f.read(1 << 20):
            h.update(part)
    return next((name for name, _, sha in FILES.values() if sha == h.hexdigest()), None)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--spirula", help="where the program lies, if it is not on the PATH (or set SPIRULA)")
    p.add_argument("--file", type=Path, help="a downloaded file of Spirula Studio: compare it with the published checksum")
    a = p.parse_args(argv)
    if a.file:
        if not a.file.is_file():
            print(f"{a.file} does not exist")
            return 1
        name = published(a.file)
        print(f"OK: this is {name}" if name else f"NOT the published file of version {VERSION}. Delete it and load it again from {RELEASE}")
        return 0 if name else 1
    looks = [("Spirula Studio", lambda: spirula(a.spirula)), *((PACKAGES[m][0], lambda m=m: package(m)) for m in PACKAGES), ("torch and the card", card), ("gsplat", draw)]
    missing = []
    with ThreadPoolExecutor() as pool:                         # torch takes its time to start, so all at once
        answers = [(name, pool.submit(look)) for name, look in looks]
    for name, answer in answers:
        ok, saw, todo = answer.result()
        print(f"{'ok     ' if ok else 'MISSING'}  {name}: {saw}", flush=True)
        if not ok:
            missing.append((name, todo))
    free = shutil.disk_usage(".").free / 1e9
    print(f"{'ok     ' if free > 20 else 'LOW    '}  disk: {free:.0f} GB free here; a scene with its trainings takes 5 to 20")
    if not missing:
        print("\nAll there.")
        return 0
    print("\nWhat to get:")
    for name, todo in missing:
        print(f"\n{name}\n  " + re.sub(r"\n", "\n  ", todo))
    print("\nDo not take another program instead because it is already installed. If something cannot be had here, tell the person which step is left out and what that costs them.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
