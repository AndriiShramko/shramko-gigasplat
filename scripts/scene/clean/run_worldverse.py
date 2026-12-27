#!/usr/bin/env python3
"""WorldVerse-AR on ONE card of 24 GB. Its own program wants more; here the model waits in the computer's memory and comes to the card block by block.

  python scripts/scene/clean/run_worldverse.py --code WORLDVERSE --model WORLDVERSE-AR --out CLEANED [--size 1280x720] PACK [PACK ...]

PACK is a folder that plan_drives.py wrote: the drawn frames of one drive with their depth, the cameras, and the bought pictures that show the same places. A drive
is written when the whole of it is done. A pack that is complete already is skipped, so a run that was stopped goes on with the next one.

--code   a clone of https://github.com/YuxueYang1204/WorldVerse (we used 9cad57f of 26 December 2026)
--model  the folder of Yuppie1204/WorldVerse-AR from Hugging Face, about 84 GB
--size   1280x720 (22 s a frame on an RTX 4090) or 832x480 (9 to 10 s a frame). Smaller sizes lose the lines of the stone. The model does not squeeze a picture into another
         shape, it CUTS the middle out: 832x480 is the middle of 853x480. mix_frames.py knows that; whoever compares pictures himself has to know it too.
--dry    invented weights: does it run here, how fast, how much memory? Before you fetch 84 GB

Measured on an RTX 4090 (24 GB) and 256 GB of memory: 40 s to read the model; a drive of 23 frames at 1280x720 takes 15 GB of the card and about 100 GB of the computer's memory, 66 GB of it the model itself.
A computer with 64 GB is too small. Let nothing else work on the card meanwhile.
Python 3.11 with torch 2.6 or newer; SageAttention is not needed.
"""
from __future__ import annotations

import argparse
import copy
import dataclasses
import gc
import importlib
import json
import os
import sys
import time
from pathlib import Path

PIECE = 16384                                                  # what is done token by token is done in pieces of so many: at 1280x720 a drive has 110,000. The result is the same


def frames_wanted(pack):
    import numpy as np
    return len(np.load(pack / "cameras.npz")["target_poses"])


def swap_blocks(torch, ARLayerCall, dev):
    """A function that takes the place of WorldVerse's own offloading: only the block that works now is on the card."""

    class Later:                                               # the hints of the control branch, 0.4 GB each, wait outside the card
        def __init__(self, x):
            self.x = x.cpu()

        def __mul__(self, k):
            return self.x.to(dev, non_blocking=True) * k

    def to_card(v):                                            # the memory of the reference pictures comes along only for its own block
        if not isinstance(v, ARLayerCall) or not v.history:
            return v
        if isinstance(v.history, tuple):
            return dataclasses.replace(v, history=tuple((i, k.to(dev), w.to(dev)) for i, k, w in v.history))
        h = copy.copy(v.history)
        h.keys, h.values = h.keys.to(dev), h.values.to(dev)
        return dataclasses.replace(v, history=h)

    def before(m, args, kw):
        for p, d in m.store:
            p.data = d.to(dev, non_blocking=True)
        return tuple(to_card(v) for v in args), {k: to_card(v) for k, v in kw.items()}

    def after(m, args, kw, out):
        for p, d in m.store:
            p.data = d
        for v in (*args, *kw.values()):
            if isinstance(v, ARLayerCall) and v.capture:
                for i, (k, w) in list(v.capture.items()):
                    v.capture[i] = (k.cpu(), w.cpu())
        return (Later(out[0]), out[1]) if type(m).__name__ == "ControlAttentionBlock" else None

    def offload(pipe, device):
        pipe.device, pipe.device_type = dev, "cuda"
        whole = {n: getattr(pipe, n) for n in ("text_encoder", "image_encoder", "vae", "light_decoder") if getattr(pipe, n, None) is not None}
        parts = [(pipe.dit, pipe.dit.blocks), (pipe.control_branch, pipe.control_branch.control_blocks)]
        for _, blocks in parts:
            for b in blocks:
                feed = b.ffn.forward
                b.ffn.forward = lambda x, f=feed: torch.cat([f(q) for q in x.split(PIECE, 1)], 1)
                b.store = [(p, p.data.pin_memory()) for p in b.parameters()] + [(p, p.data) for p in b.buffers()]
                for p, d in b.store:
                    p.data = d
                b.register_forward_pre_hook(before, with_kwargs=True)
                b.register_forward_hook(after, with_kwargs=True)

        def rest(m, blocks, where):                            # what belongs to no block is small
            inside = {id(p) for b in blocks for p in (*b.parameters(), *b.buffers())}
            for p in (*m.parameters(), *m.buffers()):
                if id(p) not in inside:
                    p.data = p.data.to(where)
            for n, v in vars(m).items():
                if torch.is_tensor(v):
                    setattr(m, n, v.to(where))

        def load(names):
            for n, m in whole.items():
                m.to(dev if n in names else "cpu")
            for m, blocks in parts:
                rest(m, blocks, dev if "dit" in names else "cpu")
            torch.cuda.empty_cache()

        pipe.load_models_to_device = load

    return offload


def in_pieces(torch, wan_dit):
    """Norm and turn of the tokens piece by piece."""
    norm, turn = wan_dit.RMSNorm.forward, wan_dit.rope_apply
    wan_dit.RMSNorm.forward = lambda self, x: torch.cat([norm(self, q) for q in x.split(PIECE, 1)], 1) if x.ndim == 3 and x.shape[1] > PIECE else norm(self, x)
    wan_dit.rope_apply = lambda x, f, h: (torch.cat([turn(q, g, h) for q, g in zip(x.split(PIECE, 1), f.split(PIECE, 0))], 1)
                                          if x.shape[1] > PIECE and f.shape[0] == x.shape[1] else turn(x, f, h))


def invented(torch, model):
    """Weights out of nothing, for --dry."""
    import worldverse.pipelines.checkpoint as ck
    import worldverse.pipelines.worldverse_pipeline as wp

    def denoiser(pipe, index, groups, **k):
        for n, p in list(pipe.named_parameters()):
            if n.startswith(("dit.", "control_branch.")):
                m, q = n.rsplit(".", 1)
                setattr(pipe.get_submodule(m), q, torch.nn.Parameter(torch.full(p.shape, 4e-4, dtype=torch.bfloat16), requires_grad=False))
        return 0

    ck._file = lambda r, n: Path(r) / n
    wp.read_manifest, wp.read_denoiser = ck.read_manifest, denoiser


def all_off(pipe):
    """After a run that broke in the middle: every block and every part back into the computer's memory."""
    for b in (*pipe.dit.blocks, *pipe.control_branch.control_blocks):
        for p, d in b.store:
            p.data = d
    pipe.load_models_to_device([])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("packs", nargs="+", type=Path, metavar="PACK")
    ap.add_argument("--code", type=Path, required=True)
    ap.add_argument("--model", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--size", default="1280x720")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--share", type=float, default=0.84, help="so much of the card this program may take; the rest stays for the screen")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    try:
        width, height = (int(x) for x in a.size.lower().split("x"))
    except ValueError:
        ap.error("--size is written like 1280x720")
    todo = []
    for p in a.packs:
        if not (p / "cameras.npz").is_file():
            ap.error(f"{p} is no pack of plan_drives.py: it has no cameras.npz")
        done = len(list((a.out / p.name).glob("*.png")))
        print(f"{p.name}: {done} of {frames_wanted(p)} frames are there")
        if done < frames_wanted(p):
            todo.append(p)
    if not todo:
        return 0
    if not (a.code / "worldverse").is_dir():
        ap.error(f"{a.code} is no clone of WorldVerse")
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    sys.path.insert(0, str(a.code))
    import torch
    from PIL import Image
    if not torch.cuda.is_available():
        ap.error("this needs an NVIDIA card")
    from worldverse.data import load_scene_inputs, scene_to_pipeline_kwargs
    from worldverse.models import wan_dit
    from worldverse.models.ar_attention import ARLayerCall
    from worldverse.pipelines.loader import build_pipeline, load_inference_config
    from worldverse.utils import inference_options
    dev = torch.device("cuda")
    torch.cuda.set_per_process_memory_fraction(a.share)
    # the package offers a function of the same name, so the module has to be asked for by its full name; without this line a long drive takes 70 GB more memory
    importlib.import_module("worldverse.diffusion.ar_rollout").cache_joint_kv = lambda: False
    in_pieces(torch, wan_dit)
    inference_options.enable_model_offload = swap_blocks(torch, ARLayerCall, dev)
    if a.dry:
        invented(torch, a.model)
    mode, t = json.loads((a.model / "config.json").read_text(encoding="utf-8"))["model_type"], time.time()
    cfg = load_inference_config(str(a.code / "configs" / f"{mode}.yaml"), checkpoint=str(a.model))
    with torch.no_grad():
        pipe = build_pipeline(cfg, torch.device("cpu"), torch.bfloat16, attn_backend="sdpa")
        inference_options.configure_inference(pipe, dict(resident_models=False, kv_cache=True, condition_cache=False, fp8_dit=False, fused_norm_rope=False,
                                                         lightvae_lite=False, fused_sp_qkv=False), dev)
    print(f"model read in {time.time() - t:.0f} s", flush=True)
    failed = []
    for p in todo:
        to = a.out / p.name
        to.mkdir(parents=True, exist_ok=True)
        scene, t = load_scene_inputs(p, width=width, height=height), time.time()
        k, n = scene_to_pipeline_kwargs(scene, device=dev), len(scene.target_poses)
        if cfg.mode == "ar":
            k.pop("num_frames")
            k["ar_first_chunk_size"] = n                       # the whole drive as one piece: its frames agree best

        def save(start, rgb, rendered, to=to):
            for i, x in enumerate(rgb[0]):
                Image.fromarray((x.float().clamp(0, 1) * 255).round().byte().permute(1, 2, 0).cpu().numpy()).save(to / f"{start + i:03d}.png")

        torch.cuda.reset_peak_memory_stats()
        try:
            with torch.no_grad():
                pipe(**k, negative_prompt="", num_inference_steps=int(cfg.num_inference_steps), cfg_scale=float(cfg.cfg_scale), shift=float(cfg.shift), seed=a.seed, stream_output=save)
        except torch.OutOfMemoryError:
            failed.append(p.name)
        if failed and failed[-1] == p.name:                    # outside of the except: only here are the tensors of the broken run free
            print(f"{p.name}: {n} frames do not fit on the card. Going on with the next one", flush=True)
            del k, scene
            all_off(pipe)
            gc.collect()
            torch.cuda.empty_cache()
            continue
        print(f"{p.name}: {n} frames {width}x{height}, {time.time() - t:.0f} s, at most {torch.cuda.max_memory_allocated() / 1e9:.1f} GB of the card", flush=True)
    if failed:
        print(f"{len(failed)} drives did not fit: {', '.join(failed)}. Let nothing else work on the card, or plan shorter drives (plan_drives.py --frames 16)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
