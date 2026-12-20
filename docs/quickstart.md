# Quick start

Two ways in: **A** if you have an AI coding agent (Claude Code, Codex or similar) and have never written code: copy the
prompts into your agent. **B** if you are a programmer: the commands.

Everything on this page is free: no World Labs account, no API key, no paid call. The paid backend (`--backend atlas`)
is not part of this page. Runs here use the **mock**: a fake World Labs server inside the program that draws frames
from a synthetic Egypt canal, so its splat counts, sizes and "credits" show how the pipeline behaves, not what a real
world will look like.

Every command below was run once on the maintainer's laptop on 2026-12-20 (Windows 11, i7-11800H, Python 3.13.3,
Blender 5.3.1, Node.js with npm); outputs are copied from those runs, shortened where marked `…`. Linux and macOS are
not verified yet.

What you need:

| | Needed for | Where |
|---|---|---|
| git, Python 3.12 or newer (3.13 tested) | everything | python.org, git-scm.com |
| Blender 5.3 or newer | `preview`, `depth --engine blender` | blender.org (a portable zip is fine; see `docs/blender.md`) |
| Node.js with npm | `export --to sog` | nodejs.org |

## A. With an AI agent (copy-paste prompts)

Open your agent in an empty folder and paste the prompts one at a time. Each one says what the agent must not do.

**1. Install**

```
Install Shramko Gigasplat for me on this computer, without admin rights and without installing anything globally.
Clone https://github.com/AndriiShramko/shramko-gigasplat.git into this folder, create a Python virtual environment
.venv inside the clone (Python 3.13 if I have it, 3.12 works too), and install the project into it with
pip install -e ".[dev]". If npm is available, also run npm ci in the clone (needed only for SOG export).
Then run `gigasplat --help` from that environment and show me the list of commands.
Never run anything with --backend atlas: that costs money and needs my explicit go.
```

You should see eleven commands: `estimate`, `plan`, `run`, `status`, `journal`, `preview`, `depth`, `export`,
`studio`, `doctor`, `mcp`. On the laptop, from a fresh clone: clone 2 s, virtual environment 8 s, `pip install` 61 s (pip download cache
warm), `npm ci` 10 s.

**2. Estimate (free, offline)**

```
In the shramko-gigasplat folder, with its .venv, run:
gigasplat estimate examples/egypt-canal/hero-boat.yaml
It is free and makes no network call. Explain the table to me in plain words: how many detail levels, cameras and
splats, what it would cost on World Labs in credits and USD, what the "≥" sign means, and which assumptions are
marked UNVERIFIED.
```

The scene `hero-boat` asks for the boat inscription readable up close on a 200 m Egypt canal. Expect a table with
levels L0 … 4, about 325 cameras, 11.7 million splats and "≥ 88,900 credits (≥ 88.90 USD)": "≥" means some World
Labs prices are not published yet, so the real cost is at least that. Takes about 25 s.

**3. Preview in Blender (free, needs Blender 5.3+)**

```
In the shramko-gigasplat folder run:
gigasplat plan examples/egypt-canal/hero-boat.yaml
gigasplat preview work/egypt-canal/hero-boat
If Blender is not found, tell me and stop; do not install it yourself. Otherwise show me the two pictures
work/egypt-canal/hero-boat/thumbs/top.png and oblique.png and explain the colours and the camera markers.
```

The pictures show the canal from above and at an angle: small dots coloured from fine (target detail a few mm per
pixel) to coarse, magenta dots where no camera reaches, and one small pyramid per planned camera.
`preview.blend` next to them opens in Blender if you want to look around yourself.

**4. Mock run (free, offline, about 2 minutes)**

```
In the shramko-gigasplat folder run:
gigasplat run examples/egypt-canal/hero-boat.yaml --backend mock
It uses a fake World Labs server inside the program: no money, no network. When it finishes run
gigasplat status work/egypt-canal/hero-boat
gigasplat export work/egypt-canal/hero-boat --to spz
and tell me how many splats the final world has, in how many tiles, and where the .spz file is.
Do not use --backend atlas.
```

Expect "master 913,438 splats in 15 tiles, 51.2 MB" (mock numbers) and `work/egypt-canal/hero-boat/export/hero-boat.spz`
(1.5 MB). Running the same command again makes no new request and finishes in under a second.

**5. Let your agent use Gigasplat as tools (optional, MCP)**

The repository has `.mcp.json`, which registers the MCP server `gigasplat mcp`. Agents that read a project `.mcp.json`
offer to enable it when started in the clone folder. `gigasplat` must be on the agent's PATH: start the agent from the
activated `.venv`, or ask it:

```
In .mcp.json of the shramko-gigasplat folder, replace "command": "gigasplat" with the full path of
.venv/Scripts/gigasplat.exe (Windows) or .venv/bin/gigasplat (Linux, macOS) of that folder. Do not change anything else.
```

The server has eight tools (`estimate`, `plan`, `run`, `status`, `journal`, `preview`, `depth`, `export`). Its `run`
works only on the mock (and the future local backend): asked for `atlas`, it refuses. How your agent app shows the
prompt to enable a project server depends on the app; verified here is the server side only (below, B, last step).

**6. Click instead of type: the Blender panel (free, needs Blender 5.3+)**

```
In the shramko-gigasplat folder, with its .venv, run:
gigasplat studio examples/egypt-canal/hero-boat.yaml
Do not install anything. If Blender is not found, tell me and stop. Never run anything with --backend atlas.
```

Blender opens with the scene; press **N** and click the tab **Gigasplat**: open or create a scene from your photo, show
the world as coloured points, put focus points at the 3D cursor, Estimate, Plan, Run (mock, free), Export. The paid
button needs a profile, a budget, a ticked "Accept unknown prices", an estimate and a confirmation. Details and
pictures: `docs/studio.md`. `gigasplat studio --install-addon` puts the tab into every Blender session.

## B. Programmer

From the clone root. Windows commands; on Linux and macOS use `python3 -m venv .venv` and `source .venv/bin/activate`.
The runs below had `.venv/Scripts` on PATH, which is what activation does.

```
git clone https://github.com/AndriiShramko/shramko-gigasplat.git
cd shramko-gigasplat
py -3.13 -m venv .venv
.venv\Scripts\activate                     # PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
npm ci                                     # optional: splat-transform for SOG export
gigasplat --help
```

### Estimate (free)

```
$ gigasplat estimate examples/egypt-canal/hero-boat.yaml                     # 24.7 s
Estimate: hero-boat (project egypt-canal, preset hero-object, mode enhance, L0 synthetic, Atlas prices)
voxel 0.100 m, sample spacing 0.500 m, k 0.25 splats/px^2, splats_per_run 2,000,000, roi_share 0.5, caps max_splats None max_credits None

Strategy anchored-batches
level  samples  uncovered   area m2  GSD mm min-max  cameras  requests  slots  chunks      splats  cloud ceiling   credits      USD  binding cap
   L0   55,019          -  13,754.8     5.39-175.02       13         4     16       1   2,677,863      2,000,000   ≥ 1,140   ≥ 1.14            -
    1   52,117      1,888  13,029.2      5.29-87.51      149        11    204       6   4,158,773     12,000,000  ≥ 38,160  ≥ 38.16            -
    2   26,458        937   6,614.5      3.20-50.00      122         9    166       5   3,483,287     10,000,000  ≥ 31,640  ≥ 31.64            -
    3      417         15     104.2       2.09-7.65       36         4     58       2   1,323,725      4,000,000  ≥ 12,320  ≥ 12.32            -
    4       13          0       3.2       2.39-3.25        5         2     16       1     101,173      2,000,000   ≥ 5,640   ≥ 5.64            -
total   55,019      2,840  13,754.8      2.09-87.51      325        30    460      15  11,744,821     30,000,000  ≥ 88,900  ≥ 88.90         none
Recon quality (scene: refined): refined ≥ 88,900 credits (≥ 88.90 USD) | auto ≥ 84,400 credits (≥ 84.40 USD), 1 of 14 level chunks draft; draft vs refined quality UNVERIFIED (E2)
Relaxations: none
≥ = unknown price (U2): 40 credits per slot (atlasGenerate first frame, highest known generation price per view)
UNVERIFIED used: U1 images2PosedRGBD output is metric (default scale_hint.factor 1.0); U2 API prices … U9 Refined output splat count ~2,000,000
```

Columns: `samples` = surface points of the detail field (one per 0.5 m), `GSD mm` = target detail in millimetres per
pixel, `slots` = billed frames, `splats` = expected splats from the GSD, `cloud ceiling` = what the API can return
(2 M per reconstruction run). `--strategy all` prints the three generation strategies, `--json` the same as JSON.
The other two scenes (`canal-ride.yaml`, `drone.yaml`) plan the whole canal and take longer.

The detail field alone, without camera planning (1.1 s):

```
$ gigasplat estimate examples/egypt-canal/drone.yaml --field-only
Field-only estimate: drone (preset drone-flight, display quest3, alpha 0.00070 rad/px, G_min 10 mm)
L0 280,324 splats; voxel 0.250 m, sample spacing 0.500 m; k 0.25 splats/px^2 (calibration, UNVERIFIED until E2)
tier   samples      area m2    GSD mm min-max   splats (k-estimate)
   0    55,019     13,754.8       12.10-16.30            16,916,888
 all    55,019     13,754.8       12.10-16.30            16,916,888
```

### Plan and preview (preview needs Blender)

```
$ gigasplat plan examples/egypt-canal/hero-boat.yaml                         # 25.0 s
work\egypt-canal\hero-boat\plan\level_0.json: 14 cameras, 4 requests
work\egypt-canal\hero-boat\plan\level_1.json: 149 cameras, 11 requests
work\egypt-canal\hero-boat\plan\level_2.json: 122 cameras, 9 requests
work\egypt-canal\hero-boat\plan\level_3.json: 36 cameras, 4 requests
work\egypt-canal\hero-boat\plan\level_4.json: 5 cameras, 2 requests

$ gigasplat preview work/egypt-canal/hero-boat                               # 4.3 s
work\egypt-canal\hero-boat\preview.blend: L0 280,324 splats, 55,019 samples (target GSD 2.1-50.0 mm, 1,932 uncovered), cameras L0 14, L1 149, L2 122, L3 36, L4 5; master 0 splats in 0 tiles; Blender 5.3.1 3.5 s
work\egypt-canal\hero-boat\thumbs\top.png
work\egypt-canal\hero-boat\thumbs\oblique.png
```

Blender is found through `GIGASPLAT_BLENDER`, then `PATH` (details in `docs/blender.md`). `plan` and `estimate` count
L0 cameras differently (14 vs 13): the plan file also lists the posed input camera.

### Mock run

```
$ gigasplat run examples/egypt-canal/hero-boat.yaml --backend mock --budget 1     # exit 1, nothing spent
plan: 4 levels, 312 cameras, 14 chunks (23.3 s)
credits: spent 0 of --budget 1 (project egypt-canal, profile mock, every run counts)
work\egypt-canal\hero-boat: levels L1 planned, L2 planned, L3 planned, L4 planned; master 0 splats in 0 tiles, 0.0 MB; 23.9 s
note: stopped: refused by budget (project and profile, all runs): spent 0 + estimate 40 > 1 credits
gigasplat run: stopped: refused by budget (project and profile, all runs): spent 0 + estimate 40 > 1 credits
```

`--budget` must be a finite number > 0 (`0`, `nan`, `inf` exit 2). It caps what the project's journal shows as spent
by that backend and profile over every run, not one run; `gigasplat status <scene dir>` shows
`credits: spent X / budget Y`.

```
$ gigasplat run examples/egypt-canal/hero-boat.yaml --backend mock               # 83 s
plan: 4 levels, 312 cameras, 14 chunks (22.9 s)
L0 9b45c0c6f4e36d21: 14 frames, l0.ply
L1: merged, 408,758 splats in 7 tiles
L2: merged, 576,972 splats in 12 tiles
L3: merged, 781,832 splats in 14 tiles
L4: merged, 913,438 splats in 15 tiles
work\egypt-canal\hero-boat: levels L1 merged, L2 merged, L3 merged, L4 merged; master 913,438 splats in 15 tiles, 51.2 MB; 82.2 s

$ gigasplat run examples/egypt-canal/hero-boat.yaml --backend mock               # 0.8 s, resumes from the journal
work\egypt-canal\hero-boat: nothing to do (every level merged); 0 requests
work\egypt-canal\hero-boat: levels L1 merged, L2 merged, L3 merged, L4 merged; master 913,438 splats in 15 tiles, 51.2 MB; 0.0 s

$ gigasplat status work/egypt-canal/hero-boat
work\egypt-canal\hero-boat: backend mock, profile mock, strategy anchored-batches
scene_hash e3df1022ff0d88c8, l0_hash 9b45c0c6f4e36d21
levels: L1 merged, L2 merged, L3 merged, L4 merged
master: 913,438 splats in 15 tiles, 51.2 MB

$ gigasplat journal
profile      task                 state       requests    credits_est
mock         atlasComposePrompt   succeeded          1           ≥ 40
mock         atlasGenerate        succeeded         13       ≥ 18,320
mock         images2PosedRGBD     succeeded          1           ≥ 40
mock         posedImages2Splats   succeeded         15         70,500
total                                               30         88,900
```

The mock prices every request like Atlas would (`journal` total = the `estimate` total) and returns 200,000 splats per
reconstruction instead of Atlas's ~2 M, so mock worlds are small. The work tree is `work/egypt-canal/`: `journal.jsonl`
(every request, written before it is sent), `L0/<hash>/` (shared by every scene of the project that uses the same
input image), `hero-boat/{state.json,plan/,frames/,chunks/,master/tiles/*.ply,master/manifest.json,report.md}`.
`journal` sums every `work/**/journal.jsonl`, so older work folders show up in it too. The mock run leaves 217 MB in
`work/egypt-canal/`.

`gigasplat run … --backend atlas` without `--profile` and `--budget` exits 2 with
"gigasplat run: --backend atlas needs --profile and --budget"; a scene YAML cannot select Atlas at all.

### Export and preview with the result

```
$ gigasplat export work/egypt-canal/hero-boat --to spz                       # 1.0 s
work\egypt-canal\hero-boat\export\hero-boat.spz: 1.5 MB

$ gigasplat export work/egypt-canal/hero-boat --to sog                       # 2.5 s, needs npm ci
work\egypt-canal\hero-boat\export\hero-boat.sog: 0.7 MB

$ gigasplat preview work/egypt-canal/hero-boat                               # 4.8 s
work\egypt-canal\hero-boat\preview.blend: L0 200,000 splats, 55,019 samples (target GSD 2.1-50.0 mm, 1,932 uncovered), cameras L0 14, L1 149, L2 122, L3 36, L4 5; master 913,438 splats in 15 tiles; Blender 5.3.1 4.0 s
…
```

After the run the L0 is the reconstructed one (200,000 mock splats) instead of the synthetic canal. `--frame blender`
writes Z-up files for Blender. `--to rad` needs Spark `build-lod`, built from source as described in
`tools/spark-build-lod.pin.json`; without it the command prints "skipped" and exits 3. Missing tools are never
installed automatically.

### MCP server

`.mcp.json` registers `gigasplat mcp` (stdio). Checked with an MCP client (the `mcp` Python SDK) that starts
`gigasplat mcp` as a child process, as an agent app does:

```
tools (8): estimate, plan, run, status, journal, preview, depth, export  [1.2 s]
estimate is_error=False
Field-only estimate: drone (preset drone-flight, display quest3, alpha 0.00070 rad/px, G_min 10 mm)
…
run atlas is_error=True: Error executing tool run: MCP refuses backend 'atlas': only mock or local here. Paid Atlas runs are CLI-only: gigasplat run <scene> --backend atlas --profile <name> --budget <credits> (D19)
```

Each tool runs the CLI command of the same name in-process and returns its text; a non-zero exit comes back as an
error result starting with `exit <code>`. Tools run one at a time. `doctor` and `mcp` are CLI only.

### Connection and key check (free)

`gigasplat doctor` sends GET requests only (its client refuses any other method, so it cannot start a paid task):
`GET /health` without a key, then, if you have a profile, one free authenticated read `GET /operations?pageSize=1`
(experiment E0). The key is never printed. Run on the laptop without a key, 2026-12-20 (exit 3 = auth skipped):

```
gigasplat doctor: https://api.atlas.worldlabs.ai/api/v2 (GET only, free)
health: GET /health -> 200 (0.6 s)
auth: skipped: no profile in ~/.gigasplat/profiles.toml
outcome: no key, endpoints reachable
next step: put ONE paid World Labs key in your own profile file ~/.gigasplat/profiles.toml (outside any repo):
    [profiles.main]
    key_env = "WLT_API_KEY"      # the key itself stays in your environment, not in the file
    access_tier = "paid"
    default = true
  set WLT_API_KEY in your shell to that key, then run E0 (free: GET only, no credits):
    python -X utf8 -m gigasplat doctor --profile main
```

Other outcomes print their own single next step: `ok` (exit 0), `no network`, `401` (key refused),
`403 REGION_NOT_DECLARED` (an account admin picks the data region in the World Labs web app), exit 1 each.

### Tests

```
python -X utf8 -m pytest -q              # offline; the network is blocked in every test
python -X utf8 -m pytest -q -m slow      # full-canal plans and the full mock run, several minutes
```
