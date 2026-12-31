# What works, what does not, and what to work on next

Read this before you try to make a scene better, and before you tell the person that something will help. It saves a day: every line below was measured. "Does not work" means: do not try it again without a new
reason. **A way that brings no clear gain in one fair trial is dropped.** Look for a finished program first; write your own last.

The numbers come from one scene unless a line says otherwise: a street 100 units long with colossal statues, made from one picture, 798 different generated views. Another kind of scene may answer differently; then
[add your line](#add-what-you-found).

## First: did the training take in its pictures?

One stretch of that street with colonnades, 674 pictures, among them two dense new requests from near; a training loop of our own on a card of 24 GB. One scene, one stretch; [the whole street](#go-on-or-build-anew) was then trained by it. The last number says how much of the fine drawing stands halfway between two cameras of one request, and in its place (1 is all of it).

| Training | Fine drawing of its own pictures | Light within 2 % of the pictured surface | Halfway between two cameras |
|---|---|---|---|
| 5,800 steps, 4 looks a picture (median); half of 2.6 million places empty | 22 to 46 % | 34 to 46 % | mush, .47 |
| 30,000 steps, 21 looks, room for 6 million, 5.0 used; 20 minutes | 63 to 70 % | 31 to 46 % | crisp stone, but grain and torn far walls from the side, .56 |
| the same, depth in the loss at weight .2 | the same | 42 to 54 % | hardly to be told from it, .58 |
| **the same at weight 1** | 61 % where it was 63 | **56 to 65 %** | **the best in every place looked at, .65** |

- **Until the scene shows its own pictures, no trial of masks, new pictures or settings says what it is worth.** So ask [the five questions](check-and-clean.md#five-questions-in-this-order) first, and use [the rule for the steps](train.md#how-many-steps) and [the depth in the loss](train.md#depth-in-the-loss).
- **What stays mush after such a training is what no picture looked at from near.** Where it came out clean, the finest picture had 1.5 to 2.5 times as many pixels on the stone as the visitor's view needs, and the third finest 1.0 to 1.8 times; where it stayed mush .45 to .8 and .3 to .5 times. So buy three pictures of one request, from no farther than 1.2 times the visitor's distance, for these places and for no others.
- **One whole new request, and the older pictures silent where it sees as finely:** columns crisp, lamps whole, also two to three units from any of its cameras. The same new pictures with nobody silenced: half of the gain. Older pictures silenced without new ones: little. Fine pictures silenced by coarse ones from far away: a wall and a column broke. [How to do it](generated-views.md#a-whole-new-request-is-judged-by-itself).

## Why a scene is soft

When the training has taken in its pictures and the light lies on the surface, this is what is left. The generated pictures stand in the right place: the shift between two of them is 0.5 to 0.8 of a pixel. They quarrel about the **drawing**. So many places show the same fine lines in both pictures (260 pairs, in brackets how many stand behind each number):

| Angle between the two cameras | Both from one request | From two requests |
|---|---|---|
| 0 to 8 degrees | 45 % (55) | 66 % (54) |
| 8 to 16 degrees | 60 % (29) | 49 % (55) |
| 16 to 35 degrees | 34 % (19) | 37 % (48) |

- A surface was seen in 29 pictures (median). The training averages 29 drawings, and the result is a stack of half-transparent splats: median opacity 0.29.
- 250 of the 890 views we bought carried 93 % of the surface that all of them showed, and 290 were taken from only ten spots. **They were not too many, they stood in the wrong places:** counted from every floor, 1,619 pictures had shown only 28 % of what a visitor sees from near and from their side, and 200 well placed ones would
  have shown the same. A spot that no picture shows like that stays murky in 47 % of the cases, one picture brings it to 25 %, three or four to 17 %. [How many cameras, where and how high](generated-views.md#how-many-cameras-where-and-how-high).
- So plan cameras evenly along everything a person can walk along, behind columns and round corners too, and stop at a surface once a near view has shown it from the front.
- `even_cover.py` measures it: from the street alone 1,021 pictures had shown 58 % of what a walking person sees from near; the upper floors were not in that number, use `--levels`. **Count on two thirds of what it promises at most:** 134 good views of 160 bought promised 11 % more and brought 7 %; with halls and upper floors in the plan it was a little over half. The first request brings most, the fifth 2 %.
- **How many looks a wall needs:** texture kept was 97 % when one picture alone taught it, 61 % with 16 looks that disagree and 82 % with 125. One picture alone keeps its drawing; what costs is disagreement. Not checked: where between these counts it turns.

### More pictures, or pictures that agree?

People say "so few pictures for such a large place". We tested it, and you can do it on your own scene in half an hour, without a credit, once the scene [shows its own pictures](check-and-clean.md#five-questions-in-this-order). Draw pictures from your trained scene with the cameras of your training: those agree perfectly. Train on
them from nothing, train on the real ones with the same settings, and each time once more with every fourth camera only. Judge on views that no scene was trained on (60 here; 12,000 steps, 4 million splats: 11 looks a picture on the left, which is under the rule of today, and 43 on the right):

| Pictures | All 1,122 cameras | Every fourth, 281 |
|---|---|---|
| agree perfectly (drawn from one scene) | 24.6 dB, fine drawing 54 % | 24.6 dB, fine drawing **61 %** |
| as bought | 18.8 dB, fine drawing 29 % | 19.0 dB, fine drawing **36 %** |

- Four times as many cameras **round the same places** brought nothing; with the same number of steps they made it a little softer, because each picture is looked at less often.
- Agreement brought 5.6 dB and nearly twice the fine drawing. **So much the quarrel costs, at equal looks.** When looks and depth are right, make the pictures agree or let one whole request lead. A loss that forgives the quarrel brought nothing ([below](#does-not-work)).
- The ground at the feet and places seen only once stay soft even with perfect pictures: there a near view is missing, and buying one helps.

## Works

| What | Measured | Needs |
|---|---|---|
| **A model cleans whole drives of the camera, drawn from the trained scene, and the training goes on with those frames.** [WorldVerse-AR](https://github.com/YuxueYang1204/WorldVerse) (December 2026, Apache-2.0), [our programs](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/scene/clean/README.md) | the best cleaner we tried, and the first that made the whole scene better: [see below](#cleaning-a-whole-scene) | a card of 24 GB for itself (15 GB for a drive of 23 frames), about 100 GB of the computer's memory; 22 s a frame at 1280 × 720 or 10 s at 832 × 480 on an RTX 4090 |
| [DualDiff3D](https://github.com/Akaneqwq/DualDiff3D) cleans drawn looks of the trained scene; the bought picture of the same camera is its pattern | fine drawing 65 % of that of the bought pictures before, 75 % after (5 pictures); a trident that was only shreds from behind came back whole; shapes stay in place | 15.3 GB of video memory at 1280 × 704, 1.2 s a picture on an RTX 4090. At 1024 × 576 only 69 %. Parts of its code are for non-commercial use: read its licence |
| [Difix3D+](https://github.com/nv-tlabs/Difix3D) does the same ([our script](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/scene/repair/README.md)) | stones a little crisper, thin things worse: one prong of the trident was lost (13 places, by eye). [When to leave it out](train.md#the-last-step-crisp-looks) | 8.2 GB, 1.2 s a picture. Research and evaluation only |
| **One request that goes in and walks behind the columns** ([`walk_behind.py`](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/scene/growth/README.md#behind-a-row-of-columns)) | seven passages, 206 views, fit together inside at the first try. Cameras of the open street had shown slices of them | 10 credits a view, 50 for the first |
| **The smallest set of cameras for what is missing** ([`even_cover.py`](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/scene/growth/README.md#even-over-the-whole-scene)) | see above; 160 views, sharp and in the style of the place. At the far end, where hardly anything was known, the service made up rocks that float in the water | a processor, one or two minutes |
| **The training begins with the new pictures' own points** ([`start_points.py`](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/scene/README.md)), and they come three times as often | without it 120 new pictures among 918 stayed fog after 30,000 steps; with it the passages stood before the first step and stayed | a processor |
| **A broken thin thing: one closed ring in one request** (24 views, 15° apart, and 6 from below), older pictures masked where they draw it | a trident that was whole from the front and shreds from behind became one thing from all sides | 340 credits |
| **Only the missing part trained, the rest frozen** ([how](train.md#boxes-nothing-may-be-cut-off)) | heads, a crown, a trident and a tower that the boxes had cut off are back, and the finished splats stay as they were. 17 of 37 things went out again because nothing held them: do the support test before the training | a loop of our own; 700 pictures, 28 looks at each, 22 minutes and 6.5 GB of an RTX 4090 |
| **The pictures judge what hangs in the air** ([`cut_floaters.py`](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/scene/cut_floaters.py) `--sky MARKS --outline N`), then one common sky behind | 2.4 % of the splats went, and with them the veil over the street and the shreds round the trident. The largest gain for the eye for the least work; the scores did not move | a processor, 4 to 7 minutes for 9 million splats |

**DualDiff3D from a camera where no picture was taken:** good where the scene nearly knows the look (street, passages along their length), useless where it does not: it turned fog into roots and planks (16 looks, by eye). So buy what is unknown, clean what is
nearly known.

**DualDiff3D cleans each frame by itself.** Along ten drives of the camera only 77 % of the places kept the same drawing from one frame to a later one (the undrawn scene: 98 %), so a scene trained on them averages the drawings to mush again. Use it for a single picture you want to show, not as the cure for a whole scene.

**How near a picture came decides how sharp a place is.** Fine drawing against the bought pictures, by how far the view stands compared with the nearest picture of that place: 76 % where a picture came nearer, 57 % at the same distance, 52 % up to twice, 41 % up to four times, 28 % beyond. More pictures from the same distance make a place a little softer. So plan by the nearest look at each place, not by the count.

### Cleaning a whole scene

Pictures drawn from one scene agree perfectly, only they are dirty. So draw drives of the camera from the trained scene, let a model clean each drive **as a whole**, with bought pictures as its pattern, and train on. Compared at seven places
whose bought picture was kept out (it is the judge):

| Cleaner | dB to the kept-out picture | LPIPS (lower is better) | Contrast (bought picture: 1) | Colour off by | Same drawing along a drive |
|---|---|---|---|---|---|
| none, the scene as it is | 20.9 | .445 | .80 | 12.5 | 98 % |
| SeedVR2 3B, 7B | 20.2, 20.3 | .457, .454 | .92, .91 | 12.8 | 92 %, 91 % |
| DualDiff3D | 20.7 | .411 | .94 | 11.4 | 77 % |
| **WorldVerse-AR** | **21.4** | **.391** | .93 | **9.5** | 88 % |

Two different drives do **not** draw one place alike. We first wrote 93 % here; counted by the fine lines it is 52 % for two drives and 86 % inside one. It did no harm to the training: three places taught by one drive alone, and by that drive together with
all other pictures, came out the same on frames nobody had taught (LPIPS .254, .202, .252 and .247, .204, .256).

After 32 drives (493 frames at 832 × 480) and 10,000 more steps from the trained scene, nine minutes: frames of the drives that no training saw went from 23.2 to 28.1 dB and from LPIPS .38 to .27. For the eye the black and white specks on the street and
the statues are gone, and thin things stay whole. Bought pictures that were kept out hardly moved (20.0 to 20.3 dB): they have their own drawing. What it took:

1. **Plan the drives from what a walker sees**, along every way people will go. Drives from bought camera to bought camera left the left colonnade at 14 % of what a walker sees there; 16 drives planned from walkers brought 55 %.
2. **Mask the bought pictures where a cleaned frame shows the same place** from the same side and as near, and keep the rest. On the cleaned frames alone the scene forgets every place no drive goes through, and dirt grows there again.
3. **Do not go on for longer than that without a look at the places where few drives go.** 20,000 steps with the cleaned frames four times in a round were sharper along the drives (28.9 against 27.9 dB), but in the colonnade, where few drives go, dark veils and shards hung right before the eyes. Whether [the depth in the loss](train.md#depth-in-the-loss) prevents that was not tried. Letting splats split on top was a draw.
4. **Move the cameras with the model's cut.** It does not squeeze a frame into another shape, it cuts the middle out: whoever compares or trains with the full camera teaches a shifted world.
5. A place that no drive shows stays as bad as it was, so over a whole street the gain is far smaller than on the frames themselves. Name such places to the person, and plan the next drives there.

**Cleaning can blur the texture while dB and LPIPS on cleaned frames look fine** (measured on one scene).

- **Measure apart, against bought pictures:** texture kept inside things, dirt inside them, dirt at their outlines. Our program for these three is not public. `score.py` has the nearest ones, for the whole picture: `lines` (fine drawing kept), `noise` (fine drawing the picture does not have), `haze` and `flicker`. Take them before and after every trial.
- **Throw out failed generations first** (waves, fog, no edges; one scene: 58 of 1,122, and more spoilt in places). They teach at full weight. Find pictures with far fewer fine edges on things than the median (under about a third), then check them on a contact sheet.
- **Let the finer pixel teach.** Mask a bought picture only where a cleaned frame sees the same place with a finer pixel; everywhere else the bought picture goes on teaching. With the failed pictures out, this gave the least dirt and won back part of the texture. Tried once, both changes together: which did how much is unknown.
- **Look for cameras that stand inside a thing** (many splats right at the eye, where other cameras have none). The picture generator draws the view as if the thing were not there. Drop them (not measured yet); better, check a camera before you buy its view.
- **After clearing wide splats along walks, look at places away from them.** One trial also cut a real column that nobody was watching.
- **Watch the card's memory with a cleaner such as WorldVerse-AR.** When its share plus open windows fill the card, it crawls: full load, low power. A smaller share or fewer frames brought the speed back.

Tried once, no cure:

- Training only the opacity (positions, sizes, colours frozen) kept a little more texture and did not remove the dirt.
- One chosen picture per surface, picked from all requests, for the fine drawing, the others blurred ([one whole request that leads](generated-views.md#a-whole-new-request-is-judged-by-itself) is another case and did help): sharper on its own places, but more dirt and worse kept-out frames overall. A guess at the cause, not tested: generated pictures agree on coarse detail, hardly on the finest (one scene: 15 % under 1 pixel, 63 % at 8 to 16 pixels).

## Go on, or build anew?

**Train the whole scene anew, in one go, from all its pictures, with [its looks and its depth](train.md#how-many-steps): that beats mending it place by place.** One street, 6,092 pictures, 108,000 steps, 14 to 40 looks. Fine drawing halfway between two cameras, where no picture was taken (1 is all of it; in brackets the worst tenth of the places):

| Kind of place | Mended place by place | Trained on from an older scene, 7 looks (median), no depth | **Anew, by these rules** |
|---|---|---|---|
| all 241 places | .14 (.01) | .41 (.12) | **.56 (.31)** |
| columns with lamps | .18 (.02) | .38 (.14) | **.59 (.31)** |
| roofs and terraces | .07 (.01) | .43 (.13) | **.53 (.33)** |
| street, statues, boats | .19 (.08) | .58 (.25) | .57 **(.38)** |
| halls inside | .19 (.05) | .47 (.07) | .47 **(.29)** |

- Where a visitor stands, matter hanging before things fell from 13.5 % in the mended scene to .6 %.
- **Weak: halls inside,** half of these places are still mush. **Worse than the mended scene in one thing:** blots in the water between two cameras near the columns with lamps. In the middle they halved (14 to 8 % of the water), in the worst tenth they grew (41 to 49 %).
- The older scenes had not seen the newest pictures. So this is the gain of the whole way, not of one setting.

**A few new pictures for a few places of a scene trained like this:** do not train everything again. Train [only there, the rest frozen](train.md#boxes-nothing-may-be-cut-off). You have no program for that? Go on from the finished scene (`--init-ply`) with all pictures, the new ones three times as often (`start_points.py`).

**Never begin from splats that hold the dirt,** when things hang in front of the surfaces in most places. Measured on one large hall with rows of columns. Read the numbers as the size of the effect there, not as limits for your scene. The same cleaned frames, the same 35 frames kept out of the training:

| Trial | dB | LPIPS (lower is better) | Texture kept | Points with matter hanging in front |
|---|---|---|---|---|
| go on from the old splats | 28.25 | .352 | 50 % | 62 % |
| go on from them, doubtful pictures taken out | 28.39 | | 51 % | 58 % |
| **built from nothing** | **28.78** | **.297** | **59 %** | **34 %** |

- So it is the old splats, not the pictures, that keep what hangs.
- The catch: where no clean frame looks, the new part breaks into coloured shards. Give pictures there; settings of the trainer do not cure it, and dirty old splats frozen round the new part [shine through it](train.md#what-the-training-begins-with).

**Judge every pixel by its depth, not a picture by where it was taken.** We first wrote here "for the inside of a hall use only pictures taken inside". That was too wide. Pictures taken from the street do draw a false curtain behind the first row of
columns, but the columns, the front and everything before them are right, and a person also looks in from the street. Mask only the pixels that most other pictures look through. What goes along as context for the inside: [the rule](generated-views.md#step-4-grow-never-jump).

**Judge a bought request by its depth before you train on it.** Lay its depth over the depth of pictures of the same place that you know are good. A request of 32 views asked with inside pictures only agreed within 10 % on 94 % of the points: 30 views
good, 2 to mask. In the same hall only 7 of 58 earlier pictures agreed.

**Bought inside views made places readable that had broken** in the newly built hall: bought views kept out of the training reached 19.3 dB, the others 16.4 to 18.1. They did not cure a hole in a ceiling where the clearing of what hangs had taken a roof
away.

### A whole large scene anew: one training, and only what is seen may move

Measured on a street 130 units long, 2,093 pictures, 9 to 12 million new splats, a training loop of our own with gsplat. A small scene hides these faults: there every splat is in nearly every picture.

- **Update only the splats the present picture sees** (step of the optimizer, thinning of opacity and size, random moves), each with its own count of looks. Plain Adam moves all splats at every step. In the large scene the error fell for 1,000 steps and
  then rose; by step 5,000 a third of the splats left the scene every 100 steps, and the picture was fog (12 dB). With the change three short trials all went down evenly.
- **Good start points beat random moves.** 9 million points from the depth of the pictures that stay where they are: 23.8 dB after 2,500 steps. The same with random moves and re-seeding (MCMC): 23.3 dB, and 1.6 times as slow.
- **Do not build it piece by piece between frozen neighbours.** In 16 pieces 1 to 17 % of the new splats walked out of their piece and lay as large blurs over the neighbours, and the next piece took them for finished
  scene. Nobody measured the whole after each piece; at the end it was 6 to 9 dB worse than the scene before. Cutting them off afterwards brought back only a part. One missing part of a clean scene is another case: there [no new splat may leave its box](train.md#boxes-nothing-may-be-cut-off).
- **A pixel without depth is not sky.** We let such pixels teach nothing. Laid over the pictures they were often columns, ground and statues. Call sky only what is far *and* outside the scene, and look at the mask on ten pictures before you train.
- **Look after the first fifth of a long training,** at the kept-out pictures and at eight fixed places, and let the program stop itself when it is far below the scene before. That cost us 20 minutes instead of two hours.
- **Our own mistake in this run: the first pictures were left out.** Of 1,122 bought pictures 577 good ones taught nothing, and of all their pixels only 27 % taught; frames redrawn from the older, softer scene took their place. The person saw at once what our
  numbers hid: statues and fronts were worse than before, over the whole scene. Before a training count how much of each kind of picture teaches, and judge on places drawn by lot, not on a few fixed ones.
- **What it gave, against the scene before:** matter hanging in front of the surface at 29 % of the points instead of 66 %, surfaces 2.0 % off instead of 4.1 % (one hall). But the stone was softer: only 4.6 of the 12 million splats were still alive.
- **A second stage brings the detail back:** go on from the finished scene, and every 500 steps cut in two the 3 % of the splats that the pictures pull at hardest (`absgrad` in gsplat); the second half goes to the place of a dead one. 10.1 million alive.
  On three sets of kept-out pictures LPIPS went from .278, .312, .425 to **.265, .303, .403**, fine drawing kept to 90, 99, 76 % (the scene before: 88, 87, 68 %); hanging matter 32 %.
- In dB this scene stayed 0.7 to 3 below the scene before (the kept-out pictures were once drawn over that one, which favours it). A later training anew, with its looks and the depth, [won](#go-on-or-build-anew).

### A finished scene made better: near views, a training, then the cut by depth

One large street, 3,730 pictures, 13.7 million splats, RTX 4090 (24 GB), a training loop of our own with gsplat that goes on from the finished scene. These pictures were taught, so the numbers say how well the scene learned them, not how it looks from new places.

| | At 27 new near views | At 532 older near views |
|---|---|---|
| before | 18.6 dB, LPIPS .599 | 24.1 dB, .473 |
| haze cut from the start (below), 48 new views in, 40,000 more steps (about 11 looks), 42 minutes | 23.9 dB, .463 | 24.1 dB, .468 |
| the same cut once more, 4,000 steps | **24.1 dB, .455** | 24.0 dB, **.466** |

- **A new near view is the strongest repair we know once the scene shows its own pictures, and it repairs only what it shows.** No setting of the trainer does its work at a place that nobody showed from near. So count the places without a near picture ([how](generated-views.md#how-many-cameras-where-and-how-high)) and buy the worst first. Let the new pictures come two or three times as often in the training.
- **Count apart by kind of place:** columns seen from the street, the paving, the upper floors. One number for the whole scene hides the worst. In our street the share without a near picture went from 71 to 51 % at the columns with 50 views, and only from 65 to 59 % on the paving.
- **How many steps?** [The rule](train.md#how-many-steps) is about twenty looks at every picture. Measured here with 634 near views among 3,682 pictures: 22.7 dB at the start, 23.2 after 16,000 steps (4 looks), 23.8 after 52,000 (14), 24.1 after 113,000 (31).
- **Do not wait for the last picture** with a small trial training: one after every batch, shown at once, and the next views from what is still murky. The full training waits for [the gate](generated-views.md#step-6-train-look-for-bad-places-buy-them) or for the end of the money.

**Cut what hangs in the air by the votes of the depth maps.** Every generated view brings its own depth. Ask every splat in every picture that sees its place: does the picture look *through* it (its surface lies clearly farther), or does it have its surface there? [`cut_by_depth.py`](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/scene/cut_by_depth.py) does steps 1 to 3 without a graphics card:

```text
python scripts/scene/cut_by_depth.py good.ply --scene SCENE --out cut.ply
```

1. **Check the scale first.** Draw the depth of the scene from the cameras of twenty pictures and divide it by theirs. The middle must be close to 1: the program stops outside of 0.95 to 1.05, for the vote would cut true surfaces.
2. **How much farther is "clearly"? Your own pictures say it, and the program measures it:** how often does one picture look through a surface that another one shows? It takes the smallest margin at which that is rare. In our street it was 5 % of the distance; do not copy the number.
3. **Cut a splat when several pictures look through it and their voices weigh much more than those that have a surface there** (`--witnesses` 3, `--times` 4: chosen in one street; try yours with `--dry`, which only counts). A voice weighs 1 / distance: a picture from near knows the place better than one from far. A pixel without depth has no voice.
   Do not simply count the pictures: together with a surface looked for two pixels around instead of one, that found only 19 % of this cut in the same scene.
   **Leave alone what is far from every camera** (more than the middle depth of the pictures, `--reach`). Far away the pictures contradict each other, and there stand the sky and the backdrop: without this rule 6,300 solid splats of the backdrop would have gone too (one scene).
4. **Then train about one look at every picture** (4,000 steps for our 3,730) and let light that stands before the depth of the picture cost something ([depth in the loss](train.md#depth-in-the-loss)). The cut alone makes the scene worse: 24.0 to 23.5 dB.

| Street, cameras nobody had bought | before | 4,000 steps, no cut | cut and 4,000 steps |
|---|---|---|---|
| light that comes from over 5 % before the surface | 31 % | 29 % | **22 %** |
| fine drawing kept (older pictures) | 80 % | 80 % | **84 %** |
| the 532 near views | 24.1 dB | 24.4 dB | 23.8 dB |

- It cuts only about 1 % of the splats, and a second time after the long training 0.2 %. For the eye the veil in the galleries and the streaks in the water are gone. **The outlines of columns and arches hardly change:** they need near pictures. White splashes behind one statue became easier to see.
- The table was measured with our own first version of the program. The published one cuts 86 % of the same splats and a few more; 36 places drawn before and after show no hole. A training that begins from its very cut is not measured.
- A harder cut takes more haze and costs 1.1 dB. As many splats cut by lot take almost none, so it is the vote that works.
- Do it before the long training too: then the training wins back what the cut cost. Not separated yet: how much is the cut, how much the price on light in the air.

### The woven grid on generated walls

Generated walls that nobody has seen from near can carry a fine grid of lines, like cloth. It is copied from picture to picture through the context, and a video cleaner keeps and strengthens it (WorldVerse-AR: from 1.4 to 2.9 % of the area over 587
frames).

- **Do not leave the woven pictures out of the context:** the place then is unknown to the request and is invented anew. Clean them and send the cleaned ones. `ungrid.py` does it ([with the cleaning programs](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/scene/clean/README.md)).
- The same six views asked again with cleaned context: woven area 15.2 % before, **2.3 %** after. Fine dots are left.
- Not checked: whether a training on the cleaned pictures shows the difference in the scene.

## Does not work

| What | Measured |
|---|---|
| Buying more views of the same surface from no nearer, with all the older ones left in | see above |
| `carry_drawing.py` on this scene | places with the same drawing fell from 47 % to 29 %, worse in 197 of 260 pairs. It helped a little in our forest. **Ask `scripts/scene/even/same_drawing.py` before and after; if the pictures agree less, train on `SCENE-LIT`** |
| Training from nothing on all pictures cleaned by DualDiff3D | the pictures agree better, 65 % of the places instead of 49 % (200 pairs, better in 177), but the scene is no sharper: 43 % of the fine drawing on pictures it never saw, 47 % before |
| Each surface taught by its four best pictures only, picked from all requests, the rest masked | from nothing the scene does not grow (641,000 splats instead of 4 million); from a trained scene the edges crumble (19.99 dB against 20.70). Four pictures of four requests are four drawings; one whole request is one |
| Sweeping needles away: long splats shortened before the training and forbidden during it (one stretch) | the lines a visitor sees fell from 55 % to 0, the picture was no clearer, the streaks became grain, kept-out pictures 19.4 dB against 20.5. Needles are a symptom: [the five questions](check-and-clean.md#five-questions-in-this-order) |
| Masks on the new pictures wherever older ones contradict them | the old drawing wins every quarrel. A new request without any mask, nobody silenced, brought half of its gain |
| Old splats of a dirty scene, frozen, round a newly built part | they shine through its openings: 81 to 98 % of the colour at six of seven places checked. One clean background instead |
| New pictures of a new place simply added to the training | they stay fog, see `start_points.py` above |
| More steps as the only cure, on a finished scene (8,000 with noise and thinning on) | fine drawing 53 % to 50 %, specks on the columns |
| Trusting the vote of the pictures for a ring that corrects them | 7 of 30 views of the ring were voted down by the old, wrong drawings. Such a ring counts whole |
| Training on few pictures only (112 and the walk) | pictures the scene never saw: 15.6 dB against 20.0 with all; what lies behind falls apart |
| Bending the pictures onto each other | nothing to bend, the shift is under a pixel |
| Splats straight from the pixels of the best pictures | the surface tears: the depths of two pictures differ by a percent or two |
| Painting every picture anew with the drawing of one picture for each place, laid by the depth of the trained scene | fine pictures, no better scene: a soft scene has another depth from every side |
| Teaching the sky as empty space from sky marks | eats thin things: the trident, the points of a crown |
| Finding the sky by its colour ("blue and without depth") | painted holes into moonlit stone, floors and boats: blue patches in the passages. Take the marks of `mark_surfaces.py` |
| Views that were voted down, let in again because places are scarce | tear walls (one trial; whether their masks were on is not written down). Keep to [the rule](generated-views.md#7-the-frames-vote): in the training with outvoted pixels masked, never as context or cover; start points only where the pictures agree |
| 30,000 more steps on a scene that is trained already, with 324 new pictures and the weight of the depth as before | the numbers rise (fine drawing 53 % to 59 %), but near columns get shiny shards from the walker's side: light before the surface ([question 3](check-and-clean.md#five-questions-in-this-order)) |
| The same without noise, without moving splats about, small steps (15,000) | no better: 56 %, the shards stay. More weight on the depth was not tried. **No setting cures pictures that quarrel about the place** |
| Picking the better of two trained scenes place by place, by the mistake in the pictures | cleans ceilings, leaves the shards: the pictures do not see them, so they do not count as mistakes |
| Another loss, because the pictures disagree: [Wasserstein Distortion](https://github.com/balle-lab/wasserstein-distortion), which compares the character of a surface, and LPIPS as in CAT3D. Same start, 281 pictures, 4,000 steps each | hardly anything: 19.3 and 19.1 dB against 19.1 with the plain loss, fine drawing 36 % and 36 % against 35 %. The paper's gain was shown on photos, which agree. **The pictures must agree, or one request must lead** |
| Cleaning the frames of the scene with [SeedVR2](https://github.com/ByteDance-Seed/SeedVR), 3B and 7B (2025) | it moves **away** from the bought pictures: 18.5 dB and 18.6 dB against 19.1 of the untouched scene (ten places, pictures the scene never saw). It takes splat noise for texture and sharpens it, and all pictures get one hard, foreign contrast. Trap: a *folder* of frames is cleaned frame by frame, and then only 46 to 61 % of the places agree; as one clip 67 to 82 % |
| Judging two trials on the kept-out frames of one of them | the other trial had trained on half of them and looked 1 dB better than it was. Score only on frames that **neither** saw |
| Newer networks that make splats in seconds: [InfiniSplat v2 and v3 (SplatAnything)](https://github.com/zju3dv/InfiniSplat), autumn 2026 | not tried: both carry parts under a Tencent licence that does not apply in the EU, the United Kingdom and South Korea, whatever the label of the weights says. Read the licence files in the folder, not only the label |
| [ReSplat](https://github.com/cvg/resplat), a network that makes splats in seconds, 16 pictures at 960 × 512 | 19.5 dB and a blur on 13 pictures of the same request that it had not seen; our cameras stand too far apart for it |

## How to judge a trial

- **Look in this list before you download anything.** We tested the same model twice within two days, because the second time nobody looked. Give the list to the agent you send to search, too.
- **A model that cleans pictures passes three questions before it touches the scene:** at places where a bought picture was kept out, does the cleaned frame come *nearer* to that picture than the uncleaned one? Is contrast and colour still that of the bought pictures? Do the frames of one drive show the same drawing on the same place?
  Ten places over the whole scene, weak ones too, take a few minutes. We were pleased by three good places once; all ten said no.
- **Ask first what is broken, then repair:** [five questions, in this order](check-and-clean.md#five-questions-in-this-order). We repaired single columns, a trident, a ceiling, later masks and needles, before we asked the first one. When the whole scene is noisy, do not work on places.
- **Show the person every trial, the failed ones too,** on the same page, right after the training and before you have studied it yourself. They see at a glance what no score says. ([How](show.md#every-trial-on-the-same-page))
- **One job at a time on the card.** Two that do not fit together do not fail, they crawl: the card shows 100 % and draws a third of its power.
- **A loader with threads gets one computing thread for each of them.** The number libraries open as many threads as the processor has, for every loader again: four loaders with eighteen each starved the trainer, 13 times slower. In a loop of your own set `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS` and `MKL_NUM_THREADS` to 1 before Python starts, and `cv2.setNumThreads(1)`. The sign: the processor is full and the card waits.
- **Look at the first minute of every job on the card:** how much it did, and how full the memory is. A program that draws 36 cameras of a 13 million splat scene in one call filled 24 GB and stood almost still for an hour and a half; six cameras a call took 4.7 GB and did all 34,704 looks in four minutes. Let the program measure its own speed and stop itself.
- **A large model may take the memory of the whole computer.** Windows then makes its page file larger, and drive C: ran full to the last 140 MB within minutes. Before a long run watch one round of it: the memory it asks for, the card, and the free space of the drive with the page file.
- Same places, same number of looks, weak places first. Below [the looks of the rule](train.md#how-many-steps) a trial does not judge a scene: with 12,000 steps on 800 pictures it did not even reach its own pictures (20 to 23 dB).
- Pictures kept out for judging have their own drawing, so they punish a sharp scene. Beside dB always give the share of fine drawing (a picture minus its own blur) and look with your eyes.

## Open: what to work on next

Take one, try it, tell us. A no with a number is as welcome as a yes.

1. **A second round of cleaned drives**, drawn from the scene that the first round made better, at 1280 × 720. Does it get cleaner, or does the drawing drift away from the bought pictures?
2. **How few views are enough from the start?** [Our count](generated-views.md#how-many-cameras-where-and-how-high) says how many a street with halls needs, but no scene has been bought that way from the first request on. The first one that is will show whether it holds. Rooms, single things and nature are not measured at all.
3. **Do new views agree better when cleaned looks of the scene go along as context**, instead of the views of earlier requests?
4. **One clean surface for all pictures** (a mesh or a fused depth) to paint by, instead of the depth of a soft scene.
5. **Whole objects from a few pictures** as a mesh first, for the backs of statues and furniture. Check the licence for your country: some of these models are not offered in the EU.
6. **The space right before a walker's eyes.** Near columns stay blurred, and scraps hang where few drives look. A depth from a model for many pictures with known cameras could say what hangs in front of a surface.
   Other cleaners of whole drives that we have not tried: [FixAnything](https://github.com/kvuong2711/fix-anything) and the slower WorldVerse with 35 steps, which may invent what no picture shows. Search for models of the last months, this field changes every few weeks, and check the licence.
7. **What the service makes up beyond the known place** (floating rocks, a second city). Can a plan or a word in the prompt prevent it, or only a mask afterwards?
8. **Halls inside and blots in open water,** what [a whole training by the rules](#go-on-or-build-anew) leaves weak. Do requests of their own cure every dark hall?
9. **How much weight of the depth does Spirula Studio bear** when the pictures agree and have their twenty looks? Our trials with 1 and 1.5 did harm, but after few looks ([numbers](train.md#depth-in-the-loss)).
10. **How much voice do the older pictures keep where a new request leads?** We never took a spot below a third of the voices it had, and tried two thirds: smears of a foreign colour went, some of the older drawing came back. The whole street was trained with two thirds, by eye the better one; other things had changed too.

## Add what you found

One line with a number, the kind of scene, the number of pictures and the graphics card. [How to share it](show.md#share-what-you-two-found); your agent can do the work.
