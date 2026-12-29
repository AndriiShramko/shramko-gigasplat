"""One request of views to World Labs Atlas: put together, checked without cost, and sent only with --paid-send and under a cap. The views come back as a results folder.

  python scripts/scene/send_request.py WORK --walk WALK.json                                             once: the person's own frames are what is known
  python scripts/scene/send_request.py WORK --name r1 --cameras PLAN/request-1-cameras.json --budget N    puts it together and checks it: free
  ... the same line with --paid-send                                                                      sends it; the credits are gone then

WORK          a folder outside the repository. It keeps known.json (every known frame: camera, asset numbers, files), prompt.txt, journal.jsonl (what was sent and what it may have
              cost) and for each request NAME.json (the body) and NAME/ (the views with operation.json, as atlas_to_scene.py reads them)
--walk        frames.json of first_folder.py (a photo measured by the service, a walk) or of scripts/web_import/download.py (a walk in the web app); its pictures lie in frames/ beside it.
              Given again with more frames it takes the place of the one before
--prompt      a text file, the words every request hears: two or three plain sentences about the place, its light and its style. Kept as prompt.txt
--context     what goes along besides the walk: request-N-context.json of pick_context.py (names like images/r1_05.jpg), or names with commas. Without it: the walk alone.
              A frame's name is NUMBER for the walk (000) and REQUEST_NUMBER for a view (r1_05)
--scene       the scene folder that --context was picked from: its views.json tells which view images/072.jpg is.
--leave-out   names that must not go along (a view that was voted down, a frame the service refused)
--only        numbers of the cameras to ask for, from 0; without it all

Before anything is sent the body is held against the service's own description of a request, the frames are counted (32 views at most, 90 frames of context), and the price is worked out
from the rate card of 22 December 2026: 50 credits for the first view with depth, 10 for each further one. --budget is the cap for everything this WORK folder has ever sent.
Requests round things that stand far apart need not wait for each other: start them some seconds apart, each picks its context from the same scene; build the scene when all are home.
The confidence maps of generated views never go along: twice they were refused and the whole ring with them. A request that was sent is never sent again under the same name.
The key is read from the environment (WLT_API_KEY, or the variable named by --key-var), and is never printed or written.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2])]
import scene_io as io  # noqa: E402

FIRST, NEXT = io.FIRST, io.NEXT                                # credits for a view with depth
MOST_VIEWS, MOST_CONTEXT = 32, 90


def price(views):
    return FIRST + NEXT * (views - 1)


def known_of(work):
    f = Path(work) / "known.json"
    return io.read_json(f) if f.is_file() else []


def take_walk(work, walk):
    """The person's own frames become the first known ones."""
    folder, out = Path(walk).parent / "frames", []
    for f in io.read_json(walk)["frames"]:
        name = f"{f['n']:03d}"
        picture = next((p for e in (".jpg", ".png", ".webp", ".jpeg") if (p := folder / (name + e)).is_file()), folder / (name + ".jpg"))
        files = {k: str(p.resolve()) for k, p in (("image", picture), ("depth", folder / (name + "-depth.exr")))}
        if missing := [p for p in files.values() if not Path(p).is_file()]:
            io.die(f"{missing[0]} is not there; scripts/scene/first_folder.py makes this file and its folder")
        if not (f.get("image") and f.get("depth")):
            io.die(f"frame {name} has no asset number in {walk}, so it cannot go along")
        out.append(dict(name=name, request="walk", camera=f["camera"], image=f["image"], depth=f["depth"], files=files))
    old = [k for k in known_of(work) if k["request"] != "walk"]
    io.write_json(Path(work) / "known.json", out + old)
    return out


def names_of(context, scene=None):
    if not context:
        return []
    raw = io.read_json(context) if Path(context).is_file() else context.split(",")
    names = {Path(f["file"]).stem: f["name"] for f in io.notes_of(scene)["frames"]} if scene else {}
    if scene and not names:
        io.die(f"{scene} has no views.json: which view a picture is cannot be told")
    return [names.get(n, n) for x in raw if (n := Path(x.strip()).stem)]


def frame(k):
    """A known frame as the service wants it: picture, depth, camera. No confidence map."""
    return {"imageAsset": {"assetId": k["image"]}, "camera": k["camera"], "depth": {"depthAsset": {"assetId": k["depth"]}}}


def put_together(known, cameras, context, leave_out, prompt, seed):
    by_name = {k["name"]: k for k in known}
    if lost := [n for n in [*context, *leave_out] if n not in by_name]:
        io.die(f"no known frame has the name {', '.join(lost[:5])}")
    along = [k["name"] for k in known if k["request"] == "walk"] + context
    along = [n for n in dict.fromkeys(along) if n not in leave_out]
    if not along:
        io.die("no frame goes along: the service would draw another world")
    if len(along) > MOST_CONTEXT:
        io.die(f"{len(along)} frames go along, more than {MOST_CONTEXT}: pick those that show the same surfaces from the nearest angle (growth/pick_context.py)")
    if not 0 < len(cameras) <= MOST_VIEWS:
        io.die(f"{len(cameras)} views: a request takes 1 to {MOST_VIEWS}")
    shape = {(c["intrinsics"]["width"], c["intrinsics"]["height"]) for c in [*cameras, *(by_name[n]["camera"] for n in along)]}
    if len(shape) > 1:
        io.die(f"pictures of several sizes in one request: {sorted(shape)}")
    body = {"contextFrames": [frame(by_name[n]) for n in along], "targetCameras": cameras, "prompt": prompt, "enhancePrompt": False, "returnDepth": True, "modelParameters": {"seed": seed}}
    return body, along


def hashes_of(known):
    """asset number -> sha256 of its file, so that the journal knows a request by what is in it."""
    from gigasplat.api.assets import sha256_file
    return {k[what]: sha256_file(k["files"][what]) for k in known for what in ("image", "depth")}


def wrong(body):
    from gigasplat.api.mock import component, schema_errors
    return [f"{'.'.join(map(str, e['loc'][1:]))}: {e['msg']}" for e in schema_errors(component("AtlasGenerateRequest"), body)]


def fetch(client, response, folder, name):
    """The views of an answer as files, operation.json beside them with the path of each, and what is known of them now."""
    folder.mkdir(parents=True, exist_ok=True)
    frames, new = [], []
    for i, f in enumerate(response["frames"]):
        d = f.get("depth") or {}
        got = {"image": (f["imageAsset"], f"{name}_{i:02d}.jpg"), "depth": (d.get("depthAsset"), f"{name}_{i:02d}-depth.exr"), "confidence": (d.get("confidenceAsset"), f"{name}_{i:02d}-confidence.png")}
        for asset, file in got.values():
            if asset and not (folder / file).is_file():
                client.download(asset, folder / file)
        put = {k: {"assetId": a["assetId"], "path": file} for k, (a, file) in got.items() if a}
        frames.append({"imageAsset": put["image"], "camera": f["camera"], "depth": {k + "Asset": put[k] for k in ("depth", "confidence") if k in put}})
        new.append(dict(name=f"{name}_{i:02d}", request=name, camera=f["camera"], image=put["image"]["assetId"], depth=put["depth"]["assetId"],
                        files={k: str((folder / got[k][1]).resolve()) for k in ("image", "depth")}))
    io.write_json(folder / "operation.json", {"response": {"frames": frames, "promptUsed": response.get("promptUsed")}})
    return new


def send(work, name, body, known, cost, budget, key, client=None):
    from gigasplat.api.client import AtlasClient
    from gigasplat.jobs.budget import BudgetGuard, BudgetRefused
    from gigasplat.jobs.journal import Journal, TaskRequest
    from gigasplat.jobs.profiles import SecretKey
    client = client or AtlasClient(SecretKey(key), profile="own")
    with client:
        guard = BudgetGuard.for_backend(client.backend, budget, profile=client.profile)
        request = TaskRequest(project=work.name, scene=work.name, level=0, request_id=name, task="atlasGenerate", body=body, credits_est=cost, price_known=True,
                              profile=client.profile, backend=client.backend, asset_hashes=hashes_of(known))
        start = time.time()
        try:
            r = client.run_task(Journal(work / "journal.jsonl"), request, guard)
        except BudgetRefused as e:
            io.die(f"not sent: {e}")
        if not r.succeeded:
            io.die(f"the service answered {r.line.get('error_code')}: {r.line.get('error_detail') or r.line['state']}. The journal keeps it; look before you send anything else")
        new = fetch(client, r.operation.response if isinstance(r.operation.response, dict) else r.operation.response.model_dump(), work / name, name)
        print(f"{len(new)} views in {work / name}, {time.time() - start:.0f} s")
        return new


def main(argv=None, client=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work", type=Path)
    ap.add_argument("--walk", type=Path)
    ap.add_argument("--prompt", type=Path, help="the words every request hears; kept as WORK/prompt.txt")
    ap.add_argument("--name")
    ap.add_argument("--cameras", type=Path, help="request-N-cameras.json of a planner")
    ap.add_argument("--only", help="numbers of the cameras to ask for, with commas")
    ap.add_argument("--context")
    ap.add_argument("--scene", type=Path)
    ap.add_argument("--leave-out", default="")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--budget", type=float, help="cap in credits for all requests of WORK together")
    ap.add_argument("--key-var", default="WLT_API_KEY")
    ap.add_argument("--paid-send", action="store_true")
    a = ap.parse_args(argv)
    a.work.mkdir(parents=True, exist_ok=True)
    if a.prompt:
        (a.work / "prompt.txt").write_text(a.prompt.read_text(encoding="utf-8").strip(), encoding="utf-8")
    if a.walk:
        print(f"{len(take_walk(a.work, a.walk))} frames of the walk are known")
    if not a.name:
        return 0
    if not a.name.replace("-", "").isalnum() or a.name == "walk":
        io.die("--name: letters, digits and - only")
    known, words = known_of(a.work), a.work / "prompt.txt"
    if not known or not words.is_file() or not a.cameras:
        io.die("first the walk (--walk), the words (--prompt) and the cameras (--cameras)")
    cameras = io.read_json(a.cameras)
    if a.only:
        cameras = [cameras[int(i)] for i in a.only.split(",")]
    body, along = put_together(known, cameras, names_of(a.context, a.scene), names_of(a.leave_out), words.read_text(encoding="utf-8"), a.seed)
    if errors := wrong(body):
        io.die("the service would refuse it: " + "; ".join(errors[:3]))
    cost = price(len(cameras))
    file = a.work / f"{a.name}.json"
    if any(k["request"] == a.name for k in known):
        io.die(f"{a.name} was sent already, its views are known")
    if twin := next((n for n in dict.fromkeys(k["request"] for k in known if k["request"] != "walk") if io.read_json(a.work / f"{n}.json") == body), None):
        io.die(f"{twin} asked for exactly this already; another drawing of it needs another --seed")
    io.write_json(file, body)
    print(f"{a.name}: {len(cameras)} views, {len(along)} frames go along ({sum(n.isdigit() for n in along)} of the walk), {cost} credits by the rate card; the body is {file}")
    if not a.paid_send:
        print("nothing was sent. With the person's yes to this number: the same line with --paid-send")
        return 0
    if a.budget is None:
        io.die("--paid-send needs --budget, the cap for all requests of this folder together")
    key = os.environ.get(a.key_var, "").strip()
    if not key and client is None:
        io.die(f"no key in the environment variable {a.key_var}")
    new = send(a.work, a.name, body, known, cost, a.budget, key, client)
    io.write_json(a.work / "known.json", io.read_json(a.work / "known.json") + new)      # read again: another request may have come home meanwhile
    return 0


if __name__ == "__main__":
    sys.exit(main())
