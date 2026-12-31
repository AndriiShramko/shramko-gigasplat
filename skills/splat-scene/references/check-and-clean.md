# Is the scene good, and what to do when it is not

## Five questions, in this order

Ask them before you buy, clean or turn a knob, and **stop at the first no: it is the cause, and what comes after it cannot be read yet.** Needles, veils and grain are symptoms: in one trial the long splats were swept away until a visitor saw none, and the picture was no clearer. The numbers come from one stretch of one street with colonnades; the whole street was then trained by them and [won](what-works.md#go-on-or-build-anew).

1. **Does the scene show its own pictures?** Draw it from its training cameras, only where the picture teaches, and compare the fine drawing (the picture minus its own blur), not only dB. `score.py` prints it as `lines`, 1 is all of it. With `--tests 1` it asks almost only pictures of the training; after a first training give the small trial as `--was`.
   Under about half: the training did not take in what it was given. [More looks, more room](train.md#how-many-steps); more pictures, other masks and cleaning cannot help now. Half or more proves only that the training ran: go on.
2. **Does it hold halfway between two cameras?** Stand in the middle between two neighbours of one request, turned halfway, and a step aside (about a tenth of the distance to the surface). Put the nearer of the two pictures beside it. Crisp at the cameras and bad here: the colour is right and lies at the wrong depth, go to 3. Crisp here and mush elsewhere: the training is right, go to 4.
3. **Is the light on the surface?** Which share of a pixel's light comes from the surface that the picture measured, which from before it, which from behind? With 35 to 45 % within 2 % of the surface there was grain, with 55 to 65 % the edges were clean. `score.py` has the coarse part: `haze` (more than 12 % before the surface) and `holes` (more than 15 % behind it); finer grain shows from the side.
   Too little on it: do the pictures agree about the depth? Yes: [depth into the loss](train.md#depth-in-the-loss). No: [one whole request leads there](generated-views.md#a-whole-new-request-is-judged-by-itself).
4. **Did three pictures of ONE request look at it from near enough?** That is, from no farther than about 1.2 times the visitor's distance and from a similar side. No: no training makes it clean, for the picture has fewer pixels on the stone than the visitor's view needs. This list is the next purchase, and nothing else is. `even_cover.py --levels --gate` names the places without any near picture; it lets 1.5 times the distance pass, so look at those yourself.
5. **What hangs?** *Whole pieces:* under the lowest part of every connected new piece there must be matter that holds together with the ground. What truly hangs or grows out of a wall (a lamp, a branch, a rock) must touch what holds it. Nothing there? A real thing whose foot was cut gets the foot from the pictures ([its box was too small](train.md#boxes-nothing-may-be-cut-off)); everything else goes out **whole**. Look from a second place before you decide. By eye or with a short script of your own; no public program of ours does it yet.
   *In the open:* where all pictures look through an opening into sky or water, draw the clean background alone, then the scene: what differs hangs there. It comes from old splats carried over, or from pixels without depth that were allowed to teach: [what the training begins with](train.md#what-the-training-begins-with).

`splat-transform SCENE.ply look.webp --camera-pos X,Y,Z --camera-target X,Y,Z` draws a look from any place without a browser.

| At its cameras | Halfway between | Light on the surface | Seen from near | Do next |
|---|---|---|---|---|
| dull | any | any | any | more looks, room for more splats |
| crisp | bad | too little | yes | depth into the loss |
| crisp | bad | enough | yes | the pictures disagree: one whole request leads, the older ones are silent where it sees as finely |
| crisp | crisp | enough | no, at the bad places | buy near pictures there |
| crisp | crisp | enough | yes | done; look at the openings and at the worst places |

## Look and measure

**Judge from where a visitor stands, where no camera stood.** Step aside from the path, turn around, look at the ground at your feet, look from half the height. A good look from a training camera proves nothing, and an average hides the bad place: begin with the worst ones. Show the person these pictures, also the bad ones.

**Places that no picture looks at say what to buy, not whether the training was good.** Judge them apart.

**Look from every place a visitor walks, all round and up, not from the main view only.** Our street looked whole from its main view; behind the start one statue had no head and another a flat crown. The place of the first photo is one of these places: up, down and to both sides, past its border. A defect is gone only when you have looked at it from where it was seen, from the first photo's place and in the page that compares both scenes. Compare the drawing inside and behind the border only at equal distances: what is farther away is softer anyway.

Then three numbers together:

1. the pictures the scene was trained on (question 1);
2. the pictures kept out of the training: they tell whether the scene is right or only remembers its pictures. They have a drawing of their own, so a crisper scene can lose dB on them: in our stretch they fell from 20.2 to 19.7 dB while the stone between the cameras became crisp. Ask question 2 before you call that worse;
3. **haze:** how much of what is drawn stands clearly in front of the known depth.

One number alone misleads. A better score in dB once hid a veil of splats before the camera. And a good number with an ugly picture is a bad scene.

For a scene to walk in, count one thing more: which share of the surfaces a visitor sees blurred or not at all, on the path and at some steps beside it. A scene of ours was good on the path and useless beside it; the score on the path did not show it.

`python scripts/scene/growth/step_aside.py SCENE old=OLD.ply new=NEW.ply --out aside` looks from five places of the walk and from as far as you say beside it into six directions, and prints for each scene: the share of pixels whose splats
lie on **one surface** (solid trunks, walls and ground give a high share, crumbs a low one: 90 % in our finished forest, 12 % in a trial of 800 steps), **specks** against those of the person's own photos, how much detail there is at all, and how often a **veil** hangs right before the eyes. It writes a sheet for
each scene: look at it. Compare scenes only within one call. It needs an NVIDIA card.

## Judge every training

First one word from a program, then your eyes.

Before the first training keep pictures out: `atlas_to_scene.py --keep-out 20` does it. Never train on them later, not even when pictures are short: then nobody can say any more what a visitor sees. New requests add to the list, nothing leaves it.

1. **Once for a scene, before you trust the word:** `python scripts/scene/score.py --prove SCENE.ply --scene SCENE` spoils copies of your scene in several ways. A line NOT SEEN means that your pictures cannot show this kind of damage: too few of them, or none looks there.
2. **After every training:** `python scripts/scene/score.py NEW.ply --was OLD.ply --scene SCENE --note "the one thing that was changed"`. It compares picture by picture, as a whole and by kind of place, and leaves out the pictures that only one of the two scenes was taught. One change at a time, or the history says nothing.
3. **Read in this order:** the word; the places that broke; the kinds that are WORSE; the line of the pictures kept out; then the sheet with the most lost and the most won. Older pictures better and kept-out ones not: ask questions 2 and 3 [above](#five-questions-in-this-order). Crisp halfway between two cameras: the training is right and near pictures are missing. Bad there: the light lies at the wrong depth. More steps alone cure neither.
4. **BETTER:** show it and go on from it. **SAME:** the change is not worth its time, do not repeat it. **WORSE:** go back to the scene before. The worst line names the cause: fine drawing (too few looks or splats, too strong a cleaning), haze (cut it, [below](#rubbish-in-the-air)), holes (a surface was cut, or no picture shows the place), flicker (splats hang before a surface). **MIXED:** look at the sheet and decide with the person; never call it better.
5. **Two trainings in a row SAME, and question 1 says yes:** more steps are over. What is left are places without three near pictures.
6. **Give the person two answers, never one:** is it better than before, and is it good by itself? A scene can win at every column and still be mush there. For every kind of place look at the middle and at the worst tenth.

Judge a cleaning step like a training. In our street a cleaning took away haze everywhere and won on average; the sheet showed two white patches that were not there before.

Limits: a thing that was missing and came back (a tower top, a trident) is counted as a blot, for the older pictures know open water or sky there. So look at the places that the test calls worse before you believe it. Splats missing one by one all over a hall (5 of 100) were called SAME. The limits of the test come from one scene, so do step 1 on yours.

## From symptom to cure

| You see | Usual cause | What to do |
|---|---|---|
| fog before the camera | splats in free air, no depth used | [depth in the loss](train.md#depth-in-the-loss), a small penalty for half-transparent splats, masks |
| grain, needles, a thin veil; far walls torn when seen from beside the cameras | the light does not lie on the surface: too few looks, or a long training without depth | questions 1 to 3 [above](#five-questions-in-this-order); do not sweep |
| mush close up, although many pictures show the place | none of them from near | question 4: three pictures of one request |
| double trunks, double edges | views of different requests disagree; with real photos: wrong cameras, or something moved | vote and mask; better context in the next request; check the cameras |
| half of a trunk sharp, the other half crumbled, with a straight edge between | the edge is the border of a picture of the walk: inside it the person's frames decide, outside several generated drawings of the same trunk are averaged | new views, asked ring by ring with the earlier ones in the context: [generated-views.md](generated-views.md); no cleaning repairs it |
| the border of the first photo stands in the scene as a frame: lighter or darker outside, or crisp inside and soft outside | every request has its own light and its own drawing, or the photo came too often in the training | one request that looks to all sides first, then [one light and one drawing](generated-views.md#one-light-and-one-drawing-before-the-training); each photo at most 6 times in the training, not 50 |
| crowns, corners or trunks far from the photos went black after the light was evened | the solved shift goes on growing with the distance | the limit for dark places in `one_light.py` (`--low`); do not switch it off |
| a surface with a hole in its depth taken for sky | a missing depth is not open sky | mark the sky from the picture; where the depth is missing, say "not known" |
| good on the path, crumbling one step aside, although many cameras stand there | the light lies at the wrong depth, or the requests drew different things | questions 2 and 3, then [one whole request that leads](generated-views.md#a-whole-new-request-is-judged-by-itself) |
| a grey band in the sky with an edge, or mist before the stars | every request drew its own stars, the training averaged them | one sky behind the scene: [below](#one-sky) |
| a hole or a smear | nobody looked there | more pictures of exactly that place |
| a head, the top of a tower, a raised hand cut flat; a far thing gone | a box of the training ends inside it or before it | [boxes that hold the whole thing; train only the missing part](train.md#boxes-nothing-may-be-cut-off) |
| a thing without a foot, a whole piece in the air | a box cut it, or a request made it up | question 5: its foot from the pictures, or out whole |
| scraps in one opening or room, although many pictures look in | the requests drew different things there | [find who quarrels](generated-views.md#step-5-send-in-batches-never-everything-at-once); one new request leads, the quarrelling ones are silent there |
| a ragged clump behind an opening, when seen from the other side | a request made up what lies behind the opening, and nobody ever looked at its back | go round and look; out whole, or pictures from that side too |
| a dark hall is mush inside | only pictures from outside show it | [a request of its own](generated-views.md#step-4-grow-never-jump) |
| good on the path, bad beside it | cameras in a narrow band | rows to the sides |
| soft ground at your feet | few looks at the ground near the path | cameras close to the path that look down |
| petals, leaves or gravel turned to porridge | several requests drew the same ground, each its own way | one request per piece of ground, its closest frame in the context of the others |
| large shapes right before one camera | the camera stands inside something | leave that view out; look for others with `scripts/qa/cameras_inside.py` |
| scraps hanging in the air | see below | see below |
| black and white dots all over | tiny splats drawn at full strength | draw with anti-aliasing |
| everything upside down | the file and the viewer use different axes | [show.md](show.md#upside-down) |
| training suddenly many times slower | the card is full; in a loop of your own also: the threads of the loader | fewer splats, smaller pictures, close other programs; [one computing thread for each loader](what-works.md#how-to-judge-a-trial) |

Cure one thing at a time, in the order of [the five questions](#five-questions-in-this-order), and compare "before" and "after" from the same camera. Looks, room, depth and masks are free; views come after them.

## Cameras inside things

`python scripts/qa/cameras_inside.py SCENE` names the cameras where four or more other frames see a surface nearer than the free room that every planned camera keeps. That room is a share of the reach, measured from the scene; the program prints it, `--radius` sets another. It reads the scene folder as it is.
One scene, with a radius of one unit: of our 512 chosen frames 38 stood inside something. The votes had trusted 23 of these 38, and the check finds 21 of them. So look at the pictures too, before a request and before a reconstruction.

## One sky

Look ten degrees above and below the edge of the photos before you show a scene: a browser window is often taller than a photo, and the scores do not see that part. With a generated night sky the small stars differ from request to request, so they are averaged
to grey, and the depth the service gives for sky is not to be trusted. What worked for us, in this order:

1. **Mark the sky in every picture.** `mark_surfaces.py` has done it already ([one light and one drawing](generated-views.md#one-light-and-one-drawing-before-the-training)). `sky_marks.py` makes the marks even, takes back what is clearly darker than the sky around it (twigs)
   and what is lit before a dark sky and stands on something (a mast at night), and adds small bright bodies in it, such as a moon.
   **Under water, in thick mist or by the open sea** the far water is this sky, and a network calls it water. `mark_surfaces.py` prints a note then; `far_water.py` puts it into the sky marks first, and leaves ponds and walls alone.
2. **One picture of the sky,** longitude by latitude (`sky_picture.py`): the tone is the mean of all requests, the stars and clouds of each direction come from one picture only, the person's own photos first. Near the horizon only the tone stays. **Look at this picture before you go on:** a painted thing that hangs in it (a fish, a piece of roof), or ripples and clouds that end at a straight edge, are seen from every place of the scene. Fill the thing from beside it and let the ripples fade; what the first photo shows stays. Lay the sky of your scene before beside it as well: in one street the sun of the new water had become a smear, the old one still had its rays. The better part of the old sky may be taken over, splats and all; let the colours of the seam learn both.
3. **Splats on a sphere far behind the scene** (`sky_splats.py`), no view-dependent colour. Keep the radius inside the far limit of the viewer (ours is 2,000 units, the viewer draws to 3,000).
4. **The old sky out, the one sky in** (`put_sky.py`, needs an NVIDIA card). It weighs the paint, not the place: every picture is drawn once, and splats that paint more than half on sky go. The rest is fitted gently: only opacity, colour and size, positions fixed, no new splats.
   13 minutes for 8 million splats on a laptop.
5. **Look at the thin ends before the sky,** from below and from behind: tops of masts and spires, twigs, raised hands and what they hold. Put the scene from before this step beside it. If an end is gone, its mark says sky: correct the marks and do steps 2 to 4 again.
   The scene need not be trained again.

The commands and their options: [`scripts/scene/sky/`](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/scene/sky/README.md).

Going on with the normal training on such frames made our scene worse: caps of mushrooms became speckled. White dots in a night sky are stars, not noise: compare with the photo before you clean them away.

## Rubbish in the air

Prevent it first: depth in the loss, masks, and only views that agree. Ask [questions 1 to 3](#five-questions-in-this-order) before you cut: in a scene that has not taken in its pictures, or whose light lies beside the surface, the rubbish comes back. What is left can be cut:

1. **A judge.** Make a cleaner scene from the same frames, for example a draft or refined run, or a training with stronger penalties. It may be softer; it has to know where the air is free.
2. **The cut.** From many cameras, compare the depth of the two scenes. A splat of the good scene that hangs where the judge sees through to something farther away is removed, unless the frames show something there.
3. **The repair.** The cut leaves small gaps. Train a short time more on the same frames with all positions fixed, so that colours and sizes adapt and nothing new flies up.

**The frames have the last word.** A judge can lack things. Ours showed a low stump where the frames show a whole tree, so the first cut took half of the trunk away, and the repair painted a smear there and a stripe on the sky.
Now the depth of the frames is asked about every splat that the judge would cut. If more of it speaks for a surface at that place than looks through it, the splat stays and does not count as rubbish. A near frame counts more than a far one,
and a pixel without depth, or masked out, says nothing.

**After every cut, look.** Draw the scene before and after from the same places: on the walk, one step beside it and a few steps beside it. Look for things that became thinner or vanished. The scores do not show it: ours went up,
on the walk and on the kept-out views, while half of the trunk was gone. Where the frames have no depth, the judge still decides alone: look there first.

With this rule 1.5 % of the splats of our scene went, the trunk stayed whole, and the share of the colour that hangs before the judge's surface fell from 1.4 % to 0.2 % (seen from the walk alone: from 1.1 % to 0.2 %).

The numbers from here to the script are older. There the judge decided alone, so real things that it lacks were counted as rubbish too. Compare them only with each other.

On our scene the share of a pixel's colour that hangs in the air fell from 3.3 % to 2.0 % by the cut, and the repair gave the sharpness back (LPIPS on the walk, lower is better: .230 after the cut, .205 after the repair).

**How long to repair, at full picture size.** Our scene has 926 frames and 3.9 million splats:

| | On the walk | On kept-out views | Hangs in the air |
|---|---|---|---|
| trained with suppression, before the cut | .176 | .614 | 3.6 % |
| repaired 1,200 steps, about one look at each picture | .184 | .606 | 2.9 % |
| repaired 4,000 steps, about four looks | .178 | .591 | 3.3 % |
| the same, and the walk is [a fifth of the looks](train.md#how-often-the-walk-comes) | **.152** | **.592** | 3.5 % |

- Give the repair about four looks at every picture. With one look it stays dull.
- **Leave `--floater-suppression strong` on during the repair.** On another scene of the same place the repair without it brought the rubbish back: 4.4 % after 1,200 steps, against 3.4 % with it after 4,000.
- A second cut after the repair finds nothing. What the measure still showed was mist and, as we know now, real things that the judge lacks.

**The depth of your own pictures is a judge too,** and a better one for the inside of halls: `cut_by_depth.py` [cuts what hangs by the votes of the depth maps](what-works.md#a-finished-scene-made-better-near-views-a-training-then-the-cut-by-depth), and a short training follows.

**No cleaner scene at hand? The pictures are judge enough:**

```text
python scripts/scene/cut_floaters.py good.ply --scene scene --sky MARKS --out cut.ply
python scripts/scene/cut_floaters.py good.ply --scene scene --sky MARKS --outline 38 --around X Y Z R --out cut.ply
```

MARKS are sky marks in which thin things are spared (`sky/sky_marks.py`). They take away the splats that paint the sky: these veil a street and hang like shreds round everything that stands before the sky. Put one common sky behind afterwards. `--outline` names the request that is one closed ring round a thin
thing: the thing is cut to the outline the ring shows. In a street of 8.9 million splats 217,000 went in seven minutes; the scores stayed, the eye saw the largest change of all steps. Look at thin things before and after.

The cut with a judge, without a graphics card (numpy):

```text
python scripts/scene/cut_floaters.py good.ply --judge clean.ply --scene scene --out cut.ply
```

It takes the depth and the masks of the frames from the scene folder, and says how many splats go and how many stay because the frames show them and the judge does not. What the judge has no word on stays too. When the folder has no depth,
it says so, and the judge decides alone; then look twice. `--judge-alone` does the same on purpose. It refuses when more than 15 % of the splats would go, when the two scenes do not lie in the same place, or when the depth of the frames
has another unit than the scene. At the end it prints the Spirula command for the repair. `--measure` adds the share of the drawn colour that hangs in the air, before and after, without what the frames confirm; it looks from the cameras of
the scene, so compare its numbers only with each other.

Run on our one scene, 3 million splats, with the judge alone: 2.9 % of all and 0.7 % of the opaque ones went, in ten minutes on a busy laptop with 1.8 GB of memory. The numbers above come from our own version, which draws on the graphics card; with the judge alone it took 3.4 % and 0.7 %.
With the frames asked, on a scene of 4 million splats with 893 frames: 1.8 % went, and about 123,000 splats stayed only because the frames show them. That took twelve minutes and 0.9 GB without `--measure`; asking the frames was one minute of it.
Our own version took 1.5 % of the same scene. We counted this cut of the script, but have not looked at it in pictures yet.
The repair has not been run after this script yet; it was run after our first version. The worst scraps also go by hand in the [SuperSplat editor](show.md).

A quick way without a judge: `splat-transform in.ply --filter-floaters out.ply` ([docs](https://github.com/playcanvas/splat-transform)) removes splats that belong to nothing solid. It may also take leaves and thin branches, so keep the original. Not tested by us.

For the training itself Spirula has `--floater-suppression strong`. At full picture size the scene trained with it had 3.6 % before any cut, our earlier scene without it 4.9 %. Use it from the start; it does not replace the cut.
