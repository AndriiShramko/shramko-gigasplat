# Ring by ring round every thing

A picture service draws one thing the same from all sides only inside one request. Ask for the front of a tree today and for its back tomorrow, and you get
two trees. Each picture is good; trained together they give mush. So the unit here is **the thing**: find the things of a scene, close a ring of cameras
round each of them in one request, and before the training let every thing keep one drawing. Nothing about the kind of scene is written in these
scripts: every length is a share of `reach`, which is measured from the first photos ([`scene_scale.py`](../growth/scene_scale.py)).

Rings come first. [`growth/`](../growth/README.md) then finds what is still blind and fills the rest.

## What you need

- A scene folder made by [`atlas_to_scene.py`](../atlas_to_scene.py) and judged by [`vote.py`](../vote.py): pictures with cameras and depth. A trained scene
  is needed for step 7 only. To score a thing later, keep more views out: `atlas_to_scene.py --keep-out 6`.
- An NVIDIA card, Python with `torch` (CUDA), [`gsplat`](https://github.com/nerfstudio-project/gsplat), and this repository with its requirements.
  `one_drawing.py` needs no card. For LPIPS in the scores: `pip install lpips`.

## The order

```text
python scripts/scene/things/find_things.py scene --out things
python scripts/scene/things/thing_trust.py scene --things things
python scripts/scene/things/plan_rings.py scene --things things --out rings --least 8 --credits 3000
python scripts/scene/growth/pick_context.py scene --model things/things.npz --plan rings/rings.json --group 1
```

1. `find_things.py` prints a line for each thing: how far aside of the walk it stands, its size, and how many looks at it contradict each other.
   **Look at `things.jpg`**, the map from above: each thing has a colour and a number, grey is what counts as wall. Is a large thing missing, or are two of
   them one, the plan will be wrong. Run this step once; the numbers of the things then stay the same for all later steps.
2. `thing_trust.py` compares every pair of pictures of a thing: where one puts a surface, does the other look through? It prints how many pictures show one
   drawing, and writes `trust.json` with those and the others.
3. `plan_rings.py` prints a table: for each thing the share of its sides that is shown now and after each request, and whether its first ring closes.
   **Look at `rings.jpg`**, from above and from the side: a ring with a hole, or cameras in one layer only, is not ready. The most wanted things come first.
   The planner begins with the things that stand largest before the walk and stops when no other can get into the plan (`--best`, 8 things); the table says which
   ones it did not look at, `--only` asks for them.
   **Read the column of the thirds:** `80/62/19 -> 91/88/84 %` says that the foot of the thing is well shown today and its top is not. The top of tall things is what is
   forgotten most often.
   **Say what you can pay:** with `--credits 3000` the plan holds only the requests that show most new sides for their price, in the order to send them, and prints the sum.
   It writes `request-N-cameras.json`, the list for `targetCameras` of `atlasGenerate`.
4. `pick_context.py` names the known pictures that go along with request N. Those that drew another thing stay at home.

How to send a request, what it costs and why to ask before each one: [generated-views.md](../../../skills/splat-scene/references/generated-views.md).

**Then one request at a time.** Look at the pictures: is it one and the same thing in front, at the sides and behind? Make the scene folder again with the new
request, let the frames vote, and pick the context of the next group with the new folder and the old plan. Say `--also 2` when request 2 of `views.json`
is the ring that came before: older pictures of another drawing may have voted it down, and it counts all the same.

When the rings have come:

```text
python scripts/scene/things/thing_trust.py scene --things things --ring 5:2,3 8:4,5
python scripts/scene/things/one_drawing.py scene --things things --times 6
python scripts/scene/things/thing_score.py scene --things things --thing 5 --part 0.45 1 new=scene.ply old=before.ply
```

5. `thing_trust.py --ring 5:2,3` says: thing 5 has its ring in requests 2 and 3. The group now starts from the ring, and it prints how much of what the ring
   shares contradicts. A few per cent are normal. Much more means that the service did not draw one thing: look at the pictures before you train.
   To see whether a ring is one thing all the way round, not only between neighbours:
   `python scripts/scene/things/ring_by_angle.py scene --things things --ring 5:2,3` prints the contradictions of pictures 15, 30, 60, 90, 130 and 165 degrees apart. A solid
   thing has 0 to 3 % at every angle. In the crowns of real rings the number rises to about a quarter from front to back: the service drifts on the way round.
6. `one_drawing.py` closes the thing in the masks of all pictures that drew it otherwise, together with what lies behind it. **Look at `one_drawing.jpg`:** red must
   cover the whole thing, not a piece of it. The person's own pictures keep every pixel. Then train the scene, all things and all pictures in one run.
7. `thing_score.py` compares trained scenes on one thing, or on the upper part of it (`--part 0.45 1`, the crown of a tree), in kept-out pictures. The score of
   whole pictures hides a bad crown, because a crown is a small part of them.

## The rings

- **Closed, in steps of 15 degrees**, every camera facing the thing, at the height from which a visitor sees it. A gap stays only where no camera can stand.
- **The first request is the whole ring** and every second place of the ring 22 degrees higher. So the service decides once what the hidden side looks like.
- **A thing too tall for one frame is cut into storeys, and every storey gets its closed ring before any gets its second request.** What stands over the visitor's eyes, a
  statue's head, a crown, a gable, a lamp under the ceiling, is asked for from below, from where people stand. A thing too wide for one frame is not cut for that: its
  width decides how far the camera stands, and more storeys would show the same again.
- **What a thing holds up belongs into the frame:** a mast, a spire, a raised arm. An end counts when it goes up from the body without a gap and the whole is no taller than 1.4 times the body. A pole much taller than what
  it stands on is not framed as a whole; look at `rings.jpg` whether it matters to you.
- **Then the rings climb:** the rest of the second ring, the rings 44 and 66 degrees higher than the first as long as they look down by no more than 62 degrees, and a
  lower ring when the ground allows. The first request goes along as context.
- A request has at most 32 views.
- A request that shows fewer than 8 points of new sides is not worth its price: `--least 8`.

## How often each picture of a ring is trained

Rings are few among the pictures of a large scene, and with too few looks the crown of a tree stays mush although its pictures agree. In a trial on a part
of a scene, measured on the crown in kept-out pictures (LPIPS, lower is better):

| Looks at each picture of the ring | LPIPS of the crown |
|---|---|
| 18 | 0.80 |
| 83 | 0.54 |
| 129 | 0.47 |

So the pictures of a ring come more often than the others (`one_drawing.py --times N`); the steps of the whole training follow [the rule of the guide](../../../skills/splat-scene/references/train.md). Not tried: whether 80 to 130 looks at each ring picture, the best of this small trial, are needed in a whole scene. Looks = steps x pictures per step x times / entries in `transforms.json`. `one_drawing.py --times N` puts the
pictures of the rings in N times and prints how many looks in all give each of them 100.

## What was tested

`python -m pytest tests/test_things_kinds.py` draws a room, one object, a street and a garden with an arch and a tree by code, each also turned, moved and
25 times larger, and runs these commands on them. Every thing that was drawn
is found, both sizes give the same plan, and no camera stands at a surface, in a house or behind a wall. The first ring closes to 100 % round the things of the room, the
object and the garden, and to 71 % or more in the street, where houses stand in the way. After all planned requests 99 % of the sides of the object are shown, 87 to
95 % in the garden, 92 to 98 % in the street, 69 and 87 % in the room. In the garden an older request with another crown on the tree was told apart picture by
picture, and `one_drawing.py` left 0.5 % of that crown open. Without an NVIDIA card these tests are skipped, and only the numpy part is tested.

On one real scene, a forest path, a private version of these scripts with the same rules planned rings round 10 things in 20 requests: 505 of 509 pictures came back
usable. Neighbours in a ring agree to 1 to 4 %. The front of a thing against its back is the hard part. Counted only between pictures that stand equally far away,
because the tolerance grows with the distance, the rings brought front and back closer together for 7 of the 10 things (for example from 16 to 6 %, from
26 to 13 % and from 24 to 16 %). For three loose crowns, leaves with sky between them, they did not: there the service draws another crown at the back even
inside one request (23 to 51 %, more than before).

What did not cure a loose crown, each tried once on one tree: a request shaped like a dome with a camera every 30 degrees (34 % against 29 %, and the neighbours agreed
less, so keep 15 degrees); leaving out of the context every older picture that quarrelled with the photos of the walk; bending all drawings to one shape; letting the
pictures nearest to the walk decide and hiding the rest. The far side does not blur the near one either: a crown learned only from the pictures within 75 degrees was
no crisper than one learned from the whole ring.

The measure itself: a drawn tree with separate leaves that is certainly one and the same from everywhere scores 1 to 2 %. An earlier version counted a leaf without
depth as open sky and made every crown look worse than it was. Now only what the sky mark calls sky is looked through; missing depth says nothing.

Then the whole forest was trained again in one run, with the rings of these 10 things and one drawing for each: 2,112 pictures, 40,000 steps, 8.0 million splats, 5 hours on a hot
laptop. Scores on pictures that neither scene was trained on, before and after (dB higher is better, LPIPS lower):

| Kept-out pictures | Before the rings | With them |
|---|---|---|
| Of the rings round the 10 things | 19.1 / 0.436 | 20.5 / 0.347 |
| Upper part of the two worst crowns, LPIPS | 0.73 and 0.90 | 0.44 and 0.44 |
| Of the walk | 25.4 / 0.149 | 25.4 / 0.152 |
| Of the earlier growth | 22.1 / 0.333 | 21.8 / 0.341 |

All ten things are better by both scores, the loose crowns too, though front and back of their pictures still quarrel: enough looks at one drawing count for more than perfect agreement. The rest of the scene
stayed as it was, with a small loss far from the rings.

Planning, one drawing and scoring were not run on a real scene by the public scripts. `find_things.py` and `thing_trust.py` were, once, on 1,592 known pictures of
that forest: 36 things in 29 seconds, and their pictures compared in 78. `plan_rings.py` for all 36 things was stopped before it ended, because the card was needed
for other work: with so many pictures plan a few things at a time (`--only 5 16`).

The whole chain ran on a second real scene, a street between tall statues, with these public scripts: 19 requests round its things, 453 of 505 views trusted by the vote
([journal](../../../docs/journal.md)). Not tested: a real room or a real single object; depth from another tool.

**Tall things, measured on a real street between statues.** The first version asked for one storey after the other and valued looks from the air at every storey. After ten rounds along the street and eleven requests round its things the lowest
sixth of the twelve largest things was shown from 14 of 24 directions on average, the highest sixth from 7, some heads from 3. Good shares for the whole thing had hidden that. Now a storey over the visitor's eyes is valued from below, and the
table tells the thirds apart. Eight requests planned that way went to the tops of five things; four of them rose from 3 to 8 directions of 24 to 15 to 20. The test draws a column seven times as tall as the visitor; rooms, objects, streets and gardens, also turned and enlarged, are planned as before.

**Wide things, measured on the same street, planned but not sent.** Round three statues with their arms out: 24 requests for 6,400 credits showed 93 to 98 % of their sides when every one was cut into four storeys, 10 requests for 2,750 credits show 91 to 95 % now.
The head of a raised trident is in 46 % of the views round its statue, before in 38 %.

Known limits. A flat, upright, long thing counts as a wall when nobody has seen the ground behind it: a hedge photographed from the front only is grey on `things.jpg` and gets no
ring; plan it with `growth/`. An arch or a hedge that stands free, with ground seen behind it, is a thing.

Missing depth is not open sky. A picture service leaves out leaves and mist as well as the sky: on that forest 58 to 83 % of the pixels without depth round four trees and
arches were no sky. So such a pixel says nothing. An earlier version took it for sky and counted twice to eight times the real contradiction between the front and the
back of a thing. The price: a tree that stands before the sky alone cannot be caught in another shape. Put marks into `sky/` of the scene folder (`<name of the picture>.png`, white where the picture shows
open sky, from any segmentation network), and there the picture does look through. `find_things.py` and `plan_rings.py` still take it for free space when they ask what a camera has looked through.
