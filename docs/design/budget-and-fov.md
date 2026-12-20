# Scene budget and field of view: budget-bound view planning

Status: **design, not implemented** (2026-12-20). Proposed as decision D28 on top of view planning v2
(`docs/design/view-planning-v2.md`, proposed D27) and the full view-sphere coverage being built on branch
`view-planning-v2b`. Numbers in §4 come from the prototype `scripts/proto/vp_budget_proto.py` on the three
synthetic Egypt scenes. The prototype gives estimates for this design and is not the planner. No paid World Labs
call was made. The web-app numbers in §1.2 come from the coordinator: free, read-only `GET /operations` and `:trace`
calls on the maintainer's account on 2026-12-20.

The maintainer's question (verbatim): «Как делать так, чтобы укладываться в заранее определенный лимит по деньгам или
по кредитам на каждую сцену, чтобы он как-то пропорционально, получается, уменьшил качество сцены. Может делать шире
угол камеры. Я видел, WordLabs может 120 градусов использовать. Может для каких-то более общих видов, более там, где
меньше детализация нужна, использовать более широкий угол. А там, где нужна более лучшая детализация, более узкий
угол. Или тот же широкий угол, но близко ставить камеры. … располагать минимальное количество нужных камер, чтобы
максимально удешевлять процесс, при этом качество получать максимально возможное. Что говорит WordLabs про широкий
угол? Сильно ли это будет хуже для генерации или это нормально? Можно ли миксовать разные углы? Чтобы для драфта,
например, установил одну цену или расход, который хотел бы использовать, а для чистового установил другой бюджет,
который готов расходовать.»

In short, he asks:
- How do we keep each scene within a credit limit set in advance, lowering quality in proportion?
- Should wide angles go to general views and narrow angles to detail, or should wide cameras simply be placed close?
- What does World Labs say about wide FOV, and can angles be mixed?
- Can draft and final each have their own budget?

His later constraint, relayed by the coordinator (verbatim): «Если на объекты ни на какие ничего не направлено, они не
сняты, то там будет просто дырка. Зачем нам дырки?»

This makes coverage a hard constraint. The budget trades only detail.

His statements are treated as questions, not sources. Every rule below rests on a World Labs document, World Labs
code, a measurement, or a published method. Each claim is marked **documented**, **measured** or **inferred**.

## Answers in brief
- **World Labs and FOV.** The API takes any pinhole focal length: the schema has no bounds on `fx`/`fy`. No document
  ties quality to FOV, and none names 120° as a limit.
  - **Documented.** World Labs' own Blender extension gives a horizontal-FOV slider with a soft range of 10–120° (hard
    1–179°).
  - **Measured.** One web-app walk today: 1 `images2PosedRGBD`, 64 `atlasGenerate` steps with one target each, and 1
    refined `posedImages2Splats` of 2,000,000 splats from 64 posed frames. Of the 49 steps whose intrinsics we hold,
    47 were at 144° horizontal (= 120° vertical) and 2 at 113.3° horizontal (= 120° diagonal), all at 1280×720.
  - **Documented (input photos only).** "Keep one lens and zoom setting across a photo set", "prefer 1×", use 0.5×
    throughout for a tight room, keep straight edges away from the outer frame.
- **Is wide worse?**
  - **Geometry (computed).** At 1280 px, 120° gives 6.5 px/° at the centre against 19.4 at 60°. Edges are stretched
    4× (120°) and 10.5× (144°). For the same GSD the camera must stand 3× (120°) or 5.3× (144°) closer.
  - **Generation quality.** Not documented. World Labs runs its own app at 144°, so wide views are clearly not
    broken (inferred).
- **Mixing.**
  - **Allowed across requests and inside one request (documented).** Intrinsics belong to each camera; only the
    image size must match.
  - **The Atlas paper (documented).** Its camera encoding was tested on per-view focal lengths and fisheye.
  - **Measured.** The web app mixed 144° and 113.3° in one session.
  - **Our rule.** One FOV per generation request, mixed FOVs across requests and levels.
- **Wide vs narrow for detail (prototype).** On flat ground the pixel footprint at a given GSD is the same for any
  FOV. Under our GSD gate (spec §4.3), however, the greedy chose the 40° "narrow and far" cameras for most detail
  views. Wide FOV wins for the zero-hole floor: sky, far background, all directions from a viewer. There the
  mixed-FOV floor needs 2.4–4.9× fewer views than the fixed 60° floor, and B_min drops by 37–38 % (§4.1).
- **Budget method.**
  1. Cover every direction a viewer can see at minimum cost first. That cost is B_min, the minimum budget for zero
     holes. Below B_min the planner refuses.
  2. Spend the rest on detail levels in value order (Funkhouser & Séquin 1993), keeping overlap fixed and
     coarsening GSD. Each refined recon run (5,000 credits) is filled before a new one is opened. The shipped
     ×2-per-tier relaxation spends as little as 37 % of the budget (drone, 40 k); the fill leaves less than one
     more run (§4.3).
  3. Default order: the focus keeps its levels longest and the background loses them first (`tiered`); `uniform`
     coarsens everything in proportion.
  4. Draft budget: L0, the floor and coarse levels with draft recon. Final budget: refined recon of the same frames
     plus finer levels.
- **Request size (correction).** One `atlasGenerate` request holds **128 views, context plus targets**. Our "≤ 11
  context frames" is only the threshold for depth inside the call (atlas-generate.md). Recomputed prices use 16
  context + ≤ 112 targets (§1.5).

## 1. What World Labs says about FOV

### 1.1 What the API accepts, per task (documented: OpenAPI `docs/research/atlas-openapi.json`, Atlas docs)
| Task | Camera model | Image size | FOV rule |
|---|---|---|---|
| `atlasGenerate` | Pinhole `fx, fy, cx, cy` per camera. No bounds on `fx`/`fy` in the schema. Distortion coefficients are rejected (422). | All targets share one size: 1280×720, 960×720, 528×704 or 720×1280. Context cameras share one size among themselves. | None. See depth paths below. |
| `atlasChisel` | Pinhole, per target frame | 1280×720 only (chisel tutorial), 1–1,440 target frames (depth-guided-generation.md; "the current model's rollout holds fewer") | None |
| `images2PosedRGBD` | Input is 1–64 images; the service estimates the cameras and, for several images, "measures focal length on several frames". | Output on one of the four grids; another aspect is centre-cropped and "costs field of view" | None |
| `posedImages2Splats` | Posed RGBD frames, each with its camera | One grid per run; 2–512 frames refined, 2–32 draft | None |

Depth paths for `atlasGenerate` (atlas-generate.md and the `returnDepth` schema text):
- **In-call depth.** Used when there are ≤ 11 context frames, ≤ 32 targets and the size is not 720×1280.
- **Separate depth step.** Used otherwise. Context and target aspect must match, and every target principal point must
  be within 5 % of the image centre.
- **Any path.** A request whose cameras all share one centre is rejected.

The FOV formula is documented: `hfov = 2·atan(width / (2·fx))`, "A 1280-wide camera with fx of 762 sees 80°"
(cameras-and-posed-images.md).

### 1.2 Wide FOV in World Labs sources
| Source | What it says | Kind |
|---|---|---|
| Atlas best-practices.md | Input photos: "Prefer wide or medium views over extreme close-ups." "Keep one lens and zoom setting across a photo set. Prefer 1× when it gives enough coverage. For a tight room, use 0.5× throughout rather than mixing 0.5× and 1× images. Keep important straight edges away from the outer frame, and leave out images with visible distortion. Use perspective photos." | documented (input photos) |
| build-a-scene.md | "From a single image, a camera can turn about half the field of view, or move about a third of the typical depth" and still show mostly known content | documented. A wider FOV allows a larger turn per step: inferred. |
| using-video-footage.md | Convert 360° or fisheye footage to perspective views before use | documented |
| images-to-posed-images.md | A target aspect other than the frames' "costs field of view" | documented |
| Official skills `atlas-splats/references/conventions.md` | "A target camera has the same shape as a posed one. Keep the posed camera's intrinsics unless you change the output size." The example uses fx 762.31 (80°). | documented |
| Official Blender extension Atlas 0.1.4 (`panels.py`, Apache-2.0) | `atlas_ui_view_fov`: "Horizontal field of view when generating from free view". Soft range 10–120°, hard range 1–179°. Targets are always 1280×720. | documented (code) |
| Atlas paper (worldlabs.ai/blog/atlas-paper) | The RICE camera encoding "handles arbitrary cameras". It was tested on "varying aspect ratio, resolution, per-view focal length, barrel distortion, and fisheye lenses". Production training uses 128 views at 1280×720. No quality-vs-FOV numbers. | documented (architecture) |
| Marble docs (record.md, image-prompt.md, multi-image-prompt.md) | The record tool changes FOV with `[` and `]`, with no values given. Multi-image prompts need one aspect and resolution. | documented, no numbers |
| World Labs web app, operation metadata surface "NOVA" | One walk: 1 `images2PosedRGBD`, 64 `atlasGenerate` (one target each, 16–63 context frames each with pose, intrinsics and depth), 1 refined `posedImages2Splats` of 2,000,000 splats from 64 posed frames. Of the 49 steps in our per-step table: 47 at hfov 144.0° (vfov 120.0°, diagonal 148.4°) and 2 at 113.3° (diagonal 120.3°), all 1280×720, `rub`. | **measured** 2026-12-20 |
| Searches of Atlas docs, Marble docs, skills repo, press | No 120° limit and no statement that wide FOV lowers quality | not found |

Where "120°" comes from: the extension's slider soft maximum is 120° horizontal. The web app's 144° horizontal is
120° vertical. Apple's 0.5× ultra wide is marketed as a 120° field of view, which is diagonal: 113.3° horizontal at
16:9. Which of these the maintainer saw is unknown; all three are inferred matches.

### 1.3 What a wider FOV costs in pixels (computed, prototype `fov_table`, 1280×720 pinhole)
| hfov | fx px | vfov | diag | px/° centre | px/° edge | px/° mean | edge stretch | solid angle sr | views ≥ to tile the sphere | distance for the same GSD (× the 60° distance) |
|---|---|---|---|---|---|---|---|---|---|---|
| 40° | 1758.4 | 23.1° | 45.3° | 30.7 | 34.8 | 32.0 | 1.13 | 0.275 | 45.8 | 1.586 |
| 60° (scene default) | 1108.5 | 36.0° | 67.0° | 19.4 | 25.8 | 21.3 | 1.33 | 0.620 | 20.3 | 1 |
| 90° | 640.0 | 58.7° | 97.9° | 11.2 | 22.3 | 14.2 | 2.0 | 1.416 | 8.9 | 0.577 |
| 113.3° | 421.2 | 81.0° | 120.3° | 7.4 | 24.3 | 11.3 | 3.31 | 2.295 | 5.5 | 0.380 |
| 120° | 369.5 | 88.5° | 126.6° | 6.5 | 25.8 | 10.7 | 4.0 | 2.596 | 4.8 | 0.333 |
| 144° (web app) | 207.9 | 120.0° | 148.4° | 3.6 | 38.0 | 8.9 | 10.5 | 3.870 | 3.2 | 0.188 |

- **Exact geometry.** On a plane facing the camera, the pixel footprint is `z/f` over the whole image, whatever the
  FOV. The planner's GSD `g_c = range/f` (spec §4.3) is conservative off-axis by `1/cos θ`. With the counting gate
  `g_c ≤ 1.25·G_l`, only pixels within 36.9° of the axis count at the target distance. So a 120° or 144° view counts
  only its centre for detail.
- **Generation (inferred).** The generator spends the same 1280×720 pixels on 3–6× the solid angle. Centre content is
  drawn at a third (120°) or a fifth (144°) of the 60° angular resolution, and the edges are stretched.

### 1.4 Mixing FOVs
- **Across requests.** Allowed (documented): every request carries its own cameras.
- **Inside one `atlasGenerate` request.**
  - Allowed by the schema (documented): intrinsics belong to each camera, and only the size is shared.
  - Supported by the model architecture (documented in the Atlas paper: per-view focal length).
  - Used by the web app across one session (measured).
- **Inside one photo set used as input.** The docs advise against it (documented): "rather than mixing 0.5× and 1×
  images".
- **`posedImages2Splats`.** Each frame carries its camera on one grid. Mixed focal lengths are not addressed
  (inferred: allowed).
- **Our rule.** One hfov per generation request (it follows the "one lens per set" advice at request level). Different
  hfov across requests and levels. The recon run then gets mixed `fx`; that is checked in experiment E3 (§6).

### 1.5 Request size: 128 views, not 11 context frames (correction)
- **Source of our 11.** `worldlabs_api.json` `limits.generate_depth_max_context = 11`, from atlas-generate.md. The
  document gives 11 only as the in-call depth threshold. The schema has no `maxItems` on `contextFrames`.
- **The real cap (documented).** World Labs' Blender extension 0.1.4 rejects `len(context) + len(targets) > 128`
  (`cameras.py` `validate_generation`). The `atlas-blender` skill says "One `generate` call takes at most 128
  views, context plus targets". atlas-generate.md also says the target capacity depends on context ("with 8 context
  frames, about 1,500") and that oversized requests can exceed the generation budget.
- **What the web app does (measured).** 16–63 context frames per request, one target each, 64 requests in one walk.
  The walk ends in a single refined run: 2,000,000 splats from the 64 posed frames, which matches the documented
  default "fit at 2,000,000 splats".
- **What we use.**
  - Context 16: the `atlas-blender` skill says "16 or more for a larger scene".
  - Up to 112 targets, so 128 views per request.
  - The separate depth step applies; our cameras are 16:9 with centred principal points.
  - The v2 wave order (12 targets at the frontier) still limits batches where little is known.
- **Price under the unknown-price rule (U2, 40 credits per slot, slots = targets + context, U4).** 45.7 credits per
  view at 16 + 112, against 53.75 at 11 + 32.
- **U4 is doubtful (inferred).** At 16–63 context frames per single target, the web app's steps would cost 680–2,560
  credits each under U4 (mean 1,630 over the 49 steps), about 64 × 1,630 ≈ 104 k credits for one walk before its
  5,000-credit recon. That is
  implausible for a consumer app, so U4 probably overstates the cost of context. One priced web walk (credits before
  and after) would settle it; until then the prototype keeps U2/U4 as the upper bound.

## 2. General evidence on FOV for reconstruction
- **Agisoft Metashape 2.0 manual, §2 Equipment.**
  - "The best choice is 50 mm focal length (35 mm film equivalent) lenses. It is recommended to use focal length
    from 20 to 80 mm interval in 35mm equivalent." That is about 84° to 25° horizontal.
  - "Avoid ultra-wide angle and fisheye lenses". The reason given is the distortion model: such lenses "are poorly
    simulated" by Brown's model. Atlas views are exact pinhole images with known intrinsics, so that reason does not
    carry over (inferred). The resolution loss in §1.3 still does.
  - "Fixed lenses are preferred". Intermediate zoom settings use separate calibration groups.
  - Aerial overlap: 60 % side, 80 % forward.
- **Pix4D, "Configuring the camera settings" (202557419).**
  - Mapping: perspective lens of 22–80 mm equivalent "To ensure a good GSD".
  - Indoor and close range: a fisheye lens with "higher overlap".
  - "For a given height, the wider the field of view … the fewer the images to achieve sufficient overlap". With a
    long focal length, "The spatial resolution will be higher".
- **Deng et al., ICCV 2025, Self-Calibrating Gaussian Splatting for Large Field-of-View Reconstruction.** Wide lenses
  let the scene "be modeled from a smaller number of images". It handles them by resampling to cubemaps and
  calibrating the lens.
- **Classical aerial cameras (Purdue CE 503 notes; Univ. Arizona photogrammetry notes).**
  - A wide angle (153 mm, about 90°) gives a larger base-to-height ratio at the same overlap, so better height
    precision.
  - A normal angle (305 mm, about 46°) gives less relief displacement. Less occlusion behind tall objects is partly
    our inference.
- **Wide-and-close vs narrow-and-far (computed).**
  - **Same.** At the same GSD both put the same footprint `W·H·G²` on a facing plane, so views per m² are equal on
    flat ground.
  - **Different.**
    - **Perspective.** Close cameras see depth ratios inside the frame grow, so GSD varies more across the image.
    - **Occlusion.** A close camera sees less around obstacles. A far camera crosses more space that can block it.
    - **Incidence.** The edges of a wide frame view the surface more obliquely.
  - **Where wide wins.**
    - Angular coverage from a fixed position: sky, far background, holes.
    - Spaces where the camera cannot back off: walls, `camera_y_range`, keep-out boxes (Pix4D indoor advice).
    - Larger turns per step (half the FOV, build-a-scene.md).
  - **Where narrow wins.** Detail under a GSD gate, as the prototype shows (§4.2).

## 3. Method: budget-bound planning

### 3.1 Rule
- **Coverage is a hard constraint.** Every direction a viewer can see has at least one view: no holes.
- **Detail is what the budget trades.** GSD, levels and refined recon.
- **Overlap is not traded.** Inside a bought level, the v2 targets stay: R ≥ R* = 2 and ≥ 3 views. Metashape and
  Pix4D treat overlap as a minimum and GSD as the free parameter, and a level with too few views gives artefacts
  rather than coarser detail.

### 3.2 Cost model (spec §6 prices, one place in the code)
- **Generation.**
  - Per request: `40 · (targets + context)` credits. This is the U2 upper bound, printed "≥".
  - ≤ 128 views per request. Context is 16 by default; ≤ 11 when in-call depth is wanted.
- **Reconstruction.**
  - Refined: 5,000 credits per chunk, ≤ 512 frames.
  - Draft: 500 credits per chunk, ≤ 32 frames.
  - A chunk is split at `E > 0.8 · roi_share · 2,000,000` expected splats (spec §4.5).
- **L0.** Its requests as priced now (`pipeline.l0_requests`; hero-boat ≥ 1,140).
- **Level l.**
  - Expected splats: `E_l = Σ k·area/G_l²`.
  - Views: `≈ α_l · E_l / (k·W·H)`. α is the views per image-load of the level, measured by the v2 greedy at about
    6–12 (§4.2).
  - Each refined chunk of 800 k splats costs 5,000. The views that feed it cost about α·0.87·45.7 ≈ 300–500. In the
    prototype's full plans detail credits are 81–84 % reconstruction (§4.2). GSD, not the view count, is the lever.

### 3.3 Zero-hole floor and B_min
- **Universe.** Viewer probes from `view-planning-v2b`:
  - the input camera;
  - viewer-zone probes;
  - drone-volume probes;
  - for a focus point that is not a viewer zone, a ring around it.

  Each probe casts N directions on a Fibonacci sphere (prototype: 256, about 12.7° apart). Each ray yields one of:
  - **A surface element.** The ray hits a proxy sample the probe can see under the planner's own visibility test.
  - **A sky/far element.** The ray escapes. The element is the direction, because content at infinity looks the same
    from any position.
- **Covered.**
  - A surface element is covered when a chosen view sees the sample (`visible_pairs`, any GSD).
  - A sky/far element is covered when a chosen view contains the direction and that view's own ray in that direction
    escapes.
  - **Hole share** = uncovered rays / mapped rays. This is the metric v2b reports.
- **Floor.**
  - Greedy weighted set cover (Chvátal 1979: pick the view with the most uncovered weight per credit; H(n)
    approximation).
  - Starts from what L0 covers.
  - Candidates are views at the probes: headings every 30°, pitches −75…75° in 30° steps, hfov family
    {60, 90, 120, 144}.
  - The floor views are reconstructed draft. They join the L0 draft run while it has frames left.
- **B_min** = L0 + floor generation + floor draft recon.
- **Budget behaviour.**
  - Budget < B_min: **refuse**. The message names B_min, the hole share the budget would leave, and the cheapest
    floor.
  - B_min ≤ budget < B_min + the cheapest level: **warn** "floor only: no detail level fits".
  - Directions no candidate can see: **warn** with their share. This is a coverage gap money cannot fix; v2b adds
    candidates for it.
- **Recompute after detail.** Detail levels see most surfaces again. The final pass recomputes the floor after the
  levels and drops floor views whose elements the levels cover. Their credits return to the detail budget.

### 3.4 Detail under the remaining budget
- **Items.** The level ladder of spec §4.3: level l halves `G_l` of its samples. Buying level l for a sample group
  costs `gen + recon ∝ E_l`, about 4× the level before per m².
- **Inside a level.**
  - The v2 objective with the lazy greedy.
  - The budget form is CELF (Leskovec et al. 2007): run the benefit/cost greedy and the unit-cost greedy, and keep
    the better. That gives ½(1−1/e) of the optimum for a monotone submodular objective under a budget (Krause &
    Guestrin 2005; Khuller, Moss & Naor 1999 for coverage).
  - Every generated view costs one slot today, so the two greedy runs coincide. The guard matters once costs differ:
    a view that opens a new recon chunk, chisel against generate, extra context.
  - Partial enumeration reaches 1−1/e but costs O(n⁵) evaluations; it is not used.
- **Across levels and tiers: the published method.** Choosing one detail level per part of a scene under a fixed
  budget is the multiple-choice knapsack of budgeted level of detail (Funkhouser & Séquin, SIGGRAPH 1993).
  - They pick one level per object under a frame-time budget, greedily by Value = Benefit/Cost. That greedy is "at
    least half as good as the optimal solution".
  - Their incremental form raises the item with the highest next Value and lowers the items with the lowest Value
    until the cost fits.
  - Shoham & Gersho 1988 give the Lagrangian optimum of the same allocation over discrete options: equal slopes on
    the convex hull.
- **Items and costs.**
  - **Item.** Sample x at level l, with target `G_l(x) = max(G(x), G_ach_L0(x)/2^l)` (spec §4.3). It needs level
    l−1 of the same sample first, because each level's frames take their context from the coarser one.
  - **Generation cost (linear).** About `α_l · e / (k·W·H)` views, where `e = k·area/G_l²` splats, at 45.7 credits
    per view (16 + 112 per request).
  - **Reconstruction cost (a step).** 5,000 per refined run for up to 800 k splats and 512 frames. A run costs the
    same with 1.6 k splats or with 800 k.
- **Allocation (proposed): value order with run steps.**
  1. Take items in the policy's priority order.
  2. An item enters the open run of its level when that run has room; it then costs only the exact increase of
     its level's generation credits.
  3. Otherwise it opens a new run, if the budget allows.
  4. Otherwise it is skipped. Later items may still fill runs that are already open.
- **Relaxed fields (proposed).** On the fixed ladder the last level of a tier can only halve G, so the fill alone
  cannot stop between rungs. The allocation therefore runs on a short sequence of relaxed requests:
  1. Multiply the requested G by √2 in policy order (`tiered`: the coarsest tier that still has level work;
     `uniform`: every sample) until the fast cost model of §3.2 fits the budget. This is the spec §4.5 loop with √2
     instead of ×2.
  2. Run the fill on the request, on every field where the focus tier changed, on every 4th field, on the last, and
     on the field the shipped ×2 rule reaches.
  3. Keep the result with the best objective. `tiered`: mean shortfall per tier in levels, `log2(achieved /
     requested)` clipped at 0, compared finest tier first. `uniform`: mean shortfall over all samples.

  Because the ×2 field is one of the candidates, the result is never worse than the shipped rule on the policy's own
  objective. In the prototype the whole budget part (4 budgets × 2 FOV modes × 3 allocations + splits) takes
  16–53 s per scene.
- **Policies are priority orders.** The benefit of a level is the importance the user painted into the detail field:
  a small G means important.
  - **`tiered` (default).** Order by (tier, level), ascending. The focus tier gets every level before the next tier
    gets any. This is the importance order of spec §4.5, applied item by item.
  - **`uniform`.** Order by (levels the sample needs − l), descending. Every sample ends short of its request by the
    same number of levels: everything is "proportionally" coarser, including the focus.
- **Why not the shipped ×2 rule (`plan/relax.py`).** One step of it is a whole level for a whole tier, while a run
  is a 5,000-credit step. So it overshoots both ways (§4.3):
  - On hero-boat at 15 k it buys 4 views for 13 samples (5,800 credits) and leaves the focus at its L0 GSD of
    16.7 mm. The fill brings the focus to 8.3 mm (60°) or 4.2 mm (mixed FOV).
  - On drone, which has one tier, it spends 16,620 of 40,000 (60°) and 14,960 (mixed), and 53,020 of 90,000. The fill
    spends 88–100 % and reaches 30–46 mm instead of 54 mm at 40 k, and 19 mm instead of 27 mm at 90 k.
  - On canal-ride at 40 k the ×2 rule reaches 12.4 mm at the focus and the fill 10.0 mm.
- **Which is standard.** Value-per-cost ordering is the standard: Funkhouser & Séquin for LOD, Shoham & Gersho for bit
  allocation. Uniform scaling is optimal only when every region's benefit per credit is the same.
  - `tiered` is the default because the detail field already encodes importance.
  - `uniform` is offered for "everything a bit coarser".
  - When E2/E3 measure the real gain of a level (sharpness or depth error per credit), the fixed priority becomes
    measured benefit/cost, which is the Funkhouser–Séquin Value.
  - Overlap (R*) is never lowered by either policy (§3.1).
  - Spatial packing: in the product a run is an octree cell (spec §4.5), not a list of samples. Items are packed
    cell by cell in priority order; the tiers are nested around the focus, so priority order is close to spatial
    order (inferred, checked by test 4).

### 3.5 FOV and distance as candidate attributes
- **Candidate.** `(centre, direction, hfov)`. For detail candidates the distance follows `G_l`: `d = G_l · fx(hfov)`.
  A wide camera stands closer, a narrow one farther.
- **Visibility and GSD.** Computed per hfov group. `visible_pairs` and `pair_gsd_m` already take hfov per call, and
  `Camera` stores `fx`.
- **FOV families.**
  - Floor: {60, 90, 120, 144}.
  - Detail: {40, 60, 90}. 120° is dropped from detail because the prototype picked it for under 10 % of detail views
    (§4.2). It returns when v2b's constrained spaces (walls, `camera_y_range`) need wide-and-close.
- **Price.** The same for every FOV (one slot), so the FOV choice changes the number of views, not the price per
  view.

### 3.6 Draft and final budgets
- **Draft budget B_d.**
  - L0, the floor, and the coarse levels that fit after the tiered relaxation.
  - Recon draft: `refine=false`, ≤ 32 frames, 500 credits per run, billed as a draft, "fit at 2,000,000 splats by
    default" (OpenAPI).
  - Result: a full world without holes at coarse detail. That is the preview for the D26 review, and it becomes the
    proxy of the final pass.
- **Final budget B_f.**
  - Generated frames persist as account assets, so the final pass does not generate them again. Items are on the
    fixed level ladder, so every draft item keeps its target and costs the final pass no generation.
  - The final pass runs the same allocation under B_f with refined runs, and adds finer items.
  - Every level of the final field is reconstructed refined. `recon.quality: auto` keeps a level draft where a finer
    level refines its whole region.
- **Unspent draft credits roll over.** `B_f` is the total minus what the draft actually spent. A draft budget that
  buys only the floor (it is below B_min plus one draft run) therefore loses nothing.
- **What the split costs.** The draft recon credits: 500 per run of ≤ 32 frames, so drafts need many runs. Nothing
  generated is thrown away. In the prototype (§4.4):
  - at 15 k the split ends where one refined pass does, and at 40 k on hero-boat and canal-ride at the same focus GSD;
  - at 90 k on hero-boat, 22.5 k + 67.5 k ends with 78–79 % of samples at their requested GSD against 100 % for one
    pass, because the 12 draft runs (6,000 credits) are what the background's last level needed;
  - at 90 k on canal-ride the focus ends at 6.7 mm against 6.2 mm.
- **The final starts from the draft.** Every draft level stays in the world until a refined level replaces it, so the
  final is never coarser than the draft. On drone at 40 k the prototype's final alone (refined items only) reaches
  46.1 mm while its draft reached 42.6 mm: a 500-credit draft run is cheaper per frame while levels need few
  frames. B5 must count kept draft levels as achieved when it allocates the final.
- **Below its own floor.** A draft budget below B_min is refused like any budget.

### 3.7 Interfaces (spec)
- **Scene YAML.**
  ```yaml
  budget:
    draft_credits: 15000
    final_credits: 60000
    policy: tiered
    below_floor: refuse
  camera:
    fov_families_deg: {floor: [60, 90, 120, 144], detail: [40, 60, 90]}
  ```
  - `policy` is `tiered` or `uniform`. `below_floor` is `refuse` or `warn`.
  - `caps.max_credits` stays: it is the single-pass budget.
  - `hfov_deg` (40–90, `scene.py`) remains the default camera. The families accept 20–150°.
- **`gigasplat estimate`.** Adds per pass:
  - B_min, hole share after the floor, the policy rounds, the FOV mix, and the GSD reached at focus and background;
  - a `refused` or `warned` line with the reason;
  - for a split, the new and reused frames of the final pass.
- **Run.** The budget check before every POST (spec §6) uses the pass budget. The draft pass stops at the D26 review.

## 4. Prototype results (labelled: estimates from `vp_budget_proto.py`, not the planner)

**Inputs.**
- The three synthetic scenes `examples/egypt-canal/{hero-boat,canal-ride,drone}.yaml`.
- Prices as in §3.2: 40 credits per slot (U2), 16 context + ≤ 112 targets per request, refined 5,000 per run of
  ≤ 800 k splats and ≤ 512 frames, draft 500 per run of ≤ 32 frames.
- Detail candidates: fixed 60°, or the mixed family {40, 60, 90, 120}. Floor: fixed 60°, or {60, 90, 120, 144}.
- GSD columns are medians of the achieved GSD over focus-tier and background-tier samples. "At request" is the share of
  all samples whose achieved GSD is within 0.1 % of the requested G. "Shortfall" is the mean of `log2(achieved /
  requested)`, clipped at 0, in levels. "R ≥ 2" is the share of samples with bought levels whose best view pair has
  pair reconstructability R ≥ 2 (the v2 parallax test).
- View counts per FOV are estimated per level from the full-request plan, so a mix may not add up exactly.

Reproduce (the floor and detail part takes minutes; `--from-json` redoes only the budget part, 16–53 s per scene):
```
python -X utf8 scripts/proto/vp_budget_proto.py examples/egypt-canal/hero-boat.yaml --out work/vpb/hero-boat.json
python -X utf8 scripts/proto/vp_budget_proto.py examples/egypt-canal/hero-boat.yaml \
  --from-json work/vpb/hero-boat.json --out work/vpb/hero-boat.json
```

### 4.1 Zero-hole floor and B_min
| Scene | Viewer probes | L0-only hole share (sky, surface) | Fixed 60° floor: views, B_min | Mixed floor: views (FOV mix), B_min | Holes after |
|---|---|---|---|---|---|
| hero-boat | 9 (input + ring of 8) | 49.2 % (92.2 %, 9.0 %) | 35, 4,180 | 8 (60°:1, 120°:2, 144°:5), 2,600 | 0 % / 0 % |
| canal-ride | 22 (input + 21 zone) | 80.8 % (93.2 %, 70.8 %) | 86, 6,720 | 36 (60°:9, 120°:4, 144°:23), 4,220 | 0 % / 0 % |
| drone | 64 (input + 63 volume) | 89.0 % (88.3 %, 91.5 %) | 34, 4,140 | 7 (144°:7), 2,560 | 0 % / 0 % |

- L0 alone leaves half to nine tenths of what a viewer can see without any view; most of it is sky.
- The wide family covers the same directions with 2.4–4.9× fewer views, and B_min drops by 37–38 %. The cover picks
  144° for most floor views.
- canal-ride at 5 k with the fixed 60° floor is **refused** (B_min 6,720). With the mixed floor it gets a "floor only"
  warning, like hero-boat and drone at 5 k.

### 4.2 Detail at the full request: fixed 60° against the mixed family
| Scene | Fixed 60°: views, credits | Mixed: views, credits | Mixed detail FOV share (40° / 60° / 90° / 120°) | R ≥ 2 fixed / mixed |
|---|---|---|---|---|
| hero-boat | 283, 88,700 | 275, 86,800 | 83 % / 14 % / 1.5 % / 2 % | 0.906 / 0.925 |
| canal-ride | 1,868, 552,960 | 1,707, 544,020 | 86 % / 13 % / 1 % / <1 % | 0.945 / 0.943 |
| drone | 862, 219,380 | 794, 215,080 | 85 % / 13 % / 1 % / 1 % | 0.942 / 0.943 |

hero-boat per level (median camera range by hfov in the mixed plan):

| Level | Samples | Fixed views | Mixed views (40° / 60° / 90° / 120°) | Median range m, 40° / 60° / 90° / 120° |
|---|---|---|---|---|
| L1 | 52,117 | 130 | 123 (108 / 14 / 1 / 0) | 91.8 / 71.7 / 46.2 / – |
| L2 | 26,458 | 94 | 92 (77 / 15 / 0 / 0) | 88.8 / 51.8 / – / – |
| L3 | 417 | 53 | 55 (40 / 7 / 3 / 5) | 9.5 / 5.9 / 2.4 / 1.5 |
| L4 | 13 | 4 | 4 (3 / 1 / 0 / 0) | 4.7 / 3.0 / – / – |

- Under the GSD gate the greedy takes 40° "narrow and far" for 83–86 % of detail views. Wide-and-close (90–120°)
  appears mostly at the finest levels, a few metres from the surface (hero-boat L3: 2.4 m at 90°, 1.5 m at 120°).
- Mixing saves 3–9 % of detail views but only 1.6–2.1 % of the full cost, because 81–84 % of detail credits are
  reconstruction runs. The FOV choice matters most for the floor.
- Overlap is the same in both modes (R ≥ 2 on 0.91–0.95 of samples).

### 4.3 Budgets: shipped ×2 rule against the proposed fill
hero-boat (focus 127 samples asked 3.46 mm, L0 16.68 mm; background 37,591 samples asked 50 mm, L0 112 mm):

| Budget | FOV | Allocation | Credits | Detail views (FOV mix) | Runs | GSD focus / bg mm | At request | Shortfall mean / focus | R ≥ 2 |
|---|---|---|---|---|---|---|---|---|---|
| 5 k | fixed | any | 4,180 | 0 (warn: floor only) | 0 | 16.68 / 112 | 0.053 | 1.016 / 2.46 | – |
| 5 k | mixed | any | 2,600 | 0 (warn: floor only) | 0 | 16.68 / 112 | 0.053 | 1.016 / 2.46 | – |
| 15 k | fixed | ×2 (spec §4.5) | 9,980 | 4 (60°) | 1 | 16.68 / 112 | 0.053 | 1.016 / 2.445 | 0.91 |
| 15 k | fixed | tiered fill | 10,860 | 26 (60°) | 1 | 8.34 / 112 | 0.053 | 0.987 / 1.46 | 0.91 |
| 15 k | fixed | uniform fill | 10,860 | 26 (60°) | 1 | 8.34 / 85 | 0.053 | 0.809 / 1.46 | 0.91 |
| 15 k | mixed | ×2 | 14,200 | 8 (40°:7, 60°:1) | 2 | 13.48 / 112 | 0.053 | 1.015 / 1.979 | 0.93 |
| 15 k | mixed | tiered fill | 15,000 | 28 (40°:24, 60°:4) | 2 | **4.17** / 112 | 0.053 | 0.996 / 0.481 | 0.93 |
| 15 k | mixed | uniform fill | 15,000 | 28 (40°:24, 60°:3) | 2 | 6.63 / 85 | 0.053 | 0.809 / 0.939 | 0.93 |
| 40 k | fixed | ×2 | 29,180 | 61 (60°) | 4 | 3.46 / 112 | 0.055 | 0.996 / 0 | 0.91 |
| 40 k | fixed | tiered fill | 36,020 | 107 (60°) | 5 | 3.46 / 112 | 0.064 | 0.972 / 0 | 0.91 |
| 40 k | fixed | uniform fill | 39,980 | 97 (60°) | 6 | 3.46 / 71 | 0.055 | 0.526 / 0.118 | 0.91 |
| 40 k | mixed | ×2 | 27,600 | 61 (40°:48, 60°:9, 90°:2, 120°:3) | 4 | 3.46 / 112 | 0.055 | 0.996 / 0 | 0.93 |
| 40 k | mixed | tiered fill | 39,880 | 118 (40°:96, 60°:17, 90°:2, 120°:3) | 6 | 3.46 / 112 | 0.076 | 0.967 / 0 | 0.92 |
| 40 k | mixed | uniform fill | 39,200 | 117 (40°:99, 60°:15, 90°:1, 120°:1) | 6 | 4.89 / 71 | 0.053 | 0.463 / 0.5 | 0.93 |
| 90 k | fixed | any | 88,700 | 283 (60°) | 14 | 3.46 / 50 | 1.0 | 0 / 0 | 0.91 |
| 90 k | mixed | any | 86,800 | 275 (40°:229, 60°:37, 90°:4, 120°:5) | 14 | 3.46 / 50 | 1.0 | 0 / 0 | 0.93 |

canal-ride (focus asked 3.12 mm, L0 60.7 mm; the background is already at its request at L0) and drone (one tier,
asked 13.5 mm, L0 85.2 mm). Each cell: credits, focus GSD mm, mean shortfall in levels.

| Scene | Budget | FOV | ×2 (spec §4.5) | Tiered fill | Uniform fill |
|---|---|---|---|---|---|
| canal-ride | 5 k | fixed / mixed | refused (B_min 6,720) / warn 4,220 | – | – |
| canal-ride | 15 k | fixed | 12,520, 60.7, 1.39 | 13,200, 30.3, 1.34 | 13,200, 30.3, 1.12 |
| canal-ride | 15 k | mixed | 10,020, 60.7, 1.39 | 10,620, 30.3, 1.34 | 10,620, 30.3, 1.12 |
| canal-ride | 40 k | fixed | 31,200, 12.4, 1.28 | 37,200, 10.0, 1.27 | 38,400, 9.8, 0.88 |
| canal-ride | 40 k | mixed | 28,500, 12.4, 1.28 | 39,620, 9.9, 1.26 | 39,980, 11.7, 0.84 |
| canal-ride | 90 k | fixed | 73,200, 6.2, 1.22 | 89,600, 6.2, 1.22 | 90,000, 6.3, 0.65 |
| canal-ride | 90 k | mixed | 69,940, 6.2, 1.22 | 86,260, 6.2, 1.22 | 87,860, 6.3, 0.64 |
| drone | 5 k | fixed / mixed | warn 4,140 / warn 2,560 | – | – |
| drone | 15 k | fixed | 9,940, 85.2, 2.17 | 10,660, 51.9, 1.86 | 10,780, 51.2, 1.70 |
| drone | 15 k | mixed | 14,960, 54.0, 1.66 | 14,960, 54.0, 1.66 | 15,000, 45.1, 1.62 |
| drone | 40 k | fixed | 16,620, 54.0, 1.66 | 35,340, 46.1, 1.39 | 36,180, 28.7, 1.05 |
| drone | 40 k | mixed | 14,960, 54.0, 1.66 | 39,360, 30.1, 1.23 | 40,000, 27.7, 0.91 |
| drone | 90 k | fixed | 53,020, 27.0, 0.91 | 89,780, 19.1, 0.57 | 89,980, 19.7, 0.47 |
| drone | 90 k | mixed | 50,880, 27.0, 0.91 | 87,120, 19.1, 0.57 | 89,080, 19.4, 0.44 |

Full request for comparison: canal-ride 552,960 / 544,020 (92 runs), drone 219,380 / 215,080 (35 runs).

- The ×2 rule leaves up to 63 % of the budget unspent (drone 40 k mixed: 14,960 of 40,000). The fill spends 71–100 %;
  what it leaves is always less than one more run (5,000 credits plus its views).
- The fill is never worse than the ×2 rule on its own objective, and better in 15 of the 18 cells where there is a
  choice. On hero-boat at 15 k mixed it brings the focus from 13.5 to 4.2 mm for 800 more credits.
- `tiered` holds the focus longest: at 40 k on hero-boat it is at its request in both modes while the background
  stays at L0. `uniform` trades focus for background: focus 4.9 mm, background 71 mm.
- On one-tier drone, `uniform` gives the lower mean shortfall at every budget; `tiered` only matters where the detail
  field has tiers.
- Overlap does not degrade with the budget: R ≥ 2 stays at 0.91–0.97 in every row.

### 4.4 Draft and final budgets
Tiered fill. The draft budget is max(25 % of the total, B_min); unspent draft credits roll over to the final.

| Scene | Total | FOV | Draft: spent, runs, focus mm | Final: budget, spent, runs, new / reused views, focus mm, at request | Total spent | One refined pass: focus mm, at request |
|---|---|---|---|---|---|---|
| hero-boat | 15 k | fixed | 4,180 (floor only), 0, 16.68 | 10,820, 6,680, 1, 26 / 0, 8.34, 0.053 | 10,860 | 8.34, 0.053 |
| hero-boat | 15 k | mixed | 2,600 (floor only), 0, 16.68 | 12,400, 12,400, 2, 28 / 0, 4.17, 0.053 | 15,000 | 4.17, 0.053 |
| hero-boat | 40 k | fixed | 10,000, 3, 3.46 | 30,000, 29,440, 5, 47 / 60, 3.46, 0.064 | 39,440 | 3.46, 0.064 |
| hero-boat | 40 k | mixed | 10,000, 4, 3.46 | 30,000, 28,320, 5, 35 / 70, 3.46, 0.064 | 38,320 | 3.46, 0.076 |
| hero-boat | 90 k | fixed | 22,500, 12, 3.46 | 67,500, 67,480, 13, 30 / 244, 3.46 (bg 50), 0.777 | 89,980 | 3.46 (bg 50), 1.0 |
| hero-boat | 90 k | mixed | 22,000, 12, 3.46 | 68,000, 67,440, 13, 29 / 239, 3.46 (bg 50), 0.793 | 89,440 | 3.46 (bg 50), 1.0 |
| canal-ride | 40 k | fixed | 10,000, 2, 25.3 | 30,000, 29,640, 5, 68 / 21, 10.0 | 39,640 | 10.0 |
| canal-ride | 40 k | mixed | 9,780, 4, 15.2 | 30,220, 28,960, 5, 51 / 31, 10.0 | 38,740 | 9.9 |
| canal-ride | 90 k | fixed | 22,340, 11, 6.8 | 67,660, 67,560, 13, 32 / 188, 6.7 | 89,900 | 6.2 |
| canal-ride | 90 k | mixed | 22,500, 14, 6.7 | 67,500, 65,000, 13, 0 / 202, 6.7 | 87,500 | 6.2 |
| drone | 40 k | fixed | 9,860, 4, 42.6 | 30,140, 28,560, 5, 57 / 66, 46.1 | 38,420 | 46.1 |
| drone | 40 k | mixed | 9,980, 5, 41.1 | 30,020, 28,080, 5, 45 / 70, 46.1 | 38,060 | 30.1 |
| drone | 90 k | fixed | 22,040, 11, 23.1 | 67,960, 67,800, 13, 54 / 246, 19.1 | 89,840 | 19.1 |
| drone | 90 k | mixed | 22,480, 14, 19.1 | 67,520, 65,800, 13, 4 / 270, 19.1 | 88,280 | 19.1 |

At 15 k on canal-ride and drone the draft budget buys only the floor, and the split ends where one pass does (canal
30.3 mm; drone 51.9 mm fixed, 54.0 mm mixed).

- The draft is a full world without holes at coarse detail; the final reuses its frames (21–270 reused views at
  40–90 k).
- The split costs the draft recon credits. It costs nothing at 15 k, almost nothing at the focus at 40 k on
  hero-boat and canal-ride, and the background's last level on hero-boat at 90 k (78–79 % at request against 100 %).
- **Draft levels can be finer than the final's refined ones** (drone 40 k: draft 42.6 mm, final 46.1 mm; mixed: one
  pass 30.1 mm, split 46.1 mm). A 500-credit draft run of 32 frames is cheaper per frame than a refined run while
  levels need few frames. The prototype counts only the final's refined items; the product keeps every draft level the
  final does not replace (`recon.quality: auto`, §3.6), so the final is never coarser than the draft.

## 5. Tests that prove it
Fixtures: the three synthetic scenes, `examples/box_room.py`, `examples/tilted_plane.py`, and a new open-ground
fixture with sky. New files: `tests/test_floor.py`, `tests/test_budget.py`, `tests/test_fov.py`; extended
`tests/test_batching.py`.
1. **FOV maths** (unit, `test_fov.py`).
   - fx 369.5, vfov 88.5°, solid angle 2.596 sr and edge stretch 4.0 at 120°.
   - vfov 120.0° and diagonal 148.4° at 144°.
   - Diagonal 120.3° at 113.3°.
   - `distance_for_gsd` scales with fx.
2. **Hole metric** (`test_floor.py`).
   - Box room with one probe: L0 alone leaves holes; the floor reaches 0.
   - Open ground: every escaping direction is covered only by views whose own ray escapes. A view blocked by a wall
     must not cover sky.
   - A ray whose hit sample fails the probe's visibility test is unmapped, not a hole.
3. **B_min.**
   - On every scene the mixed-family floor is ≤ the fixed-hfov floor.
   - A budget below B_min raises `BudgetRefused` naming B_min.
   - B_min ≤ budget < B_min + the cheapest level gives the "floor only" warning.
   - After the floor the hole share is 0 except for uncoverable directions, which are reported.
4. **Budget respected, spent and monotone** (`test_budget.py`).
   - For budgets 5k / 15k / 40k / 90k the planned total is ≤ the budget.
   - Unspent credits are smaller than the cheapest item still unbought (with its run if it needs one). The ×2 rule
     fails this on drone at 40 k (23,380 left).
   - On the policy's objective the result is never worse than the shipped ×2 rule on the same budget.
   - The mean number of levels short of the request never grows as the budget grows.
   - `tiered`: no item of a coarser tier is bought while an item of a finer tier that would fit is skipped.
   - `uniform`: the levels short of the request differ by at most one between any two samples.
   - Runs are spatially compact: on hero-boat every run's box is ≤ 2 × the box of its octree cell in the
     unbudgeted plan.
5. **Overlap kept.** In every bought level the share with R ≥ R* equals the unbudgeted v2 run's share ± 2 %. The
   budget never thins a level.
6. **Draft and final.**
   - Draft total + final total ≤ B_d + B_f.
   - No frame is generated twice when its level target is unchanged (journal keys).
   - Final GSD ≤ draft GSD for every sample, counting the draft levels the final keeps (§3.6).
   - The final plan contains every draft frame.
7. **Request size and depth path** (`test_batching.py`).
   - No request exceeds 128 views.
   - A request with > 11 context or > 32 targets passes the separate-depth checks: one aspect, principal point within
     5 %.
   - Every generation request has one hfov.
8. **CELF guard.** On a fixture where the benefit/cost greedy fails (one costly candidate worth more than all cheap
   ones together), the planner returns the better of the two greedy runs.
9. **Negative controls** (`scripts/make_mutants.py`).
   - Dropping the floor fails test 2.
   - Reversing the tier order fails test 4.
   - Pricing context at 0 changes the 128-view batches and fails the snapshot of test 7.

## 6. Implementation stages (each ≤ 30 agent steps, one commit + STATUS line)
- **B1 limits and prices.**
  - `gigasplat/data/worldlabs_api.json`: add `limits.generate_max_views = 128` with the extension and skill as
    sources; relabel `generate_depth_max_context` as the in-call depth threshold.
  - `gigasplat/plan/batching.py`: context count as a parameter (default 16), ≤ 128 views, separate-depth checks.
  - `gigasplat/api/` request validation.
  - Snapshot update in `tests/snapshots/estimate_*.txt`; test 7.
- **B2 FOV per camera.**
  - `gigasplat/scene.py`: `camera.fov_families_deg`, bounds 20–150°.
  - The v2 families module (`plan/families.py` from v2 S2) builds each family per hfov.
  - `plan/visibility.py` and `plan/gsd.py` callers group by hfov.
  - `blender/build_preview.py` draws each camera with its own FOV.
  - Test 1.
- **B3 floor.**
  - New `gigasplat/plan/floor.py`: universe from v2b's probes and hole metric, Chvátal cover, B_min.
  - `plan/estimate.py` columns: B_min, hole share.
  - Tests 2–3.
  - Waits for `view-planning-v2b` to merge; it consumes their probes and metric rather than the prototype's.
- **B4 budget.**
  - New `gigasplat/plan/budget.py`: cost model, `tiered` and `uniform` policies, CELF guard, refuse and warn.
  - `plan/relax.py` takes the policy.
  - `scene.py` gets the `budget:` block.
  - `cli.py estimate --budget`, `--draft-budget`, `--final-budget`.
  - Tests 4, 5, 8.
- **B5 draft and final passes.**
  - `gigasplat/pipeline.py` and `gigasplat/jobs/`: a draft run (draft recon, stop for the D26 review), then a final
    run that reuses frames by journal key.
  - `recon.quality: auto` for levels refined below.
  - Test 6.
- **B6 docs.**
  - `docs/build-spec.md` §4.5 and §6.
  - `docs/decisions.md` D28.
  - `STATUS.md`.
  - Negative controls (test 9).
- **E3 (after D26, tiny paid run).** One scene region generated at 60° and at 144° from the same context, each
  reconstructed draft. Compare:
  - depth consistency between views;
  - the share of each view that passes the acceptance gate (v2 S7);
  - splat sharpness at the centre and the edge.

  This decides whether 120–144° stays in the floor family.

## 7. Open risks
- **Wide-FOV generation quality is unmeasured for our use.** We only know World Labs' app runs at 144° and that the
  docs advise one lens per photo set. E3 is the check. Until then the floor family may be capped at 120°.
- **Prices are unknown (U2), and the slot formula (U4) is doubtful** after the web-app measurement (§1.5). All
  credits here are "≥" upper bounds.
- **Draft vs refined recon quality is unknown (E2).** A draft preview may look worse than the final for reasons other
  than detail.
- **Run size drives the budget.** Runs are 81–84 % of detail credits, and the spec caps a run at 800 k splats
  (0.8 · roi_share 0.5 · 2 M). The web app fitted one refined run of 2 M splats from 64 frames for a whole world
  (measured). If our chunks can hold 2.5× more, a level's recon credits drop up to 2.5× while a level costs 4× the
  one before, so a budget buys up to about 0.66 level finer (inferred). E2 should measure quality against splats per
  run before B4 fixes the cap.
- **Sky as splats.** Escaping directions get views, but how far content is reconstructed (splats at finite depth or a
  background model) belongs to v2b and the merge step. Sky views are cheap; sky floaters are the risk.
- **The prototype's floor has limits.**
  - It samples ≤ 64 probes and 256 directions per probe, so small gaps between probes and directions are not seen.
  - The universe and metric are the prototype's, not v2b's.
  - The floor is computed against L0 only, so floor views that levels make redundant are still paid in §4.
- **The cost model is linear in E_l, with α measured at full detail** on a random subset of ≤ 5,000 samples per
  level. Relaxed fields can need relatively more views (small regions, orbits).
- **The GSD gate `range/f` (spec §4.3) penalises wide-FOV edges.** With an exact footprint gate (`z/f` for facing
  surfaces), wide-and-close would tie with narrow-and-far on planes. The "narrow wins for detail" result partly comes
  from the gate. Both gates should be compared on the real E1 proxy.
- **Synthetic scenes are mostly horizontal.** Real facades and boats will change the floor and the family mix.

## Sources
- World Labs Atlas docs: https://docs.atlas.worldlabs.ai/
  - cameras-and-posed-images.md
  - best-practices.md
  - build-a-scene.md
  - using-video-footage.md
  - images-to-posed-images.md
  - atlas-generate.md
  - depth-guided-generation.md
  - posed-images-to-splats.md
  - splat-best-practices.md
  - billing.md
- Atlas OpenAPI 2.0.0, saved as `docs/research/atlas-openapi.json`:
  - `AtlasGenerateRequest.returnDepth`
  - `contextFrames` (no `maxItems`)
  - `PosedImages2SplatsRequest.posedFrames`
  - `refine` / `targetSplatCounts`
- World Labs skills:
  - https://github.com/worldlabsai/skills, `atlas-splats/references/conventions.md`;
  - `atlas-blender/references/background.md` ("at most 128 views, context plus targets") and `commands.md`
    (context 8 / 16+).
- World Labs Blender extension "Atlas" 0.1.4 (Apache-2.0):
  - `src/cameras.py` `validate_generation` (128 views);
  - `src/panels.py` `atlas_ui_view_fov` (10–120° soft, 1–179° hard).
- Atlas paper: https://www.worldlabs.ai/blog/atlas-paper
- Marble docs:
  - https://docs.worldlabs.ai/marble/create/studio-tools/record.md
  - https://docs.worldlabs.ai/marble/create/prompt-guides/image-prompt.md
  - https://docs.worldlabs.ai/marble/create/prompt-guides/multi-image-prompt.md
- Web-app measurement: coordinator, 2026-12-20, `GET /operations` and `:trace` (read-only, free); per-step table
  without images.
- Agisoft Metashape 2.0 User Manual, §2: https://www.agisoft.com/pdf/metashape_2_0_en.pdf
- Pix4D, Configuring the camera settings: https://support.pix4d.com/hc/en-us/articles/202557419
- Deng et al., Self-Calibrating Gaussian Splatting for Large Field-of-View Reconstruction, ICCV 2025:
  https://arxiv.org/abs/2502.09563
- Purdue CE 503 photogrammetry notes (aerial camera angles) and Univ. of Arizona photogrammetry notes, as in the
  v2 design's Sources.
- Chvátal, A greedy heuristic for the set-covering problem, Math. Oper. Res. 4(3), 1979.
- Khuller, Moss, Naor, The budgeted maximum coverage problem, Inf. Process. Lett. 70, 1999:
  https://en.wikipedia.org/wiki/Maximum_coverage_problem
- Krause, Guestrin, A note on the budgeted maximization of submodular functions, CMU-CALD-05-103, 2005:
  https://kilthub.cmu.edu/articles/journal_contribution/A_note_on_the_budgeted_maximization_of_submodular_functions/6591131
- Leskovec, Krause, Guestrin, Faloutsos, VanBriesen, Glance, Cost-effective outbreak detection in networks, KDD
  2007 (CELF: better of benefit/cost and unit-cost greedy; lazy evaluation "700 times faster").
- Funkhouser, Séquin, Adaptive display algorithm for interactive frame rates during visualization of complex virtual
  environments, SIGGRAPH 1993, pp. 247–254: https://www.cs.princeton.edu/~funk/sig93.pdf
- Shoham, Gersho, Efficient bit allocation for an arbitrary set of quantizers, IEEE Trans. ASSP 36(9), 1988:
  https://dblp.org/rec/journals/tsp/ShohamG88.html
- Smith et al. 2018 and Koch et al. 2019 (pair term, incidence taper): as in `docs/design/view-planning-v2.md`.
