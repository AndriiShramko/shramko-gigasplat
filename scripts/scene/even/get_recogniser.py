#!/usr/bin/env python3
"""Fetches the open network Mask2Former (Meta), which names water, glass, mirrors and sky for mark_surfaces.py, once, from its owner's page.

  python scripts/scene/even/get_recogniser.py

For non-commercial use: its weights are published under CC BY-NC 4.0 (the code is MIT). Is your scene for commercial use? Set GIGASPLAT_MARKS=off: nothing is
fetched, and marks you make by hand or with another program do the same (vote_marks.py). One fixed version, every file checked by the SHA-256 written below;
another file is refused and removed. 0.9 GB (~/.gigasplat/models, or GIGASPLAT_MODELS). Nothing of the network is part of this repository.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

NAME, VERSION = "facebook/mask2former-swin-large-ade-semantic", "aa25c92404a40599614215e76514c79b427c7527"
FILES = {
    "config.json": "573b9330846ed787069557d7eaf78d20a695a4ac7155b957becff02748a8d293",
    "model.safetensors": "b143c144341c15b4f20165cc6d2c9305fb1b66792f68a6e0e06d2b20dc063b14",
}
# what reads the network, in a folder of its own: your other packages stay as they are
PACKAGES = ("transformers==4.38.2 huggingface_hub==0.25.2 tokenizers==0.15.2 safetensors==0.8.0 filelock==4.1.0 regex==2026.9.29 pyyaml==6.0.5 requests==2.34.2 "
            "tqdm==4.70.2 packaging==26.4 fsspec==2026.9.0 typing_extensions==4.16.0 urllib3==2.8.1 idna==3.22 certifi==2026.11.20 charset_normalizer==3.5.3").split()
OFFICIAL = f"https://huggingface.co/{NAME}/resolve/{VERSION}/"


def switched_off():
    return os.environ.get("GIGASPLAT_MARKS", "on").strip().lower() in ("off", "0", "no", "false")


def folder():
    return Path(os.environ.get("GIGASPLAT_MODELS") or Path.home() / ".gigasplat" / "models") / f"mask2former_ade-{VERSION[:8]}"


def ready(at=None):
    return ((at or folder()) / "ready.json").is_file()


def fetch(source, want, to):
    """Writes what ``source`` gives to ``to``; only a file with the right SHA-256 gets its name."""
    to.parent.mkdir(parents=True, exist_ok=True)
    part, count = to.with_name(to.name + ".part"), hashlib.sha256()
    with open(part, "wb") as out:
        while block := source.read(1 << 22):
            out.write(block)
            count.update(block)
    if count.hexdigest() != want:
        part.unlink()
        raise SystemExit(f"{to.name}: the SHA-256 differs from the one written in get_recogniser.py. The file is refused and removed.")
    os.replace(part, to)


def main():
    if switched_off():
        print("GIGASPLAT_MARKS is off: nothing is fetched. Marks made by hand or with another program go straight to vote_marks.py.")
        return 0
    at = folder()
    if ready(at):
        print(f"The network is here already: {at}")
        return 0
    print("Mask2Former by Meta, weights for non-commercial use (CC BY-NC 4.0). For commercial scenes set GIGASPLAT_MARKS=off.\n" + f"From {OFFICIAL}\nto   {at}", flush=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--upgrade", "--target", str(at / "packages"), *PACKAGES], check=True)
    for f, want in FILES.items():
        with urllib.request.urlopen(OFFICIAL + f) as source:
            fetch(source, want, at / f)
        print(f"  {f}: checked", flush=True)
    (at / "ready.json").write_text(json.dumps({"model": NAME, "version": VERSION}), encoding="utf-8")
    print("Ready.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
