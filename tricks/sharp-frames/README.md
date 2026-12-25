# sharp-frames: from the frames of a video, keep the sharpest of every few neighbours

## When you need it

A phone video has blurred frames wherever the hand shook. Taking every tenth frame takes some of them. This looks at each group of neighbours and keeps the sharpest one, so the way
of the camera stays whole and the blur stays out.

## How to run it

```text
python tricks/sharp-frames/trick.py frames --out sharp --every 5
```

`frames` is a folder with the frames as .jpg or .png, the names in the order of the video. The chosen ones are copied to the new folder `sharp`; nothing is deleted. A score is only
compared inside one group, because a wall always scores lower than a tree.

## Checked on

Only on the drawn frames of the test. Whether more photos find their place afterwards on a real phone video is not measured yet: that number is a contribution.
