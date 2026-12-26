# Wanted: tasks with code

Every task comes from a place where [our own scenes](../docs/how-one-scene-was-made.md) are still weak or where we did something by hand. Each one is a [trick](README.md): your own folder, one script, one test.
None needs a graphics card, an account or credits: the test draws its own small data.

Take one: tell your agent the name of the task and the [prompt for tricks](README.md#add-yours). Look first in the [open pull requests](https://github.com/AndriiShramko/shramko-gigasplat/pulls) whether somebody is at it.
Two solutions of one task are no harm: we take the best of both and name both people. You found a better way than the one described? Take yours and say why.

**Done, for every task:** `python scripts/trick.py check NAME` says OK, the README says what it was checked on, and the pull request deletes the task from this page.

## One evening, any coding agent (`level: agent-100`)

### missing-photos
Which photos found no place? The program that finds the cameras drops some without a word, and we only count them ([step 3](../skills/splat-scene/references/real-photos.md#3-frames-and-cameras)). Read `sparse/0/images.bin` of
COLMAP and the folder of pictures; name the missing ones in groups of neighbours ("frames 41 to 58"), and say when there is a `sparse/1`.
**Test:** an `images.bin` of five pictures that the test writes itself; two of seven files are missing and are named.

### light-jumps
Day and evening, or two exposures, in one set make a scene flicker. Compare the brightness and the colour of neighbouring photos and name the places where the set jumps.
**Test:** ten drawn pictures, the last four darker: exactly one jump, at the right place. A slow change gives none.

### solid-or-crumbs
Our measure for "crumbled": which share of the neighbouring pixels of a depth picture lies on one surface ([the description](../skills/splat-scene/references/check-and-clean.md#look-and-measure)). We computed it inside other programs; make
it a small one that takes one or two `.npy` depth files and prints the share.
**Test:** a tilted plane gives nearly 100 %, the same plane with noise a low share, a plane behind an edge loses only the edge.

### who-looked-back
At the end of one walk the scene is weak when you turn around, because only one ring looked that way. Read the cameras of a scene (`transforms.json`) and print for places along the walk from how many cameras each of eight directions was
seen; mark the thin ones.
**Test:** cameras on a line that all look ahead: "back" is empty. Add three that look back: it is not.

## A few evenings, a strong agent (`level: agent-200`)

### nose-to-the-wall
A camera inside a trunk spoils the views around it. [`cameras_inside.py`](../scripts/qa/cameras_inside.py) found 21 of our 38, because it asks only the other frames. The picture itself knows too: a large part of it is much nearer than in the
neighbours, or has no detail at all. Find such views from their own depth and picture.
**Test:** a drawn row of views in which one camera stands behind a surface: only that one is named, and a normal close view of a wall is not.

### how-far-to-trust
Generated views agree about a tree near by and not about one at the horizon. We cut the depth at 15 units by looking at it ([`near_depth.py`](../scripts/scene/near_depth.py)). Compare the depth of overlapping frames ring by ring of distance and propose
the number.
**Test:** two cameras, one plane near and one far, the far one with a different depth in each frame: the proposal lies between them.

### holes-on-a-map
Where may a visitor step aside, and where does the scene end? Draw a map from above: for each place on and beside the walk, how many cameras saw the ground and the things around it from within a chosen angle. Pillow is enough for the picture.
**Test:** three cameras and one wall: the places in front of it are covered, those behind it are not.

## Repairs of our own scripts (`level: agent-100`)

**Web import on Linux and Mac.** [`atlas_read.py`](../scripts/web_import/atlas_read.py) imports `winreg`, which only Windows has, so all of `scripts/web_import/` stops there with an error. Read the registry only on Windows, elsewhere the
environment alone. This is not a trick: change the script itself.
**Test:** there are two already, `test_download_writes_into_chosen_folder` and `test_photo_camera_comes_from_the_walk`. Take away their `skipif`; they have to pass on Linux too, our server shows it.

## Hard, for people who know the field (`level: pro`)

### one-sky-panorama
Every request draws its own stars; the mean of all is a grey band. We made one sky for the scene by hand ([the way](../skills/splat-scene/references/check-and-clean.md#one-sky), steps 1 and 2) and the scripts are not in the project. Build the panorama
from frames, cameras and sky marks: the tone from all, the stars of each direction from one.
**Test:** two frames of one drawn sky with different stars: each star is in the panorama once, with its full brightness.

### one-drawing-outward
The step that makes the border of the first photo disappear: lead the fine drawing of bark, stone and ground from the photo outwards, picture by picture, only on solid surfaces with known depth
([the rule](../skills/splat-scene/references/generated-views.md#one-light-and-one-drawing-before-the-training)). `even_io.py` in [`scripts/scene/even/`](../scripts/scene/even/README.md) already reads the pictures, depth and marks and writes the new scene.
**Test:** three views of a drawn wall with a floor of water; the outer two have another fine pattern: afterwards the pattern of the first is on the wall in all three, and the water is untouched.

### not-solid
Mark water, mirrors, glass, windows, screens and sky in every picture and let the pictures vote, so that one wrong mark does not count. The network must be fetched by a fixed version with its SHA-256 and its licence named.
**Test:** no network needed: five drawn marks of one mirror, one of them wrong: the vote gives the four.

### dark-water
The reflections in water differ from request to request, so water at the feet of the visitor is blurred. Find the pixels that are water or a mirror, where frames agree about the place but not about the colour, and write a mask, so that one
request decides there.
**Test:** two views of a floor with a mirror in the middle, drawn by the test: the mask covers the mirror and not the floor.
