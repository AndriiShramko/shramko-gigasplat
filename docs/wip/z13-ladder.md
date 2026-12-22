# Z13: ladder to far and high cameras (lead decision, 22.12.2026)

## Source
The owner's idea (22.12.2026, kept verbatim in the vault brief): grow step by step, like slime mould, up to a far or high camera that sees the whole scene from 4 sides. One example is a ring 20–30 m above the mexica bridge. Then delete the intermediate views. One red-team pass checked it against the local World Labs docs and published methods. The lead's draft was corrected where the critic showed it was wrong.

## Evidence
- **Growing step by step is a documented Atlas workflow.** "add useful returned RGBD views to your context… Repeat" (how-to-use-atlas.md:95). Generated RGBD views are valid context (atlas-generate.md:104–107).
- **Step limit from one image:** turn about half the FOV, *or* move about ⅓ of the typical depth (build-a-scene.md:72–73). That is one or the other, not both.
- **A ladder makes invention consistent, not smaller.** Seeds "diverge where they do not" observe (Atlas paper). What no view saw is invented either way.
- **No doc gives the generation order inside a 12-view request.** The hierarchical keyframe rollout is described for sequences beyond the 128-frame window. The docs say: "Generate the views in one request" (build-a-scene.md:69). Errors "can carry into later requests" (how-to-use-atlas.md:164).
- **Fusion cost does not depend on the view count:** a refined splat costs a flat 5,000 credits for 2–512 frames, a draft 500 credits for 2–32 (posed-images-to-splats.md:19, 38–39). Deleting a generated view saves nothing at generation (it is already paid) and nothing at fusion.
- **Published methods keep the generated views and filter by quality, not by role:**
  - CAT3D (arXiv 2405.10314): anchors first, reconstruct from observed and generated views;
  - SEVA (2503.14489): anchors first, then fill in chunks with a memory of earlier anchors;
  - ViewCrafter (2409.02048): plan, generate, update the point cloud, 3DGS on all generated views;
  - LucidDreamer (2311.13384) and Text2Room (2303.11989): fuse every step and filter bad geometry;
  - WonderJourney (2312.03884): a check regenerates a bad step before moving on;
  - Skyfall-GS (2510.15869): steps the camera height down from satellite level and keeps those views as training data.

## Decision
1. **Goal-driven growth.**
   - Goal cameras are chosen first for coverage, for example a ring at heights taken from the viewer zone.
   - The planner then grows chains to each goal. Every step is within the one-image limit: turn ≤ ½ FOV or move ≤ ⅓ of the typical depth.
   - Chains are ranked by needed coverage per paid view, not by length. The planner counts the steps. The critic expects about 8–15 views for a 4-side ring over mexica.
2. **Requests are chained only as a check gate.**
   - A rung request is checked before its views become context: a view that disagrees with the others is dropped or regenerated (WonderJourney style).
   - All cameras of one goal ring go together in one final request, so Atlas decides the unseen far side once for the ring.
3. **No deletion by role.**
   - After generation every view, rung or not, goes through the same disagreement check.
   - A view that adds less than X % unique coverage at the needed vppd becomes context only. X is set from the T2 results.
4. **The height ring is a viewer-zone setting.**
   - It is on when the viewer flies. On mexica, the owner's own flight sits at p50 12 m and p90 48 m above the surface, so rungs at 10–15 m are viewer views there, not scaffolding.
   - It is off for a walking viewer, because a camera 30 m up gives a standing viewer little detail (vppd law).
5. **Test before building it into the default** (paid, needs the owner's yes, after T2): on mexica, the same 3 rungs and 4 ring cameras generated three ways.
   - **A:** one request ordered near to far, plus 2 held-out targets at his 12 m walk cameras (9 views).
   - **B:** chained requests of 1 + 1 + 1 + 4 (7 views).
   - **C:** the ring alone from the photo (4 views).

   Score:
   - the depth reprojection error of each ring view against the photo and against its ring neighbours;
   - from A, two draft splats, with and without the rungs, rendered at the held-out cameras (LPIPS, holes, floaters).

   Fix the pass margins before the run. The cost is 20 views × 40 + 2 drafts × 500 = 1,800 credits.

   Reading:
   - A as good as B means the check gate is not needed;
   - C as good as A means the ladder is not needed;
   - "without rungs" no worse means deleting is harmless but saves nothing.

## Status
- [ ] S21: goal cameras, chains and the check-gate export in the planner (after S20f).
- [ ] T3: the ladder test above, after T2 and the owner's yes.
