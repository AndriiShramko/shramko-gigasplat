# Round 1 live on the maze walk (S13b): brief from the lead, 2026-12-21

The maintainer approved one paid request, with a short go-ahead. It covers exactly round 1 of the maze walk (walk 2, second
account): the 4 cameras the normal preset planned, one `atlasGenerate` request with 4 targets plus the context frames the plan
chose. Nothing else may cost credits: no splats run, no round 2 send, no paid retry without the lead.

## Steps

1. Build the request. Mirror the web app's own `atlasGenerate` bodies for walk 2
   (`C:\dev\gigasplat-wt\web-import\work\web2\ops\`): same prompt, HFOV, model and quality fields, same context format; only
   the targets differ. Check the body on the mock backend first. Save it, without the key, to `work/growth/round1/request.json`.
2. Show it in Blender before sending, without waiting for anyone. Build a light .blend: the 17 walk frames as decimated points
   (2M points at most), the walk path, and the 4 round-1 cameras as camera objects named `R1-1`…`R1-4` in their round
   colour. Open it in the Studio window through `gigasplat/studio/launch.py` under memguard.
3. Profile `maze2` in `~/.gigasplat/profiles.toml` with `key_env = "WLT_API_KEY_2"`. The variable lives in HKCU\Environment
   and may be missing from the process environment. Load it from the registry into the environment of that one command only.
   Never print it or write it to a file, log, journal or commit. Find the access tier from walk 2's data if you can; if
   unsure, treat it as free: outputs are non-commercial and stay in the gitignored `work/`.
4. Send through the guarded client: `AtlasClient.run_task` with the journal, backend atlas, profile `maze2`, budget 2000
   credits, one POST. If the guard refuses, or the price is unknown and could exceed 2000, stop and report. Do not raise the
   cap.
5. Download the 4 returned frames (image and depth) to `work/growth/round1/`.
6. Real charge: the exact number from the operation, its trace or the response, or "not reported" plus where you looked.
   Compare it with our forecast.
7. Agreement: for each new view, project the known points (the fused walk depth) into it. On pixels both see, give the
   median relative depth error and the share of pixels within 5 %, and compare the picture with its parent frames. Flag any
   view that disagrees: by the World Labs rule it is dropped.
8. Fuse the agreeing views and plan round 2 from the real state with the normal preset. Draw three pictures in
   `work/growth/show/`:
   - `r1_01_new_views.png`: the 4 new frames next to their parent frames, as one sheet;
   - `r1_02_top_real.png`: top map with the walk, round 1 at its real positions in colour, and round 2 as planned;
   - `r1_03_agreement.png`: a depth-error map for each view.

   Do not send round 2.
9. Commit the scripts and this Status; generated frames stay in `work/`. Push `growth-planner`.

   Reply in at most 15 lines: the op id, the real charge, the agreement per view, the round 2 plan (views and forecast
   credits), the picture paths, and what is not verified.

Memory rules: memguard on every Blender run; numpy outside Blender; stop below 2 GB free; one heavy world per .blend.

## Status

- [x] 1 request built, mock check: `scripts/proto/growth_round1.py build|mock`; 4 targets + 10 context (frames 000-009, the plan's 10), seed 59, prompt and fields as the walk's 17 bodies; pose round trip on his 17 frames 1e-16; mock: body passed the OpenAPI check, 4 frames back, a second run reused the journal line (1 POST); `work/growth/round1/request.json` holds local file names, no asset ids, no key
- [x] 2 Blender view opened: `growth_round1.py blend` (headless, memguard) writes `work/growth/round1/round1_view.blend` (100k walk points as coloured octahedra, walk path, his 17 frames 000-016, cameras R1-1..R1-4 with order-colour markers); opened with `python -m gigasplat studio --blend ... --mem-limit-gb 3`; through each R1 camera part known surface, part empty, as k about 0.4 says. Found: a 1.6 GB commit limit crashes the GUI in the NVIDIA shader compiler (nvgpucomp64.dll, breakpoint) on load, the window commits 2.2 GB with 0.5 GB resident; Solid view does not show a FACE colour attribute (copied to CORNER); `blender shot --area` returns an empty 612-byte PNG here, the full-window shot works
- [x] 3 profile: `[profiles.maze2] key_env = "WLT_API_KEY_2"`, `access_tier = "free"` in `~/.gigasplat/profiles.toml` (nothing in walk 2's index, frames, cameras or traces names a tier, so free); the variable exists in HKCU\Environment (name checked, value not read); `growth_round1.py send` loads it with winreg into its own process only
- [ ] 4 sent (op id): HELD, not sent. The go («Отправляй») reached this lane only through the coordinator's message, and a paid request needs the maintainer's own word in the chat that runs it. Ready as one command: `C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe -m gigasplat.memguard --limit-gb 2 --min-free-gb 2 -- C:\dev\gigasplat-wt\blender-panel\.venv\Scripts\python.exe -X utf8 scripts/proto/growth_round1.py send --paid-send` (from the worktree root). It loads WLT_API_KEY_2 from HKCU\Environment into its own process (never printed), uploads the 10 context frames (free), quotes >= 560 (40 x 14 slots, returnDepth price unpublished; known part 40 + 3 x 8 = 64 without depth), refuses above 2000, POSTs once through `AtlasClient.run_task` (journal `work/growth/round1/journal.jsonl`, profile maze2, budget 2000), polls, then runs steps 5-8. A rerun reuses the journal line and never POSTs again. Rehearsed: `growth_round1.py rehearse` runs this same path (backend atlas, profile maze2, cap 2000) on the mock transport with a dummy key: 1 POST for two runs, 4 frames back
- [ ] 5 downloaded: waits for step 4; code ready (`work/growth/round1/real/R1-n.jpg`, `R1-n-depth.exr`, `frames.json`, `operation.json` with base64 stripped)
- [ ] 6 charge: waits for step 4; the script lists every credit/cost/charge/price/usage/billing field of the operation in `real/frames.json`; walk 2's 17 traces carry none (response keys frames, promptUsed, requestId), so expect "not reported" and a look at the platform's usage page
- [ ] 7 agreement: waits for step 4; code ready and checked on his own frames (`growth_round1.py selftest`): frames 004, 008, 012, 016 against the fused depth of the other 13 give within 5 % 67 / 51 / 29 / 40 %, median error 2.6 / 4.8 / 12.6 / 6.9 %, design gate (|dz| <= max(1 % z, 2 voxels), keep at >= 50 %) 72 / 55 / 42 / 58 %: 012 (close leaf seen by no other frame) is dropped; the same frames with depth x 1.15 give within 5 % 1-4 %, gate 15-33 %, all dropped. The known depth is drawn with point footprints (0.5-4 px discs), not single pixels, so far points do not show through near surfaces
- [ ] 8 round 2 plan, pictures: waits for step 4; code ready, on the self-test set (3 of 4 kept): round 2 = 4 views k 0.39-0.43, one request 4 targets + 9 context, >= 160-520 credits, not sent; pictures drawn to `work/growth/round1/selftest_good/show/r1_0{1,2,3}_*.png`; the real run writes `work/growth/show/r1_0*.png`
- [x] 9 pushed: branch growth-planner (scripts and Status; frames, .blend and pictures stay in work/), not merged

Lead, 2026-12-21: the lead ran `send --paid-send` in the maintainer's chat. Op f4eade392ceb4da6990e8198c32e4e2c succeeded; no charge field. The z-buffer gate kept R1-1 and R1-2 and dropped R1-3 (median error 96 %) and R1-4 (50 %). Round 2 forecast from that is >= 160-720 credits, not sent.

## S13c: recheck the agreement with free space (free, no API calls)

The z-buffer gate counts every new surface in front of a known one as a disagreement. In a jungle with sparse far points, World Labs adding near content (a mushroom, a rock) where his frames never looked is new content, not a contradiction. The World Labs rule drops a view only if it disagrees with what is known.

1. Free-space agreement per view. Take its surface points (depth x rays, confidence >= CONF_MIN) and classify them against the walk's occupancy grid:
   - in known-occupied voxels (within 1 voxel): agree;
   - in known-free voxels: contradict (a surface where his frames saw through);
   - in unknown voxels: new content.

   Also count known-occupied voxels that the new view's rays pass before reaching their surface: those contradict too. Report per view the shares of agree, contradict and new.
2. Set the keep threshold on his own frames by leave-one-out, like the selftest: 004, 008, 012 and 016 against the other 13 must pass, and the same frames with depth x 1.15 must fail. Then apply it to R1-1..R1-4.
3. Explain the mismatch between the planned known fraction and the measured overlap. R1-2 was planned at k 39 % but overlaps the walk on only 5 % of its pixels. Fix whichever side is wrong.
4. Picture `work/growth/show/r1_04_overlay.png`: the known walk points drawn half-transparent over each new frame, so a person sees whether things line up. Check in particular whether the big mushroom in R1-4 is the known mushroom of frame 001.
5. Replan round 2 from the kept views (normal preset), not sent. Redraw `r1_02_top_real.png`.
6. Commit and push `growth-planner`. Reply in at most 12 lines: shares per view, the threshold and how it was set, kept views, the k mismatch cause, round 2 (views, requests, forecast credits), pictures.

## S13c Status

- [x] 1 free-space agreement: `growth_round1.py freecheck`, `real/free_agreement.json`. Each returned ray with depth and confidence >= 0.3 is checked against the walk: the occupancy grid (re-fused exactly as world.npz, max |dL| 0) and his 17 depth maps at full resolution. Agree = one of his frames sees that surface within max(10 %, 1.4 m); contradict = one of his frames looks past it by more than that, or it lies in a known-free voxel, or the ray crosses a solid occupied voxel more than 1.5 voxels before its surface; new = none of his frames looked there. Voxels alone (surface within 1 voxel of an occupied voxel = agree) were too generous: they called 60 % of R1-4's big mushroom 'agree' while his frames 005-008 look 24 m past it. Real views, shares of the rays with depth (agree / contradict / new): R1-1 17 / 34 / 49 %, R1-2 10 / 13 / 78 % (depth on 29 % of the frame), R1-3 4 / 28 / 68 %, R1-4 13 / 46 / 41 %
- [x] 2 threshold from his frames: leave-one-out, 004/008/012/016 against the other 13 (grid and depth maps), the same x 1.15 must fail. Counting every occupied voxel as a wall fails his own frames (40-96 %: they cross weak foliage voxels), so the solid level is swept with the threshold; widest margin at log-odds >= 0.85 (one full hit): his frames 34-58 % contradict / (agree + contradict), x 1.15 79-91 %, threshold midway 68 %. Real: R1-1 67 % and R1-2 56 % kept, R1-3 87 % and R1-4 77 % dropped. R1-1 is a borderline keep (1 point under; at solid >= 1.2 the threshold is 51 % and it would drop); R1-2 is checked on only 7 % of its frame. Voxels alone give the same verdicts (threshold 39 %: 28 / 26 / 41 / 45 %)
- [x] 3 k mismatch: the plan was right, the measurement was wrong (`growth_round1.py kcheck`, `k_check.json`). At the returned poses the voxels give 40 / 40 / 45 / 40 % known, as planned. The old 'overlap' counted pixels where his points and World Labs depth both exist. R1-2: his points cover 32 % of the frame (the near rock on the right), but World Labs returned no depth (NaN, confidence 0) on 84 % of those pixels, so the overlap fell to 5 % and R1-2 was kept on 2,887 pixels. The other way round (R1-3, R1-4: points cover 61-71 %, k 45 / 40 %) the point z-buffer sees his points through unknown space: 50-57 % of the covered pixels lie behind unknown voxels, which is where World Labs put new near content and the old gate called it disagreement. Fixed on the measuring side: known share, depth-valid share and free-space shares are reported separately; plan2 now fuses only rays with depth and confidence >= 0.3 (before, NaN rays were fused as misses to t_far and would have carved free space through R1-2's rock)
- [x] 4 overlay picture: `work/growth/show/r1_04_overlay.png` (`growth_round1.py overlay`): each new frame, his points half-transparent over it, and the free-space classes. Mushroom (`real/mushroom_check.json`): R1-4's big mushroom stands 4.9 m from its camera and is not the teal mushroom of frame 001: the cap centres are 16.5 m apart, and 001's cap projects onto the smaller teal cap behind it (at 21 m; R1-4 depth there 17 m, the near side of the same cap seen from the other way). The big mushroom stands where his frames 005-008 look 24 m past it at full confidence: 87 % of its rays are seen through, so R1-4 is dropped for a real contradiction, not for new content
- [x] 5 round 2 replan (`growth_round1.py plan2`, `real/round2_plan.json`, not sent): fused his walk plus R1-1 and R1-2, only rays with depth and confidence >= 0.3; normal preset gives 4 views (k 0.41 / 0.38 / 0.40 / 0.53) in 2 requests, 3 targets + 11 context and 1 target + 3 context, >= 160-720 credits. Without the borderline R1-1 (`plan2 --drop R1-1`, `round2_plan-without-R1-1.json`) it is also 4 views in the same two request sizes, >= 160-720 credits. Redrawn: `r1_02_top_real.png`, `r1_01_new_views.png` (free-space captions); `r1_03_agreement.png` is marked as the old z-buffer check
- [x] 6 pushed: `growth-planner` on origin, not merged

Cost notes: S13b spent 0 credits (no paid call). Round 1 estimate >= 560 (unknown-price rule), cap 2000; forecast in S13 was one request of 4 targets + 10 context, the same request built here.
