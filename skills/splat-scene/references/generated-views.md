# From one photo to views: the path, the cameras, the request

For a person who has one picture. World Labs Atlas makes the views; what is ours is where the cameras stand, in which order to ask, and how to judge. A person with a video or many photos of a real place does not
need this file: [real-photos.md](real-photos.md).

Tested with real requests on a forest path and on a street under water between tall statues, by the same rules and the same scripts; in a room only the first request. Single objects and open fields were tried in drawn worlds only.

## 1. The picture

Look at it with the person. Good: sharp, taken at eye level, ground to walk on, things at different distances, one light. Suggest another one, and say why, when it

- is blurred, strongly filtered, or a collage;
- shows no ground, or mostly sky, leaves or one bare wall;
- has people, cars or animals that matter: they freeze or fall apart.

More cameras do not repair a bad picture. For "only an idea": let them make or choose three pictures, and pick one by this list. A picture from an image tool works the same way; its terms decide what the person may do with it.

**Agree on a size.** Ask one question: where does the visitor walk, and where may they step aside? For a first scene: a path about ten steps long, stepping aside a little, three rings of 32 views.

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

So one ring of 32 views costs 360 credits. Our path of 48 units: twelve rings, 4,320 credits, before anything beside it.

**When they ask "what will it cost in the end?"** A small first scene by this plan: photo 2, walk 140, three rings 1,080, together about 1,220 credits. Say 1,300 to 2,000, because a request
may have to be repeated. This is arithmetic from the table, not a measured average. Training at home adds nothing.

## 3. The first frames are the person's

Send the photo to `images2PosedRGBD` ([guide](https://docs.atlas.worldlabs.ai/images-to-posed-images)) with `targetResolution` set to the size you will generate at, 1280 x 720 for example. It returns the picture on that grid, a depth map and a camera.

Then about ten views straight ahead, each a step further. Two ways: the person walks in the World Labs web app, which is how our scene began; or you ask for them in one small request (140 credits by the card above; the documented way, not tried by
us as a start). Reading a walk back from the web app is what `scripts/web_import/` does for us, on Windows and with our folder names, so read and adapt it. The web app may turn the world before the walk starts: compare a camera with its
picture before you trust it.

Look at every frame together. Redo now what they do not like. Everything later copies these frames.

## 4. Where the cameras stand

**Grow the world outwards from the photos. Never jump to what nobody has shown yet.** A new camera draws well what the request shows it, from a like distance and a like direction. The rest it invents, and the next request invents it again,
differently. How often a surface came back drawn anew, in our 928 older views (camera at a like distance, within 5° of the frame that shows it): shown in the walk 2 %, shown in another context frame 5 %, not shown at all 16 %. From 30 to 45° aside: 24,
38 and 45 %. Part of these last three is the error of the measure itself.

### How many cameras, where and how high

**Most bad scenes have too few cameras in the right places, and nobody counted.** We made the same mistake in two scenes, and both times found it only after days of cleaning and training. So count before you train in full and before you show anything.

A surface is **shown** when a picture stands about as near as the visitor will (up to 1.5 times as far) and looks from a like side (within about 35°). A picture from farther away or from aside does not count, however many there are. Measured in a street 100 units long with halls,
upper floors and statues, 1,619 good pictures, 40,000 spots that a visitor sees from 1,012 places to stand:

| Pictures that show a spot from near and a like side | none | 1 | 2 | 3 to 4 | 5 to 8 |
|---|---|---|---|---|---|
| share of all spots | 72 % | 15 % | 6 % | 5 % | 2 % |
| of these still murky after the training | 47 % | 25 % | 21 % | 17 % | 13 % |

- **Many pictures, badly spread, are no cover.** Three quarters of the spots were somewhere in more than 33 pictures, and a third of those were murky all the same. 1,619 pictures had shown 28 %. By our count 200 well placed ones would have shown as much.
- **What a whole place needs,** by the same count, placed well from the start: 200 views show 28 %, 400 show 41 %, 600 show 49 %, 1,000 show 61 %, 1,600 show 72 %; no camera in free air can show more than 87 %. That is about one view for each place to stand (a grid as wide as the eyes are high, on every floor) for 60 %, and 1.6 for 70 %. Some
  views fail the vote: buy half as many again. It is one scene, so take it as the size of the bill and let `even_cover.py` count yours.
- **The upper parts are what is forgotten.** What lies high up was shown to 18 %, the rest to 32 to 36 %.

Rules for every scene, a room, an object, a street or a valley:

1. **Say the whole bill first.** Before the first request: how many places to stand on all floors, how many views, how many requests, what they cost. The person decides then. Money too short? **Make the place smaller, not the cover thinner.** Ten good metres are a scene, a hundred murky ones are not.
2. **Grow like a slime mould in a maze.** From the photo outwards, along every way, branch and passage, on every floor. Each new view sees at least half of what is known already from within 15°. No jumps.
3. **Every height where a person can be, and every height they look at.** Eyes on each floor, stairs and gallery; for tall things the foot, the middle and the top; undersides of arches and ceilings from below; ledges and roofs only where someone can look down on them.
4. **As near as the visitor comes.** A far view of the whole street gives the shape. The wall beside the path needs its own near view, from the side people see it.
5. **Two or three such pictures for each surface, then go on.** The first one halves the murk, the next ones help a little, ten more only bring other drawings of the same stones.
6. **Even.** Before you pay, colour the map by the number of pictures. Red ground beside a crowd of cameras means a bad plan, not a small one.
7. **Count again after every second request** with the views that passed the vote, and plan the next from what is still open. Our plans kept about two thirds of what they promised.
8. **The gate.** `python scripts/scene/growth/even_cover.py SCENE --out cover --levels --gate` stands on every floor and prints READY, or NOT READY with the floor, the height and the number of requests that are missing. Not ready: buy them, or make the place smaller, or say plainly which part is a sketch. Never call it finished.
   Run it after every batch: it knows only the shape that the pictures have shown so far, so a room nobody has looked into is missing from the count, not from the scene. A tiny roof may hold it shut; look where the level is before you pay for it. Its mark, 80 % of what cameras can show, is our choice and not yet proven by a finished scene.
9. **Cleaning comes after the cover.** A model such as WorldVerse makes a half known place crisp, and it does the more the more looks it gives. Where nothing was shown it paints the murk again.

### Nine questions to every plan

They are the same for a room, an object, a street or a valley. The answers come from the pictures and their depth, not from the name of the place. A plan that has no answer to one of them is not ready to be paid for.

1. **Whose eyes?** The path, the height of the eyes, how far aside people may step. Every camera serves a look from there, not the look of a bird.
2. **What stands there?** `find_things.py` lists the things by itself. Look at `things.jpg`: is a large one missing, are two of them one?
3. **Is the path closed?** One request to all sides at its start and at every step, on every branch: close together where things stand close, wider in the open. `look_round.py --along` finds the places by itself.
4. **Is every thing closed, at every height?** A ring for its foot, its middle and its top. What stands over people's eyes, a head, a crown, a gable, a lamp under the ceiling, is asked for from below.
5. **Does it fit into the frame?** The whole thing with what it holds up (a mast, a spire, a raised arm), or a whole storey of it. A camera too close gives texture without form. Storeys are for height only: a thing too wide for one frame gets no more rings for that.
6. **Is the way free?** The camera stands in proven free air and sees past the other things.
7. **Is half of it known?** At least half of what a camera will see was shown before from within 15°.
8. **Is it enough for the whole place?** Count it, on every floor: [how many cameras](#how-many-cameras-where-and-how-high).
9. **What first, for this money?** The path, then the requests that show most new sides for their price: `plan_rings.py --credits N` picks and orders them.

**Measure the scene first: its reach.** A room, a table and a valley need the same plan at another size. The *reach* is the depth that a quarter of what the first photos show is nearer than (10 units in our forest). Every length below is a
share of it, so there is no list of scene kinds to choose from. The free places and the sides that nobody has shown decide where cameras go.

**One photo: the first request looks to all sides.** What lies beyond the border of the photo must be drawn once, by one request that sees the whole border. Otherwise the sharp photo stays visible in the scene as a frame. `python scripts/scene/growth/look_round.py SCENE --out PLAN`
writes these 31 cameras: a level row every 24°, a row 40° up and a row 40° down every 45°, 85° wide, all standing a little behind the photo's place. Look at every view before you ask for more.

**Then the same round along the whole path,** before anything beside it. `look_round.py SCENE --out PLAN --along` puts one at every step, on every branch, way back and flight of the walk, and says the price. Send them one after the other, each with the accepted views of
the ones before. Short steps cost more and lost fewer views: with 0.4 of the reach between rings 792 of 800 were trusted, with 0.6 to 1.5 between rounds 273 of 310. These were two places, a forest and a street, so take it as a hint. The program steps between 0.5 and 1.

**The unit is one place: up to 32 views, one request.** The service draws 32 views in one step, together. So give it all looks from one place at once, and the place closes on itself. The round of `look_round.py` does it from one stand. Our forest was asked for from three stands, which shows more where people step aside:

| Looks | From | Tilt |
|---|---|---|
| 8, every 45° | the middle | down 8° |
| 8, turned by 15° | a quarter of the reach to the right, a little ahead | up 12° and down 18° in turn |
| 8, turned by 30° | a quarter of the reach to the left, a little behind | down 18° and up 12° in turn |
| 4 and 4 | the middle | down 42°, up 38° |

Width 85°. There the first ring stood at the start of the walk, the next a small step further, 0.4 of the reach (4 units on our path of 48). Each was asked with the walk and the rings before it as context. Rings beside the path come last, when the path is closed.

**What it brought.** Votes of the frames (section 7): 792 of 800 views in 25 rings were trusted. Of what a ring shares with the earlier ones, 2 to 11 % was drawn anew. Our first scene began with five places over the whole path at once, 110° wide, and then rows to the sides: 627 of 928 were trusted. By the same measure its later requests drew 16 to 25 % anew. In training that became
crumbling trunks one step beside the path. With the rings neighbouring pixels lie on one
surface in 84 % on the path and 77 and 72 % two and four units aside; before it was 76, 66 and 54.

- **None only turns.** Each camera stands a little behind the middle of its stand and looks through it.
- **Only in free air.** A camera may stand where the depth of known frames proves empty space. A place is taken when two known frames see a surface within a tenth of the reach of it, however many others look past it: a thin trunk is always
  outvoted. Once there is a set of views, `python scripts/qa/cameras_inside.py DATASET` lists suspects (it finds about half; look at the pictures too).
- Steeply up there is mostly sky. Of the looks we left out of the rings nearly all were those; four per ring are enough.
- Give the ground at the visitor's feet more looks than anything else.
- **A ring wherever the visitor may step.** Decide first how far aside a visitor may go; the outermost rings stand there. Beyond them our scene falls off quickly: good up to one reach aside, where the last rings stand, a dark veil and crumbs at 1.5.
- Far things (distant trees, floating rocks) keep their look, but their depth differs from ring to ring. [Trust depth only near by](train.md#depth-only-near-by).
- Open land: first decide how far the visitor may go, and do not buy the horizon.

### Then go round every thing

**Rings are the first half. A camera that looks outwards from the path shows each thing from one side only.** Two neighbouring rings show a trunk from two sides, and nobody shows the part between them. The trainer smears two different drawings
over each other there. One tree of ours stood in 83 pictures, all of the same half: one side was crisp, and 130° of the other had never been shown. "This surface is in many pictures" says nothing about its sides.

**Count the angle.** For a place where a visitor may stand and a surface they see from there: how many degrees lie between their look and the nearest look of a picture at the same surface? Up to 15° is fine, over 30° is invented.

- **Hold on to the known.** At least half of what a new view sees has been shown from within 15° before, by an accepted picture or by a view planned earlier. The plan creeps from the walk outwards and round the things, like a slime mould in a maze.
- **Go round a thing facing it,** in steps of at most 15°. Where a wall hides the thing from the camera, the service may draw another thing behind the wall: put the camera between the two, or leave that side out if nobody can ever stand there.
- **A closed ring round every thing comes first,** one thing after the other, the whole circle in one request; what is still blind after that is filled by growth. `scripts/scene/things/` finds the things, tells which pictures drew one of them otherwise, and writes the rings as requests ([how](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/scene/things/README.md)).
- **Go up with the thing.** A thing that fits into the frame gets a second ring 22° higher. One that is too tall gets a closed ring for every storey before any storey gets its second request, and what is over the visitor's eyes is looked at from below, from where people stand.
  Crowns, heads and the undersides of things are what is missed most often. Step back until the storey fits.
- **Ask how well every height is shown, not only the whole thing.** In our street the lowest sixth of the twelve largest things was shown from 14 of 24 directions, the highest from 7, some heads from 3, while the share for the whole thing looked fine.
  `plan_rings.py` prints the lowest, middle and highest third apart: `80/62/19 -> 91/88/84 %`.
- **Close the loop.** When the arc joins two known sides, pictures of both sides go into the context of that one request.
- **One piece of growth is one request** of 16 to 32 views side by side, so the service decides once what the hidden side looks like.
- **Judge the form, not the brightness.** Put a place of a new view beside the same place in known pictures: edges, forks and roots must stand where they stood. One new picture alone deceives. Lighter or darker by 5 to 20% is normal between requests, and no reason to drop a view.
- Add what was accepted to the known, and plan again after a few requests.
- **Ask only for what the pictures leave open.** A trained scene holds haze: a veil over water, blobs in the air. When known pictures look straight through a place, nothing is there. Our first plan took such haze for unseen surface and sent camera after camera to it.
- **When a new group stands where the last one stood, stop** before you send it, and find out what the plan is still waiting for. `scripts/scene/growth/check_gain.py` compares after each request what the plan promised with what the accepted views show.

Tested on that tree: nine views along an arc, 13° apart, both known sides in the context, 130 credits by the rate card. All nine were accepted. On two of them that were kept out of a short training the scene with the arc scored 19.7 dB, the same training without it 18.3.

`arc` in the snippet below writes such cameras for one thing. For a whole scene `scripts/scene/growth/` (needs an NVIDIA card) finds the free places and the blind sides, prints how many of them the next n views would close, and writes the
groups in the order of growth. We checked these plans on a drawn room, an object and a street, each also turned and 25 times larger. Real requests were made in a forest and in a street between statues, with the same rules and no length changed. In another kind of scene lead the first request with your own eyes.

### The cameras as code

This snippet writes such cameras (plain Python, checked against the example in the [World Labs camera guide](https://docs.atlas.worldlabs.ai/cameras-and-posed-images)). It assumes a path straight ahead from the origin. Start from the camera of
the posed photo instead: its position, and its direction without the up part. Check the free air around each camera before you send.

```python
import math

def camera(x, y, z, turn, up=0.0, fov=85.0, w=1280, h=720):
    """One Atlas camera ("rub": looks along -Z, Y is up). turn: degrees to the right, up: degrees upwards."""
    a, b, f = -math.radians(turn) / 2, math.radians(up) / 2, w / 2 / math.tan(math.radians(fov) / 2)
    q = [math.cos(a) * math.sin(b), math.sin(a) * math.cos(b), -math.sin(a) * math.sin(b), math.cos(a) * math.cos(b)]
    return {"extrinsics": {"position": [x, y, z], "quaternion": q, "coordinateSystem": "rub"},
            "intrinsics": {"fx": f, "fy": f, "cx": w / 2, "cy": h / 2, "width": w, "height": h}}

def place(x, y, z, n=8, radius=0.6, start=0.0, ups=(-8,), fov=85.0):
    """n cameras on a small circle; each looks through the middle to the far side."""
    turns = [start + 360 / n * i for i in range(n)]
    return [camera(x - radius * math.sin(math.radians(t)), y, z + radius * math.cos(math.radians(t)), t, ups[i % len(ups)], fov)
            for i, t in enumerate(turns)]

def ring(x, y, z, reach):
    """32 looks from one place of a path that runs along -Z: one step of the service."""
    side, ahead, r = reach / 4, reach / 7, 0.06 * reach
    return (place(x, y, z, radius=r) + place(x + side, y, z - ahead, radius=r, start=15, ups=(-18, 12)) + place(x - side, y, z + ahead, radius=r, start=30, ups=(12, -18))
            + place(x + 1.3 * r, y, z, n=4, radius=1.5 * r, start=22, ups=(-42,)) + place(x - 1.3 * r, y, z, n=4, radius=1.5 * r, start=67, ups=(38,)))

def arc(x, y, z, far, start, end, up=0.0, step=13.0, fov=85.0):
    """Cameras round the thing at x, z, all facing it from `far` away. start, end: the turns of the two known looks that the arc joins."""
    n = max(1, math.ceil(abs(end - start) / step))
    turns = [start + (end - start) * i / n for i in range(1, n)]              # between the known looks: their pictures go into the context
    return [camera(x - far * math.sin(math.radians(t)), y, z + far * math.cos(math.radians(t)), t, up, fov) for t in turns]

reach = 10.0                                                                  # a quarter of what the first photos show is nearer than this
requests = [ring(0, 0, -0.1 * reach - 0.4 * reach * k, reach) for k in range(12)]      # twelve places along the path, one request each
credits = sum(50 + 10 * (len(r) - 1) for r in requests)                       # with depth, by the card of 22 December 2026
```

## 5. What goes into one request

- **One ring, 32 views, place by place.** The service works in steps of 32 new views and holds at most 127 frames at once. A larger request is done in several steps and drifts between them: in our path of 259 views neighbours in the list denied
  0.3 % of each other's points, views 9 to 16 apart 4 %, as much as separate requests. The same seed does not make two requests agree.
- **Context: frames of the walk and of the rings before,** up to about 90. When more would fit, take those that show the same surfaces **from the nearest angle**. Choosing by distance alone left five of the six pictures of one end of our arc at home. (128 context frames with 259 views were refused with code 422, free of charge.)
- **Only sharp frames that agree go along.** Leave out a view that shows a thing in another place, and a doubtful one. **Never a render of your own trained scene:** we sent some as hints for the shape, and the new views copied the smear. The same
  request with sharp generated views instead gave one crisp tree from all sides.
- **Judge each ring before you ask for the next** (sections 6 and 7). When it shows another world, stop, and find out what it had not been shown.
- **Inside a hall, or with a fine cloth-like grid on the walls,** read [when a scene is dirty](what-works.md#when-a-scene-is-dirty-build-it-anew) first: which pictures go along, how to judge the answer by its depth, and how to clean the grid.
- All new views have one size: 1280x720, 960x720, 528x704 or 720x1280, and the context has the same shape. Ask for depth (`returnDepth: true`). Reuse the returned `promptUsed` with `enhancePrompt: false`, so that all requests hear the same words.
- **No confidence maps of generated views in the context.** The field is optional. Two of our rings were made, charged by the rate card and then held back (code 403, `CONTENT_POLICY`), in a harmless forest. Each time one grey confidence map
  of an earlier ring in the context was closed as well. Since we send picture, depth and camera only, all rings came whole and agree as well as before.
- **When the service holds something back, its word stands.** Do not disguise or upload again what was refused; leave that frame out of the context. If it happens twice at one place, leave the place out.

### One light and one drawing, before the training

Every request paints the same place a little lighter, paler or with more haze, and draws the fine lines of bark, plaster or gravel its own way. The training averages both: that is the visible frame round the first photo. Three steps, in this order:

1. **One light.** `python scripts/scene/even/one_light.py SCENE --out light.json --apply SCENE-LIT` gives every generated picture one gain and one shift per colour, solved for all together from the points they share. The person's photos are never touched and hold the solution. Dark places keep their
   drawing: a wider range of tones is fine, a crown or a corner pressed to black is not. Judge darkness by lost detail, not by the number.
2. **Marks of water, glass, mirrors, screens and sky.** `python scripts/scene/even/get_recogniser.py` once, then `python scripts/scene/even/mark_surfaces.py SCENE-LIT --out MARKS --sheet marks.jpg`. An open network names them, then the pictures vote, so that one wrong mark does not count. Look at the sheet: water that is not marked
   gets the reflection of another camera. The network's weights are for non-commercial use; for a commercial scene set `GIGASPLAT_MARKS=off` and give marks made by hand or with another program (`--by-own-marks DIR`). Say this to the person in one calm sentence.
3. **One drawing, led outwards from the photo.** First a trial training of some minutes on `SCENE-LIT` ([train.md](train.md)): its depth lays all pictures over each other by one form. The depth that came with the pictures is off by a percent or two, enough to spoil the fine lines. The better that scene, the more exact the drawing lies: if one was trained in full on the same pictures, give that to `--ply`. Expect a calmer border round the photos, not a new scene. Then
   `python scripts/scene/even/carry_drawing.py SCENE-LIT --out SCENE-ONE --ply runs/trial/trial.ply --marks MARKS --sheet one.jpg`; for a large scene first with `--only 300`. Look at the sheet. **Then measure:** `python scripts/scene/even/same_drawing.py SCENE-LIT SCENE-ONE --ply runs/trial/trial.ply`. Only when it says "agrees better" train on `SCENE-ONE`, otherwise on `SCENE-LIT`: in our second scene this step did harm ([numbers](what-works.md)). Where a generated picture shows a surface that a picture nearer to the photo has shown sharply, take the drawing from there. **Only on solid, opaque surfaces with known depth.** Never on water, mirrors, glass, windows, screens or sky: what they show depends on where one stands.
   Not on loose leaves, whose depth jumps from pixel to pixel. The script keeps to these rules by itself; it needs the marks of step 2 for them.

**What it brought,** together with the all-round first request and the last step of [train.md](train.md#the-last-step-crisp-looks): the step of light at the border of the first photo halved, at the side from 13.7 to 7.4 (of 255), at the top from 13.5 to 6.5. The fine drawing right behind the edge, as a share of that inside, went from 61 to 69 %. Whole-scene numbers: [how one scene was made](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/docs/how-one-scene-was-made.md).
How these pieces work in a room is not tested with paid requests yet; the rules name surfaces and angles, not kinds of places.

### Behind the columns, and even over the whole scene

Two plans that rings and rounds do not give. Both are free and need no graphics card:

- **A passage that is only seen from outside** (behind columns, a side aisle, a corridor): `python scripts/scene/growth/walk_behind.py SCENE --out aisle` draws a map with a grid. Read the corners of the passage from it and give them with `--way=X,Y --way=X,Y --wall left`. One request goes in from the open side and walks through.
- **What is still missing for a walking person:** `python scripts/scene/growth/even_cover.py SCENE --out even` says how much is known from near and what each next request would add; `--requests N` plans them, `--levels` stands on every floor, `--gate` says whether the scene is ready to be shown ([the rules](#how-many-cameras-where-and-how-high)). Send every second band first, let the views vote, then the bands between.

Then `pick_context.py` as for every request. Leave out new views that look out of the known place when they show what does not belong there. **Before the training: `python scripts/scene/start_points.py SCENE --requests N .. --base TRAINED.ply --out start.ply --times 3`.** Without it new places stay fog.

## 6. Plan, show, rehearse, pay

1. Draw the plan from above and from the side, coloured by request. Look at it yourself first. Count the cameras near a surface, and ask of each: is what it will see shown in the context?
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
