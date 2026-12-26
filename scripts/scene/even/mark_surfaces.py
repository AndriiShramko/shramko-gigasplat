#!/usr/bin/env python3
"""Marks water, glass, mirrors, windows, screens and sky in every picture of a scene. There every camera sees something else, so no drawing may be led over them.

  python scripts/scene/even/mark_surfaces.py SCENE --out MARKS [--sheet marks.jpg]
  python scripts/scene/even/carry_drawing.py SCENE ... --marks MARKS

A network names the surfaces in every picture by itself (get_recogniser.py fetches it once and says what its licence allows). It takes a window for trees in one
picture and names it in the next, so then the pictures vote: a place is marked when enough of the pictures that see it say so (vote_marks.py).

MARKS/not_solid_seen/NAME.png   water, glass, mirrors, windows, screens as named in each picture alone
MARKS/not_solid/NAME.png        the same after the vote; this one is used
MARKS/sky/NAME.png              the sky, its edge brought to the leaves and roofs before it; not voted, because the depth of a sky means nothing
255 = such a surface. NAME is the file name of the picture. A picture that is marked already is not looked at again, so a stopped run goes on.
**Look at the sheet before you go on:** marked places are red (sky) and blue (the rest). A wrong mark costs little (that place keeps its own drawing); water that is not
marked gets the reflection of another camera. A PNG painted by hand in MARKS/not_solid is used as it is, when you paint it after this script.

--by-own-marks DIR  no network: DIR/NAME.png are marks of water, glass and mirrors you have; only the vote is done (a commercial scene, or a better program)
--no-vote           keep the marks of each picture as they are (pictures without depth)
Needs torch; an NVIDIA card makes it about 20 times faster.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import even_io as even  # noqa: E402
import get_recogniser  # noqa: E402
from even_io import io  # noqa: E402

NOT_SOLID = {"water", "sea", "river", "lake", "swimming pool", "pool", "waterfall", "fountain", "mirror", "glass", "windowpane", "window", "screen", "crt screen",
             "television", "monitor", "shower"}
BRIGHTER = ((1.8, 0.6), (1.0, 1.0), (3.0, 0.8))                 # times, power: a night picture is dark for a network taught on day
MEAN, SPREAD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)     # what the network expects of a picture


def draw_masks(self, outputs, pixels, attention_mask_target_size=None):
    """The step of the network that draws its masks, in one multiplication. The library adds 256 layers one by one in Python: the same result, three times slower."""
    import torch
    masks = torch.einsum("bqc,bchw->bqhw", self.mask_embedder(outputs.transpose(0, 1)), pixels)
    near = torch.nn.functional.interpolate(masks, size=attention_mask_target_size, mode="bilinear", align_corners=False)
    return masks, (near.sigmoid().flatten(2) < 0.5).repeat_interleave(self.num_heads, 0)


class Network:
    """Shares of the named surfaces in a picture (colours 0 to 1), about a quarter of its input size."""

    def __init__(self):
        at = get_recogniser.folder()
        sys.path.insert(0, str(at / "packages"))
        import torch
        from transformers import Mask2FormerForUniversalSegmentation
        from transformers.models.mask2former.modeling_mask2former import Mask2FormerMaskPredictor
        self.as_published, Mask2FormerMaskPredictor.forward = Mask2FormerMaskPredictor.forward, draw_masks
        self.torch, self.device = torch, "cuda" if torch.cuda.is_available() else "cpu"
        self.net = Mask2FormerForUniversalSegmentation.from_pretrained(str(at), use_safetensors=True, local_files_only=True).to(self.device).eval()
        names = {int(k): v for k, v in self.net.config.id2label.items()}
        parts = {k: {p.strip().lower() for p in v.replace(";", ",").split(",")} for k, v in names.items()}
        self.not_solid = [k for k, p in parts.items() if p & NOT_SOLID]
        self.sky = [k for k, p in parts.items() if "sky" in p]

    def look(self, pictures, classes, short, long):
        """One map per picture (all of one size): the share of ``classes`` at every place."""
        torch, F = self.torch, self.torch.nn.functional
        h, w = pictures[0].shape[:2]
        k = min(short / min(h, w), long / max(h, w))
        h, w = round(h * k), round(w * k)
        H, W = -(-h // 32) * 32, -(-w // 32) * 32
        x = np.stack([(np.asarray(Image.fromarray((p * 255 + 0.5).astype(np.uint8)).resize((w, h), Image.BILINEAR), np.float32) / 255 - MEAN) / SPREAD for p in pictures])
        x = torch.tensor(x, dtype=torch.float32, device=self.device).permute(0, 3, 1, 2)
        seen = torch.zeros(len(x), H, W, dtype=torch.long, device=self.device)
        seen[:, :h, :w] = 1
        with torch.no_grad(), torch.autocast(self.device, dtype=torch.float16 if self.device == "cuda" else torch.bfloat16, enabled=self.device == "cuda"):
            r = self.net(pixel_values=F.pad(x, (0, W - w, 0, H - h)), pixel_mask=seen)
        s = torch.einsum("nqc,nqhw->nchw", r.class_queries_logits.float().softmax(-1)[..., :-1], r.masks_queries_logits.float().sigmoid())
        s = s[:, classes].sum(1) / s.sum(1).clamp_min(1e-6)
        return s[:, :max(1, round(h * s.shape[1] / H)), :max(1, round(w * s.shape[2] / W))]


def to_edges(torch, share, picture, size, r=12, eps=2e-4):
    """Brings the edge of a coarse map to the edges of the picture (guided filter); stars are taken out first, a star is no edge."""
    F = torch.nn.functional
    h, w = size
    p = F.interpolate(share[None, None], (h, w), mode="bilinear")
    g = torch.tensor(picture @ even.LIGHT, dtype=torch.float32, device=share.device)[None, None].sqrt()
    g = -F.max_pool2d(-F.max_pool2d(g, 1), 1)
    g = torch.stack([torch.roll(g, (i, j), (2, 3)) for i in (-1, 0, 1) for j in (-1, 0, 1)]).median(0).values

    def box(q):
        return F.avg_pool2d(F.pad(q, (r,) * 4, mode="replicate"), 2 * r + 1, 1)

    mg, mp = box(g), box(p)
    k = (box(g * p) - mg * mp) / (box(g * g) - mg * mg + eps)
    return (box(k) * g + box(mp - k * mg)).clamp(0, 1)[0, 0]


def name_surfaces(scene, F, out, log=print):
    """The network looks at every picture that has no marks yet. Returns how many it looked at."""
    todo = [f for f in F if not all((out / d / f"{even.stem(f)}.png").is_file() for d in ("not_solid_seen", "sky"))]
    if not todo:
        return 0
    net = Network()
    torch, t0 = net.torch, time.time()
    for n, f in enumerate(todo, 1):
        x = np.asarray(Image.open(scene / f["file_path"]).convert("RGB"), np.float32) / 255
        h, w = x.shape[:2]
        lit = np.clip(x * min(3, max(1, 0.35 / max(0.02, float(x.mean())))), 0, 1) ** 0.8
        s = net.look([lit], net.not_solid, 512, 928)
        s = torch.nn.functional.interpolate(s[None], (h // 2, w // 2), mode="bilinear")[0, 0]
        tries = net.look([np.clip(x * a, 0, 1) ** b for a, b in BRIGHTER], net.sky, 576, 1024)
        sky = to_edges(torch, tries.sort(0).values[1:].mean(0), x, (h, w))                       # the two that see most of it
        for d, m in (("not_solid_seen", s), ("sky", sky)):
            save(out / d / f"{even.stem(f)}.png", (m.clamp(0, 1) * 255).byte().cpu().numpy())
        if n % 200 == 0 or n == len(todo):
            log(f"  {n} of {len(todo)} pictures, {(time.time() - t0) / n:.2f} s each", flush=True)
    return len(todo)


def save(path, m):
    """A whole file or none: a stopped run must not leave half a mark behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    Image.fromarray(m).save(part, format="PNG", compress_level=1)
    part.replace(path)


def sheet(scene, F, out, to, most=24, w=480):
    """Pictures from all over the scene with their marks laid over: red the sky, blue the rest. Pictures with marks come first."""
    def share(f, d):
        p = out / d / f"{even.stem(f)}.png"
        return float((np.asarray(Image.open(p).resize((48, 27))) > 110).mean()) if p.is_file() else 0.0

    marked = sorted(F, key=lambda f: -share(f, "not_solid"))[:most // 2]
    rest = [f for f in F if f not in marked]
    tiles = []
    for f in [*marked, *rest[::max(1, len(rest) // max(1, most - len(marked)))]][:most]:
        im = Image.open(scene / f["file_path"]).convert("RGB")
        im = im.resize((w, round(w * im.height / im.width)))
        x = np.asarray(im, np.float32) / 255
        x = np.clip(x * min(3, max(1, 0.35 / max(0.02, float(x.mean())))), 0, 1)
        for d, colour in (("sky", (0.6, 0.05, 0.05)), ("not_solid", (0.05, 0.15, 0.6))):
            p = out / d / f"{even.stem(f)}.png"
            if p.is_file():
                m = np.asarray(Image.open(p).convert("L").resize(im.size)) > 110
                x[m] = x[m] * 0.45 + np.array(colour)
        tiles.append((x.clip(0, 1) * 255).astype(np.uint8))
    h, wide = max(t.shape[0] for t in tiles), min(4, len(tiles))
    s = np.zeros((h * -(-len(tiles) // wide), w * wide, 3), np.uint8)
    for i, t in enumerate(tiles):
        s[i // wide * h:i // wide * h + t.shape[0], i % wide * w:i % wide * w + w] = t
    to.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(s).save(to, quality=85)


def deep(scene, F, seen, most=60):
    """Share of all pixels that are marked as water and have no depth: the deep behind a sunken place, or the open sea."""
    got = []
    for f in F[::max(1, len(F) // most)]:
        p = seen / f"{even.stem(f)}.png"
        if p.is_file():
            z = np.asarray(even.raw_depth(scene, f), np.float32)
            m = np.asarray(Image.open(p).convert("L").resize(z.shape[::-1], Image.BILINEAR)) > 127
            got.append((m & ~(np.isfinite(z) & (z > 0))).mean())
    return float(np.mean(got)) if got else 0.0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--sheet", type=Path)
    ap.add_argument("--by-own-marks", type=Path, metavar="DIR")
    ap.add_argument("--no-vote", action="store_true")
    a = ap.parse_args(argv)
    import vote_marks
    _, F = even.pictures(a.scene)
    if a.by_own_marks:
        seen = a.by_own_marks
    else:
        if get_recogniser.switched_off():
            io.die("GIGASPLAT_MARKS is off, so the network is left out. Give marks made by hand or with another program: --by-own-marks DIR")
        if not get_recogniser.ready():
            io.die("the network is not here yet: python scripts/scene/even/get_recogniser.py (once; it says what the licence allows)")
        print(f"{len(F)} pictures; the network names water, glass, mirrors, screens and sky", flush=True)
        name_surfaces(a.scene, F, a.out)
        seen = a.out / "not_solid_seen"
    if a.no_vote or not all(f.get("depth_file_path") for f in F):
        print("no vote" + ("" if a.no_vote else ": not every picture has depth") + "; each picture keeps its own marks")
        for f in F:
            if (seen / f"{even.stem(f)}.png").is_file():
                even.link(seen / f"{even.stem(f)}.png", a.out / "not_solid" / f"{even.stem(f)}.png")
    else:
        vote_marks.vote(a.scene, F, seen, a.out / "not_solid")
        d = deep(a.scene, F, seen)
        if d > 0.03 and (a.out / "sky").is_dir():
            print(f"NOTE {d:.0%} of the pictures is water without any depth. Does the place lie under water or by the open sea? Then this is its sky, before the sky step:\n"
                  f"  python scripts/scene/sky/far_water.py {a.scene} --marks {a.out} --out {a.out / 'far'}      then sky_marks.py with --marks {a.out / 'far'}")
    if a.sheet:
        sheet(a.scene, F, a.out, a.sheet)
        print(f"look at it before you go on: {a.sheet}")
    print(f"written: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
