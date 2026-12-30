# Why it is done this way

For the guide. Take one reason at a time, when the person meets it. The pictures from everyday life are suggestions; use one that fits the person. Numbers come from our one scene, a forest
path walked in 11 frames and grown twice (928 views, then 800), unless a line says otherwise.

## Why many views that overlap

A splat trainer guesses where a blob of colour stands and corrects the guess until all pictures look right. One picture cannot tell a small thing nearby from a large thing far away. Two pictures of the same
spot from two places can. *Like closing one eye and then the other: the finger jumps, the far wall does not.*

- Neighbouring pictures should share about half, never less than a tenth
  ([World Labs' guide](https://docs.atlas.worldlabs.ai/splat-best-practices) names the same numbers).
- What no camera saw stays a hole or a smear. Training does not invent it.

## Why the camera must move, not only turn

A camera that turns on the spot sees along lines that all start in one point. Any depth fits those pictures. So the cameras of one place stand on a small circle and look through its middle to
the other side: they see all around, and every neighbour looks from another point. Atlas refuses a request for depth when all cameras share one centre
([its guide](https://docs.atlas.worldlabs.ai/atlas-generate)).

## Why one request agrees with itself

The model decides what stands behind the tree while it answers a request, once for all views in it. The next request decides again. It knows only the frames that you send along, the *context*.
*Like asking two painters for the same garden: one painter finishes one garden, two painters need to see each other's pictures.*

We compared the pattern of leaves and petals between frames that see the same place. It was the same in 39 % of the windows inside one request, in 31 % between a new view and an older view in its context, and in 19 %
when the older view was not in the context. Small detail travels in no other way.

## Why the world grows in small steps from the photos

What the service is shown, it draws again. What it is not shown, it invents, even when you know the place from an earlier request: 16 % of such surfaces came back as another drawing, and only 2 % of those shown in a frame of the
walk (camera at a like distance and direction). *Like telling a story in turns: whoever did not hear the last chapter makes up a new one.*

Our first scene jumped over the whole path and far to the sides. On the path it looked good. One step aside half of a trunk was crumbs, because two or three drawings of that trunk were averaged. More views, more splats and cleaning did not
help; new views, asked ring by ring from the photos outwards, did. The votes are no guard against this: bark drawn anew has the same place and a like colour. So look from two steps aside, early.

## Why doubtful views are masked and not used as they are

Two frames that show one trunk in two places give two half-transparent trunks. So every surface point of a view is looked at by all other frames, and they vote. Where they contradict it, the pixels are painted
black in a mask and the trainer skips them. The rest of the picture still helps: with all views and masks our scene came out better than with the trusted views alone. A doubtful view is never sent as context, because the
next request would copy its mistake. One case is turned round: a whole new request that agrees with itself is one drawing, and there the older pictures are the ones that fall silent ([how](generated-views.md#a-whole-new-request-is-judged-by-itself)).

## Why depth, and what a zero means

A picture says what colour a line of sight has, not how far away. Depth says where the surface is, so the trainer does not hang the colour somewhere on the way.

In a returned depth map, **0 (or NaN) means "the service does not know", not "sky"**. The confidence map says how far to trust the rest. In our frames other views contradicted 3 to 4 % of the points
with a confidence of .95 and more, and 12 to 31 % of the points with a low one. Give the sure points to the trainer and leave the others out.

## Why every picture is looked at twenty times, and why that needs the depth

The trainer corrects a little at each look. After four looks the large shapes stand and the fine lines do not: the scene does not even show the pictures it was made from, and nobody can say whether more pictures would help. *Like judging a portrait after the first sketch.*

Longer training alone has a price. A picture is content when the colour is right, wherever along the line of sight it hangs. So the trainer goes on repairing single pictures with splats before the wall, and from the side one sees grain and torn walls. With the depth in the loss the colour is right only at its place.
Then long training makes the stone crisp from between the cameras too. How many looks and which weight: [train.md](train.md#how-many-steps); how to check it: [five questions](check-and-clean.md#five-questions-in-this-order).

## Why one side of a tree can be good and the other mush

A picture shows the side of a thing that faces the camera. Cameras that stand on the path and look outwards all show the same half of a tree, however many there are. The next group of cameras stands further on and shows the tree from
its own side. Between the two halves lies a strip that nobody looked at, and each group ends its drawing there in its own way. The trainer has to believe both, so it averages them.

More pictures of the same half do not help. A few steps round the tree do, facing it, each step small enough that the service still recognises what it drew before: up to 15°. When the round joins the two known halves in one request, both
are shown to it and it draws one tree. How to plan that: [generated-views.md](generated-views.md#then-go-round-every-thing).

## Why rubbish hangs in the air, and how it goes away

A splat right before a camera can repair that one picture: a little green where the leaves do not match. Seen from there it looks right. From the side it is a scrap in the air. It comes from views that contradict
each other, from places that few cameras cross, and from training without depth in the loss. Less of it appears with depth, masks and a small penalty for half-transparent splats.
What is left can be cut out afterwards with a second, cleaner scene as the judge, as long as the frames have the last word: [check-and-clean.md](check-and-clean.md#rubbish-in-the-air).

## Why more splats stop helping

Splats are like pixels of a print: they can show the detail that the pictures hold, not more. When the scene shows its own pictures and twice as many bring almost nothing, the pictures are the limit. Then closer, sharper or better agreeing views
help, and nothing else. How to find that point without guessing: [train.md](train.md#how-many-splats).

For the same reason, cutting the same frames into pieces brings no new detail. Pieces that overlap a lot came out equal to training in one go, pieces with a small overlap worse. Pieces are for scenes
that do not fit into the card.

## What stays hard

Large sky, leaves and grass, bare walls, thin wires, windows, mirrors, water, and everything that moved while it was filmed. Say it before the person chooses the picture, not after.
