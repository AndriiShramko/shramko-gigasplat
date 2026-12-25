#!/usr/bin/env python3
"""Fetches the open repair model Difix3D+ (NVIDIA) for repair_looks.py, once, from its owner's page.

  python scripts/scene/repair/get_model.py

For research and evaluation: that is what the licence of the model allows (LICENSE.txt is stored beside it). Is your scene for commercial use? Set
GIGASPLAT_REPAIR=off and the step is left out; everything else of this repository works the same.
One fixed version, every file checked by the SHA-256 written below; another file is refused and removed. About 5.2 GB are read, 2 GB stay on the disk
(~/.gigasplat/models, or GIGASPLAT_MODELS). Nothing of the model is part of this repository.
"""
from __future__ import annotations

import hashlib
import json
import os
import struct
import subprocess
import sys
import urllib.request
from pathlib import Path

NAME, VERSION = "nvidia/difix_ref", "d4830559772a5795c9d136302c5b197d6418d3fb"
SMALL = {
    "LICENSE.txt": "e2f578631a7d4b5aff03be4489b5defbd6536c8878024720c8261a3b0eea6c1a",
    "NOTICE": "9fb1c3887e21c02407a5aa5f995f3a522aab46c05aee7f8a1aa0f3cdc13f5962",
    "text_encoder/config.json": "dcd891d1479e4e083780455e8b7dddedc230515abe098e7df2ef34f31be99b29",
    "tokenizer/merges.txt": "9fd691f7c8039210e0fced15865466c65820d09b63988b0174bfe25de299051a",
    "tokenizer/special_tokens_map.json": "c2d0fb8b86ad86b1f46134d4a5f93fd1e688c932a78efc8d149087c33a53ad06",
    "tokenizer/tokenizer_config.json": "b91e0a1eba063043b4ee76bec870f2fa0c12a3ff404155b30e64c77d25c0758f",
    "tokenizer/vocab.json": "e089ad92ba36837a0d31433e555c8f45fe601ab5c221d4f607ded32d9f7a4349",
    "unet/config.json": "7d12877cd698d80a4f028c75f5b6e81dd73c984054610a4e5e501ffaecfe1fe9",
    "unet/unet_2d_condition.py": "d2acb23ac4d0bd164311b6622006c7184cf5e3469086cb255cfa8b32e6a184b5",
    "vae/config.json": "a4c243c684069c913f79da23d23c9cd8ac98f4cb957b899b2603e2adbfbebc19",
    "vae/autoencoder_kl.py": "a0c16e2fe489d0386b04274b25e6cec212f37264283f8ce1c042270d27250edf",
}
LARGE = {
    "text_encoder/model.safetensors": "67e013543d4fac905c882e2993d86a2d454ee69dc9e8f37c0c23d33a48959d15",
    "unet/diffusion_pytorch_model.safetensors": "cf723d40f29c6915b6ac2aac3c1dab4fe685afe35a41e725ad63a34124c0ec46",
    "vae/diffusion_pytorch_model.safetensors": "d3aa93824c839302d1103d72b0ea933df65206945b0e93140328562fffa6cf65",
}
# the versions the model was written for, in a folder of their own: your other packages stay as they are
PACKAGES = ("diffusers==0.25.1 transformers==4.38.2 huggingface_hub==0.25.2 tokenizers==0.15.2 safetensors==0.8.0 accelerate==0.30.1 peft==0.9.0 einops==0.7.0 "
            "filelock==4.1.0 regex==2026.9.29 pyyaml==6.0.5 requests==2.34.2 tqdm==4.70.2 packaging==26.4 fsspec==2026.9.0 importlib_metadata==9.0.1 zipp==4.1.2 "
            "typing_extensions==4.16.0 psutil==7.2.2 urllib3==2.8.1 idna==3.22 certifi==2026.11.20 charset_normalizer==3.5.3").split()
OFFICIAL = f"https://huggingface.co/{NAME}/resolve/{VERSION}/"


def switched_off():
    return os.environ.get("GIGASPLAT_REPAIR", "on").strip().lower() in ("off", "0", "no", "false")


def folder():
    return Path(os.environ.get("GIGASPLAT_MODELS") or Path.home() / ".gigasplat" / "models") / f"difix_ref-{VERSION[:8]}"


def ready(at=None):
    return ((at or folder()) / "ready.json").is_file()


class Stream:
    """Reads a file from the net and counts its SHA-256 on the way."""

    def __init__(self, source):
        self.source, self.sum = source, hashlib.sha256()

    def read(self, n):
        out = bytearray()
        while len(out) < n:
            part = self.source.read(min(1 << 22, n - len(out)))
            if not part:
                break
            out += part
            self.sum.update(part)
        return bytes(out)


def small(source, want, to):
    s = Stream(source)
    data = s.read(1 << 24)
    if s.sum.hexdigest() != want:
        raise SystemExit(f"{to.name}: the SHA-256 differs from the one written in get_model.py. The file is refused, nothing was stored.")
    to.parent.mkdir(parents=True, exist_ok=True)
    to.write_bytes(data)


def weights(source, want, to):
    """A safetensors file, stored in half precision; only a file with the right SHA-256 gets its name."""
    import numpy as np
    kinds = {"F32": np.float32, "F16": np.float16, "I64": np.int64}
    s = Stream(source)
    head = json.loads(s.read(struct.unpack("<Q", s.read(8))[0]))
    head.pop("__metadata__", None)
    items = sorted(head.items(), key=lambda q: q[1]["data_offsets"][0])
    new, at = {"__metadata__": {"format": "pt"}}, 0
    for k, v in items:
        long = v["dtype"] == "I64"
        size = int(np.prod(v["shape"], dtype=np.int64)) * (8 if long else 2)
        new[k] = {"dtype": "I64" if long else "F16", "shape": v["shape"], "data_offsets": [at, at + size]}
        at += size
    text = json.dumps(new).encode()
    text += b" " * (-len(text) % 8)
    to.parent.mkdir(parents=True, exist_ok=True)
    part = to.with_suffix(".part")
    with open(part, "wb") as out:
        out.write(struct.pack("<Q", len(text)) + text)
        for _, v in items:
            a, b = v["data_offsets"]
            x = np.frombuffer(s.read(b - a), dtype=kinds[v["dtype"]])
            out.write((x if v["dtype"] == "I64" else x.astype(np.float16)).tobytes())
        s.read(1 << 22)
    if s.sum.hexdigest() != want:
        part.unlink()
        raise SystemExit(f"{to.name}: the SHA-256 differs from the one written in get_model.py. The file is refused and removed.")
    os.replace(part, to)


def words(at):
    """The model is always asked with the same two words, so its text part runs once and is not kept."""
    import torch
    from safetensors.torch import load_file
    from transformers import CLIPTextConfig, CLIPTextModel, CLIPTokenizer
    file = at / "text_encoder/model.safetensors"
    with torch.device("meta"):
        net = CLIPTextModel(CLIPTextConfig.from_pretrained(at / "text_encoder"))
    net.load_state_dict({k: v for k, v in load_file(str(file)).items() if not k.endswith("position_ids")}, strict=False, assign=True)
    net.text_model.embeddings.position_ids = torch.arange(net.config.max_position_embeddings)[None]
    turn = CLIPTokenizer.from_pretrained(at / "tokenizer")
    ids = turn("remove degradation", padding="max_length", max_length=turn.model_max_length, truncation=True, return_tensors="pt").input_ids
    with torch.no_grad():
        torch.save(net.float().eval()(ids)[0], at / "prompt.pt")


def main():
    if switched_off():
        print("GIGASPLAT_REPAIR is off: the repair step is left out, nothing is fetched.")
        return
    at = folder()
    if ready(at):
        print(f"The repair model is here already: {at}")
        return
    print("Difix3D+ by NVIDIA, for research and evaluation. For commercial scenes set GIGASPLAT_REPAIR=off.\n" + f"From {OFFICIAL}\nto   {at}")
    get = lambda f: urllib.request.urlopen(OFFICIAL + f)                      # noqa: E731
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--upgrade", "--target", str(at / "packages"), *PACKAGES], check=True)
    sys.path.insert(0, str(at / "packages"))
    for f, want in SMALL.items():
        small(get(f), want, at / f)
    for f, want in LARGE.items():
        if not (at / f).is_file():
            weights(get(f), want, at / f)
        print(f"  {f}: checked", flush=True)
    words(at)
    try:
        (at / "text_encoder/model.safetensors").unlink()
    except OSError:
        pass                                                                  # Windows still holds the file: 0.7 GB more, no harm
    (at / "ready.json").write_text(json.dumps({"model": NAME, "version": VERSION}), encoding="utf-8")
    print("Ready.")


if __name__ == "__main__":
    main()
