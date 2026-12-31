# What we did and what we learnt

The working journal of Shramko Gigasplat, newest entry first. Each entry has the same four parts: the problem,
what we tried, the result with numbers, and what follows from it. Attempts that failed are entries like any other.

**In two minutes**

- The offline prototype plans cameras, talks to a mock of the World Labs Atlas API, merges chunks and exports files.
- On one real scene ("test 2") we generated 77 views in three small batches and checked each view against its
  neighbours. 48 passed, 16 failed, and 13 had no neighbour close enough to be compared with. The three batches and one draft reconstruction cost about 1,390 credits.
- The share of failed views rose with every batch: 1 of 28, 6 of 28, 9 of 21. We stopped
  sending. The first finding: new views contradict earlier frames that were not in their request.
- We then changed the plan: one large request of wide views around the whole path, then requests that add detail. 192 views in four
  requests gave a closed scene in all directions along the path, trained on a laptop. Five more requests (464 views) made the field of cameras seven times wider.
- A single request of 259 views taught us the order: one request agrees with itself over about 16 views in a row, so detail is asked for place by place.
- The scene is trained on a laptop from 926 frames and more. The number of splats is measured, not named: this scene takes about 4 million.
- Beside the path that scene was made of crumbs. So we began again from the eleven photos, ring by ring: 32 views of one place per request, the next place a small step further. 792 of 800 views agree with each other, and trunks beside the path are whole.
- Rings look outwards, so many things had a side that nobody had shown. 25 more requests went round them, facing them, in small steps from what was known: 793 of 800 views accepted. The planner measures the missing sides and works for any scene.
- The whole story with pictures of the cameras, request by request: [how-one-scene-was-made.md](how-one-scene-was-made.md).
- A second scene, a whole street from one picture, was trained anew in one go from about 6,100 pictures. It came out better than the same street mended place by place; dark halls stay its weak part.
- One refined reconstruction from 512 frames is done. There is no real chunked scene and no 50-million-splat world yet.

**Words used here.** A *generated view* is an image with depth and a camera, made by the model. An *operation* is one
API call that returns the views of one plan step, with depth. A *request* or *batch* is one or more operations sent for one plan.
The *context* is the set of already known frames sent along with an operation. A *draft reconstruction* is the cheap
splat run of the service. *Accepted* means that the checks said pass or warn.

**Rights.** The runs on "test 2" used free credits. By the World Labs terms (2.3(a)) such outputs belong to World Labs
and are for personal, non-commercial use. So this repository has no generated picture, no splat and no render of a
generated world. Code, numbers, method and our own diagrams are here.

---

## 31 December 2026: The whole street in one training, and a king without a head

**The problem.** The long training with the depth in the loss was proven on one stretch only. Does it hold for a whole street, trained anew in one go, against the same street that had been mended place by place for days?

**What we tried.** 6,092 pictures, new start points on measured surfaces, no splats of an older street under them, 108,000 steps, 14 looks at an older picture and up to 40 at a new one, the depth in the loss, older pictures silent where a new request sees as finely. It took under four hours on a card with 24 GB.
The test stood where no picture was taken: at 241 places halfway between two cameras of one request, and at 77 places where a visitor stands. Fine drawing, 1 is all of it, in brackets the worst tenth of the places:

| Kind of place | Mended place by place | Trained on from an older scene: 4,504 pictures, 46,000 steps, 7 looks (median), no depth | Anew, in one go |
|---|---|---|---|
| halfway, all 241 | .14 (.01) | .41 (.12) | **.56 (.31)** |
| columns with lamps | .18 (.02) | .38 (.14) | **.59 (.31)** |
| fluted columns | .02 (.01) | .63 (.09) | **.68 (.57)** |
| roofs and terraces | .07 (.01) | .43 (.13) | **.53 (.33)** |
| street, statues, boats | .19 (.08) | .58 (.25) | .57 **(.38)** |
| halls inside | .19 (.05) | .47 (.07) | .47 **(.29)** |
| where a visitor stands, 77 | .27 (.04) | .44 (.18) | **.53 (.31)** |
| matter hanging before things there | 13.5 % | 5.9 % | **.6 %** |
| blots in the water there | 12.5 % | 18.1 % | **6.4 %** |

**The result.** One training of the whole street beats the mended one at every kind of place; against the scene trained on from an older one the worst places gained most. Two things stay weak. In halls half of the places are still mush. And the blots in the water between two cameras near the columns with lamps: the middle halved against the mended scene (14 to 8 %), the worst tenth grew (41 to 49 %).
At its own training cameras the new scene lost a little against the one before it (statues .66 to .54, halls .57 to .44); between the cameras, where people stand, it won.
Read this as the gain of the whole way, not of one setting: the older scenes had not seen the newest pictures, and the limits of our test were set on this same street.

**Then somebody turned round.** Behind the start one statue had no head, and the crown of another was cut flat. New splats had been allowed to live in 30 boxes, and the lids were lower than the statues. A day earlier we had seen in the main view that a spire and a prong of a trident were gone, copied them from an older scene, and stopped looking.
So we listed what lies outside the boxes from 508 places where a visitor can stand, and gave 37 things small boxes of their own. Only these were trained, everything else frozen: 700 pictures, 20,000 steps, 28 looks, 22 minutes. Heads, crown, trident and tower are back.
But 17 of the 37 things went out again. Trees, pieces of roof and rocks had nothing under them, because no picture showed what they stand on. Of 1.78 million new splats 0.57 million stayed; most of the rest was one pier that came out no better than the pier we had. Had we asked "what does it stand on?" before the training, half of it could have been saved.

**The last two requests** went where the street was worst. In an upper arch the older requests had drawn three different things: an orange inner arch, a lit room with a door, open water. No training can make one arch of that. Ten new views were asked with companions that agree, and inside the arch the others fall silent. The second place was a dark hall that pictures from the street look into and do not teach: 24 views walk through it.
On average the two requests knew 48 and 40 % of what they would see. Five single views in the hall knew only 4 to 9 %, and all 34 came home good; they lay between neighbours that knew more. In a first training of the two places, everything else frozen and five of the new views kept out, these five went from 18.3 to 24.7 dB and their fine drawing from .22 to .73. Then all 34 were taught, and the two places joined to the street.

**Joined, and judged again.** At the places in the hall where a visitor stands the scene now shows 68 % of the fine drawing of the nearest picture (35 % before), at the arch 63 % (41 %). Everywhere else the test says "same", as it must when the rest is frozen.
The test also said "worse, blots in the water" at 9 of 41 places. We looked at the ten worst: most of these blots were the tower and the trident that had come back. The older pictures know open water there, so the test takes a returned thing for dirt.
Three were real: an orange clump, some black strokes, a scrap. And behind the upper arch stood a whole second arcade that the new pictures had made up. Through the arch it looked fine; from the terrace behind it was a ragged clump. It went out whole, with 877 loose pieces and some 9,000 single splats. The finished street has 20.8 million splats.

**The water itself.** The far water is a sphere of 300,000 splats put together from many requests. In it hung a blue painted lump that three of our test places looked at, and patches of ripples ended at an edge. On a flat map of the sphere the lump was filled from beside it and the ripples made to fade; then only the colours of these splats learnt the new map, in ten seconds. In the main view the picture changed by less than a thousandth.

**What follows.** The guide no longer says "going on from the finished scene is the rule". It says: train the whole scene in one go, and train a missing part alone with the rest frozen. Before a training, list what the pictures show outside the boxes; afterwards look from every place a visitor walks, all round and up; every new piece needs something to stand on; find out who quarrels before you buy a failed place again. Look at what the test calls worse before you believe it, look at every made-up thing from its other side, and look all round at the far water or sky.
Not proven: the same in Spirula Studio, for the street was trained with a loop of our own. Not public yet: that loop, the scene test, and programs for the list and the question what a piece stands on.

## 30 December 2026: The scene had never taken in its own pictures

**The problem.** For days we bought pictures, masked the quarrelling ones and swept needles out of the street, and the colonnades stayed mush. Nobody had asked the simplest question: does the scene show the pictures it was trained on?

**What we tried.** One stretch of the street, 674 pictures, was drawn from its own training cameras. Then the same data were trained longer, and then once more with the depth of the pictures in the loss. A second kind of place was added to the test: halfway between two cameras of one request, where no picture was taken.

| Training | Fine drawing of its own pictures | Light within 2 % of the pictured surface | Fine drawing halfway between two cameras (1 is all) |
|---|---|---|---|
| 5,800 steps, 4 looks a picture | 22 to 46 % | 34 to 46 % | .47 |
| 30,000 steps, 21 looks | 63 to 70 % | 31 to 46 % | .56 |
| the same, depth in the loss, weight .2 | the same | 42 to 54 % | .58 |
| the same, weight 1 | 61 % where it was 63 | 56 to 65 % | .65 |

**The result.** The training had been too short, and half of the places for splats were empty. Longer training alone made the stone crisp between the cameras, but it hung more light before the walls; the depth in the loss put it back. What is mush now is what no picture looked at from near.
Two more things came out of the same night. A whole new request of 32 views is one drawing: nearly all views that older pictures had voted down agreed with their own request on 80 to 98 % of the shared spots. And of 480 bought views those that knew 30 to 50 % of what they saw came home good as often (92 %) as those that knew more (93 %).

**What follows.** The guide now begins every check with five questions in a fixed order, asks for about twenty looks at every picture instead of ten, and lets a camera go where a third is known instead of half. Not proven on that day: the whole street trained like this ([measured since](#31-december-2026-the-whole-street-in-one-training-and-a-king-without-a-head)). Not settled: the weight of the depth in Spirula Studio. Our 1 belongs to another program; there a weight of 1 did harm in a forest, after few looks.

## 29 December 2026: The first step had no program

**The problem.** A reader who had never seen the project followed the guide for one photo and stopped before the first plan. The service had measured the photo, but nothing turned its answer into the folder that every planner reads. `send_request.py` asked for a file that only the import of the web app wrote.

**What we tried.** `first_folder.py` closes the gap, and a test walks the whole beginning against the free stand-in of the service: photo, short walk, round to all sides, context of the next request.

**The result.** The test found a second stop at once: `scene_scale.py`, the first command of the plan, ended with an error when a scene held one picture. Both of our real scenes began with a walk, so nobody had seen it.

**What follows.** A beginning that was always done by hand is not tested by the scenes that came out of it. Not checked: a real answer of the service in this program, and a paid walk from its cameras.

## 29 December 2026: A scene for a phone is not grown from few splats

**The problem.** The street has 13.4 million splats. A weak phone draws about a million at most, and superspl.at takes an archive in which the scene lies in several sizes. How are the small ones made: by thinning the large scene, or by keeping the training on its way, at 100,000, 200,000, 400,000 splats?

**What we tried.** Three ways to the same two sizes, measured on the same 150 pictures, which no level had been taught: thinned only; thinned and then trained shortly at the new size; grown from few points.

| Splats | thinned only | thinned, then 8,000 steps | grown, 8,000 steps |
|---|---|---|---|
| 1.1 million, full width | 21.73 dB | **22.28 dB** | 20.08 dB |
| 1.1 million, a quarter of the width | 22.58 dB | **23.24 dB** | 20.65 dB |
| 140,000, full width | 19.66 dB | **21.09 dB** | 19.54 dB |
| 140,000, a quarter of the width | 20.34 dB | **22.01 dB** | 20.17 dB |

**The result.** Thin, then train. The large scene knows already where everything stands; a scene that grows needs tens of thousands of steps to find that out, and 15,000 were not enough to reach plain thinning. Moving the weakest splats to better places, which helps a large scene, made the
small ones worse: holes open where they are taken away. Looks of the large scene from cameras between the pictures help, also against the real pictures.

**What follows.** Eight levels of this street, each half of the one above, took 26 minutes of a graphics card. `scripts/scene/levels/make_levels.py` does it for any scene, and hands over four files: the full scene, a small one, the levels, and the pictures with their cameras (COLMAP), so that somebody else can train on. Not checked: the levels on a phone.

## 28 December 2026: 1,619 pictures, and most of the city had never been shown from near

**The problem.** The street with the giants stayed murky after days of cleaning and training, in most places at once. "Every surface is in dozens of pictures" was true and did not help.

**What we tried.** We stood at 1,012 places where a visitor can be, on every floor, looked to all sides, and asked for 40,000 spots how many of the 1,619 good pictures show them from near (at most 1.5 times as far as the visitor) and from a like side
(within about 35°). A spot is murky when the trained scene has several surfaces along one ray there.

| Pictures that show a spot like that | none | 1 | 2 | 3 to 4 | 5 to 8 |
|---|---|---|---|---|---|
| share of the spots | 72 % | 15 % | 6 % | 5 % | 2 % |
| of these murky | 47 % | 25 % | 21 % | 17 % | 13 % |

**The result.** Only 28 % had been shown. Three quarters of the spots were in more than 33 pictures at any distance, and a third of those were murky. By the same count 200 well placed views would have shown the 28 %, 1,000 would show 61 % and 1,600 72 %; cameras in free air can show 87 % at most.
This is a count on one scene, not a scene bought that way.

**What follows.** We had counted pictures and not looked where they stand. `even_cover.py --levels --gate` now counts for any scene, floor by floor, and says NOT READY before anybody trains in full or shows the scene. The whole bill comes first; when the money is short, the place gets smaller and not the cover thinner.

## 26 December 2026: Behind the columns there was fog, and the trident had two shapes

The street looked good from the middle. Behind its columns there was nothing to walk through, and the trident of the first statue was whole from the front and shreds from behind.

**What we tried, and what came of it**

- **Seven requests that go in and walk through** (206 views, 2,340 credits). Inside, walls, ceiling, lanterns and the backs of the columns fit each other at the first try. `walk_behind.py` now plans such a request for any scene.
- **The training did not take them.** 120 of these pictures among 918: 30,000 steps gave each picture about 33, and the passages stayed fog, even seen from the very cameras of the new pictures. The same pictures alone were learnt in 5,000 steps, one minute.
- **So the training now begins with the new pictures' own points** (`start_points.py`), the old fog in their way is taken out, and the new pictures come three times as often. The passages stood before the first step and stayed.
- **The trident: one closed ring, 30 views in one request, 340 credits.** Older pictures had drawn it at two depths, one for the front and one for the back. In the ring it is one thing from every side. The vote of the pictures threw 7 of the 30 out, because the many old drawings outvote the few right ones: a ring round a thing that was wrong counts as a whole.
- **Every surface taught by its four best pictures only, the rest masked: no.** From nothing the scene did not grow (641,000 splats instead of 4 million), and a trained scene lost its edges: thin things turned to crumbs.
- **All 798 pictures cleaned by DualDiff3D**, drawn from the trained scene with the bought picture as the pattern. The pictures agree better, 65 % of the places instead of 49 % (200 pairs, better in 177, worse in 16). A scene trained on them from nothing was no sharper: 43 % of the fine drawing of pictures it had never seen, before 47 %.
  Trained on from there, with the new places, it reached 52 %.

- **The last dirt was the sky.** The trainer paints the sky of every picture with splats in the air. They veiled the street and hung round the prongs like shreds. `cut_floaters.py` now lets the pictures judge: 217,000 of 8.9 million splats went,
  one common sky came behind, and the trident stood clean from the front and from behind. On pictures it had never seen the scene did not change (20.8 dB, 53 % of the fine drawing): numbers do not show this, eyes do.
- **More steps on top made it worse:** 8,000 further steps, detail 53 % to 50 %, specks on the columns.

**What follows.** Look where a visitor will walk, not only where the cameras stood. A new place needs its own start in the training. A thing that is broken needs one ring in one request, not more single views.

## 26 December 2026: The street is soft because its pictures quarrel, and one of our own steps made it worse

**The problem.** The street between giants had 798 good pictures and came out soft: loose surfaces, edges without a line, a trident that fell to shreds when seen from behind. More pictures had not helped.

**What we tried.** First we asked whether the pictures stand wrong or draw differently. Then we tried what others publish and what we had thought of ourselves, each in one fair trial.

**The result.**

- The pictures stand right: the shift between two of them is 0.5 to 0.8 of a pixel. They draw the same stone differently, the more so the farther apart the cameras stand. `same_drawing.py` measures it now, for any scene.
- `carry_drawing.py`, our own step against exactly this, made it worse here: 47 % of the places looked alike before it and 29 % after. In the forest it had been a small gain. It stays in the repository, but no longer as a step for every scene.
- Did not help: bending the pictures onto each other (there is nothing to bend), training on few pictures only (what lies behind falls apart: 15.6 dB on kept-out pictures against 20.0), making splats straight from the pixels of the best pictures (the surface tears, two depths differ by a percent or two),
  painting all pictures anew by the drawing of one picture for each place (fine pictures, no better scene), teaching the sky as empty space from marks (it eats the trident), and ReSplat, a network that makes splats in seconds (19.5 dB and a blur, our cameras stand too far apart for it).
- 250 of the 890 views carry 93 % of the surface. We had bought three to four times too many, 290 of them from only ten spots, while nobody had looked behind the columns.
- What does help single pictures: a repair network that is given a look of the trained scene and the bought picture of the same camera (DualDiff3D). Its fine drawing went from 65 to 75 % of that of the bought pictures, and the trident came back whole.

**What follows.** Measure the quarrel before and after every step that changes pictures. Spread the cameras over everything a person can walk along, and stop at a surface once a near view has shown it from the front. Whether the repaired looks give a clean scene when it is trained on them is the next entry.

## 26 December 2026: A street between giants, planned by the public scripts

**The problem.** Everything we knew came from one forest path. Do the same rules and the same scripts carry a different place: a street under water, with statues several times as tall as the houses' arcades, a photo and a walk of 23 frames?

**What we tried.** No rule and no length was changed for the place. Ten rounds of 31 looks along the walk, one every 0.6 to 1.5 of the reach; then closed rings round the things that `find_things.py` had found, two or three requests at once when their things stood far apart.
Then we asked how well every height of the things was shown.

**The result.**

- The vote trusted 273 of 310 views of the rounds and 453 of 505 views of 19 requests round things. Neighbouring pictures see one surface at 100 % of the points in the middle of all pairs.
- The tops were missing. After eleven rings the lowest sixth of the twelve largest things was shown from 14 of 24 directions, the highest sixth from 7. The planner had valued looks from the air at every storey and had dropped the rings that look up from the street.
  With the corrected planner eight more requests went to the tops of five things. Four of them are shown from 15 to 20 of 24 directions now, before from 3 to 8. The fifth turned out to be two things: the top of the lower one is shown from 19, that of the taller one still from 2.
- Where a wall stands between the camera and a thing, the service may draw another one behind it. One request drew a sitting figure behind a colonnade where a standing statue should show its back: 18 of its 30 views were trusted, and the vote took the others out by itself.
- How far apart the rounds stood made no difference to the trust: 25 to 29 of 31 views at steps of 0.6 to 0.9 of the reach, 23 to 31 at 1.0 to 1.5.
- One drawing led out from the photos (`carry_drawing.py`) brought little here. On 6 requests, trained in full on the same pictures: kept-out pictures 22.38 dB without it and 22.31 with it, pixels on one surface 73 and 76 %.
- Depth used only near by did not help either: 22.10 dB against 22.38.
- A half-size trial of 3,000 steps misleads about surfaces: 27 % of the pixels lay on one surface, in the full training of the same pictures 73 %. Use the trial to look at the scene, not to judge its settings.

- The whole scene, 913 pictures: a first training of 12,000 steps (2 minutes on an RTX 4090), one drawing led by its depth, a second training of 30,000 steps with 8 million splats (10 minutes). The person's walk rose from 27.6 to 30.2 dB, kept-out pictures from 20.1 to 20.5.
  Pixels on one surface in the second: 74 % on the walk, 77 % at 0.3 of the reach aside, 64 % at 0.6. The kept-out pictures are harder than in the small comparison above, many of them look down on the tops, so do not compare the two rows.
- The sky step found no sky: the network had named the deep behind the houses water. `far_water.py` puts such water into the sky where no depth is known or the other pictures look through it. The marked sky grew from 1.8 to 13.2 % of the pictures, and 50 sources gave one surface of the water with one sun.
- The first sky bit the prongs off both tridents. The marks spared only things darker than the sky, and under water stone is lighter than it. `sky_marks.py` now also keeps a lit thing when its colour is not that of the sky, the network doubts it, and it is held by something that stands.
  Domes, towers and chains became things as well; 3.9 % of the marked sky went. A star or a cloud is held by nothing and stays sky.
- One of these tridents falls to crumbs when you look at it from behind the statue, before the sky step as well. From that side 9 pictures hold its head and 41 cut it off above. The planner had taken the top of a thing without its highest hundredths, 14.8 units; the trident ends at 18.1.
  The same rule would cut a mast, a spire, a raised arm or a floor lamp.
- Looking for that, we found that a thing wider than one frame was always cut into four storeys, although all four rings then stand at the same distance and show the same. Both are corrected now. Planned again for the three largest wide things, on the pictures we have: 10 requests for 2,750 credits show 91 to 95 % of their sides,
  before it was 24 requests for 6,400 credits and 93 to 98 %. The trident's head is in 46 % of the views round its statue, before in 38 %. These plans were not sent.
- Weak still: the head of that trident from behind, the dark inside of the arcades at the start of the street, and the street behind the first photo, which got two rounds and no rings.

**What follows.** The plan needs no list of kinds of places. It needs a question for every height, and a budget that it spends by itself: `plan_rings.py` now has both, and the guide asks eight questions of every plan.
The rounds were placed by hand; `look_round.py --along` places them itself now, close together where things stand close, on every branch of the walk. On this walk it plans 13 rounds where we had put 10. That plan was not sent.

## 26 December 2026: Fog taken for light

**The problem.** The second real scene is a street under water between giant statues. `one_light.py`, made for the forest, turned the sharp near pictures grey and flat.

**What we tried.** The script compares the same place in two pictures and gives each picture a gain and a shift. Under water the same wall is paler from 30 units than from 5, and the script took that for the light of the request. Now it
compares only looks from a like distance, within 1.5 times, in steps that overlap.

**The result.** 161 pictures of six requests: the middle gain went from 0.72 to 1.03, the contrast against the walk is 1.00, the middle difference of light fell from 8.1 to 0.3 of 255. About six pictures are still a little too pale. In a drawn foggy street
the old rule pressed the gain of half the pictures to its limit of 0.6, the new one keeps all between 0.81 and 1.24.

**What follows.** A rule learnt in clear air may be wrong in fog. With a camera that only goes forward the new rule fails like the old one, because each picture stands nearer than the last: rounds need looks back.

## 26 December 2026

### The guide named the trainer, and the agent took another one

**Problem.** An agent that worked by our guide was to train a scene on a computer without Spirula Studio. Another trainer was installed there, so it took that one and wrote a converter for it. The program then refused: its command line needs a
licence. The converter was for nothing, and nobody had been asked.

**What we found.** The guide said which trainer we tested. It did not say what to do when that trainer is missing, and its table offered "another trainer" to everybody who "knows it already". The same with gsplat: it was installed, it could be
imported, and it could not draw, because ready-made files exist for Python 3.10 only. We knew that since 21 December, but it stood in a working note that no guide mentions.

**Result.** `scripts/scene/check_tools.py` runs before the first step. It starts the trainer, asks for the card, draws one splat, and says for each missing thing the file, its size and its address. On that computer it found both gaps in half a minute.

**What follows.** A guide that names a tool must also say where to get it and what not to do without it. A tool counts as there when it has done something, not when it can be imported.

## 24 December 2026

### One side of a tree was good, the other mush: nobody had counted the angle

**Problem.** In the second world a tree two steps from the path had a sharp left half and a smeared right half. Our measures had called the place covered: enough cameras saw it.

**What we found.** They all saw the same half. Going round the tree, there was a gap of about 130° between one camera and the next. Every ring looks outwards from its own centre, so rings along a path show the front of a thing again and
again, and its side only from far behind or far ahead, where another request draws it in another way. Coverage counted cameras, not the angle between them. That was our mistake, and it hides in any scene: a sofa in a room, a car in a street.

**What we tried.** Nine views on an arc round that tree, facing it, in steps of at most 15°. The arc starts at a frame we had and ends at another one, and both went along in the request. Price: 130 credits. All nine were accepted. Then the same
short training twice, with the arc and without it, scored on two views of the arc that neither training had seen:

| | Without the arc | With the arc |
|---|---|---|
| PSNR, higher is better | 18.33 dB | 19.73 dB |
| LPIPS, lower is better | .345 | .269 |
| SSIM, higher is better | .457 | .562 |
| The frames of the walk, PSNR | 29.60 dB | 29.52 dB |

**What follows.**

- A place counts as seen only when the next camera looks at it from a direction within 15°. The tools measure this now for every piece of surface, and the plan sends cameras to where it is missing.
- New views grow out of what is known in small steps. Round a thing the two ends have to meet, so both go into the request.
- Lengths in the plan are shares of the size of the scene, not metres of this forest. The planner is tested on a drawn room, a single thing on a table and a street, each also turned and 25 times larger: the plan has to stay the same.

**The whole scene, the same day.** 25 requests of 32 views, 793 of 800 accepted, 1 to 7 % of the shared surface drawn anew. Directions with no camera within 15° went from 20 to 14 % on the path and from 36 to 20 % up to 4 units beside it. The numbers of the trained scene: [how-one-scene-was-made.md](how-one-scene-was-made.md#then-round-every-thing).

- A plan gets old. After about fifteen requests it asked for places that others had shown on the way; now it is made again before every request.
- Two requests at far ends of the scene run side by side, and the marks for the sky are made while the service draws. The trainer must not share the graphics card with them: the check of 32 views took minutes instead of 20 seconds.
- **The plan believed the haze.** The seventeenth plan put its cameras where the sixteenth had stood; we stopped it before it was sent. The planner asked the trained scene which surfaces there are, and a trained scene holds a veil over the water and blobs in the air. 44 % of the sides it asked for were places that the known pictures look straight through. Now such a look counts as an answer, a test draws a veil over the ground to keep it so, and two plans in a row are compared before the second is paid for. `check_gain.py` compares the promise of a plan with the result: 2 points and more for each of the next four requests, 1 to 2 for the last ones, so we stopped there.
- **Cutting that haze out of the trained scene did not help.** We removed the splats that at least four pictures look through and almost none shows. The strictest rule took 0.5 % of all splats: the frames of the walk fell from 25.2 to 25.0 dB, 64 new views the scene had never seen stayed at 20.3 dB. Looser rules cost more and gained nothing. Such splats also carry shine and soft edges. The haze has to go by training with the new views, not by cutting.
- The brightness of requests differs by 5 to 20 %. We wrote a correction and threw it away; the trainer's own changed nothing either (22.49 against 22.47 dB). What counts is the form, checked by putting one place of a new view beside the same place in known ones.

### Half a trunk was crumbs: we threw away 928 views and grew the world again, ring by ring

**Problem.** One step beside the path the scene fell apart. Half of a trunk was sharp, the other half crumbled, with a straight border between them. More views, more splats and cleaning had not changed it.

**What we tried.**

1. **Where does the border come from?** It is the edge of a photo of the walk. Inside it the person's frames decide; outside, generated views of several requests.
2. **Do the requests draw the same thing?** We compared drawings instead of depth. Between two requests a third of the common surface is drawn differently, inside one request a tenth. The votes had not seen it: bark drawn anew has the same
   place and a like colour.
3. **Free repairs first:** masks that leave one drawing per place, near frames repeated, other penalties in the trainer. Repeating the near frames helped most (surfaces in one piece on the walk 75 → 81 %), masks brought one point. The trunk stayed broken.
4. **Renders of our own scene as hints** for new views: the new views copied the smear. A dead end.
5. **A new world from the eleven photos alone:** 32 looks around one place in one request, the next place 4 units further with the rings before in its context, each ring judged before the next.

**Result.**

- 25 rings, 800 views, 9,000 credits by the rate card. The votes trust 792 of them, 99 %, against 627 of 928. Of what a ring shares with earlier ones, 2 to 11 % was drawn anew (without the water); the later requests of the first world, measured the same way, 16 to 25 %.
- The scene: 790 frames, 30,000 steps, 75 minutes on the laptop, 8.1 million splats with the sky, 8 million allowed for the rest. Neighbouring pixels on one surface, the sky left out: 84 % on the walk, 77 % two units aside, 72 % four units aside; before 76, 66 and 54. Seen from the same places, trunks, roots and stone arches beside the walk are whole now.
- The count of all 928 old views says when the service draws a thing anew: 2 % when a picture of the walk that shows it went along, 16 % when we knew the surface and had not sent it (same side, same distance). Coming one and a half times nearer: 24 %
  instead of 5 %.
- What we tried again on the new world and did not keep: repeated near frames, a stronger penalty on faint splats, a higher weight for structure (SSIM). None beat the plain settings. Depth only within 15 units helped (surfaces in one piece on the walk 56 → 60 % in a
  short trial).
- Two rings were made and held back by the content filter (720 credits by the rate card). A confidence map of an earlier ring was closed each time. We send none of generated views any more, and all later rings came whole.

**What follows.** A request must be shown whatever its cameras will see, from about as far and about the same way; what it is not shown it invents. So the world grows from the person's photos in small steps, and a scene is judged one step beside the path, not on it. The rules in the guide were changed for this: [generated-views.md](../skills/splat-scene/references/generated-views.md).

### A stripe in the sky: every request draws its own stars

**Problem.** Above the upper edge of the photos the sky was a blurred band with a visible border. A photo is 42° high, a tall browser window shows 62°, so the person saw it at once. Our scores did not: they look through the cameras of the set.

**Why.** The Milky Way stands at the same place in all rings, the small stars do not. The training averaged them to grey, and because the service gives the sky a false near depth in many frames, that grey hung as mist in the air.

**What we tried.**

1. Mark the sky in every frame from the picture (a segmentation network; the depth cannot do it), and cut the splats that lie in the marks of enough frames: scraps of mist stayed before the stars.
2. **Weigh the paint instead of the place:** draw each frame once and count, for every splat, how much of what it paints falls on sky and how much on things. A cut at 30 % sky removed the mist and also the lianas between the rocks.
3. Go on training on frames that all have the same sky: worse. The mushroom caps became speckled and the mist came back.
4. Correct the marks first: what is clearly darker than the sky around it is a twig; where the splats of a frame's "sky" paint things in the other frames, the mark of this frame is wrong. Then remove only what paints more than half on sky, put **one sky** behind
   the scene and let only strength, colour and size of the other splats adapt. Nothing moves and nothing is born, and cover before the sky costs a little.

**Result.** The one sky takes its tone from all rings and the stars of each direction from a single request, first of all from the person's own photos: 0.5 million splats on a sphere far behind the scene. The share of sky covered by mist went from 66 to 17 %, the lianas and caps
are whole, the border is gone at all eleven places. It took 13 minutes on the laptop. The price is one tone of sky along the whole walk; in the photos it goes from dark blue to grey.

**Not cured.** The dark water at the feet of the first photos is blurred for the same reason: reflections differ from request to request.

### The cleaning took half of a real tree, and every score said that all was well

**Problem.** We cut splats that hang in the air with a cleaner scene of the same place as the judge. Then we looked at the result from the side: half of the trunk of a real tree was gone, with a smear in its place and a stripe on the sky.

**What we tried.**

1. **Where did it come from?** The judge shows a low stump where our frames show the whole tree. For the judge the air above the stump is free, so the trunk was rubbish.
2. **Why did no number warn us?** The scores on the walk and on the kept-out views went up. One trunk is a small part of a few pictures. And the share of rubbish is measured with the same judge, so the lost trunk looked like a success.
3. **A second witness.** The depth of the frames is now asked about every splat that the judge would cut. When more of it speaks for a surface there than looks through it (a near frame counts more than a far one), the splat stays and is not
   counted as rubbish.

**Result.**

- With the rule 1.5 % of the splats went, and the trunk stayed whole.
- The share of colour that hangs before the judge's surface fell from 1.4 to 0.2 %, seen from the walk from 1.1 to 0.2 %. The older numbers in this journal also count real things that the judge lacks, so do not compare them with these.
- The rule is in [`cut_floaters.py`](../scripts/scene/cut_floaters.py), on by default. A test puts a post into a made-up room that every frame shows and the judge lacks: without the rule two thirds of its splats go, with it none, and the
  scraps in the air go both times.
- These percentages come from our own version, which draws on the graphics card. The public script, without one, took 1.8 % of the same scene of 4 million splats in twelve minutes; about 123,000 splats stayed only because the frames show them.
  We counted this cut, but have not looked at it in pictures yet.

**What follows.** A judge that is right about the air can be wrong about things, so the frames may always object. Where they have no depth the judge still decides alone. So after every cut we draw the scene before and after from the same places, on the walk and beside it, and look for
things that became thinner or vanished. How: [check and clean](../skills/splat-scene/references/check-and-clean.md#rubbish-in-the-air).

## 23 December 2026

### 259 views on one camera path, the right number of splats by measure, and a third less rubbish at full size

**Problem.** The small trials of the entry below had to prove themselves: with full pictures, with more views, and with a number of splats that nobody guesses.

**What we tried.**

1. **One request of 259 views** in the order of one camera path, 2,630 credits by the rate card, and after it a ring of 13 views around one spot, 170 credits.
2. **The ladder of splats at full picture size:** 4 million allowed, then 8 million, 926 frames, 10,000 steps.
3. **The cleaning at full size:** suppression in the training, cut, repair, with 1,200 and with 4,000 steps, with suppression in the repair and without.
4. **The walk shown more often** during the repair: a fifth of all looks instead of a fourteenth.

**Result.**

- **The long path was not the cure we hoped for.** The votes trust 154 of 259 views, 59 %, about as many as in the requests before. The reason: one request agrees with itself over about 16 views in a row. Neighbours in the list
  deny 0.3 % of each other's points, views 17 or more places apart 4 to 5 %, as much as views of separate requests. The path came back to the same ground too late.
- **The ring came back whole:** 13 of 13 trusted. Older views of the same kind, near the path and looking down, reach 29 of 34. So the order looks right, and 13 views do not prove it.
- **About 4 million splats are the answer for this scene.** With 8 million allowed the count stood at the same 3.96 million, and the trainer added none. The guide had said that with full pictures it "went on past 4 million". That was wrong: they
  went on up to the limit of 4 and would not have gone further.
- **Rubbish 4.9 → 3.5 %**, a third less, not half as in the small trials. The walk is sharper than in the best scene before (LPIPS 0.152 against 0.162), the kept-out views are equal (0.592 and 0.590).
- 1,200 steps of repair are too short for 926 frames, 4,000 are enough. Without suppression in the repair the rubbish comes back.
- A fifth of all looks for the walk: LPIPS 0.178 → 0.152 there, nothing lost elsewhere.
- **More views did not mend the places beside the path.** The last scene of this world, at full size, reads LPIPS 0.145 on the walk and 0.604 on the kept-out views. One step aside its trunks are still crumbs. The entry of 24 December says why.

**What follows.** Ask for detail place by place: whatever looks at one piece of ground stands within about 16 views in a row, and the path never comes back. The scripts do two more things by themselves now:
[`atlas_to_scene.py`](../scripts/scene/atlas_to_scene.py) gives the walk its fifth, and [`cut_floaters.py`](../scripts/scene/cut_floaters.py) prints a repair that is long enough. More splats will not help this scene any more, better pictures will.

### Rubbish in the air cut by half in small trials, two mistakes of ours found, and one prompt instead of a manual

**Problem.** The sharpest local scene had small splats hanging in the air, before the camera and between the trunks. And a person who wanted to try the project had to read a lot before anything happened.

**What we tried.**

1. **A number for rubbish.** Which share of a pixel's colour stands nearer than 0.8 of the surface, where the surface comes from a second, cleaner reconstruction of the same cameras.
2. **Eight short trainings** at half the picture size: stronger depth, stronger suppression of floaters, a hard cut, a soft cut, and a repair after the cut.
3. **Chunks with a wide overlap:** 12 units instead of 4.
4. **One prompt.** The person pastes it into their own agent; the agent reads [the skill](../skills/splat-scene/SKILL.md), asks what the person wants and has, looks at the computer, explains, shows the ways with
   their price, and goes step by step.

**Result.**

- Suppression in the training, then the cut, then 1,200 steps with frozen positions: rubbish 3.3 → 2.5 % at half the picture size (our full-size scene before had 4.9 %; the full-size result is behind the link below), and the pictures of the walk are sharper after the repair than before the cut (LPIPS 0.205 against 0.230). Each of the
  three alone is not enough. Stronger depth made the scene worse. Table and commands: [how one scene was made](how-one-scene-was-made.md#rubbish-in-the-air-and-how-it-went-away).
- **First mistake: a depth of 0 is not the sky.** It means that the service does not know. We had thrown away good surfaces because of it.
- **Second mistake: the limit of 128 frames.** It does not count all new views. The service works in steps of 32 views and holds 127 frames at once, so about 94 frames of context fit with any number of new views. A
  request with 128 frames of context and 259 views was refused (422, no charge); the same request with 94 was taken.
- Chunks with the wide overlap are as good as one piece (26.9 dB on the walk, blur 29 % against 30 %). They are the answer to a full graphics card, not a way to more detail.
- Two fresh agents of different size got nothing but the prompt. Both asked one question at a time, explained the way in plain words, and named what is tested and what is not.

**What follows.** The next request is one camera path of 259 views in order, each sharing about half of its picture with the one before. The number of splats is no longer named by anybody: [`splat_ladder.py`](../scripts/qa/splat_ladder.py)
doubles it until more stops helping.

### Haze halved, 512 frames chosen, and the ground at our feet is the weak spot

**Problem.** The wide scene of the entry below was closed, but a veil was left before the camera, and beside the path a third to a half of the surfaces were
still blurred. And one refined run takes 512 frames, while we have 667.

**What we tried.**

1. **Six trials of four minutes** at half the image size, each with one change, judged by three numbers: frames of the walk, kept-out frames, haze.
2. **A program that chooses the 512 frames.** The walk always, every trusted view that is not kept out, then the best of the failed ones with their outvoted
   pixels masked. It takes one view after the other, always the one that helps most. A surface counts by how large it looks from the path.
3. **A trial of the choice itself:** the chosen 512 frames against all frames, same settings.

**Result.**

- Two small penalties helped: one on almost transparent splats, one on light that passes through where a frame reports a surface. In the full run the haze fell from 13.1 to
  6.4 % in the wide views and from 19.9 to 11.8 % in the kept-out ones. Blurred or unseen: 21 → 11 % on the path, 31 → 22 % at 8 units aside, 36 → 21 % at 16, 48 → 32 % at 24. The
  score on the kept-out frames did not move (18.8 dB). The price: the frames of the walk fell from 27.2 to 26.4 dB, they are a little softer.
- The choice of 512 loses nothing in the trial: 0.6 dB better on the walk, 0.1 dB worse on the kept-out frames.
- The selection showed something we had not asked for: **the ground within 3 units of the path has the fewest good looks**, 2.9 per point in the middle of the range, against
  4.3 at 3 to 8 units and 7.1 beyond 8. It is what a visitor sees largest. The planner measured a visitor who looks around, and gave its views to the wide field.

**What follows.** The next cameras stand close to the path and look down. The rules of this scene are now a skill that an AI agent can follow with a person:
[skills/splat-scene](../skills/splat-scene/SKILL.md) (D42).

**Later the same day: small detail travels only through the context.** The worst frames look down at petals on the water. We matched the pattern of small windows between frames
that see the same place: 39 % the same inside one request, 31 % between a new view and a generated view in its context, 19 % without the context, 70 % with frames of the walk in the context. Our last
three requests had only 32 to 48 context frames, and only 16 to 33 % of the close neighbours we already had were among them. From now on: 80 to 94 context frames (the entry above corrects the limit we believed in). Masks afterwards, with one owner per piece of ground, did not cure it: blur 28 % instead of 25 %. Details in
[how one scene was made](how-one-scene-was-made.md#why-the-petals-on-the-water-turned-to-porridge).

**The refined run came back.** 512 frames, one request, 5,000 credits, 22 minutes, 2,000,000 splats, already in the frame of our cameras. It showed two faults of ours. In 38 of the 512
frames something solid stands right before the lens, and 23 of the 38 had passed the votes. We first blamed later requests. In fact, for 19 of them a frame bought earlier already showed a surface
at that place: our map of free air let the frames that look past a thin trunk outvote the ones that see it. The planner now warns when two known frames see a surface within 1 unit; that would have found
18 of the 38 before paying. A second check before the reconstruction, with all frames, marks 71 and finds 21. And 57 % of the splats lie farther than 15 units from the path, 26 % within 8. So chunks
along the path are needed for the detail at our feet, not only because of the limit on frames. The file also needs anti-aliased drawing, or tiny splats show as dots. Details in
[how one scene was made](how-one-scene-was-made.md#the-refined-run-what-came-back).

**Two chunks, a trial on the laptop.** The same frames, cut across the path, each half trained on its own and joined. No visible seam, but no gain either: blur 33 % against 30 % in one piece, the walk
26.3 against 26.9 dB, and each chunk stopped near 2 of its 3 million splats. New detail needs new cameras. Chunks only make room for it.


### The scene was good only where the cameras had stood, so the field became seven times wider

**Problem.** The scene of the entry below looked closed from the path. One step aside it fell apart. We had measured it only from the path, so
the number did not show it.

**What we tried.**

1. **Measuring from the side.** The visitor of our gap measure now also stands 8, 16 and 24 units to the right and to the left (the cameras had stood in a
   band 8 units wide). Blurred or not seen at all: 20 % on the path, 50 % at 8 units, 71 % at 16, 88 % at 24.
2. **A map of free air.** A program reads the depth of all bought views and marks where the air is known to be free. Cameras stand only there, in a
   crossing pattern: the cameras of one place stand on a circle and look through its middle.
3. **Two wide requests, then three for detail,** 96 views each, the last one 80. The first covers three bands to each side (110 degrees), the second one and two storeys above
   (100 degrees). The other three (85 degrees) go where the measure still finds blur.

**What we learnt about the generated views.**

- **The pair check is the wrong judge for a wide request.** It failed 74 of the 96 views of the first one. But the pixels of the failed views were denied by
  other frames as rarely as those of the passed ones: 7.6 % against 7.0 %. Now all frames vote on every surface point, and a near
  camera has more weight than a far one (D37).
- **Views agree by distance.** The share of shared pixels that contradict each other is 3 % for cameras up to 3 units apart, about 10 % at 6 to 12 and 22 % at 20 to 30.
  Being in the same request helps only a little. So the context of a detail request is now picked near what the new views look at (D38).
- **Looking down is safe, looking up is not.** Contradicted points by pitch: 7 % at 35 degrees down, 10 % at 18 down, about 15 % near the horizon, 19 % steeply up.
- **Our mistake: 45 of the 96 views of the third request looked steeply up, many of them into empty sky.** Frames have no depth in the sky, and the planner took "no depth" for "never seen", so it
  kept ordering sky. We saw it on the contact sheet of the returned views, held the fourth request back before it was sent, and planned it again.

- **Part of the fog beside the path was not missing views, and cleaning it during training does harm.** Some of it was splats hanging in air that the frames
  see as empty: 13 % of the splats of a short trial. Removing them after the training made trees and arches visible behind the fog, but the
  score on the kept-out frames fell from 18.4 to 17.3 dB. We then built the same cleaning into our trainer. That was a mistake: every pass wiped 21 to
  48 % of the visible splats, the score went down instead of up, and the full run had to be stopped. The numbers of the short trial already
  showed the fall, and we did not act on them.
- **Our own training script was the slowest part of the loop.** It needed two hours for the scene of the entry below and would have needed three for this
  one. [Spirula Studio](https://github.com/harry7557558/spirula-studio), an open-source trainer with a command line, reads the same images, masks and start points and took 14
  minutes for the whole scene on the same laptop (3.5 million splats, 10,000 steps, full image size). Look for a finished tool and time it for one minute before running your own for hours.
- **A better score hid a haze.** Our second run in the new trainer scored higher than the scene of the entry below on the path (28.5 against 26.9 dB) and on the kept-out frames
  (18.7 against 17.7 dB). Yet on the path 21 % of the points it drew stood clearly in front of the depth the frame itself came with; in the older scene it was 8 %. A thin
  veil hung before the camera. The depth maps that arrive with the views push it back. We had rejected them an hour earlier because the score in dB fell a little.
  Now every trial is judged by three numbers together: the frames of the path, the kept-out frames and the haze.
- **Our forecast was wrong.** The measure on the old scene promised that 19 % would stay blurred after the fourth request. A short trial scene showed 41 %, and still 39 % after
  the cleaning. So the fog explains only a small part of the miss. The trial was trained for a few minutes at half size, and we do not know yet how much of the rest is that.
- **Plan on a cleaned scene.** Before the cleaning 42 of 80 planned cameras looked up, after it 15. The fifth and last request (80 views) was planned after the cleaning.

**Result.** The scene is trained from 635 frames in 13 minutes (4 million splats, 10,000 steps, depth maps on). Blurred or not seen at all, by the measure that now
  counts the sky too: 43 → 31 % at 8 units aside, 63 → 36 % at 16, 80 → 48 % at 24. On the path itself it got worse, 13 → 21 %. On the frames of the path the score went from 26.9 to
  27.2 dB, on 32 kept-out frames from 17.7 to 18.8 dB. The older scene had 192 views and our own trainer, so this compares two whole recipes, not one change.
  Drawn clearly in front of the true depth: 33 → 13 % of the points in the wide views, 8 → 6 % on the path. What is left sits right before the
  camera: by the frames that stand near the path, 4 % of the points closer than 20 units, against 1 % in the older scene. That is most likely why the path number rose. Foliage close to the eye is still soft.

### One wide request around the whole path gave the scene that eleven small ones did not

**Problem.** We had bought 142 views of "test 2" in eleven operations, each view 68 degrees wide. The scene trained from them looked
bad: black gaps, fog, trees cut off in the air. Better checks and stricter rules did not change that.

**What was wrong.** The plan, not the checks. Every request decides on its own what the unseen part of the world looks like, and
requests know of each other only through the few frames in the context. The service's own guide says it plainly: views that must
agree go into one request. We had read it and still planned small batches.

**What we tried.**

1. One request of 32 views, 110 degrees wide, from 5 places along the path: a full circle at each, tilted up and down in turn, and two
   views straight up. Context: the 11 frames of the walk. Only this request decides what the world looks like.
2. One request of 64 views, 85 degrees wide, from 8 places between the first ones, left and right of the path in turn. Context: the walk
   and the accepted views of step 1.
3. Two requests, 80 and 16 views, for what was still poor. A program puts a visitor at 16 places on the path, 48 directions each,
   finds the surfaces that no view shows or shows too coarsely for that distance, and picks the cameras that repair the most.

After each step we trained the splats on a laptop GPU (gsplat, 8 GB) and looked at the scene from the path.

**Result.** Both sets of views, trained in the same way (3.5 million splats, full size, about 100 showings per view):

| | Small batches | Wide requests |
|---|---|---|
| Generated views | 142, 68 degrees | 192, 110 and 85 degrees |
| Requests | 11 | 4 |
| Credits by the rate card | 1,860 | 2,080 |
| Surfaces a visitor on the path sees blurred or not at all | 46 % | 25 % |
| LPIPS on views kept out of training (lower is better) | 0.52, 8 views | 0.37, 6 views |
| Looking back from the path | fog and smears, large parts of the world missing | a closed scene |

- "Blurred" means that no view shows the surface with at least half the detail the visitor's eye could see. Each scene is measured on its own
  surfaces, and each set has its own views kept out, so read the numbers together with the pictures, not alone.
- **Our mistake in measuring.** At first we compared the share of empty pixels: 5.8 % before, 0 % now. That number says nothing about the plan. It fell
  because we now train with a random background colour. With black, dark water stays empty at no cost. Trained the new way, the scene of the small
  batches has 0 % empty pixels too and is still broken. We found this only by training the old views again with the new recipe.
- The first wide request alone, 32 views for 360 credits, already gave one closed, soft world. The other three added the detail.
- The share of accepted views did not rise: 16 of 32, 48 of 64, 50 of 80 and 9 of 16. The scene became good anyway. So this
  share does not measure the scene. A failed view still helps when the pixels that others contradict are masked.
- Training without the failed views looked sharper at first (LPIPS 0.52 against 0.55 on six views kept out). That was our mistake in the
  comparison: with fewer views, every view had been shown more often. At equal showings all the views together win, 21.1 dB and 0.50 against
  20.8 dB and 0.52, and the far end of the path is visibly more complete.
- The final training: 3.5 million splats, 20,000 steps at full size, about 100 minutes on the laptop. Against the short training at half size,
  LPIPS on the six views kept out fell from 0.50 to 0.37 (better) and PSNR from 21.1 to 20.8 dB (worse): the detail is sharper, but generated
  views do not agree on it pixel by pixel.
- What did not help on our data, in short trainings at half size: a colour matrix per view (21.0 dB, the same as without), a perceptual loss
  (20.9 dB), leaving out the blocks of a view that fit worst (20.5 dB with 10 % left out, 19.8 dB with 25 %).

**What the service does not accept.** More than 127 frames held at once in one step (context plus 32 views; we first read this as a limit for all views together). `maskAsset` on a context frame
of `atlasGenerate` (422, no charge), so a doubtful frame stays out whole. More than 32 frames in a draft reconstruction (422, no charge).

**What follows.** D36: first one wide request around the whole path, then requests between those places, then requests by
measurement. Still open: surfaces right next to the path are softer than the rest.

## 22 December 2026

### 13 accepted views were never compared with anything

**Problem.** In Blender the points of an accepted view stood in front of what a frame of the walk sees. The checks had said
nothing about it.

**What we tried.** We counted for every view how many neighbours it had really been compared with. A pair is compared only when
each of the two views sees at least 20 % of the other.

**Result.** 13 of the 61 accepted views had no compared pair at all: 6, 3 and 4 in the three batches. Such a view fell through as
"pass" or "warn". The walk frame sees 43 % of the
view that started this, but that view sees less than 4 % of the walk frame, so the pair was skipped together with its bad score. (A first version of this entry
blamed the angle between the views. That was wrong: 28 pairs turned by more than 60 degrees had been compared.)

| Batch | Views | Compared | Fail | Not compared |
|---|---|---|---|---|
| Request 1 | 28 | 22 | 1 | 6 |
| Request 2 | 28 | 25 | 6 | 3 |
| Request 3, part 1 of 3 | 21 | 17 | 9 | 4 |

**What we changed.** A view that was compared with nothing now has its own state, "unchecked". It goes neither into later
context nor into the reconstruction. Pairs where only one side sees enough of the other are used too, but only to fail a view and never
to accept it: a test on space that must be empty, and a test on surfaces standing in front. Their limits come from a new
calibration with planted defects at turns from 0 to 180 degrees. Clean pairs are failed wrongly in at most 4.3 % of cases per range of
turns, and pushed surfaces are caught in 71 to 100 %. Colour is not used there, because its false alarms grow with the turn.

With the new rules the three batches read: 48 accepted, 17 failed, 12 unchecked. The view that started this now fails.

**What follows.** "Accepted" in the entries below means "not failed" under the old rule. The planner has to give every new view a
neighbour that can judge it: each must see at least 25 % of the other in the prediction. Our last plan broke this for 63 of 93
views.

### Why views fail: not colour, not depth, but frames the model could not see

**Problem.** The share of failed views rose from batch to batch. We had two suspects: images that get brighter along the
path, and a depth scale that drifts.

**What we tried.** No new generations. We compared the same surfaces across all 88 frames we had (11 of the walk, 77
generated) and solved for one colour gain and one depth scale per frame. Planted gains and scales came back within 1.5 %
and 0.1 %. Then we corrected the frames and ran the unchanged checks again. We also counted failures per pair of
frames, and asked whether the earlier frame of the pair had been in the request's context.

**Result.**

- Both suspects are cleared. The median depth scale of the three batches is 1.00, 0.99 and 0.99, so the 1.08 from
  our first estimator was an error of the estimator. Brightness on the same surfaces does not rise. Corrections rescue none
  of the 16 failed views and make some good ones fail. What does grow is a warm cast: red against blue is
  1.18, 1.31 and 1.45 times that of the photo. It does not decide the verdicts.
- Part of the rise comes from the check. A view fails on its worst pair, and later views have more earlier frames to be compared
  with: 2.9, 5.1 and 5.3 pairs per view. With an equal number of earlier frames the shares would be about 4, 9 and 19 %
  instead of 4, 21 and 43 %.
- The strongest link is the context:

| Pair of a new view with | Failed pairs | Share |
|---|---|---|
| an earlier frame that was in the request's context | 7 of 104 | 7 % |
| an earlier frame that was not in the context | 16 of 63 | 25 % |
| another view of the same operation | 4 of 85 | 5 % |

The model contradicts what it was not shown. The chance to see such a gap by luck is about 1 in 1,000 (Fisher's exact test).
It is still an association in data we already had, not an experiment. And it does not explain everything: 6 of the 21 views of
request 3 also fail against frames they were given or against their own batch.

**What follows.** Two best-seeing frames per target were too few: every accepted frame that sees a target should be in
its context, with more and smaller operations when they do not fit. Before we change the planner we test it: the
same failed cameras again, once with the old context and once with the frames that judge them. The old context is needed as a
control, because a second roll alone could rescue some views. Colours and depths of the context stay as they are.

### More views fail in every batch, so we stopped

**Problem.** We want one scene that looks right along a path in all directions. The input is one photo plus 10 frames
made while walking forward in the World Labs web app. New views are planned around that path in small batches, and each
batch is checked before the next one is planned.

**What we tried.** Three batches and one draft reconstruction. The thresholds of the checks were the same for all three.

| Batch | Views | Pass or warn | Fail | Credits by the rate card |
|---|---|---|---|---|
| Request 1 | 28 | 27 | 1 | 320 |
| Draft reconstruction (524,288 splats) | - | - | - | 500 |
| Request 2 | 28 | 22 | 6 | 320 |
| Request 3, part 1 of 3 | 21 | 12 | 9 | 250 |
| **Total** | **77** | **61** | **16** | **about 1,390** |

The credits are our arithmetic from the rate card. The API answer does not report the charge.

![Share of failed views per batch: 1 of 28, 6 of 28, 9 of 21](assets/failure-rate-test2.svg)

**Result.** The share of failures went from 3.6 % to 21.4 % to 42.9 %. We measured two drifts:

| | Photo | Walk frame 005 | Walk frame 010 | Request 1 | Request 2 | Request 3, part 1 |
|---|---|---|---|---|---|---|
| Mean image brightness (0 to 1) | 0.18 | 0.30 | 0.36 | 0.15 | 0.21 | 0.29 |
| Median depth scale against the photo | - | - | - | 1.00 | 1.01 | 1.08 |

Both were suspects, not causes, and both were cleared later the same day (entry above). The mean brightness of a whole
image mixes what is in the picture with a real drift, and the 1.08 came from a biased estimator.

**What follows.** The two remaining parts of request 3 were not sent. A stop rule is now a decision
([D35](decisions.md)). A free diagnosis on the views we already have is running: the same surfaces are compared across
frames, and we test whether a colour or a depth correction rescues failed views.

### Local training on generated frames: the first attempt was unusable

**Problem.** The cloud run returns a fixed amount of detail. To control it we want to train the splats ourselves.

**What we tried.** gsplat with the MCMC strategy, 1 million splats, on a laptop GPU with 8 GB of memory, on a scene made
of generated frames.

**Result.** In the first attempt 31 to 59 % of the splats flew far away from the scene. Training in a normalised world
fixed that. There is no quality result yet.

**What follows.** The run continues. We will write down the quality on views that were held out of the training.

### Two best-seeing frames per target: a good rule that did not cure the failures

**Problem.** 6 of 28 views failed in request 2. Our explanation was poor context: for 6 of the 28 targets, the accepted
frame that sees the target best was missing from its operation.

**What we tried.** A rule for request 3: the two accepted frames that should see a target best must be in the context
of its operation, with at most 11 context frames. Two and not one, because the view does not exist yet and "best" is a
prediction. The plan for request 3 had no target that broke the rule. An earlier plan for the same part of the path
broke it for 6 of 25 targets.

**Result.** 9 of 21 views failed anyway. The warning was in our own backtest: of the 6 targets that broke the rule in
request 2, only 2 had failed, and 4 failures were among the 22 targets that did not break it.

**What follows.** "Poor context" is not supported as the cause. We keep the rule because it is cheap (40 credits
for each extra operation), and we call it insurance, not a cure ([D32](decisions.md)).

### Operations of one request do not see each other

**Problem.** The context rule splits request 3 into three operations of 5, 21 and 5 views. Each operation invents what
no frame shows, and the operations do not know about each other.

**What we tried.** Send the largest operation first and check it. Then rebuild the context of the smaller ones from the
views that passed. We rehearsed the whole chain on the mock before spending anything.

**Result.** In the rehearsal 6 of the 22 context frames of the two small operations changed after the rebuild. The price
is the same: 250 + 90 + 90 = 430 credits in any order. On the real run the check after the first operation is what
stopped us from sending the other two.

**What follows.** Largest first, then check, then rebuild ([D33](decisions.md)).

### Masks work, and the reconstruction does not clean up for us

**Problem.** Sometimes only a small region of a good view is wrong. Does the draft reconstruction average such a defect
away? If not, does it obey a per-frame mask (`maskAsset`)?

**What we tried.** We painted two coloured discs on two different frames before the draft reconstruction. One disc had
no mask. The other one was covered by a mask.

**Result.** The unmasked disc stayed: 99 % of its area was still coloured in the draft. The masked disc was gone: 0 %.
So the reconstruction does not remove a colour that only one view shows, and masks are honoured. The mask must be on
every posed frame of the request or on none. Otherwise the API answers 422 and does not charge.

The draft also lined up with the input. A render from the photo's camera matched the photo best at a shift of 0 pixels
(gradient correlation 0.65). With the draft turned by 4 degrees the correlation fell to 0.10.

**What follows.** A local defect gets a mask, and the rest of the view stays in the reconstruction
([D34](decisions.md)). So far this is tested on planted defects only.

### Our cost estimate was four times too high

**Problem.** Prices per generated view are not in the public API docs. We had priced every view as if it were the first
one in its operation.

**What we tried.** We read the rate card in the signed-in Atlas developer settings on 22 December 2026.

| Item | Credits |
|---|---|
| Generated view with depth, first output frame of an operation | 50 |
| Generated view with depth, each further frame | 10 |
| Generated view, colour only | 40 first, 8 each further |
| Draft splats | 500 |
| Refined splats | 5,000 |
| Mesh | 500 |
| Images to posed RGBD | 2 per image |

**Result.** 28 views in one operation cost 320 credits, not 1,400. Many targets in one operation are cheap. The refined
reconstruction is what costs.

**What follows.** Plans use few, large operations. The pilot scripts quote by the rate card and refuse to send above
1.25 times the quote. The general `gigasplat estimate` command still uses its older upper bound for views with depth.

### Checks for generated views, calibrated with planted defects

**Problem.** A generated view can look good alone and still contradict its neighbours: an object that nobody else sees, a
wall that stands twice, a copy of another view. One bad view then spoils the later context and the splats.

**What we tried.** Every view is reprojected into its neighbours with its own depth and camera. The checks measure depth
error, colour, surfaces standing in space that another frame sees as empty, doubled surfaces, new objects, copies, and
the depth scale against the photo. To set the thresholds we planted defects in frames we already had, from two walks:
11 frames with a 68 degree field of view, and 65 frames of which most have 144 degrees.

| | 68 degree walk | 144 degree walk |
|---|---|---|
| Clean pairs wrongly failed | 2 of 17 | 21 of 453 |
| Copied view caught | 10 of 10 | 12 of 12 |
| Pushed surface caught as doubled | 9 of 10 | 10 of 12 |
| Pasted object caught as new | 9 of 10 | 8 of 12 |
| Camera turned by 30 degrees caught by geometry | 6 of 10 | 5 of 12 |

**Result.** The checks separate planted defects from clean pairs well on the narrow walk and less well on the wide one.
Turned views are often missed because too little overlap is left to test. The narrow thresholds rest on only 17 clean
pairs, so they are provisional.

**What follows.** The thresholds were fixed before the first batch and are never loosened to rescue one
([D31](decisions.md)). More scenes with depth are needed for a better calibration.

### The photo was turned by 37 degrees

**Problem.** In Blender the first frame looked to the side, although the walk goes straight ahead.

**What we tried.** We estimated the turn between the first two frames from the images alone and compared it with our
imported cameras. Then we reprojected the depth of the photo into the next frame.

**Result.** The images say 3.1 degrees. Our cameras said 35.3. With our camera the depths disagreed by 47.7 % (median).
With the camera that the web app itself had sent as context they disagreed by 5.6 %. The cause: the photo is posed in its
own world first, and the web app turns that world by 36.87 degrees about the vertical axis before the walk starts. We had
taken the camera from the first answer. Both walks we imported had the same turn.

One day earlier a calibration on another walk had already failed on its first frame, with a turn of 36.6 degrees. We
left that frame out as bad data and did not look for the cause in the importer.

**What follows.** The importer now takes a frame's camera from the first later request that uses it, with a test. An
outlier in a calibration is a question to answer, not a row to delete.

### From a tree to growth along the walked path

**Problem.** The planner has to choose where cameras stand and in which order they are generated. Our present
answer is the fifth. The first four were replaced, each for a reason.

| Method | Why it was replaced |
|---|---|
| Fixed rigs on levels of detail (20 December) | All cameras looked nearly straight at the surface, up to 88 % of them steeply down, and the sky was never planned |
| Rounds by known share (21 December) | Views scattered along the walk and shared little. Only 3 of 8 were kept |
| Tree with a full sphere of views at every node (21 December) | Several views from one spot give no parallax, and nodes heaped up near the start |
| Ladder to far cameras (22 December) | No gain in the one test, see the entry below |

**What we tried.** Growth from the walked path. The path is the trunk. Cameras grow outward from it in rounds, only
through space that known frames show as empty. Each camera is chosen by how much new surface it covers, and whether that
surface can be reconstructed from at least two views. A budget sets how many views are kept.

**Result.** This planner made all three batches on "test 2". Its plan shows falling returns: with 76 further views the
planner's coverage score is 0.761, and with 102 views it is 0.776.

**What follows.** The method stays ([D29](decisions.md)). What is open is not where the cameras stand, but why later
views fail more often.

### One large request against several small ones: the ladder is off

**Problem.** Far and high cameras see much and share little with the photo. The idea was a ladder: a chain of small steps
towards each far camera, each step checked before the next.

**What we tried.** We took a scene of which we hold a scan, so the true geometry is known. The same 24 views were sent as
three requests that build on each other, and as one joint request with only the photo as context. A third variant sent
views one by one, 12 in all. It also used a wider lens, so its column mixes two effects.

**Result.**

| | Three chained requests | One joint request | One view at a time |
|---|---|---|---|
| Share of surface within 10 % of the scan (median, after one scale per view) | 0.27 | 0.29 | 0.16 |
| Agreement of far views with each other (median) | 0.25 | 0.69 | not measured apart |
| Near copies of a context frame | 0 of 24 | 0 of 24 | 3 of 12 |

Growing step by step bought no accuracy. The joint request kept the far views consistent with each other. Beyond about
3 m from the photo roughly half of each view does not match the scan, whatever the plan. That is expected: the model
invents what the photo does not show. We also looked for a free predictor of bad views from planner numbers. It did not
work: rank correlation 0.48 when tested in one direction and -0.14 in the other.

**What follows.** Ladder chains are off by default. The planner packs a plan into as few operations as the limits allow:
at most 32 views with depth and 11 context frames each. A plan is checked for likely copies before it is sent.

---

## 21 December 2026

### Our measure gave almost zero to a world that looked good

**Problem.** We compared our plans with a 65-frame walk made by hand, whose world looked good. Our coverage measure gave
that walk 0.01 to 0.06.

**What we tried.** We looked for the error in the measure and not in the walk.

**Result.** Two choices of ours were wrong. A fixed reach of 20 m made everything farther away count as empty. And the
walkable ground was taken as the lowest surface, a valley floor, while the walk goes over a bridge. A measure built
around what a viewer sees from the path gives the walk 0.37. The rest is mostly image resolution: with a coarser detail
target the same walk gets 0.70.

**What follows.** Plans are scored from the places where a viewer can be. A score near zero for something that looks
good is first of all a sign of a broken score.

### Rounds of four views, chosen by known share

**Problem.** A new view that sees little of what is known invents its own world. How much of it should be known already?

**What we tried.** Two rounds of four views on a 17-frame walk. Each view was planned so that 38 to 53 % of it was known.

**Result.** 3 of 8 views were kept. Then we found that our check was too blunt for foliage and recalibrated it: all 51
planted controls failed as they should, and 16 of 17 frames of the walk passed. It was still 3 of 8, but not the same
three. One kept view was dropped and one dropped view was kept.

**What follows.** The third round was planned closer to the known area (61 to 74 %) and was never sent, because the
scattered layout itself was the weak point. Changing a check after seeing the verdicts is what [D31](decisions.md) now
rules out.

### Import of a web walk into Blender

**Problem.** People walk in the World Labs web app, frame by frame. We want those frames, depth maps, cameras and splats
in Blender to plan from them.

**What we tried.** Free read-only API calls and a Blender scene built from the answers.

**Result.** A walk of 65 frames came in with cameras and depth. The camera convention had to be proved, not assumed.
Splats from the API lined up as imported, with a median distance of 1.06 units to the frame points, against 6.0 and 3.6
when turned about one axis or another. PLY files exported from the web app are different: they come in upside down. On
the first try, 6.7 million points and 2 million splats in one Blender window, next to a heavy analysis, froze the
laptop.

The coverage analysis of that walk showed that no frame saw 30 % of the directions along the path. Most of the gap was
above and below.

**What follows.** The import is light by default (500,000 splats), and every heavy process runs under a memory limit.

---

## 20 December 2026

### Why the first camera planner was not enough

**Problem.** Seen in Blender, the planned cameras of the prototype all looked in similar directions.

**What we tried.** We measured the plans of three synthetic scenes with a published measure for pairs of views.

**Result.** 73 to 88 % of the cameras looked steeply down. A surface counted as covered with three views, even when they
stood 4 degrees apart and could not triangulate anything. The sky and everything outside the photo were never targets.

**What follows.** Pairs of views with real parallax count, not the number of views. This became the base of the later
planners.

### A Blender panel, and a bridge for agents

**Problem.** Plans must be seen before credits are spent. Clicking through Blender by screen control did not work: the
clicks did not reach the sidebar tabs.

**What we tried.** A sidebar panel ("Gigasplat Studio") that runs the same commands as the command line, and a bridge
that lets an agent work inside the open Blender window.

**Result.** The panel has tabs for scene, world, detail, plan, run and export. The bridge uses files in a session folder.
It opens no network port and adds no dependency. Description: [studio.md](studio.md).

**What follows.** The plan is shown in Blender before every batch, and the maintainer says yes or no
([D26](decisions.md), [D27](decisions.md)).

### Independent review of the path that spends credits

**Problem.** A crash, a retry or a mix-up must never pay twice.

**What we tried.** A review of the code before the first real call.

**Result.** 1 blocker, 4 major and 6 minor findings. The blocker: a real run could reuse files that a mock run had left
in the same project. All are fixed, each with a test that fails on the old code.

**What follows.** The rules are in [D25](decisions.md). The report is
[wip/review-paid-path.md](wip/review-paid-path.md).

### Offline prototype

**Problem.** Test the whole chain without spending anything: detail field, camera plan, requests, chunks, merge, export.

**What we tried.** A mock of the Atlas API that checks every request against the official OpenAPI file, and a journal
that writes each step down before it is sent.

**Result.** 360 tests and 58 negative controls (tests that must fail on broken code), all offline. The mock run of one
synthetic scene gave 913,438 splats in 15 tiles in 83 seconds. A second run sent nothing again. These are mock numbers
and say nothing about picture quality.

**What follows.** Real runs, in small steps. How to try the prototype: [quickstart.md](quickstart.md).

---

## Open questions

Each one can be tested without credits and without our data. The code named here is in `main` unless the
lane table in [STATUS.md](../STATUS.md#lanes) says otherwise. Take one by opening an
[issue](https://github.com/AndriiShramko/shramko-gigasplat/issues).

1. **A verdict that does not depend on the number of neighbours.** A view fails on its worst pair, so a view with more
   earlier frames has more chances to fail. On our data this explains a large part of the rise. Propose a rule for the whole
   view with a fixed false alarm rate, and test it: take any set of posed images with depth (your own capture or a
   synthetic scene), add the same small noise to every frame, and run `gigasplat/qa/gen_checks.py` with 10, 30 and 60
   earlier frames. Does the share of failed views rise while the noise stays the same?
2. **At which drift do the checks begin to fail?** Multiply the depth of clean frames by 1.02, 1.05, 1.08 and 1.15, and
   their brightness by the same steps. Report for each detector the first step that gives warn and the first that gives
   fail.
3. **A better estimate of depth scale for one view.** Our single-view estimator reads a planted factor of 1.5 as 1.34, 1.2 as
   1.13 and 0.7 as 0.78. A joint solution over all pairs recovers planted factors within 0.1 %, but it needs the whole set of
   frames. Write one for a single new view that stays within 2 % on planted factors when half of the image shows new content.
4. **Better calibration.** The thresholds for normal lenses rest on 17 clean pairs. Run
   `scripts/qa/calibrate_gen_checks.py` on another set with depth and cameras. Report the false alarm rate and the share
   of planted defects that were caught.
5. **Can a colour correction from shared surfaces undo a tone drift?** Take a chain of overlapping images, change the
   tone a little more in each one, fit one gain and offset per image on surfaces that neighbours share, and report what
   error is left. A correction that also hides a planted wrong object is a fail.
6. **Splats that fly away in local training.** Train any public multi-view set with gsplat and MCMC, once in its original
   units and once in a normalised world. Report the share of splats outside three times the scene radius. The result
   should be a test that stops a bad run early.
7. **The rate card in `estimate`.** The command prices views with depth by an old upper bound. Add the rule "first frame
   plus further frames" from `docs/research/worldlabs_api_facts.json`, with tests, and show the new estimate of the three
   example scenes.
8. **Upside-down PLY files.** Exports from the web app come in with y pointing down, and the converter drops the colours
   that depend on the view. Both are listed in [wip/known-issues.md](wip/known-issues.md) and can be tested on a
   synthetic file.
