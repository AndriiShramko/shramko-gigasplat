# Lane: walk mode in Blender (S12)

Maintainer's request (verbatim, Russian):

> Я должен просто в блендере, так же, как в веб-интерфейсе. Открыл картинку, сгенерировалась первая глубина. Дальше
> продвигаюсь по этой сцене. Сгенерировал следующую картинку. Продвинулся, сгенерировал следующую. И так углубляюсь до
> бесконечности в эту сцену, пока WordLabs генерирует каждую следующую картинку.

> Иду по тому пути, который я бы хотел, чтобы был максимально проработанный. И вот когда я прошел по этому пути, тебе
> нужно будет дальше расставить остальные камеры так, чтобы максимально детализировать все вдоль этого пути.

## What it is

An interactive mode in the Gigasplat Blender panel that works like the World Labs web app:

1. Open an image. `images2PosedRGBD` gives its pose and depth; Blender shows the photo as coloured points on that depth,
   with the camera at its pose.
2. The maintainer moves the camera (no Blender skills assumed: panel buttons for forward, back, turn, up, down, and the
   game-style walk navigation for those who want it). The step size is limited to what one generation can carry
   (World Labs step rules: about ⅓ of the typical depth or ½ of the field of view), and the panel shows it.
3. "Generate" sends one `atlasGenerate` with the current camera as the target and the earlier frames as context, with
   depth. The new frame appears in Blender as coloured points. Repeat for as long as he wants.
4. The walk is saved: poses, frames, depth, prompt, cost. It becomes a path of the highest detail tier.
5. "Plan the rest" places the remaining cameras with the planner (v2, full view-sphere coverage, no holes, budget) so
   that everything along the walked path gets the most detail; the walk frames are reused as context anchors and as
   reconstruction input, never thrown away.

## Money

Each "Generate" is one paid call, started by his own click (that click is the approval for that step, D26). The panel
shows the price of the next step and the total of the walk, honours a walk budget set before starting, and writes every
call to the journal with an idempotency key (D19–D25). "Plan the rest" shows its estimate and waits for a yes, as D26.

## Facts measured on the web app (free read-only `GET /operations` and `:trace`)

The web app (operation surface "NOVA") made 49 `atlasGenerate` steps on the maintainer's account: one target per
request, HFOV 144° on 47 steps and 113° on 2, 1280×720, coordinate system "rub", 16 to 63 context frames per request,
each with pose, intrinsics and depth; one `posedImages2Splats` at the end. The design should match these where the API
allows; the "≤ 11 context frames" limit in our notes is being rechecked.

## Status

- [ ] Design: `docs/design/walk-mode.md` (UI, step rules, context selection, money, save format, "plan the rest").
- [ ] Build in `gigasplat/studio/` plus tests with a mock Atlas (no paid calls in tests).
- [ ] Show the mode on the mock in the maintainer's Blender; first paid step only after his yes.
