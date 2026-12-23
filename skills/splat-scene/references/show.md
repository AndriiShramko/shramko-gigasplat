# Open the scene, compare, share

The work is finished when the person has walked through their scene. Do this after the first small training already: it keeps people with you and shows mistakes early.

## One web page that opens by double click

[`splat-transform`](https://github.com/playcanvas/splat-transform) (MIT, by PlayCanvas; needs Node.js) packs a scene and a viewer into one HTML file:

```text
npx @playcanvas/splat-transform runs/first/first.ply scene.html
```

`npx` downloads the tool once; ask first. The page needs no server and no internet. We use this way ourselves: 2 to 4 million splats gave files of 36 to 84 MB. It needs a browser with WebGL; phones may be too weak for a large scene.

## Without installing anything

The [SuperSplat editor](https://superspl.at/editor) (MIT, [source](https://github.com/playcanvas/supersplat)) runs in the browser. Drag the `.ply` into the window. The person can walk, select scraps and delete them, and save the file. Publishing from
there puts the scene online: that is the person's decision, and the rights of the pictures count.

Spirula Studio shows its own results in its window. `spirula export RUN scene.spz` writes other formats: `.ply`, `.compressed.ply`, `.spz`, `.sog`, `.glb`. Send people a `.spz` or `.sog`; keep the `.ply` as the original.

## Before and after, one camera for both

[`assets/compare.html`](../assets/compare.html) shows two scenes side by side with one shared camera. Copy it next to the two files, then:

```text
python -m http.server 8000
http://localhost:8000/compare.html?left=before.ply&right=after.ply&names=before,after
```

Drag to look around, W A S D to walk, Q and E for down and up. **C** writes the present view into the address, so the next comparison starts from the same place. It takes `.ply`, `.spz` and `.sog`. The scenes stay on the computer; the page fetches three.js and
[Spark](https://sparkjs.dev) (both MIT) from the internet. Tested with two small scenes in a Chromium browser, not with millions of splats.

Never compare two scenes from two different cameras: a better place always wins.

## Upside down?

Trainers and viewers disagree about which way is up. In the comparison page add `&flip=1`. In Spirula train with `--export-y-up 1` or export with `--y-up 1`. In `splat-transform` add `-r 180,0,0` before the output name.

## Pictures for the person

Take five: the view of the first picture; the same place from two steps aside; behind you; the ground at your feet; the farthest point of the path. Show them with one line each: good, soft, broken. Then ask what they would like to change.

## The last message

What was made and from what. What was spent. What is good, what is still soft and where. Where the files lie. What the person may do with them (free credits: personal, non-commercial). One suggestion for the next step, not five.
