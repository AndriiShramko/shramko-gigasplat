# From one photo to views: the path, the cameras, the request

For a person who has one picture. World Labs Atlas makes the views; what is ours is where the cameras stand, in which order to ask, and how to judge. A person with a video or many photos of a real place does not
need this file: [real-photos.md](real-photos.md).

Tested with real requests on a forest path and in a street between tall statues with halls and upper floors, by the same rules and the same scripts; in a room only the first round. Single objects and open fields were tried in drawn worlds only.

## 1. The picture

Look at it with the person. Good: sharp, taken at eye level, ground to walk on, things at different distances, one light. Suggest another one, and say why, when it

- is blurred, strongly filtered, or a collage;
- shows no ground, or mostly sky, leaves or one bare wall;
- has people, cars or animals that matter: they freeze or fall apart.

More cameras do not repair a bad picture. For "only an idea": let them make or choose three pictures, and pick one by this list. A picture from an image tool works the same way; its terms decide what the person may do with it.

**Agree on a size.** Ask one question: where does the visitor walk, and where may they step aside? For a first scene: one room, one object, or a path about ten steps long with a little room to step aside.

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

So a request of 32 views costs 360 credits.

**When they ask "what will it cost in the end?"** The bill has two parts, and you name both before the first yes:

1. **The views.** Count the requests by [the table of section 4](#how-many-cameras-where-and-how-high), reserve included: about 1,800 credits for one object, 2,900 to 3,300 for a room, 4,100 to 4,400 for a short street with arcades.
2. **The scene made of them.** Trained on the person's own card: nothing. **No card that can train:** World Labs makes it, 500 for a draft and 5,000 for the refined scene ([train.md](train.md#c-world-labs-api-posedimages2splats)). So the object above costs 2,300 with a draft and 7,300 with both. A draft takes 32 views at most.

## 3. The first frames are the person's

**1. Measure the photo.** It costs 2 credits; ask for a yes to them. Nothing can be planned or counted before.

```text
python scripts/scene/first_folder.py --ask photo.jpg --out ask             the request for images2PosedRGBD, with the photo inside
worldlabs tasks run images2PosedRGBD --request ask/ask.json --json         sends it; then wait and download as in section 6, into the folder photo
python scripts/scene/first_folder.py photo --out first --ahead 5           the first scene folder, first/scene: the SCENE of all commands below
```

The service returns the picture at 1280 x 720, a depth map and a camera ([guide](https://docs.atlas.worldlabs.ai/images-to-posed-images)). When the photo has another shape, look whether something was cut off.

**2. Now the bill** ([steps 1 and 2 of section 4](#step-1-measure-the-scene)), on `first/scene`, and the yes to the whole sum.

**3. A short walk:** up to ten views straight ahead, each a step further, only as far as the photo shows the way. It gives the plan its path; in a room five views to the far end are enough. **For one object leave it out** and begin with the round of section 4. `--ahead` has written the cameras, `words.txt` holds the words
that every request hears: two or three plain sentences about the place, its light and its style. The first line costs nothing, the second is the free rehearsal; with `--paid-send` it buys (90 credits for five views).

```text
python scripts/scene/send_request.py WORK --walk first/frames.json --prompt words.txt
python scripts/scene/send_request.py WORK --name r0 --cameras first/walk-cameras.json --budget SUM
python scripts/scene/first_folder.py photo WORK/r0 --out own               photo and walk together: own/scene is the SCENE now
python scripts/scene/send_request.py WORK --walk own/frames.json           from now on all of them go along
```

Or the person walks in the World Labs web app, which is how our first scene began. Then `python scripts/web_import/fetch_ops.py WEB`, `python scripts/web_import/download.py WEB` (they only read; the web app may turn the world before the walk, they take that into account) and `first_folder.py WEB --out own`. Compare a camera with its picture before you trust it.
This beginning by request was tested against a stand-in of the service, not yet with a paid request: say so.

**Take `send_request.py` for every request of a scene.** It keeps the list of known frames that the next request needs. It reads the key from an environment variable that the person sets; its head names it.

Look at every frame together. Redo now what they do not like. Everything later copies these frames.

## 4. Where the cameras stand

**This section owns the rules.** The map, the other pages, the READMEs and the programs point here; where another text says otherwise, this one counts. The rules are the same for a room, an object, a street or a valley:
lengths and numbers are measured, never copied from a scene of ours. Read it from top to bottom, it is the order of the work.

| Word | Meaning |
|---|---|
| **reach** | the depth that a quarter of what the first photos show is nearer than. Every length is a share of it |
| **known** | an accepted picture, or a camera planned earlier, shows the spot from at most 1.5 times as far and within 37° of the same look. "It is somewhere in many pictures" does not count. That is near enough to grow from; for clean stone a visitor needs [nearer ones](#step-6-train-look-for-bad-places-buy-them) |
| **whole** | a view that the others trust, or one of a new request that [agrees with itself](#a-whole-new-request-is-judged-by-itself). Only whole views count as cover and go along as context |
| **round** | 31 looks to all sides round one spot, planned by `look_round.py`, one request |
| **request** | up to 32 views, drawn by the service together, so they agree |
| **batch** | the requests that are sent before the next plan |

### Step 1: measure the scene

`python scripts/scene/growth/scene_scale.py SCENE` says which way is up and prints the reach. `python scripts/scene/things/find_things.py SCENE --out things` lists the things; look at `things.jpg`: is a large one missing, are two of them one?
Then write down with the person where a visitor walks, on which floors, how far they may step aside, and which **kinds of place** there are: open way, things to walk round, passages (behind columns, side aisles, corridors), upper floors.

### How many cameras, where and how high

**Most bad scenes have too few cameras in the right places, and nobody counted.** We made that mistake in two scenes and found it only after days of cleaning and training. So step 2 is the bill: right after the photo is measured, before the first request for views.

| Kind of place | What it needs | Requests |
|---|---|---|
| **open way**: a path, a square, the floor of a room | a round: a row at eye height, a row 40° up, a row 40° down (`look_round.py`) | one at the photo, one at every step of 0.5 to 1 reach, on every branch. A small room: start, middle, far end. Steps aside of more than half a reach: rounds there too |
| **a thing one can walk round**: a statue, a table, a tree, the object itself | a closed ring facing it, a camera every 15° (24), the other 8 on a ring 22° higher (`plan_rings.py`) | one; a second one for its top and what hangs over the eyes. Taller than the frame: one for every storey |
| **a passage** behind columns, a side aisle, an arcade, a corridor | about 30 views that go in from the open edge and walk through (`walk_behind.py`; on an upper floor `even_cover.py --levels`) | one for each stretch of about 15 heights of the eyes, on each side, on each floor; the program says how many it makes |
| **another floor**, a gallery, a stair | the same three kinds again, counted for that floor | as above |

- **Then add half as many again.** This reserve pays for the views that do not come home whole and for the last batch (step 6).
- **Large places: count a second way** and take the larger number. After the first two requests `python scripts/scene/growth/even_cover.py SCENE --out cover --levels` prints the whole bill "from nothing". In a street with halls it was 1.6 whole views for each place to stand (a grid as wide as 1.5 heights of the
  eyes, on every floor) to show 70 %; no camera in free air can show more than 87 %.
- **Say the bill first. Money too short? Make the place smaller, not the cover thinner.** Ten good metres are a scene, a hundred murky ones are not.

Examples of the views alone, by the rate card above, reserve included; arithmetic, not a measured average:

| Scene | Requests | Views, credits |
|---|---|---|
| **a room of 5 x 4 m, one photo** | a short walk, 3 rounds, a ring round each of 2 or 3 things, 3 in reserve: 9 or 10 | about 255 to 290, 2,900 to 3,300 |
| **one object on a table, one photo** | 1 round at the photo, 2 requests round the object, 2 in reserve: 5 | about 160, 1,800 |
| **a street with arcades on both sides, 15 heights of the eyes long** (about 25 m) | a short walk, 3 rounds, 2 passages, 2 or 3 things, 4 in reserve: 12 or 13 | about 360 to 390, 4,100 to 4,400; an upper arcade: 2 passages and 1 in reserve more |

Why so many, and why not more: in a street with halls (1,619 good pictures, 40,000 spots that a visitor sees) 47 % of the spots that **no** picture showed from near and a like side stayed murky after the training, with one such picture 25 %, with two 21 %, with three or four 17 %.
So three for each surface, from one request, then go on. Those 1,619 pictures were badly spread and showed only 28 %; 200 well placed ones would have done the same.

### Step 3: share the money by kind

One score for the whole scene always buys the easy place: in that street every plan went to the open way, and the upper floors and the halls stood still. So

- count the share without a near picture **for each kind of place apart**, and for each floor;
- every batch holds at least one request for every kind that is behind;
- every third request goes to the kind that gained least in the last batch. On equal terms: the open way first, then things, passages, upper floors.

### Step 4: grow, never jump

**The world grows outwards from the photos like a slime mould in a maze.** What a request is not shown it invents, and the next request invents it again, differently. The order: the round at the photo, rounds along the way, things and passages beside what is known, then their upper parts and the next floor.

**Every camera** (the programs check most of it; look yourself too):

1. **knows about a third of what it will see,** and the request takes along the pictures that show exactly this. Of 480 bought views in one street those that knew 30 to 50 % came out good in 92 %, those over 50 % in 93 %; a whole request that knew 35 % came home with 30 of 32 good. Waiting for half costs only time. Under a third on average: buy the request at the edge first. A single view may know far less when its neighbours in the request hold it: in our last two requests, short walks that knew 40 and 48 % on average, five views knew only 4 to 9 %, and all 34 came home good. That is what we saw, not a law: where a whole request knew hardly anything, the service made up rocks.
   What helps more than a higher share are the right companions: name the requests that show this very place, lay their pictures by their depth into the planned view and look what stays empty, and leave out those that quarrel with the newest one there. (`even_cover.py` plans by a third. `plan_growth.py` asks for half, for it counts only what is shown from nearly the same side);
2. **stands in proven free air:** known pictures look through the spot, and no surface lies within a tenth of the reach. A trunk or a column is easily overlooked;
3. **serves a visitor's look:** as near as the visitor comes and from their side, at every height where a person can stand or look. Undersides and tall things from below, tops of tables from above, no bird's views;
4. **sees the whole thing or a whole storey of it**, with what it holds up. Too close gives texture without form;
5. **does not only turn:** the cameras of one place stand on a small circle and look through its middle. 85° wide.

**A hall or a passage grows from its edge.** First the request at its open side, that looks in; when it is home, the next one deeper. Its context are the pictures that show these walls unhidden and from near, wherever they were taken; far pictures of the open place hang a false curtain between the columns.
**A dark place inside a building gets a request of its own,** a walk that shows each stretch of wall in three near pictures. Pictures from the street do not teach it, however many there are.

What 1,481 views of 47 requests in one street said ([the whole table](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/scene/growth/README.md#after-every-round-which-cameras-were-good)). "Whole" was the word of the older pictures here, and many of those quarrelled; in the 480 later views above, whole walks with chosen companions, the known share made no difference from a third on:

| | came home whole | lost |
|---|---|---|
| nearest known look within 8° / 8 to 60° / over 120° | 89 / 76 / 58 % | 1 / 4 / 13 % |
| open way / halls below / before the upper floors / halls above | 78 / 75 / 71 / 44 % | 2 / 3 / 8 / 20 % |

How far the surface was and how many pictures went along (45 to 90) said nothing. And **the halls above were judged too hard:** many old pictures from far away each had a voice there. Three of the worst requests, judged again with one voice for each old request, went from 25 to 62 % whole.

### Then go round every thing

Cameras that look outwards from the path show each thing from one side only. Neighbouring rounds show a trunk from two sides, nobody shows the part between them, and the trainer smears two drawings over each other there.

- **Here the measure is stricter: a side counts as shown within 15°.** The outline of a view fits up to 37° and more, but the fine drawing of bark or stone does not. Over 30° it is invented.
- **The whole circle in one request,** so the service decides once what the hidden side looks like. When an arc joins two known sides, pictures of both go along.
- **Go up with the thing.** First a closed ring for every storey, then the second requests. What is over the visitor's eyes is looked at from below, from where people stand. Heads, crowns and undersides are what is missed most often: `plan_rings.py` prints the lowest, middle and highest third apart.
- Storeys are for height only: a thing too wide for one frame gets no more rings for that.
- **How far and how high the cameras stand, `plan_rings.py` decides; you check.** The thing fills its frame, but no camera stands farther than a visitor would; where something is in the way it tries nearer and farther places; where none is free there is no camera. The first ring has the height of the eyes on the nearest part of the walk.
  Read `table.txt`: 60 % in the column "first ring closed" means that the rest of the circle has no free place, "no free place round it" that there is no ring. Look at `rings.jpg` from above and from the side.
- **A thing against a wall** gets the part of the ring that has room, and that is enough where nobody can walk behind. When the program took it for a piece of the wall, it is grey on `things.jpg` and has no number: `blind_sides.py` and `plan_growth.py` plan its cameras.
- **On an upper floor** take `even_cover.py --levels --requests N`: it puts the eyes over every known floor by itself, and each floor has a map of its own. `plan_rings.py` measures from the height of the walk and `walk_behind.py` from the lowest floor under the way, so neither fits a floor the walk did not reach.
- **A wall between camera and thing:** the service draws another thing behind it. Stand between the two, or leave that side out if nobody can ever be there.
- **Judge the form, not the brightness.** Put a spot of the new view beside the same spot in known pictures: edges, forks and roots must stand where they stood. Lighter or darker by 5 to 20 % is normal between requests.
- **Old pictures with another drawing may vote a good ring down.** Its views agree with each other: then the ring counts whole ([how](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/scene/things/README.md)).

What is still blind between the things is filled by `blind_sides.py` and `plan_growth.py` ([how](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/scene/growth/README.md)).

### Nine questions to every plan

A plan that has no answer to one of them is not ready to be paid for. This is the rehearsal, together with the free check in [section 6](#6-rehearse-pay-look).

1. **Whose eyes?** Does every camera serve a look from where people walk?
2. **What stands there?** Is every thing on `things.jpg` in the plan or left out on purpose?
3. **Is the way closed?** A round at its start and at every step, on every branch?
4. **Is every thing closed, at every height?** Foot, middle, top; from below what is over the eyes?
5. **Does it fit into the frame?** With the mast, the spire, the raised arm?
6. **Is the way free?** Proven free air, nothing before the lens?
7. **Is about a third of it known,** and do the pictures that show this very place go along?
8. **Is it enough for the whole place?** The bill of step 2, for every kind and floor? Even on the map, no red ground beside a crowd of cameras?
9. **What first, for this money?** Edge before inside, and a request for every kind that is behind? `plan_rings.py --credits N` picks and orders the rings.

### Step 5: send in batches, never everything at once

- **A batch is at most a third of the money.** Requests that see the same place wait for each other; two that are far apart may go together.
- **After every batch, in this order:** look at every view; let them vote; `python scripts/scene/growth/what_came.py SCENE`: which cameras came home whole, and what had the others in common; `even_cover.py SCENE --out cover --levels --gate`: what is still open, for every kind; a short trial training to look at. **Then a new plan from what really came home,** not the rest of the old one.
- **The forecast counts only the share of views that come home whole,** at most two thirds of the promise. In the street it was a little over half where halls were in the plan.
- **When a round comes home with less than two thirds whole, each request [judged by itself](#a-whole-new-request-is-judged-by-itself), halve the step** to the next one. With steps of 0.4 of the reach 792 of 800 views were trusted, with 0.6 to 1.5 it was 273 of 310; two places, so take it as a hint.
- **Before you buy a failed place again, find out who quarrels.** Where old requests drew different things (one a room, one open water), the training makes scraps, and a new request alone is one more opinion. Lay the depths of the requests over each other there, each request against each other one: those that agree go along, the others stay out of the context and [fall silent there in the training](#a-whole-new-request-is-judged-by-itself). Two requests into upper halls with the same known share: 32 of 32 whole in a new place, 9 of 32 where an earlier one had failed, its quarrelling pictures still in the context.
- **Stop a line** when a request shows less than half of what it was sent for (`check_gain.py`), when it draws another world, or when a new group stands where the last one stood: the plan waits for something that is not there.
- Is a surface shown three times from near by one request, more pictures of it only bring other drawings of the same stones.

### Step 6: train, look for bad places, buy them

1. **The gate:** `python scripts/scene/growth/even_cover.py SCENE --out cover --levels --gate` prints READY, or NOT READY with the floor, the height and the requests that are missing. It wants 80 % of what cameras can show, on every floor; that mark is our choice, not yet proven by a finished scene. Not ready: buy, or make the place smaller. All the money is
   spent: train, and say plainly which part is a sketch. For a single object the table of `plan_rings.py` is the gate: every height shown from all sides.
2. **Train in full, the whole scene in one go:** first [list what the boxes would cut off](train.md#boxes-nothing-may-be-cut-off), then [twenty looks at every picture, the depth in the loss](train.md#how-many-steps), the newest pictures from `start_points.py`.
3. **Ask the [five questions](check-and-clean.md#five-questions-in-this-order)** in their order. Only when the scene shows its own pictures and holds between the cameras, look from every place a visitor walks, on the path and two steps aside, on every floor, all round and up, and note what is mush, cut off or hanging.
4. **The last batch, from the reserve, goes to these places only:** three pictures of ONE request on each near surface, from no farther than about 1.2 times the visitor's distance. A near view repairs only what it shows, and two requests are two drawings. Then train these places only, or everything anew: [which of the two](what-works.md#go-on-or-build-anew).
5. **Cleaning comes after the cover.** Where nothing was shown a cleaning model paints the murk again.

The gate knows only the shape that pictures have shown so far: a room nobody has looked into is missing from its count, not from the scene. Look at its maps too.

### The commands of the plan

```text
python scripts/scene/growth/look_round.py SCENE --out PLAN                 the round at the photo, 31 cameras
python scripts/scene/growth/look_round.py SCENE --out PLAN --along         a round at every step of the walk, and the price
python scripts/scene/things/thing_trust.py SCENE --things things           after find_things.py: which pictures show one drawing of a thing (trust.json); plan_rings.py reads it
python scripts/scene/things/plan_rings.py SCENE --things things --out PLAN --credits N
python scripts/scene/growth/walk_behind.py SCENE --out aisle               draws a map with a grid; read the corners of the passage from it:
python scripts/scene/growth/walk_behind.py SCENE --out aisle --way=X,Y --way=X,Y --wall left
python scripts/scene/growth/even_cover.py SCENE --out even --requests N    what a walking person still misses, everywhere
```

Then, for every request N of a plan (MODEL is `things/things.npz` of `find_things.py`, later the trained `.ply`; the first round needs no context, the walk goes along by itself):

```text
python scripts/scene/growth/pick_context.py SCENE --model MODEL --plan PLAN/growth.json --group N       which known pictures go along; for rings the plan is PLAN/rings.json
python scripts/scene/send_request.py WORK --name r1 --cameras PLAN/request-N-cameras.json --context PLAN/request-N-context.json --scene SCENE --budget SUM
```

**No NVIDIA card?** `find_things.py`, `thing_trust.py`, `plan_rings.py`, `plan_growth.py` and `pick_context.py` need one; the other planners, the vote and the gate do not. Then count the things in the photo by eye, plan the ring with `arc` [below](#the-cameras-as-code) and give the names of trusted views (`votes.json`) as `--context r1_03,r1_07`, those that show the same surfaces from the nearest angle, 90 at most.

The first round stands at the photo's place because what lies beyond the border of the photo must be drawn once, by one request that sees the whole border; otherwise the photo stays visible in the scene as a frame.
We checked these plans on a drawn room, an object and a street, each also turned and 25 times larger; real requests were made in a forest and in a street, and in a room only the first round. In another kind of scene look at the first request with your own eyes.

### The cameras as code

Only when `look_round.py` or `plan_rings.py` cannot run: plain Python for a round and for an arc round a thing. This round is a second form of the same request: 32 looks from three stands close together, where the program has 31. Both count as one round in the bill; do not send both. Checked against the example in the [World Labs camera guide](https://docs.atlas.worldlabs.ai/cameras-and-posed-images). It assumes a path straight ahead from the origin. Start from the camera of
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
    """One round, for one place of a path that runs along -Z: 32 looks, one step of the service."""
    side, ahead, r = reach / 4, reach / 7, 0.06 * reach
    return (place(x, y, z, radius=r) + place(x + side, y, z - ahead, radius=r, start=15, ups=(-18, 12)) + place(x - side, y, z + ahead, radius=r, start=30, ups=(12, -18))
            + place(x + 1.3 * r, y, z, n=4, radius=1.5 * r, start=22, ups=(-42,)) + place(x - 1.3 * r, y, z, n=4, radius=1.5 * r, start=67, ups=(38,)))

def arc(x, y, z, far, start, end, up=0.0, step=13.0, fov=85.0):
    """Cameras round the thing at x, z, all facing it from `far` away. start, end: the turns of the two known looks that the arc joins."""
    n = max(1, math.ceil(abs(end - start) / step))
    turns = [start + (end - start) * i / n for i in range(1, n)]              # between the known looks: their pictures go into the context
    return [camera(x - far * math.sin(math.radians(t)), y, z + far * math.cos(math.radians(t)), t, up, fov) for t in turns]

reach = 10.0                                                                  # a quarter of what the first photos show is nearer than this
requests = [ring(0, 0, -0.1 * reach - 0.7 * reach * k, reach) for k in range(3)]       # three places along the path, one request each
credits = sum(50 + 10 * (len(r) - 1) for r in requests)                       # with depth, by the card of 22 December 2026
```

## 5. What goes into one request

- **Up to 32 new views.** The service draws 32 in one step; a larger request is done in several steps and drifts between them as much as separate requests. The same seed does not make two requests agree.
- **Context: up to 90 whole views and photos** (the service holds at most 127 frames, the new ones included), those that show the same surfaces **from the nearest angle**, not the nearest cameras. `pick_context.py` does it. Fewer is fine when no more show the place. Two requests drew the place differently? Take the newest whole one and leave out what quarrels with it: requests that were shown quarrelling pictures came home worse ([step 5](#step-5-send-in-batches-never-everything-at-once)).
- **Only sharp frames that agree go along.** Leave out a view that shows a thing in another place, and a doubtful one. **Never a render of your own trained scene:** we sent some as hints for the shape, and the new views copied the smear. The same
  request with sharp generated views instead gave one crisp tree from all sides.
- **A fine cloth-like grid on the walls** of a picture is copied into the new views. Clean such pictures before they go along ([how](what-works.md#the-woven-grid-on-generated-walls)).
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

## 6. Rehearse, pay, look

1. Draw the plan from above and from the side, coloured by request, and answer the [nine questions](#nine-questions-to-every-plan) yourself. The person need not judge camera positions; show the drawing if they like to see it.
2. Is the price inside the sum they agreed to? Then go on without asking again. There is no sum yet, or the plan costs more: say the price of this request and of everything after it, and wait for a yes to the number.
3. Rehearse for free. With this repository installed (`pip install -e ".[dev]"`), check the body against the official API description, offline:
   `python -c "import json,sys; from gigasplat.api.mock import component, schema_errors as e; print(e(component('AtlasGenerateRequest'), json.load(open(sys.argv[1]))) or 'ok')" request.json`
   It finds missing fields and wrong types, not a bad plan.
4. Send one request: `python scripts/scene/send_request.py` with `--budget` and `--paid-send`, or `worldlabs tasks run atlasGenerate --request request.json --json`. Write down the operation id at once. After a broken connection repeat the same body
   with the same idempotency key, never a fresh one: that could pay twice.
5. `worldlabs operations wait ID --json`, then `worldlabs operations download ID --out views/request-1 --json`. Look at every view.

## 7. The frames vote

For every view take its surface points (sure depth only) and look at each from all other frames that can see the place:

- **yes:** the other frame has a surface there, within 10 % of the distance, in a like colour;
- **no:** it looks through the place by more than 15 %, or shows that surface in another colour;
- **no vote:** something stands before it, or the depth is unknown.

A vote counts 1 / distance², votes of the walk four times. A weakness: many far pictures of one old request can vote a good new view down, most of all inside halls. So a whole new request is first [judged by itself](#a-whole-new-request-is-judged-by-itself). A view is *trusted* when at most 12 % of its points are outvoted and at least 30 % are confirmed. Right after the first request few views can be confirmed (13 of 32 for us): that is
missing company, not an error. And where nothing was known nobody can object: look at such views yourself. Do not loosen these limits afterwards to save a request.

**What happens to a view that is not trusted:** it stays in the training with its outvoted pixels masked, and it is never context and never counts as cover. `vote.py` does this by itself. In our first scene all views with masks gave a better scene than the trusted ones alone. When more than half of a view is outvoted, `what_came.py` calls it lost: look at it, and take it out when it shows another place. **First ask the next question:** is it the view that is wrong, or the older pictures?

### A whole new request is judged by itself

One request is one drawing: its views were made together. An older picture that contradicts it has only another drawing, and mostly there are more older pictures than new ones, so in the common vote the old drawing wins every quarrel. In one street nearly all views that the vote had masked or thrown out agreed with their own request on 80 to 98 % of the shared spots.

1. **Ask the request about itself.** Copy the scene folder, give every view of the other requests the word `lost` in a words file (below) and let `vote.py` run on the copy: now only the request and the walk speak. Of the spots that have any vote, `confirmed / (confirmed + outvoted)` in `votes.json`, the mean over its views, is its own agreement. **70 % or more within 10 % of the distance: the request is good,** and all its views count `whole`. Less: it is torn in itself, buy it again with other companions.
   Still look at every view: agreement does not see a melted face.
2. **Where it sees a spot at least as finely as the older pictures, the older ones fall silent there,** also where they put the surface at another place. Inside an opening that they filled with another thing they fall silent altogether. As finely means: three of its views have at least about .8 of the older picture's pixels on the stone. A finer picture is never silenced by a coarser one: that cost us a wall and a column. No spot may be left with fewer than three pictures. Everywhere else the older pictures go on teaching.
3. **With our programs of today:** `vote.py` paints its masks on the views that most others contradict, and the word `whole` makes a view trusted but leaves its mask on. So give the older views of that place that show nothing finer and nothing else the word `lost`: they lose their voice, and the masks of the new ones open. This use of the two words follows from how the program works; we have not run it on a paid request yet, so look at the masks. Pixel by pixel no public program of ours does it: say so to the person.
4. **Check:** the masks of the new request are nearly white where it is near, and [halfway between its cameras](check-and-clean.md#five-questions-in-this-order) the stone is crisp.

This is not a looser limit for a bad request: one that disagrees with itself stays out.

### Your own word on a view

The votes compare surfaces. They do not see a melted face, a second moon or a missing thing. A view looks bad although it is trusted, or good although old pictures deny it? Write it into a file and let the frames vote again:

```text
words.json:  {"r3_07": "lost", "r5_02": "whole"}
python scripts/scene/vote.py scene --verdicts words.json
```

`lost`: it leaves the training, the vote and all later contexts. `part`: it teaches with its mask, but is not trusted. `whole`: it is trusted, and its mask stays. Keep the file beside the scene folder and give it every time, also when the folder is made anew. `what_came.py --verdicts` reads the same file.

Two scripts of this repository do it, on the processor alone (numpy, Pillow, OpenEXR). The first makes one scene folder of all requests, the second lets the frames vote:

```text
python scripts/scene/atlas_to_scene.py --request WORK/r1.json --views WORK/r1 --request WORK/r2.json --views WORK/r2 --walk own/frames --out scene
python scripts/scene/vote.py scene
```

`r1.json` is the body you sent, `WORK/r1` the folder of its views. Name all requests so far, but not the walk's `r0`: photo and walk come from `--walk own/frames` (for one object `first/frames`). `votes.json` names every view as trusted or not, with the reason; `masks/` hides the outvoted pixels. An object that only one view has is found. A view that lacks an object is
not, so look at the pictures too. Run on our one scene: 587 frames took four minutes and 1.3 GB of memory.

Keep about one view in twenty out of the training (`atlas_to_scene.py` does, `--keep-out 20`). These judge the scene later. Next: [train.md](train.md).
