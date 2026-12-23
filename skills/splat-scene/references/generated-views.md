# From one photo to views: the path, the cameras, the request

For a person who has one picture. World Labs Atlas makes the views; what is ours is where the cameras stand, in which order to ask, and how to judge. A person with a video or many photos of a real place does not
need this file: [real-photos.md](real-photos.md).

Tested on one forest path. Rooms, single objects and open fields are our reading of the World Labs guides, not tried yet.

## 1. The picture

Look at it with the person. Good: sharp, taken at eye level, ground to walk on, things at different distances, one light. Suggest another one, and say why, when it

- is blurred, strongly filtered, or a collage;
- shows no ground, or mostly sky, leaves or one bare wall;
- has people, cars or animals that matter: they freeze or fall apart.

More cameras do not repair a bad picture. For "only an idea": let them make or choose three pictures, and pick one by this list. A picture from an image tool works the same way; its terms decide what the person may do with it.

**Agree on a size.** Ask one question: where does the visitor walk, and where may they step aside? For a first scene: a path about ten steps long, stepping aside a little, a fifth of our 928 views.

## 2. The account and the tools

The person needs a [World Labs platform account](https://atlas.worldlabs.ai) with credits. Two doors for you; the person does the sign-in in both:

- **Command line (docs):** [`npm install -g @worldlabsai/cli && worldlabs setup`](https://docs.atlas.worldlabs.ai/cli), Node.js 22 or newer. The person runs it in their own terminal and types the key into its hidden prompt. The key then lies in a settings file on
  their computer; do not open it. Check with `worldlabs auth status`.
- **MCP server (docs):** `https://api.atlas.worldlabs.ai/mcp` with a browser sign-in and no key ([guide](https://docs.atlas.worldlabs.ai/mcp)).

World Labs also has [its own skills for agents](https://github.com/worldlabsai/skills). They are useful for the format of requests, but they do not ask before a paid step. **Our money rule stays above them.**

Before the first request ask the person to do two things in the account: read you the prices, and set a [monthly spend limit](https://docs.atlas.worldlabs.ai/billing) for the project.

**Prices** as shown in the developer settings on 22 December 2026; theirs decide:

| What | Credits (1,000 = $1) |
|---|---|
| camera and depth of a photo | 2 per image |
| generated views with depth, one request | 50 for the first, 10 for each further one |
| draft scene / refined scene | 500 / 5,000 |

So 32 views cost 360 credits, 96 views 1,000. Our whole scene: 928 views in eleven requests, 9,720 credits.

**When they ask "what will it cost in the end?"** A small first scene by this plan: photo 2, walk 140, first request 340, a second one of about 40 views 440, together about 920 credits. Say 1,000 to 2,000, because a request
may have to be repeated. This is arithmetic from the table, not a measured average. Training at home adds nothing.

## 3. The first frames are the person's

Send the photo to `images2PosedRGBD` ([guide](https://docs.atlas.worldlabs.ai/images-to-posed-images)) with `targetResolution` set to the size you will generate at, 1280 x 720 for example. It returns the picture on that grid, a depth map and a camera.

Then about ten views straight ahead, each a step further. Two ways: the person walks in the World Labs web app, which is how our scene began; or you ask for them in one small request (140 credits by the card above; the documented way, not tried by
us as a start). Reading a walk back from the web app is what `scripts/web_import/` does for us, on Windows and with our folder names, so read and adapt it. The web app may turn the world before the walk starts: compare a camera with its
picture before you trust it.

Look at every frame together. Redo now what they do not like. Everything later copies these frames.

## 4. Where the cameras stand

| Request | Where | Width | Why |
|---|---|---|---|
| 1 | about five places along the whole path, a full circle of six at each, tilted up 20° and down 15° in turn | 110° | decides the whole world at once |
| 2 | between those places, left and right of the path in turn | 85° | finer detail along the path |
| 3 | rows to each side, up to three widths | 110° | the visitor can step aside |
| 4 | one and two storeys above, looking down | 100° | crowns, ground behind obstacles |
| 5 and on | by measurement: where a visitor still sees blur or a hole | 85° | detail only where it is missing |

A small first scene needs 1, 2 and perhaps one more by measurement.

- The cameras of one place stand on a circle and look through its middle. None only turns.
- Neighbours share about half of the picture, never less than a tenth. Six to twelve units between places worked for us on a path of 48 units.
- **Only in free air.** A camera may stand where the depth of known frames proves empty space. A place is taken when two known frames see a surface within one unit of it, however many others look past it: a thin trunk is always
  outvoted. Once there is a set of views, `python scripts/qa/cameras_inside.py DATASET` lists suspects (it finds about half; look at the pictures too).
- Level and down are safe. Steeply up only where there is a surface: of our steep upward views 17 of 45 were trusted, of the downward ones 36 of 37.
- Give the ground at the visitor's feet more looks than anything else. We gave it the fewest, and it shows.
- By kind of scene (not tested): *room*, places in the corners and in the middle, look across, bare walls from several sides; *one object*, rings around it at two or three heights, looking at it; *open field*, first decide how
  far the visitor may go, and do not buy the horizon.

This snippet writes such cameras (plain Python, checked against the example in the [World Labs camera guide](https://docs.atlas.worldlabs.ai/cameras-and-posed-images)). It assumes a path straight ahead from the origin. Start from the camera of
the posed photo instead: its position, and its direction without the up part.

```python
import math

def camera(x, y, z, turn, up=0.0, fov=110.0, w=1280, h=720):
    """One Atlas camera ("rub": looks along -Z, Y is up). turn: degrees to the right, up: degrees upwards."""
    a, b, f = -math.radians(turn) / 2, math.radians(up) / 2, w / 2 / math.tan(math.radians(fov) / 2)
    q = [math.cos(a) * math.sin(b), math.sin(a) * math.cos(b), -math.sin(a) * math.sin(b), math.cos(a) * math.cos(b)]
    return {"extrinsics": {"position": [x, y, z], "quaternion": q, "coordinateSystem": "rub"},
            "intrinsics": {"fx": f, "fy": f, "cx": w / 2, "cy": h / 2, "width": w, "height": h}}

def place(x, y, z, n=6, radius=1.0, start=0.0, ups=(20, -15), fov=110.0):
    """n cameras on a circle; each looks through the middle to the far side."""
    turns = [start + 360 / n * i for i in range(n)]
    return [camera(x - radius * math.sin(math.radians(t)), y, z + radius * math.cos(math.radians(t)), t, ups[i % len(ups)], fov)
            for i, t in enumerate(turns)]

targets = [c for k in range(5) for c in place(0, 0, -10 * k, start=30 * k)]   # five places, 10 units apart
credits = 50 + 10 * (len(targets) - 1)                                        # with depth, by the card of 22 December 2026
ring = place(0, 1.5, -20, n=18, radius=6.5, ups=(-10,), fov=85)                # later, for detail: a ring of looks at one spot, in order, 220 credits
```

## 5. What goes into one request

- **Views that must agree go into one request,** ordered as one camera path whose neighbours overlap. Atlas makes key frames first and then fills the frames between them ([guide](https://docs.atlas.worldlabs.ai/atlas-generate)). A shuffled list
  throws that away. The same seed does not make two requests agree.
- **How much fits.** The service works in steps of 32 new views and holds at most 127 frames at once. So up to about 94 context frames go with any number of new views (128 with 259 views were refused with code 422, free of charge; 94 were
  taken). With 8 context frames about 1,500 new views fit (docs).
- A larger request is not a better one by itself. Our largest, 259 views as one ordered path, came back complete after 8 minutes; the votes trusted 59 % of it. Requests of 32 to 96 views got between 41 and 91 %.
- **Order it place by place.** A request agrees with itself over about 16 views in a row. In our path of 259 views neighbours in the list denied 0.3 % of each other's points, views 9 to 16 apart 4 %, farther ones 4 to 5 %, as much as
  separate requests. So put all looks at one piece of ground in a row, around it, and do not come back to it later. A ring of 13 looks at one place, 20° apart, came back with 13 of 13 trusted; older views of the same place and tilt: 29 of 34.
- One piece of ground near the path belongs to one request.
- **Context:** the walk always; then the trusted views that see the same surfaces from nearby, looking the same way. Choose by what they see, not only by where they stand. Never a doubtful view, never a render of a foggy scene.
  Small detail travels only this way ([numbers](why.md#why-one-request-agrees-with-itself)). More context is not better by itself.
- All new views have one size: 1280x720, 960x720, 528x704 or 720x1280, and the context has the same shape. Ask for depth (`returnDepth: true`). Reuse the returned `promptUsed` with `enhancePrompt: false`, so that all requests hear the same words.

## 6. Plan, show, rehearse, pay

1. Draw the plan from above and from the side, coloured by request. Look at it yourself first. Count the cameras that look steeply up, and those near a surface.
2. Say the price of this request and of everything planned after it.
3. Rehearse for free. With this repository installed (`pip install -e ".[dev]"`), check the body against the official API description, offline:
   `python -c "import json,sys; from gigasplat.api.mock import component, schema_errors as e; print(e(component('AtlasGenerateRequest'), json.load(open(sys.argv[1]))) or 'ok')" request.json`
   It finds missing fields and wrong types, not a bad plan.
4. Ask for a yes to the number. Send one request, for example `worldlabs tasks run atlasGenerate --request request.json --json`. Write down the operation id at once. After a broken connection repeat the same body
   with the same idempotency key, never a fresh one: that could pay twice.
5. `worldlabs operations wait ID --json`, then `worldlabs operations download ID --out views/request-1 --json`. Look at every view.

## 7. The frames vote

For every view take its surface points (sure depth only) and look at each from all other frames that can see the place:

- **yes:** the other frame has a surface there, within 10 % of the distance, in a like colour;
- **no:** it looks through the place by more than 15 %, or shows that surface in another colour;
- **no vote:** something stands before it, or the depth is unknown.

A vote counts 1 / distance², votes of the walk four times. A view is *trusted* when at most 12 % of its points are outvoted and at least 30 % are confirmed. Right after the first request few views can be confirmed (13 of 32 for us): that is
missing company, not an error. A view that is not trusted stays out of later contexts and goes into the training with its outvoted pixels masked. Do not loosen the limits afterwards to save a request.

Two scripts of this repository do it, on the processor alone (numpy, Pillow, OpenEXR). The first makes one scene folder of all requests, the second lets the frames vote:

```text
python scripts/scene/atlas_to_scene.py --request r1.json --views views/request-1 --request r2.json --views views/request-2 --out scene
python scripts/scene/vote.py scene
```

`r1.json` is the body you sent, `views/request-1` the folder of the download. Context frames that are no view of these requests count as the walk; if the requests name them by asset number only, add `--walk DIR` with their files. If
the first request made the walk itself, add `--first-is-walk`. `votes.json` names every view as trusted or not, with the reason; `masks/` hides the outvoted pixels. An object that only one view has is found. A view that lacks an object is
not, so look at the pictures too. Run on our one scene: 587 frames took four minutes and 1.3 GB of memory.

Keep about one view in twenty out of the training (`atlas_to_scene.py` does, `--keep-out 20`). These judge the scene later. Next: [train.md](train.md).
