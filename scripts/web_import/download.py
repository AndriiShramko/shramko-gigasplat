"""Step 1b: group the operations into walks and download every frame, source image and splat. Read-only, free.

Usage: python -X utf8 scripts/web_import/download.py [work/web]
Needs <out>/index.json and <out>/ops/*.trace.json from fetch_ops.py.
Writes <out>/frames/NNN.<ext> (+ NNN-depth, NNN-confidence), <out>/source/, <out>/splats/,
<out>/frames.json (our table) and <out>/cameras.json (the Atlas extension's import manifest).
"""
from __future__ import annotations

import collections
import concurrent.futures as cf
import json
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import atlas_read as ar  # noqa: E402
import wi_out  # noqa: E402

out = wi_out.out_dir()
index = json.loads((out / "index.json").read_text(encoding="utf-8"))
traces = {i["id"]: json.loads((out / "ops" / f"{i['id']}.trace.json").read_text(encoding="utf-8")) for i in index}


def aid(ref):
    return (ref or {}).get("assetId")


# --- frames in generation order: the posed photo(s) first, then every atlasGenerate response -------------------
frames = []
for i in index:
    tr = traces[i["id"]]
    if i["task"] not in ("images2PosedRGBD", "atlasGenerate"):
        continue
    rq, rs = tr["request"], tr["response"] or {}
    for k, f in enumerate(rs.get("frames") or []):
        intr = f["camera"]["intrinsics"]
        ctx = rq.get("contextFrames") or []
        frames.append({
            "n": len(frames), "op": i["id"], "task": i["task"], "t": i["createdAtSecs"], "time": i["time"],
            "camera": f["camera"], "image": aid(f["imageAsset"]), "depth": aid((f.get("depth") or {}).get("depthAsset")),
            "confidence": aid((f.get("depth") or {}).get("confidenceAsset")),
            "hfov": round(2 * math.degrees(math.atan(intr["width"] / (2 * intr["fx"]))), 1),
            "ctx_images": [aid(c["imageAsset"]) for c in ctx],
            "source_image": aid(rq["frames"][k]["imageAsset"]) if i["task"] == "images2PosedRGBD" else None,
            "seed": (rq.get("modelParameters") or {}).get("seed"),
            "prompt_len": len(rq.get("prompt") or ""),
        })


# --- the walk's camera of a frame = the camera the later requests send with it (context / posed frames) ----------
# The posed photo's own response (images2PosedRGBD) is in the posing op's world; the web app turns that world about
# +Y (36.87 deg in both of his accounts) before the walk, and the generated frames live in the walk's world
# (pose_check.py: the images agree with the context camera within 0.3 deg, with the response one by 37 deg).
def _same_extrinsics(a, b):
    qa, qb = a.get("quaternion"), b.get("quaternion")
    if qa is None or qb is None or a.get("coordinateSystem") != b.get("coordinateSystem"):
        return qa is None and qb is None
    dot = abs(sum(x * y for x, y in zip(qa, qb))) / math.sqrt(sum(x * x for x in qa) * sum(y * y for y in qb))
    return dot > 1 - 1e-9 and max(abs(x - y) for x, y in zip(a["position"], b["position"])) < 1e-6


walk_cam = {}
for i in index:
    rq = (traces[i["id"]].get("request") or {})
    for c in (rq.get("contextFrames") or []) + (rq.get("posedFrames") or []):
        a = aid(c.get("imageAsset"))
        if a and (c.get("camera") or {}).get("extrinsics") and a not in walk_cam:
            walk_cam[a] = c["camera"]
for f in frames:
    c = walk_cam.get(f["image"])
    if c and f["camera"].get("extrinsics") and not _same_extrinsics(c["extrinsics"], f["camera"]["extrinsics"]):
        f["camera_response"] = f["camera"]
        f["camera"] = {**f["camera"], "extrinsics": c["extrinsics"]}
        print(f"frame {f['n']:03d} ({f['task']}): camera from the walk's context, not from its own response")
by_image = {f["image"]: f["n"] for f in frames}

# --- context links, walks (connected components over context use) and the splats run ---------------------------
parent = list(range(len(frames)))


def find(a):
    while parent[a] != a:
        parent[a] = parent[parent[a]]
        a = parent[a]
    return a


foreign_ctx = collections.Counter()
for f in frames:
    f["ctx"] = sorted(by_image[a] for a in f["ctx_images"] if a in by_image)
    for a in f["ctx_images"]:
        if a not in by_image:
            foreign_ctx[a] += 1
    for c in f["ctx"]:
        parent[find(c)] = find(f["n"])
roots = {}
for f in frames:
    f["walk"] = roots.setdefault(find(f["n"]), len(roots) + 1)

splat_ops = [i for i in index if i["task"] == "posedImages2Splats"]
splat_assets, splat_inputs = [], set()
for i in splat_ops:
    tr = traces[i["id"]]
    used = {aid(p["imageAsset"]) for p in tr["request"]["posedFrames"]}
    splat_inputs |= used
    for count, ref in ((tr["response"] or {}).get("refinedSplats") or {}).items():
        splat_assets.append((i["id"], f"refined_{count}", aid(ref)))
    if (tr["response"] or {}).get("draftSplat"):
        splat_assets.append((i["id"], "draft", aid(tr["response"]["draftSplat"])))
    print(f"splats op {i['id'][:8]}: {len(used)} posed frames, refine={tr['request'].get('refine')}, "
          f"in our frames {len(used & set(by_image))}, foreign {len(used - set(by_image))}")
for f in frames:
    f["in_splats"] = f["image"] in splat_inputs
enh = [traces[i["id"]] for i in index if i["task"] == "atlasEnhancePrompt"]
source_assets = {f["source_image"] for f in frames if f["source_image"]} | set(foreign_ctx) | {
    aid(im) for t in enh for im in t["request"].get("images") or []} | (splat_inputs - set(by_image))

# --- download ---------------------------------------------------------------------------------------------------
MAGIC = [(b"\x89PNG", ".png"), (b"\xff\xd8", ".jpg"), (b"v/1\x01", ".exr"), (b"RIFF", ".webp"), (b"II*\x00", ".tif"),
         (b"MM\x00*", ".tif"), (b"ply", ".ply"), (b"\x1f\x8b", ".spz"), (b"\x93NUMPY", ".npy")]


def ext_of(b):
    return next((e for m, e in MAGIC if b.startswith(m)), ".bin")


def get_asset(asset_id, stem: pathlib.Path):
    done = list(stem.parent.glob(stem.name + ".*"))
    if done:
        return done[0], done[0].stat().st_size
    url = ar.call("POST", f"/assets/{asset_id}:createReadUrl")["readUrl"]
    data = ar.fetch_signed(url)
    p = stem.with_suffix(ext_of(data))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p, len(data)


jobs = []
for f in frames:
    s = f"{f['n']:03d}"
    jobs.append((f, "image", f["image"], out / "frames" / s))
    if f["depth"]:
        jobs.append((f, "depth", f["depth"], out / "frames" / f"{s}-depth"))
    if f["confidence"]:
        jobs.append((f, "confidence", f["confidence"], out / "frames" / f"{s}-confidence"))
for k, a in enumerate(sorted(source_assets)):
    jobs.append((None, "source", a, out / "source" / f"source_{k:02d}_{a[-8:]}"))
for op, name, a in splat_assets:
    jobs.append((None, "splat", a, out / "splats" / f"{name}_{op[:8]}"))

sizes = collections.Counter()
counts = collections.Counter()
with cf.ThreadPoolExecutor(8) as ex:
    futs = {ex.submit(get_asset, a, stem): (f, kind) for f, kind, a, stem in jobs}
    for fu in cf.as_completed(futs):
        f, kind = futs[fu]
        p, n = fu.result()
        sizes[kind] += n
        counts[kind] += 1
        if f is not None:
            f[kind + "_file"] = p.relative_to(out).as_posix()

for f in frames:
    f.pop("ctx_images")
(out / "frames.json").write_text(json.dumps({"frames": frames, "splats": [
    {"op": op, "name": name, "file": next((out / "splats").glob(f"{name}_{op[:8]}.*")).relative_to(out).as_posix()}
    for op, name, a in splat_assets]}, indent=1), encoding="utf-8")
manifest = [{"camera": f["camera"], "imageAsset": {"localPath": f["image_file"]},
             "depth": {"depthAsset": {"localPath": f["depth_file"]},
                       "confidenceAsset": {"localPath": f["confidence_file"]}}} for f in frames]
(out / "cameras.json").write_text(json.dumps({"frames": manifest}, indent=1), encoding="utf-8")

print("frames:", len(frames), "walks:", len(roots), dict(collections.Counter(f["walk"] for f in frames)))
print("foreign context assets (not a response):", len(foreign_ctx), "source assets:", len(source_assets))
print("frames in splats:", sum(f["in_splats"] for f in frames), "not in splats:",
      [f["n"] for f in frames if not f["in_splats"]])
print("hfov:", dict(collections.Counter(f["hfov"] for f in frames)))
print("ctx count min/max:", min(len(f["ctx"]) for f in frames[1:]), max(len(f["ctx"]) for f in frames[1:]))
gaps = [round((frames[k + 1]["t"] - frames[k]["t"]) / 60, 1) for k in range(len(frames) - 1)]
print("largest time gaps (min):", sorted(gaps)[-5:])
print("downloaded:", dict(counts), "MB:", {k: round(v / 1e6, 1) for k, v in sizes.items()},
      "total MB:", round(sum(sizes.values()) / 1e6, 1))
print("ext:", dict(collections.Counter(p.suffix for p in (out / "frames").iterdir())))
