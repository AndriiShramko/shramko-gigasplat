# From a video or real photos: no invented views

For a person who has filmed or photographed a real place or thing: a phone video of a room, a few hundred drone photos of a building. **They need no World Labs account and no generated views.** Tell them so first. Real pictures of one place
agree with each other; that is what a splat scene needs most.

What we tested is the training step (Spirula Studio, Windows, 8 GB NVIDIA card). The steps before it are taken from the programs' own help and pages (docs). Run them on a small part first and look at the result.

## 1. The pictures

Look at ten of them, spread over the whole set, and at the numbers: how many, how large, from one camera or several.

- **Enough and overlapping:** every spot in three or more pictures from different places. A room: slow steps along the walls, then across the middle, camera at two heights. A building: rings at two or three heights, plus some from
  above. 100 to 300 sharp pictures are a normal set; 300 from a drone is plenty.
- **Moved, not turned.** A film made by turning in the middle of the room gives almost no depth. Then ask for a second film, walking. This is the most common reason to film again.
- **Sharp, one exposure.** Leave out blurred ones. Do not mix day and evening.
- **People, cars, screens** that moved: mask them (step 4).
- **Rights and privacy.** Everything below runs on their own computer. Ask before faces, number plates or the inside of a home go to any online service or are published.

## 2. The program

[Spirula Studio](https://github.com/harry7557558/spirula-studio) does all steps in one program: frames from video, cameras, masks, training. It has a window with buttons and a command line. Free, GPL-3.0, Windows, Linux and macOS on Apple Silicon (docs).
Say the size and ask before the download from its [releases page](https://github.com/harry7557558/spirula-studio/releases). If `spirula --help` does not answer (on a Mac the program is an app), use the window: the steps have the same names.

A Mac with an Intel processor, or a computer where it does not start: find the cameras with [COLMAP](https://colmap.github.io/install.html) (free; `brew install colmap` on a Mac), then train in
[Brush](https://github.com/ArthurBrussee/brush), which also runs in Chrome and Edge. Both docs.

## 3. Frames and cameras

```text
spirula sam extract room.mp4 -o scene/images --slam          only for a video: keeps a frame when the view has moved on
spirula sfm auto scene/images -o scene --pairs sequential    for a video; leave out --pairs for photos in no order
```

The second command finds where each picture was taken and writes `scene/sparse/0` in the format of COLMAP. (`--skip 15` instead of `--slam` simply takes one frame in 15.)

**Check before you train.** This is the step that decides everything:

- How many pictures were placed? `python -c "import struct; print(struct.unpack('<Q', open('scene/sparse/0/images.bin','rb').read(8))[0])"`. Nearly all is good. Under about 80 % (our rule of thumb): find out which are missing.
- Is there a `sparse/1`? Then the set fell into pieces that share too little. Usual causes: a doorway passed in one jump, a turn on the spot, bare walls. Add pictures between the pieces, or work with the larger one.
- Open the cameras in the window of Spirula. Do they stand where the person walked or flew?

## 4. Masks, only if something moved

White in a mask means "use", black means "ignore". One mask per picture, same name, in `scene/masks` next to `scene/images`:

```text
spirula sam track --model MODEL --frames scene/images --text "person; car" --out scene/masks
```

It needs a model file that is downloaded once; the window offers it. Ask first, and look at three masks. For a few passers-by you may instead train with `--distraction-robustness mild`. Do this before step 3 if the moving things are large:
the search for cameras uses the masks too.

## 5. Train and look

```text
spirula train 3dgs --disable-viewer 1 --data scene --train-resolution-divisor 2 --cap-max 1000000 --output-dir-prefix runs --output-dir-name first --eval-mode interval --eval-interval 20 --eval-lpips 0
```

The scene is then `runs/first/first.ply`. The last three flags keep every twentieth picture out of the training and score the scene on them (`metrics.json` in the run folder). Without `--eval-lpips 0` the program first downloads about 800 MB for one more score.

First at half size or less, then full. Drone pictures are large: `--max-resolution 1600` keeps them small. A building outdoors has sky: try `--background-mode skybox`. Pictures of several cameras or with changing light: the preset
`in-the-wild` instead of `3dgs`. One object on a table: `centered-object`. All of these are in `spirula train --help`; none is tested by us.

Then ask the first two of the [five questions](check-and-clean.md#five-questions-in-this-order): does the scene show its own photos, and does it hold halfway between two of them? No to the first: more steps and more room, before you take new photos. How many splats, other trainers, and when the card is full: [train.md](train.md). What to do with fog, doubles and holes: [check-and-clean.md](check-and-clean.md).
Open and share it: [show.md](show.md).

## 6. When the card is too small, or there is none

- Fewer splats, half-size pictures, a part of the pictures. A smaller scene is better than none.
- **World Labs can do it for pay** (docs): [`images2PosedRGBD`](https://docs.atlas.worldlabs.ai/images-to-posed-images) finds cameras and depth for 1 to 64 pictures (2 credits each on 22 December 2026),
  [`posedImages2Splats`](https://docs.atlas.worldlabs.ai/posed-images-to-splats) makes the scene (draft 500, refined 5,000). For a room they suggest
  [8 to 16 frames](https://docs.atlas.worldlabs.ai/using-video-footage). The pictures leave the person's computer, and content from free credits may be used by the service (terms 2.6): get a clear yes for a private place.

## 7. When something was never photographed

A hole behind the sofa is a hole. Best cure: take five more pictures. If that is impossible, views can be generated from the known ones ([generated-views.md](generated-views.md)). Say clearly that this part is invented. Never do it for a survey,
an insurance case or evidence. Mixing real and generated views in one scene is not tested by us.

## A laser scan

A splat file: [show.md](show.md). An E57 or LAS scan: `spirula e57 --help` and `spirula lidar --help` describe how a scan becomes a training set (docs, not tested).
