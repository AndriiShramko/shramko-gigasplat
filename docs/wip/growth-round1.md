# Round 1 live on the maze walk (S13b): brief from the lead, 2026-12-21

The maintainer approved one paid request, verbatim: «Отправляй». It covers exactly round 1 of the maze walk (walk 2, second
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
- [ ] 4 sent (op id)
- [ ] 5 downloaded
- [ ] 6 charge
- [ ] 7 agreement
- [ ] 8 round 2 plan, pictures
- [ ] 9 pushed

Cost notes:
