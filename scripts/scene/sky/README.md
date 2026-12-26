# One sky behind the scene

Every request of a generator draws its own stars and its own small clouds. A training averages them: the sky becomes a grey band with an edge where the photos end, and scraps of it hang in the air like mist. These scripts make one sky
from all pictures, put it far behind the trained scene and take the old one out. They work for a night with stars, a day with clouds or an evening, outside or through a window.

```text
python scripts/scene/even/mark_surfaces.py SCENE --out MARKS
python scripts/scene/sky/sky_marks.py   SCENE --marks MARKS/sky --out SKY2 --sheet marks.jpg
python scripts/scene/sky/sky_picture.py SCENE --marks SKY2 --out sky.png
python scripts/scene/sky/sky_splats.py  sky.png --scene SCENE --out sky.ply
python scripts/scene/sky/put_sky.py     SCENE SCENE.ply sky.ply --marks SKY2 --out NEW.ply
```

`SCENE` is the folder the splats were trained with, `SCENE.ply` is the trained scene in the coordinates of that folder. Nothing you have is changed; every step writes new files.

1. **`sky_marks.py`** makes the marks better. Marks may come from any tool: one 8-bit PNG for each picture, with the name of the picture, 255 = sky. Twigs, wires and masts before the sky are taken out, a moon that was a hole is put in. A lit thing before a dark sky, a mast at night or a trident under water, is taken out too when it is held by something that stands.
2. **`sky_picture.py`** makes one 360 degree picture. The tone is the mean of all requests, the stars and clouds of every direction come from one of them, your own photos first. **Look at this picture before you go on.** Is a request in it that
   you do not like, leave its drawing out with `--leave NUMBER`; does the moon of one photo matter to you, name the photo with `--first`.
3. **`sky_splats.py`** turns the picture into about half a million splats on a sphere. Any 360 degree picture will do, also one of your own.
4. **`put_sky.py`** finds out how much paint every splat puts on sky and how much on things, takes out those that paint mostly sky, and fits the rest gently to the new sky. Nothing moves and nothing is born. `--steps 0` leaves the fit out.

The first two steps need numpy, scipy, Pillow and torch; a processor is enough, a graphics card is faster. The last two need an NVIDIA card and [`gsplat`](https://github.com/nerfstudio-project/gsplat).

How long it takes, measured with a forest of 2,462 pictures and 8 million splats on a laptop with a card of 8 GB:

| Step | Time | Memory of the card |
|---|---|---|
| `sky_marks.py`, all pictures | 4.5 minutes | 0.1 GB |
| `sky_picture.py`, 7680 x 3840 | 1.5 minutes | 3.3 GB |
| `sky_splats.py`, 500,000 splats | 1 minute | 1.4 GB |
| `put_sky.py` with `--most 600 --steps 300` | 4.6 minutes | 5.6 GB |

`--most 600` weighs with 600 pictures spread over the scene and all your own photos. With all pictures and the usual 3,000 steps the last step takes longer: 6 minutes for 913 pictures and 8 million splats on an RTX 4090. The table was made before `sky_marks.py` looked for lit things; that adds about 0.05 seconds to a picture on the card.

## Under water, or by the open sea

A network calls the blue deep behind sunken houses "water", and it is right. But no two requests draw it alike and no depth of it means anything, so for the splats it is a sky. `mark_surfaces.py` says so when it finds much water without depth. Then one step comes first:

```text
python scripts/scene/sky/far_water.py SCENE --marks MARKS --out FAR --sheet far.jpg
python scripts/scene/sky/sky_marks.py SCENE --marks FAR --out SKY2 --sheet marks.jpg
```

A place marked as water goes into the sky when it has no depth, or when the other pictures look through it. Water on whose depth the pictures agree stays water: a pond, a river, a wall that was taken for water. In our sunken street the marked sky grew from 1.8 to 13.2 % of the
pictures, in 22 seconds for 798 of them. Leave the step out indoors: windows and mirrors often have no depth either.

## What to look at

- **The edge of the photos.** A browser window is often taller than a photo. Look ten degrees over the edge of your photos: that is where the old band was.
- **Thin things before the sky.** Did a twig get thinner, try `put_sky.py` with a smaller `--cover`, or a larger `--share`. The paint is kept in `NEW_paint.npz`, so the second try is quick.
- **White dots in a night sky are stars.** Compare with the photo before you clean them away.

## What the scripts measure instead of assuming

- **Where the drawing begins.** Requests may agree about a Milky Way and disagree about every cloud. The script compares them at 2 to 32 degrees and takes as common tone only what they agree about; you can set it with `--tone`.
- **What is dark.** A thing before the sky is darker than the sky round it in every colour. So a twig before a white cloud goes, and the blue between two clouds stays.
- **Borders between pieces.** Every picture of a generator has its own haze and dark corners. The script brings them to one light and then prints how much the tone jumps where one piece ends, next to how much the sky changes where
  nothing ends. The first number should not be larger than the second. In our night forest it is 2.5 against 2.8 of 255, in a drawn day sky 0.2 against 0.5.
- **What does not belong there.** When the requests agree about the sky, a place where one of them is far from all others is a thing (a roof, a lit cap) and is not used.
- **What is open sky.** Sky in gaps of less than 4 degrees between leaves gives its tone, but no stars and clouds: they are full of what the leaves left. Your first own photo and the photos named with `--first` are taken whole.
- **How many moons.** A moon that is drawn already is not drawn again next to it by another request. Two moons in one photo stay two.
- **How far away the sky is.** 200 times as far as you walked and 20 times as far as most things are, at most 2,000 units: some viewers draw nothing that is farther than 3,000. `--radius` sets it.

## What stays visible

Where no picture looked, mostly overhead, turned pieces of the same sky fill the gap. They are chosen to be like the sky round them, but at the rim of the gap a faint line can stay: in our forest 2.9 of 255 about 60 degrees up, seen only
with more contrast. A generated picture that looks straight up removes it. Requests also draw more or fewer stars, so the number of stars can change from one part of the sky to the next.

`put_sky.py` takes out what paints sky. A splat that hangs in the air and paints a tree in many other pictures stays, and before the clean sky you see it better than before. That is work for the clean-up, not for this step.

The test draws its own small night: `python -m pytest -q tests/test_one_sky.py`. The part that needs a card is left out when there is none.
