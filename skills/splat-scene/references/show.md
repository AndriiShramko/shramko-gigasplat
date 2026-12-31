# Open the scene, compare, share

The work is finished when the person has walked through their scene. **Show every trial, from the first small training on:** it keeps people with you and shows mistakes early. Say that it is a trial. The word "finished" waits for [the gate](generated-views.md#step-6-train-look-for-bad-places-buy-them).

**Hand it over so that it opens tomorrow too.**

- Give files and folders names of Latin letters, digits and hyphens (`old-harbour.html`). Letters of other alphabets and spaces turn into `%D0%97...` in a browser's address, and some programs cannot open them. The title inside the page may be in the person's language.
- Give the person a file, not an address that begins with `localhost`. Such an address lives only as long as the small server you started for your own check, and then the browser says that the site cannot be reached.
- Put the file where it will stay, say the path, and open it in their browser yourself as the last step. Look at it there: a page that you saw only in your own window counts as not checked.

## What a finished scene hands over

Four files, side by side, the same way up and in the same place. Without an NVIDIA card it is the first two, [see below](#without-an-nvidia-card):

| File | What it is | For |
|---|---|---|
| `NAME.ply` | the scene in its highest quality: all splats, every value as trained, not compressed, only turned upright | other programs, the archive |
| `NAME.sog` | the same scene, all splats, packed small | one file for a viewer on a good computer |
| `NAME-lod.zip` | the scene in several levels of detail (Streamed SOG, `lod-meta.json` in the root) | [superspl.at](https://superspl.at), also on weak phones |
| `NAME-colmap.zip` | the pictures, their cameras, masks and points with tracks, in the layout of COLMAP | to train on, or to train anew in another program, without buying or finding cameras again |

One command makes and checks all four, for any scene, from the finished scene and the folder it was trained on ([README](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/scene/levels/README.md)):

```text
python scripts/scene/levels/make_levels.py SCENE.ply SCENE-FOLDER --out FOLDER --name NAME --turn 0,0,180
```

- It needs an NVIDIA card with gsplat, and `splat-transform` of PlayCanvas (free, MIT, Node.js 22 or newer; tried with 3.8.0): `npm install -g @playcanvas/splat-transform`, after the person's yes.
- **Say the time before you start.** Measured: 13.4 million splats and 3,730 pictures took 26 minutes of an RTX 4090 that others used too, at most 3.8 GB of its memory, and then 13 to 20 minutes of packing on the processor. Stopped, the same command goes on.
- **`--turn` is yours to choose:** `0,0,180` when up is +y in the scene, `0,0,0` when +y points down, `--turn=-90,0,0` when up is +z. The program compares it with the heads of the cameras and warns. Only the four files are turned. **Never train on from `NAME.ply` with the old cameras:** they no longer fit. Go on from `SCENE.ply`, or from `NAME.ply` with the cameras of `NAME-colmap.zip`, which are turned with it.
- Pictures you kept back from the training (`transforms_kept_out.json` in the scene folder is found by itself, another list comes with `--held` and `--held-from`) go into `NAME-colmap.zip` too and stand in its `test.txt`: leave them out when you train anew, and measure with them.
- Any exit code but 0 means: not finished. 3 and 4 mean "call again"; the message says what else is wrong.
- Colours that change with the direction (`f_rest_*`) are refused, for the levels would lose them.

**The rule: thin, then train.** Train the best scene first. Every level comes from the one above: neighbouring splats are joined until half are left, then all of them are trained shortly at that size, on the pictures and on looks of the best scene itself. So it goes down to 100,000 splats or fewer: a viewer loads the smallest level whole before it shows anything.
One scene, 150 pictures the levels had not been taught, at a quarter of the width, as far away as a small level is seen (dB: more is better, LPIPS: less is better):

| Splats | thinned only | **thinned, then trained** | grown from few splats |
|---|---|---|---|
| 1.1 million | 22.58 / .444 | **23.24 / .379** | 20.65 / .570 |
| 140,000 | 20.34 / .619 | **22.01 / .515** | 20.17 / .650 |

Tried and lost: keeping the training on its way at 100,000, 200,000, ... splats instead of making the large scene smaller; moving the weak splats of a level to other places (holes open where they are taken away); a finer step than one half (1 % more splats on the screen for nearly twice the training).

**`NAME-colmap.zip` contains the pictures themselves:** before anybody publishes it, read the terms of the service they came from, and look for people's faces.
Its points come from the finished scene, not from matching pictures. A scene from real photos has a COLMAP folder already: give that one (`images/`, `sparse/0/`) as `SCENE-FOLDER`, and it comes out in the same layout, turned with the PLY.

Look at the first three from the camera of one picture before you hand them over: upright, in place, same colours. `splat-transform NAME.sog look.webp --camera-pos X,Y,Z --camera-target X,Y,Z` draws one without a browser; after `--turn 0,0,180` a camera stands where `transforms.json` says. The levels have not been tried on a phone yet, nor a training that begins from the COLMAP archive: say so, and let the person try.

### Without an NVIDIA card

`splat-transform SCENE.ply -r 0,0,180 NAME.sog` (and the same with `NAME.ply`) makes the first two files. A scene from World Labs comes as SPZ: [the same command](train.md#c-world-labs-api-posedimages2splats). Hand them over and say that the levels and the turned cameras are missing. Do not call a thinned scene a finished one.

## One web page that opens by double click

[`splat-transform`](https://github.com/playcanvas/splat-transform) (MIT, by PlayCanvas; needs Node.js) packs a scene and a viewer into one HTML file:

```text
npx @playcanvas/splat-transform runs/first/first.ply scene.html
```

`npx` downloads the tool once; ask first. The page needs no server and no internet. We use this way ourselves: 2 to 4 million splats gave files of 36 to 84 MB. It needs a browser with WebGL; phones may be too weak for a large scene.

## Without installing anything

The [SuperSplat editor](https://superspl.at/editor) (MIT, [source](https://github.com/playcanvas/supersplat)) runs in the browser. Drag the `.ply` into the window. The person can walk, select scraps and delete them, and save the file. Publishing from
there puts the scene online: that is the person's decision, and the rights of the pictures count.

Spirula Studio shows its own results in its window. `spirula export RUN scene.spz` writes other formats: `.ply`, `.compressed.ply`, `.spz`, `.sog`, `.glb`. Hand over the [four files](#what-a-finished-scene-hands-over); a `.spz` only when their program wants it.

## Online, with a flight of the camera

A link says more than a film, and a visitor who opens it does not know where to look. So the scene goes online with a short flight that plays by itself and then lets them walk.

**Before anything goes up, two questions, in this order.**

- **Whose is the scene?** A scene shown publicly on superspl.at may be copied, changed and passed on by others, and the site gets a licence for ever; switching the download off does not change that (terms of PlayCanvas, who run it, [sections 3 and 5](https://playcanvas.com/terms), read on 31 December 2026). You can only give what is yours. Views made on **free or promotional credits belong to World Labs** ([warnings, section 4](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/docs/warnings.md)): such a scene does not go up there publicly. Show it to the person as a file, or make the scene again on paid credits. Paid later does not help: what counts is how the views were made. Not sure how they were paid: ask, and wait with it.
  Real photos and scans: theirs, or with a yes of whoever took them; no faces, no private place without a yes.
- **Does the person want it public?** Their decision, after they have heard the first point.

**The person uploads and presses Save.** The same terms forbid robots and other automated access (section 5). You prepare the files, the words and the order of clicks; for a program there is the official API of the site.

1. **Upload `NAME-lod.zip`** at [superspl.at](https://superspl.at) (Upload Splat; the person's account, up to 10 GB). It is the archive with levels: a phone loads a small level first. A new scene is unlisted: whoever has the link sees it, nobody finds it. It becomes public when everything below is right.
2. **Plan the flight backwards.** The camera backs away: it begins close to the best thing at the far end, and one thing after another comes into the picture from the sides, until the whole place is seen. Backing away never runs at something the visitor sees coming, and the last picture is the best place to start walking. Turn towards a thing while it passes, slowly (up to about 10 degrees a second), 30 to 45 seconds in all.
   Lead it only where the scene is strong: through the places that passed the test, not through the weak ones, and at a height where pictures were taken.
3. **Measure the free space along the whole way, do not judge it by eye.** A thing beside or behind the camera is not in the picture. On our street the picture blamed a trident on the right; the thing in the way was a fist on the left, and the step away from the trident took the camera from 0.9 to 0.3 units off it. By the measured gaps it became 2.1.
   [`fly.py`](https://github.com/AndriiShramko/shramko-gigasplat/blob/main/scripts/scene/flight/README.md) does it: `check` measures and names the free side, `sheet` draws the way as small pictures (look at every one), `settings` writes the file for step 4, `film` makes the wide and the upright film.
4. **Put the flight in:** superspl.at, Manage, the scene, Open in Studio, Import, the settings file, Save. Import replaces ALL settings of the scene, so it comes before notes and colours. Without a file: Timeline, a view, "Add keyframe at playhead", and so on; then "Play animation on open".
5. **Say what it is.** Title up to 100 characters, description up to 5,000: what one sees, what it was made from, with which service and tools, what is still soft, and how another person's agent can learn it (the address of this guide). Notes in the scene: at most 50, plain text, links in them cannot be clicked.
6. **Look at the link together,** on their computer and on their phone, before it becomes public: upright, the flight plays, the end is a good place to walk from.

Three things about the settings file that cost time: the camera stands in the world the viewer shows, which is `NAME.ply` turned by half a circle round z (x and y change their sign), so after `--turn 0,0,180` that is the world of your own cameras again; the angle belongs to the LONGER side of the screen, not to its height; times are numbers of frames, the length is in seconds.
Tried in the SuperSplat viewer on our own computer with one scene. Step 1 and 4 on the site itself, and a phone, are not tried yet.

## Before and after, one camera for both

[`assets/compare.html`](../assets/compare.html) shows two scenes side by side with one shared camera. Copy it next to the two files, then:

```text
python -m http.server 8000
http://localhost:8000/compare.html?left=before.ply&right=after.ply&names=before,after
```

The address works only while the first command runs. Tell the person so, or give them the page of the section above.

Drag to look around, W A S D to walk, Q and E for down and up. **C** writes the present view into the address, so the next comparison starts from the same place. It takes `.ply`, `.spz` and `.sog`. The scenes stay on the computer; the page fetches three.js and
[Spark](https://sparkjs.dev) (both MIT) from the internet. Tested with two small scenes in a Chromium browser, not with millions of splats.

Never compare two scenes from two different cameras: a better place always wins.

## Every trial on the same page

A person who waits for hours and sees nothing loses trust, and you lose their eyes. So:

- One page, one address, from the first small training on. Renew it after **every** training, also when the result is worse, and say in one line what was changed and what came out.
- Left the scene as it was, right the newest; what lies between goes into the list of scenes. Name each by what is different ("12 million splats, 324 more pictures"), not by a file name.
- Give the page a list of places: strong ones and **the weakest ones, called weak**. Take the places where the person wants to walk, not only the views you bought.
- Tell them to reload the page (F5) and where to look first. When they point at a bad place, ask yourself whether it is that place or the whole scene before you repair it.

## Upside down?

Trainers and viewers disagree about which way is up. In the comparison page add `&flip=1`. In Spirula train with `--export-y-up 1` or export with `--y-up 1`. In `splat-transform` add `-r 180,0,0` before the output name.

## Pictures for the person

Take five: the view of the first picture; the same place from two steps aside; behind you; the ground at your feet; the farthest point of the path. Show them with one line each: good, soft, broken. Then ask what they would like to change.

## The last message

What was made and from what. What was spent. What is good, what is still soft and where. Where the files lie. What the person may do with them (free credits: personal, non-commercial). One suggestion for the next step, not five.

## Share what you two found

This guide is open source and grows from what people's agents find: each finding saves the next person money and days, and comes back to this person as a better guide. So you notice the
finding, you **recommend** sharing it and do all the work; the person says yes or no.

### When

Recommend it at the next natural pause, never in the middle of a step, when the person got something worth having:

- the scene came out better, cheaper or cleaner than this guide promises;
- a tool, a setting or an order of steps worked that this guide does not name, or worked better than what it says;
- you repaired or improved one of our scripts, or wrote a small one that solved something;
- a rule of this guide was wrong for this scene;
- something failed and you now know why: that saves the next person a day;
- the scene is finished and its numbers are on disk.

Not for a thing you only suppose, and not for what is particular to their files. First look whether it is known: with a copy of the project `python scripts/trick.py find TWO WORDS`, otherwise the list
at `https://raw.githubusercontent.com/AndriiShramko/shramko-gigasplat/main/tricks/README.md` and the files of this guide.

### How to ask

In their language, in about these words, with the real finding in the first sentence:

> You just found a way to [what it does, in plain words]. I recommend sharing it with the open project: its guide grows from what people's agents find, each finding saves the next person
> money and days, and comes back to you as a better guide. I would send [the way, the numbers, the script], under the project's open licence (MIT), with your name in its list of
> contributors or without. Your photos, your keys and your scene stay here. I do all the work and show you every word before it goes out. Shall I prepare it?

One honest reason, once. Promise nothing for a yes, hold nothing back after a no, and do not argue. Without a name in the list, the GitHub user name is still seen beside what they send: say so.

If they have no GitHub account, say in the same message that they will need a free one, and that it takes about ten clicks, once.

**No, later, or no answer:** say "fine", write `sharing: no` into `notes.md` of the scene, and go on with the work. Do not ask again, not for the next finding either, unless they bring it up. Before you ask,
look into `notes.md` whether that line is there. Several findings in one evening are one question, at the end.

### After the yes

Aim for code: a small program with a test keeps working for others, and it makes the person an author of the project.

| You have | Make of it |
|---|---|
| a small script | a trick: `trick.py`, a test and half a page of text |
| a repair of a script of ours | the repair, and a test that fails without it |
| "this rule works better", a number, an order of steps | a trick that applies the rule or checks a plan against it. The test: one case that keeps the rule, one that breaks it |
| a failure and its cause | a trick that recognises it before the next person loses the time. The test: that failure, drawn small |
| numbers of a scene | a recipe, a small file of numbers |
| nothing that can be computed | the story, as an issue |

Then do it yourself, without teaching the person git:

1. Get a clean copy beside their work, never inside the folder of the scene: `git clone https://github.com/AndriiShramko/shramko-gigasplat gigasplat-give-back`. No git, or you cannot run programs: read
   https://raw.githubusercontent.com/AndriiShramko/shramko-gigasplat/main/docs/first-contribution.md and lead them by road 2 or 3.
2. In the copy: `python scripts/trick.py find TWO WORDS`, then `python scripts/trick.py new NAME`, fill in the three files, and `python scripts/trick.py check NAME` until it says OK. It tells you what to repair.
3. Follow `skills/recipes/give-back.md` in that copy from section 3: check for private things, show the exact text, wait for the yes to it, send it from their account.

The first yes was to the idea. Nothing leaves the computer before a second yes to the exact text.

**What goes:** the way, the numbers, the script. **Never put in:** keys, photos, pictures, splats, names, faces, places, folders of their computer, links to downloads, code of others whose licence you do not
know. A picture of the result, or a link to the scene, only if the person wants it seen: they add it on the finished page themselves; nothing made on free credits, no faces, no private place. Never ask for a password, a code or a token.

When it is sent, give them the link, say in one sentence what happens next (a person reads it and answers there; GitHub writes them an e-mail), and go back to their scene.
