# How one scene was made, request by request

One photo of a forest path and 10 more frames of a walk straight ahead in the World Labs web app. This is what we built around
that walk between 21 and 24 December 2026: which cameras we placed, why there, what came back, and what we would do differently.

The pictures show **where the cameras of a request stood and where they looked**. A small pyramid is one generated view, the orange
line is the walk. The forest itself is not in the pictures: it was made on free credits, and by the World Labs terms (2.3(a)) such
outputs are for personal, non-commercial use only.

Words: a *request* is one call of `atlasGenerate`; all its views are generated together. *Context* is the set of known frames sent
along. *Trusted* means that the other frames confirm the view (see [the votes](#all-frames-vote)). A *unit* is the length unit of the
scene; the walk is about 48 units long. Credits are by the rate card of 22 December 2026: 50 for the first view with depth of a
request, 10 for each further one.

| Step | What | Views | Width | Trusted | Credits |
|---|---|---|---|---|---|
| 0 | dropped: eleven small requests | 142 | 68° | not in the scene | 1,860 |
| 1 | around the whole path, five places | 32 | 110° | 13 | 360 |
| 2 | between those places, eight more | 64 | 85° | 49 | 680 |
| 3 | where the measure still finds blur | 80 | 85° | 62 | 840 |
| 4 | the same measure again | 16 | 85° | 10 | 200 |
| 5 | three widths to each side | 96 | 110° | 69 | 1,000 |
| 6 | one and two storeys above | 96 | 100° | 87 | 1,000 |
| 7 | detail on the left | 96 | 85° | 57 | 1,000 |
| 8 | detail everywhere, more on the right | 96 | 85° | 67 | 1,000 |
| 9 | the last gaps | 80 | 85° | 46 | 840 |
| 1 to 9 | | **656** | | **460** | **6,920** |
| 10 | one long camera path through the whole field | 259 | 85° | 154 | 2,630 |
| 10b | a small test of the better order: a ring of looks at one place | 13 | 85° | 13 | 170 |
| 1 to 10b | the first world | **928** | | **627** | **9,720** |
| 11 | [a second world](#a-second-world-grown-ring-by-ring) from the same photos, 25 rings | **800** | 85° | **792** | **9,000** |
| 12 | [round every thing](#then-round-every-thing), 25 requests facing the things | **800** | 85° | **793** | **9,000** |

## Step 0. The plan we dropped: many small requests

![Top view of the path: 142 narrow cameras crowded along one line](../web/site/public/img/scene/step-0.webp)

**Why we did it.** To spend little at a time and to check every batch before the next one.

**What came of it.** Gaps, fog, trees cut off in the air. A request invents the unseen part of the world on its own and knows the
others only by the few frames in its context. Eleven requests invented eleven slightly different forests. The share of failed views rose with
every batch. New views contradicted 25 % of the earlier frames that were missing from their request, against 7 % of those that were in it.

**Lesson.** Views that must agree belong in one request. World Labs says the same in its guide. None of these views is in the scene.

## Step 1. Everything around the path at once

![Five blue clusters of cameras along the path](../web/site/public/img/scene/step-1.webp)

**Why.** The first request decides what the whole world looks like, so it must see all of it: five places along the path, a full
circle at each, tilted up and down in turn. A width of 110° gives neighbouring views a lot in common.

**What came of it.** One closed, soft world. Only 13 of the 32 views are trusted, because at that moment almost nothing else
existed that could confirm them. Everything after this request only adds to it.

## Step 2. Between those places

![Eight green clusters between the first five](../web/site/public/img/scene/step-2.webp)

**Why.** What lies between the five places was seen only from afar. Eight new places, left and right of the path in turn. A
narrower lens (85°) spends the same pixels on a smaller part of the scene and shows finer detail.

**What came of it.** 49 of 64 views trusted: the walk and the accepted views of step 1 went along as context.

## Steps 3 and 4. Where a visitor still sees blur

![Purple cameras in a narrow band around the path](../web/site/public/img/scene/step-3.webp)
![16 yellow cameras in the same band](../web/site/public/img/scene/step-4.webp)

**Why.** From here on a program chooses. It puts a visitor at 16 places on the path, looks in 48 directions from each, finds the
surfaces that no view shows with at least half the detail the eye could see, and picks the cameras that repair the most of them.

**What came of it.** Blurred or unseen surfaces, seen from the path, fell from 46 % in the scene of step 0 to 25 %, trained in the same way.
**But one step aside the scene fell apart.** We had measured only from the path, and the number did not tell us.

## Step 5. Three widths to each side

![24 red rings of cameras, three rows on each side of the path](../web/site/public/img/scene/step-5.webp)

**Why.** The cameras had stood in a band 8 units wide, so the world ended right beside the path. Now 24 places in rows to the
right and left. A place is allowed only where the depth of earlier frames proves that the air is free. The cameras of one place
stand on a circle and look **through its middle**, so their pictures cross. A camera that turns on the spot sees the same thing from the same point
and gives no depth.

**What came of it.** The old check compared views in pairs and failed 74 of the 96. But the points of the failed views were contradicted
as rarely as those of the passed ones: 7.6 % against 7.0 %. The check was wrong, not the views.

### All frames vote

Every surface point of a view is looked at by all other frames. A near camera's vote weighs more than a far one's (1 / distance²),
because generated depth is right near the camera and drifts with distance: two frames contradict each other in 3 % of the shared pixels when their
cameras stand up to 3 units apart, in about 10 % at 6 to 12, in 22 % at 20 to 30. A view is trusted when at most 12 % of its points are
outvoted and at least 30 % are confirmed. Decisions [D37 and D38](decisions.md).

## Step 6. One and two storeys above

![Side view: two rows of cyan cameras above the field](../web/site/public/img/scene/step-6.webp)

**Why.** Crowns of trees and the ground behind obstacles are seen only from above.

**What came of it.** The best share of all nine: 87 of 96 trusted. The model is safest looking down. Contradicted points: 7 % at
35° down, about 15 % near the horizon, 19 % steeply up.

## Step 7. Detail on the left, with our mistake in it

![Pink cameras over the left half of the field](../web/site/public/img/scene/step-7.webp)

**Why.** The wide views gave the shape, not the detail. The program of step 3 again, but its visitor now also stands 8, 16 and 24
units aside.

**What came of it.** 45 of these 96 cameras looked steeply up, many into empty sky. Frames have no depth in the sky, and the planner
read "no depth" as "never seen", so it kept ordering sky. We noticed it only on the pictures that came back. Of 37 views
that looked down 36 were trusted, of the 45 steep ones only 17.

## Step 8. Detail everywhere

![White cameras, most of them in the right half](../web/site/public/img/scene/step-8.webp)

**Why.** The plan was ready, with the same mistake in it. We held it back, planned it again and only then sent it. Looking at a plan is free,
a wrong request is not. Since then every plan is looked at as a picture before it is sent.

## Step 9. The last gaps

![Brown cameras over the whole field](../web/site/public/img/scene/step-9.webp)

**Why.** Haze in a trial scene hides the real gaps from the planner, so we cleaned the haze first and planned after that. Before the cleaning
42 of the 80 planned cameras looked up, after it 15. In the request that went out 59 look down.

![All 656 cameras from behind the start of the path, one colour per request](../web/site/public/img/scene/all-start.webp)

## Step 10. One long path

![Green cameras strung on one long line across the field](../web/site/public/img/scene/step-10.webp)

**Why.** Between two separate requests small detail does not agree. So we asked for as many views as the credits allowed in one request, in the order of one camera path: first the places where the measure
finds blur, then the shortest way through them, then views in between, so that neighbours are never more than 4 units and 32° apart. With them neighbours share 54 % of the picture instead of 26 %.

**Before we paid.** 33 cameras stood in or at a known surface and were moved to the nearest free place, by 0.6 units in the middle of the range. Five that would have shown only bark were left out. The first try carried 128 context frames
and was refused, free of charge: the service holds 127 frames at once. With 94 it went through.

**What came back.** All 259 views in 8 minutes. The pictures are clean and flow into each other. The votes trust 154 of them, 59 %. That is not better than the requests before (41 to 91 %), and we looked for the reason:

| How far apart in the list | Points one view denies of the other |
|---|---|
| 1 to 2 views | 0.3 % |
| 3 to 8 | 1.9 % |
| 9 to 16 | 4.0 % |
| 17 and more | 4 to 5 %, as between separate requests |

It is not only the distance between the cameras. With cameras 5 to 8 units apart, views near each other in the list deny 2.1 %, views far apart in it 4.6 %.

**What follows.** One request agrees with itself over about 16 views in a row, not over its whole length. Our path ran in lanes along the walk and came back to the same ground many views later. The better order
goes place by place: all looks at one piece of ground in a row, around it, and then never back.

**A small test of that order (step 10b).** 13 views in a ring around one spot on the path, 20° from one to the next, looking 10° down, 94 known frames as context, 170 credits. All 13 are trusted. To be fair to the older views we
compare only those that stand within 8 units and look down in the same way: 29 of 34 are trusted, and 6 of 8 from the long path. So the order looks right, but 13 views prove little, and views that look level or
down near the path are the easy ones. Most of the doubtful views of the long path look up into the sky or into the dark far trees.

## Training: what went in, and why

- **667 frames**: 11 of the walk and 656 generated. **32 are kept out.** The trainer never sees them; they tell whether the scene is right or only
  remembers its pictures.
- **A mask instead of the bin.** A view that failed the votes still goes in. Only its outvoted pixels are masked. With all views the scene
  came out better than with the trusted ones alone.
- **A ready trainer.** Our own script needed two hours. [Spirula Studio](https://github.com/harry7557558/spirula-studio) (open
  source, GPL-3.0, run as a separate program) trains 4 million splats for 10,000 steps in 16 minutes on a laptop with 8 GB of video memory.
- **Three numbers, not one.** Frames of the walk, kept-out frames, and *haze*: how much of what is drawn stands clearly in front of the
  depth the frame came with. Once a better score in dB hid a veil of splats hanging before the camera.
- **Two small penalties against haze.** One on splats that are almost transparent, one on light that passes through where a frame says there is a
  surface. Haze on the kept-out views fell from 19.9 % to 11.8 %. The price: the frames of the walk are 0.8 dB softer.

| Scene | Walk, dB | Kept out, dB | Haze on kept-out views | Blurred or unseen: path / 8 / 16 / 24 units aside |
|---|---|---|---|---|
| steps 1 to 4, our own script | 26.9 | 17.7 | 37.8 % | 13 / 43 / 63 / 80 % |
| steps 1 to 9, Spirula Studio | 27.2 | 18.8 | 19.9 % | 21 / 31 / 36 / 48 % |
| the same with the two penalties | 26.4 | 18.8 | 11.8 % | **11 / 22 / 21 / 32 %** |

The first row and the second differ in views and in trainer, so they compare two whole recipes, not one change. The penalty on faint splats in the last row turned out to thin the surfaces as well; today's settings are in
[train.md](../skills/splat-scene/references/train.md).

The flags of the last row: `--sh-degree 1 --cap-max 4000000 --num-iterations 10000 --depth-supervision-weight 0.2
--depth-unit-scale-factor 0.0025 --depth-distortion-reg 0.1 --distortion-reg-warmup 4000 --refine-stop-num-iter 3000 --min-opacity 0.03
--opacity-reg 0.03 --alpha-reg-weight 0.05 --alpha-reg-warmup 4000 --background-transparency-suppression noise --calib-correction off
--use-bilateral-grid 0 --use-ppisp 0`.

## The 512 frames for one refined reconstruction

`posedImages2Splats` takes up to 512 frames in one refined run, for 5,000 credits. A frame is up to four files: the picture, its depth map (required), the
confidence of the depth, and a mask of the pixels to ignore. So 512 frames are about 2,000 files, and still one request. We have 667 frames, so a program chose:

1. The walk always goes in: 11 frames.
2. Every trusted view except the 32 kept out: 435.
3. The best 66 of the 167 views that failed the votes, with their outvoted pixels masked. A view that is outvoted in more than 30 % of its points is
   never taken.

The program adds one view after the other and always takes the one that helps most. A surface counts the more, the larger it looks from
the path. A second look from the same side counts less than a look from a new side. 123 views stay out of this run, 22 of them because of that limit; they are not deleted.

**Does the choice lose anything?** We trained both sets for the same short trial. With the 512 frames the walk came out 0.6 dB better and the kept-out
frames 0.1 dB worse. So nothing was lost.

**Where the next cameras belong.** Good looks per surface point, in the middle of the range, by distance from the path: 2.9 within
3 units, 4.3 at 3 to 8, 7.1 at 8 to 30, 4.9 beyond. The ground right at the walk, which a visitor sees largest, has the fewest. The planner had spent
its views on the wide field. That is the first thing the next plan will repair.

## The refined run: what came back

One request, 512 frames, 5,000 credits. The upload took 16 minutes, the run 22. Back came one file with 2,000,000 splats, already in the frame of our
cameras: nothing had to be moved, turned or scaled. We show no picture of it and do not compare it with other trainers, for the reason at the top of this page.
What it taught us about our own cameras and about the format is here:

**1. Some cameras stood inside things.** For 38 of the 512 frames there is something solid right before the lens in the finished scene; 12 of them see almost
nothing else. 34 of the 38 are in the wide field, 4 near the path. The votes did not notice: 23 of the 38 counted as trusted, because a vote compares surfaces and does not ask where the
camera stands.

Our first explanation was that a later request had drawn a trunk where the camera was planned. The depth maps say something else. For **19 of the 38 a frame bought earlier already showed a
surface** within 1 unit of that place. For 6 it was the same request, for 3 only later ones, and for 10 no frame shows anything there. So half of them were our planner's fault: its map of free air
called a place free when more frames looked through it than saw a surface there. Thin trunks and bushes pass such a vote as air.

*Before a request* the planner now warns about each camera where two or more known frames see a surface within 1 unit, however many look past it. That would have marked 78 of the 512 and
found 18 of the 38. Moving a camera costs nothing before the request is paid.

*Before a reconstruction,* for each camera, count the other frames whose depth puts a real piece of surface within 1 unit of it. Four or more: look at the frame by
eye before it goes into a run. Among the 512 that marks 71 and finds 21 of the 38. It needs only cameras and depth maps and takes about a minute for 667 frames:
[`scripts/qa/cameras_inside.py`](../scripts/qa/cameras_inside.py). It does not find the rest.

**2. One run is one budget.** The two million splats cover the whole field. 26 % lie within 8 units of the path, 57 % farther than 15 units from it, where the visitor
hardly ever looks closely. So a scene is cut into chunks along the path not only because of the limit of 512 frames. Each chunk brings its own two million, and the ground at the walk gets its share.

**3. A scene keeps what its frames agree on.** Leaves, petals and gravel that every request had scattered in its own way cannot survive in one scene, whoever trains it. The next
section shows where that came from.

**4. Draw the file the way it was made.** The header of the file carries a flag (`0x40`) that the public readers of the SPZ format do not know. Drawn as usual, the scene is strewn with
black and white dots: splats much smaller than a pixel, each shown at full strength. With anti-aliased drawing, where a splat fades as it gets smaller than a pixel (`rasterize_mode="antialiased"`
in gsplat), the dots are gone. That the flag means this is our reading, not a documented fact.

## Why the petals on the water turned to porridge

The worst frames of the local scene all look down at the water near the path. The water there is covered with small white petals, and in the scene they
are a grey smear. We first compared colours at the same surface and found little difference between frames of one request and frames of different requests (31 % and 37 % of the points
disagree). That comparison was too blunt: two pictures of white petals on dark water disagree wherever a petal moves by its own width.

So we compared the pattern. Frame B is drawn into frame A over A's depth map, and small windows of the fine detail are matched over shifts of up to 10 pixels:

| Pair of frames | Windows with the same pattern |
|---|---|
| a new view and a frame of the walk that was in its context | 70 % |
| two views of one request | 39 % |
| a new view and an earlier generated view in its context | 31 % |
| a new view and an earlier view that was not in its context | 19 % |

Between two different requests, closer than 5 units, the pattern agrees hardly better than between two unrelated windows. Every request scatters its own petals, and the training
averages them.

**Our mistake.** For the later requests we asked for 80 or 96 views with 32 or 48 frames of context, because we believed that the two together may not pass 128. The first two
of them went where nothing had been bought yet, so there was no neighbour to give. For the last three there was: of the close neighbours we already had, only 33, 21 and 16 % went into the
context.

**And we had the limit wrong.** It does not count all the new views. One `atlasGenerate` takes about 1,500 views with 8 frames of context; it works through them in steps of 32 and may hold 127 frames
at once. So 128 frames of context with 259 views were refused (for free: "keep 160 views in the widest rollout step ... over its committed-view budget of 127"), and 94 frames of context leave room for a
step. The guide says the rest: give the whole camera path in one request, in order; the service makes key frames itself and leans on them for the frames between.

**The rule.** Detail is one camera path in one request, in the order somebody would film it: neighbours no farther than about 4 units and 32° apart, so that each view shares half of its
picture with the one before. The closest frames you already have, up to 94 of them, go along as context, and only those that the other frames agree with.

**What did not help.** We tried to repair it afterwards, with masks: one owner for each piece of ground, and everything other requests show of it left out of the training. Three
variants, by frame and by whole request. The walk gained 0.2 dB at best. A visitor on the path and beside it saw more blur, 28 % instead of 25 %, and the ground near the path was visibly
softer. Every mask also removes good data. The cure belongs in the request, not in the training.

## Rubbish in the air, and how it went away

The sharpest local scene had one ugly fault: small splats hanging in the air, before the camera and between the trunks. Frames that disagree a little leave a trainer no better place for the
difference than the empty space between camera and surface.

**Step one: what does the service really say about depth?** A depth of 0 with a confidence of 0 means *the service does not know*. We had read it as *sky* and had thrown away good surfaces
and good pixels because of it. The confidence is worth reading too: where it is 0.95 or more, other frames contradict 3 to 4 % of the points, where it is low, 12 to 31 %. Weighed this way,
the frames contradict each other in only 2 to 3 % of the pixels.

**Step two: a judge.** We needed a number for rubbish. A second reconstruction of the same frames with clean air tells where nothing should be: the share of a pixel's colour that comes from
nearer than 0.8 of the clean surface is rubbish. Any clean reconstruction of the same cameras will do, a mesh from the depth maps too, as long as you do not expect leaves from it.
But it must not decide alone, as we learnt later (below).

**Step three: three moves that work only together.**

1. Train with strong floater suppression (`--floater-suppression strong` in Spirula).
2. Cut the splats that hang where the judge sees free air. That is 3 % of all splats and under 1 % of the opaque ones.
3. Train 1,200 more steps with all positions frozen (`--init-ply cut.ply --means-lr 0 --means-lr-final 0 --noise-lr 0 --noise-lr-final 0 --refine-start-iter 999999`). Nothing can fly back, and
   the neighbours close the small holes.

| Trial, half the picture size | Rubbish | Pixels with more than a tenth of it | Walk, LPIPS | Kept out, LPIPS |
|---|---|---|---|---|
| the best scene before | 4.9 % | 10.6 % | full-size run, not comparable | |
| 1. trained with suppression | 3.3 % | 7.3 % | 0.230 | 0.671 |
| 2. cut | 2.0 % | 4.4 % | 0.249 | 0.672 |
| 3. repaired | **2.5 %** | **5.6 %** | **0.205** | **0.645** |

LPIPS says how different two pictures look to an eye; lower is better. The cut alone makes the scene cleaner and duller. The repair gives the sharpness back and more.

**The same at full picture size.** Half-size trials are for choosing, so we did it again with full pictures and all 926 frames of steps 0 to 10 (the walk and 915 views), 3.9 million splats:

| Full picture size | Rubbish | The same, seen from the walk | Walk, LPIPS | Kept out, LPIPS |
|---|---|---|---|---|
| the best scene before (667 frames) | 4.9 % | 4.1 % | 0.162 | 0.590 |
| 1. trained with suppression | 3.6 % | 3.3 % | 0.176 | 0.614 |
| 2. and 3. cut, repaired 1,200 steps | 2.9 % | 2.6 % | 0.184 | 0.606 |
| 2. and 3. cut, repaired 4,000 steps | 3.3 % | 2.9 % | 0.178 | 0.591 |
| the same, and the walk is a fifth of all looks | **3.5 %** | **3.0 %** | **0.152** | **0.592** |

So at full size the rubbish fell by a third, not by half as the small trials had promised, and the scene lost no sharpness for it. Two things were different from the trials:

- **1,200 steps are too short for 926 frames.** Each picture gets hardly more than one look. With 4,000 steps, about four looks each, the kept-out views came back to where the best scene had been.
- **Suppression has to stay on during the repair.** We repaired the older scene once without it: 1,200 steps brought the rubbish back to 4.4 %. With it, after 4,000 steps, it stayed at 3.4 %.

The last row changes only how often the eleven frames of the walk are shown in the repair: 18 times in a round instead of 6. The walk became much sharper and the kept-out views did not move. Remember that the trainer sees
the frames of the walk, so their number says how well the scene keeps them, not how well it guesses.

**What the cut took that it should not have.** Then we looked at a cleaned scene from the side, and half of the trunk of a real tree was gone. The judge had a hole in its knowledge: it shows a low stump where our frames
show the whole tree. So the cut took the trunk for rubbish, and the repair painted a smear there and a stripe on the sky. No number had warned us. The scores on the walk and on the kept-out views even went up: one trunk is a small
part of a few pictures. And the measure of rubbish asks the same judge, so it counted the lost trunk as a success. Since then the frames have the last word: a splat is never cut, and never counted as rubbish, when the depth of more frames
speaks for a surface at its place than looks through it, near frames counting more. With this rule 1.5 % of the splats went and the trunk stayed whole. The share of colour before the judge's surface fell from 1.4 to 0.2 %, seen from the walk
from 1.1 to 0.2 %. These two pairs do not belong in the tables above, where things that the judge lacks still count as rubbish. And after every cut we now draw the scene before and after from the same places, also beside the walk, and look for
things that became thinner.

**What did not help.** More weight on depth (1.5 instead of 0.2 to 0.6): 1.7 dB worse and as much rubbish. A second cut after the repair: it finds nothing. A soft cut that only fades the
splats: it leaves more behind than a hard one.

## Chunks

**A first trial, on the laptop.** We cut the scene across the path in the middle, with 4 units of overlap, and gave a frame to a chunk when at least a quarter of what it shows
within 40 units lies there. Both chunks were trained locally at half the picture size with equal looks per frame, then cut at the border and joined:

| | in one piece | two chunks, joined |
|---|---|---|
| frames of the walk | 26.9 dB | 26.3 dB |
| kept-out frames | 19.0 dB | 18.9 dB |
| blurry share of what a visitor sees | 30 % | 33 % |
| splats | 3.00 M | 3.12 M |

We see no seam in the pictures, so the joining works. But **cutting the same frames into chunks adds nothing.** Each chunk was allowed 3 million splats and stopped near 2, and each one lost some of
the frames that look in from outside.

**A wide overlap takes the loss away.** With 12 units instead of 4, and a frame given to a chunk when only a twentieth of what it shows lies there, each chunk holds 622 of the 690 training looks:

| | in one piece | overlap 4 | overlap 12 |
|---|---|---|---|
| frames of the walk | 26.9 dB | 26.3 dB | 26.9 dB |
| kept-out frames | 19.0 dB | 18.9 dB | 18.9 dB |
| blurry share of what a visitor sees | 30 % | 33 % | 29 % |

So chunks are the answer to a graphics card that runs out of memory, not a way to more detail. New detail comes only from new frames that agree with the old ones.

## A second world, grown ring by ring

![Rings of cameras along the walk and beside it, violet for the first requests, yellow for the last](../web/site/public/img/scene/step-11.webp)

On the evening of 23 December the scene was looked at from one step beside the path. Half of a trunk was sharp and the other half crumbled, and the border between them was straight: the edge of a photo of the walk. Beside the walk nearly
everything was made of crumbs. More frames and more splats had not changed that.

**Why.** Inside the picture of the walk its eleven frames decide, because they count many times. Outside only generated views speak, and they came from eleven requests. We compared the drawings, not only the depth: of the surface that a later
request shares with earlier ones, 16 to 25 % was drawn differently, inside one request 5 to 10 %. The votes had let this pass. They ask for the same place in a like colour, and bark drawn anew is bark again. The training averaged two or three
drawings of one trunk, and an average of drawings is crumbs.

**When does the service draw a thing anew?** Counted over all 928 views, where the camera stands about as far from the thing as before and looks at it from nearly the same side (within 5°):

| The surface was | Drawn anew |
|---|---|
| in a picture of the walk that went along | 2 % |
| in another picture that went along | 5 % |
| asked for earlier in the same request | 4 % |
| **known to us, but not shown to the service** | **16 %** |

It grows when the camera comes much nearer (24 % instead of 5 % at one and a half times nearer) and with the angle. So the cameras had not stood in wrong places as such. They looked at things that the request did not show.

**One wrong turn.** We sent renders of our own scene along, as hints for the shape. The new views copied their smear. With seven sharp generated views instead, the same request gave one crisp trunk from all sides.

**The new way.** We left all 928 views aside and began again from the eleven photos:

- **One request is one place:** 32 looks all around, up, down and level. The service draws 32 views in one step, together.
- **The next place is a step of 4 units further,** and its request carries pictures of the walk and of the rings before.
- **Each ring is judged before the next is asked for:** how much of what was known is drawn anew.
- **Rings beside the walk come last,** first 5 units to the right and to the left, then 9.5 to 10.5, where the air is free.

| | First world | Second world |
|---|---|---|
| Requests, views | 11, 928 | 25, 800 |
| Trusted by the votes | 627 (68 %) | 792 (99 %) |
| Of what a request shares with earlier views, drawn anew (without the water) | 16 to 25 %, the last three requests of the wide field | 2 to 11 % |
| Credits by the rate card | 9,720 | 9,000 |

Two more rings were made, charged by the rate card (720 credits) and held back by the content filter of the service. Each time a grey confidence map of an earlier ring, sent along in the context, was closed too. Confidence maps are optional. Since we
stopped sending those of generated views, every ring came whole.

**What still differs** are far things: trees at the horizon and floating rocks. Their depth changes from ring to ring, so depth is trusted only within 15 units ([`near_depth.py`](../scripts/scene/near_depth.py)). Beyond that the pictures from
several places decide.

**The result.** Both scenes trained on the same laptop, seen from the same places:

| | First world | Second world |
|---|---|---|
| Kept-out views of the own set, LPIPS (lower is better) | .590 | .358 |
| Frames of the walk, LPIPS | .162 | .154 |
| Neighbouring pixels that lie on one surface, the sky left out: on the walk / 2 / 4 units aside | 76 / 66 / 54 % | 84 / 77 / 72 % |
| Splats used | 4.0 million | 8.1 million |

The kept-out views are not the same pictures in both columns, because the worlds differ beside the walk. The last-but-one row and our eyes are the fair comparison.

**What is still weak.** No ring stood farther than 10.5 units from the walk, so 16 units aside the scene is a backdrop and in places worse than the first one. Eight units to the left of three places the camera stands inside a trunk. One step aside at the very end of the walk some trees are still made of crumbs, and looking back from there is weak: only one ring looked. The dark water at the feet of the first photos is blurred, because reflections differ from request to request.

**The sky was a story of its own.** Above the edge of the photos it was a grey band with a border, since every request had drawn its own stars. Now one sky stands behind the scene: [how](../skills/splat-scene/references/check-and-clean.md#one-sky), and [what did not work](journal.md#a-stripe-in-the-sky-every-request-draws-its-own-stars).

## Then round every thing

![The rings in grey, the growth round the things in colour, violet for the first requests, yellow for the last](../web/site/public/img/scene/step-12.webp)

On the morning of 24 December one tree was looked at closely, two steps from the path. Its left half was sharp, its right half was mush.

**Why.** Every ring stands at one place and looks outwards. Rings along a path show the front of a tree many times. Its side is seen only from far behind or far ahead, in another request, which draws it in another way. Going round this tree there
was a gap of about 130° between one camera and the next. Our measure had called the place covered, because it counted cameras and not the angle between them. That was our mistake.

**A small test first.** Nine views on an arc round the tree, facing it, in steps of at most 15°, for 130 credits. The arc starts at a frame we had and ends at another, and both went along in the request. All nine were accepted. Two of them were
kept out of the training: with the other seven the scene shows them at 19.7 dB instead of 18.3, and the smear on that side is gone.

**The way a slime mould fills a maze.** So the whole scene goes on like this:

- **Measure the sides.** For every piece of surface near the walk: from which directions may a visitor look at it, and is there a camera within 15° of that direction? Before the growth there was none for 20 % of the directions seen from the path itself, for 36 % from up to 4 units beside it, and for 57 to 64 % from farther out.
- **Creep from the known.** A new view is allowed only when at least half of what it shows is already known from within 15° (today 37° for a view, 15° for the sides of a thing: [the rules](../skills/splat-scene/references/generated-views.md#4-where-the-cameras-stand)). So the plan crawls out of the walk and round the things, and no side is drawn from a jump.
- **Let the ends meet.** Round a thing, the views that come from its left and from its right end up in one request, with the known frames of both sides in its context.
- **Ask in groups.** 32 views near each other are one request, because the service draws them together. Two requests at far ends of the scene can run at the same time, they do not see each other anyway.
- **Judge, then go on.** After every request: how much of the known was drawn anew, and a look at all the pictures.

**Where the plan went wrong.** The seventeenth plan put its cameras almost exactly where the sixteenth had stood. We stopped before sending it. The plan had believed the trained scene, and a trained scene holds haze: a thin veil above the water, blobs
in the air. No picture can ever show the side of something that is not there, so the plan kept asking. Of the sides it had asked for, 44 % were places that the known pictures look straight through. Now a picture that looks through a place counts as
an answer: nothing is there. The frames bought until then are good and stay in the scene, but some of them stand where they were not needed most.

**What came of it.** 25 requests of 32 views each, 800 views, 9,000 credits by the rate card. 793 were accepted. Of what a new view shares with earlier ones it drew 1 to 7 % anew; the rings had 2 to 11 %. 2 more requests failed inside the service within a minute (code 13); asked again with another seed, or left to the next plan, the place was drawn without trouble.

The first requests came from one plan. After about fifteen of them the plan was out of date: some of its places had been shown on the way. Since then the plan is made again before every single request. That takes 40 seconds and no credit.

| | The rings alone | Rings and growth |
|---|---|---|
| Directions with no camera within 15°: on the path / up to 4 units beside it / 4 to 7 / 7 to 10 | 20 / 36 / 57 / 64 % | 14 / 20 / 25 / 34 % |
| Neighbouring pixels that lie on one surface, the sky left out: on the walk / 2 / 4 units aside | 84 / 77 / 72 % | 87 / 79 / 76 % |
| Frames of the walk, LPIPS (lower is better) | .154 | .149 |
| The same kept-out views of the rings, LPIPS | .357 | .361 |
| 50 kept-out views of the growth, which neither scene was trained on, dB / LPIPS | 20.1 / .418 | **22.1 / .333** |
| Splats | 8.1 million | 7.9 million |

Trained on the same laptop: 4 h 36 min for the splats and half an hour for the sky. The laptop was hot, 80 to 89 °C, and its card worked at a fraction of its speed; how much a cool one would need we did not measure.

**What is still weak.** The gain is clear beside the path and small on it. One tree at 28 units is still mush when you stand right in front of it. Near 34 units a leaf hangs in front of the visitor and blurs half of the view. The water under the first photos is dark and unclear. And everything that can be seen only from above or from below, see further down.

**Brightness is not form.** Two requests seldom agree on how light a place is, 5 to 20 % is normal. We first tried to correct that, then trained nine requests with the trainer's own correction and without it: 22.49 against 22.47 dB on kept-out views. So no view is dropped for its brightness; what must be right is that edges, forks and roots stand where they stood. To the eye the difference did show, as a frame round the first photo, and [one light for all pictures](#the-forest-you-can-walk-through) took it away later.

**One floor only.** After the last request we looked at all cameras from the side, and they form one thin layer: 92 % of the 1,603 stand within 0.3 units of the height of the eye, none more than 1.3 above it. The rings looked up and down by tilting the camera, and
the growth inherited their height. The path climbs, so at its end there are six units of roots below the cameras and not one camera among them. A tilted camera does not see over a root, or under a branch; it has to go there. Measured on the new scene: at the height of the eye 25 % of what a visitor sees has no camera within 15°, 2.6 units higher it is 52 %, 2.6 units lower 62 %. So the planner now has floors: places one step apart from
the ground to the crowns, wherever the way is free, looking level, down on things and up under them, by the same rule of holding on to the known. No request has been made with it yet.

**It costs more than we thought.** The first plan with floors promised to answer 63 % of the missing sides with 12 requests. A test that photographs the planned views in a drawn room and counts again said that a third of the promise came. The planner had counted looks
from far away, which our own measure does not accept: a picture from more than twice the distance of the visitor shows a thing too coarsely. With the same rule in both, promise and result agree (12.1 and 12.5 points in that room), and 12 requests answer 4 to 23 % of
the sides on all floors together. One request in the forest is worth about one and a half points, so where to spend it matters.

**It is not about a forest.** All lengths in the plan are shares of the reach of the scene, the distance to the near things in the first photos. We tested the planner on three drawn scenes: a room, one thing on a table and a street, each also turned
and 25 times larger. The plan stayed the same, and five requests answered 35 % of the missing sides on all floors of the room, 68 % round the thing and 15 % in the street, which is long. The tools: [scripts/scene/growth](../scripts/scene/growth/README.md).

## The forest you can walk through

[**Compare it yourself**](https://gigasplat.flyreelstudio.eu/en/compare/): one camera moves three windows, the scene that the World Labs service built from 512 pictures, our earlier forest and our new one.

Between the two forests of ours the way changed like this, in this order:

1. **The first request looks to all sides** from the place of the first photo ([`look_round.py`](../scripts/scene/growth/look_round.py)), so the border of the photo is drawn once.
2. **Closed rings round 16 things,** every 15°, a second ring 22° higher, and more looks up into the crowns ([`scripts/scene/things/`](../scripts/scene/things/README.md)).
3. **One light** for all generated pictures, held by the photos ([`one_light.py`](../scripts/scene/even/README.md)).
4. **One drawing** of bark, stone and ground, led from the first photo outwards, never over water, glass or sky ([`mark_surfaces.py`, then `carry_drawing.py`](../scripts/scene/even/README.md)).
5. **One training of the whole scene,** 40,000 steps, then the [repair of 1,200 looks](../scripts/scene/repair/README.md) and 10,000 more steps.

| | Our earlier forest | Our new forest |
|---|---|---|
| Pictures in the training, splats | 2,112, 8.0 million | 2,462, 8.4 million |
| Step of light at the border of the first photo, side and top (of 255; 0 is best) | 13.7 and 13.5 | **7.4 and 6.5** |
| Fine drawing right behind that border, as a share of the drawing inside | 61 % | **69 %** |
| Kept-out pictures of the walk (dB, higher is better; LPIPS, lower is better) | 26.8, .147 | 26.9, .149 |
| Kept-out pictures of the rings and of the growth (dB) | **21.4** and **22.6** | 20.9 and 21.8 |
| Kept-out pictures of the things (dB; LPIPS) | **20.9**; .388 | 20.5; **.370** |

Read the last rows honestly: the new forest looks crisper and has less of a frame, but pixel by pixel it is a little farther from the kept-out pictures of the rings. Crisp edges that sit a hair beside the picture cost more dB than a blur.

**Still weak:** the crowns right above the big tree, its trunk from close up, the dark water in front of the first photo, and a line above the photo when you look up from its place. Whoever finds a cure: [this is how it comes in](first-contribution.md).

## The rules we took from it

1. Walk the path yourself first: one photo, then about 10 frames straight ahead. Everything else is built around them.
2. Choose a place the model can hold on to: textured, bounded, with visible ground. Large skies, leaves, bare walls, thin wires and windows are hard.
3. Grow the world outwards from the photos: 32 looks around one place in one request, then the next place a small step further, with the earlier rings in the context. Never ask for a place that the request does not show.
4. Then go round every thing near the path, facing it, in steps of at most 15°, until both known sides meet in one request.
5. Move the camera between shots, do not turn it on the spot. Neighbours share about half of the picture, never less than a tenth.
6. Look level and down. Steeply up only where there is something to see.
7. Look at the plan as a picture, know its price, rehearse the request for free. Then pay.
8. Do not build on a doubtful view: mask what others contradict, keep the view out of the next context. Never send renders of your own scene as context.
9. Judge the scene from where a visitor may stand, on the path **and a few steps beside it**, with numbers and with your own eyes.

An AI agent can teach you all this and do it with you: [skills/splat-scene/SKILL.md](../skills/splat-scene/SKILL.md). The days in detail,
failures included: [journal.md](journal.md).
