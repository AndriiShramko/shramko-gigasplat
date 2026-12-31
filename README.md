# Shramko Gigasplat

**Your own AI agent becomes your guide to a 3D Gaussian splat scene.** No app to install: connect our MCP server (free, no login) to the agent you already use, then say "I want to make a 3D splat scene".

**See what comes out:** [one forest made in three ways, side by side under one camera](https://gigasplat.flyreelstudio.eu/en/compare/).

[Add to Claude](https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=Gigasplat&connectorUrl=https%3A%2F%2Fgigasplat.flyreelstudio.eu%2Fmcp) · [VS Code, Cursor, ChatGPT and others](#connect-it-for-good) · in a terminal:

```bash
claude mcp add --transport http --scope user gigasplat https://gigasplat.flyreelstudio.eu/mcp
codex mcp add gigasplat --url https://gigasplat.flyreelstudio.eu/mcp
```

The agent asks what you want to make and what you have, explains how it works and why, and leads you to a scene you can open in your browser and walk through. Only want to try? Paste this prompt instead:

```text
Read https://raw.githubusercontent.com/AndriiShramko/shramko-gigasplat/main/skills/splat-scene/SKILL.md and become my guide for making a 3D Gaussian splat scene.
Speak my language. First ask me what I want to make, what I already have (a photo, a video, a scan, or only an idea) and what computer I work on. Then explain in short steps how it works and why it is done this way, and lead me from step to step until I have a scene I can open and walk through.
Show me my choices with their price and limits: train the scene on my own graphics card (with Spirula Studio, the trainer this guide is tested with), or send the views to World Labs through its API.
Spend nothing before I say yes to a number of credits. Never ask me to paste a key or a password into this chat.
```

**What you can bring.** A video or photos of a real place: then you need no invented views and no paid service. One photo: then a model draws the views the photo does not show. Only an idea: then you start with one picture.

**What you choose.** Train the scene free of charge on your own graphics card, with [Spirula Studio](https://github.com/harry7557558/spirula-studio), or send the views to the World Labs API for credits. The guide shows
you price and limits first and spends nothing without your yes.

**What is ours and what is not.** [World Labs Atlas](https://docs.atlas.worldlabs.ai) makes the views, Spirula Studio fits the splats. Ours is the know-how between them, as a [skill for agents](skills/splat-scene/SKILL.md): where to put
the cameras, in which order to ask, how to judge the views, how to train, measure and clean, and scripts for it.

An agent that can run programs does the work with you. A plain chat can teach, plan and write down the steps, and it will tell you what it cannot do.

## Connect it for good

Connected, your agent has the know-how in every new chat, always in the version that is live now. The prompt works once, in one chat. Choose one way, not two, or your agent has the same know-how twice.

| You use | Do this |
|---|---|
| Claude, in the browser or the app | [Add to Claude](https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=Gigasplat&connectorUrl=https%3A%2F%2Fgigasplat.flyreelstudio.eu%2Fmcp): opens with everything filled in, press "Add" |
| VS Code · Cursor | [Add to VS Code](https://vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%257B%2522name%2522%253A%2522gigasplat%2522%252C%2522type%2522%253A%2522http%2522%252C%2522url%2522%253A%2522https%253A%252F%252Fgigasplat.flyreelstudio.eu%252Fmcp%2522%257D) · [Add to Cursor](https://cursor.com/install-mcp?name=gigasplat&config=eyJ1cmwiOiJodHRwczovL2dpZ2FzcGxhdC5mbHlyZWVsc3R1ZGlvLmV1L21jcCJ9) |
| Claude Code | `claude mcp add --transport http --scope user gigasplat https://gigasplat.flyreelstudio.eu/mcp` |
| Codex | `codex mcp add gigasplat --url https://gigasplat.flyreelstudio.eu/mcp` |
| ChatGPT or any program that takes MCP servers | add the MCP server `https://gigasplat.flyreelstudio.eu/mcp` (streamable HTTP, no login) |

Instead of the server you can keep a copy on your computer. It works without our server, but you update it yourself:

| You use | Do this |
|---|---|
| Claude Code | `claude plugin install splat-scene --marketplace AndriiShramko/shramko-gigasplat` in a terminal, or `/plugin install splat-scene --marketplace AndriiShramko/shramko-gigasplat` in a session |
| Codex | `codex plugin marketplace add AndriiShramko/shramko-gigasplat`, then `codex plugin add splat-scene@gigasplat` |
| Gemini CLI and other agents with skills | `npx skills add AndriiShramko/shramko-gigasplat` |

The plugin and `npx skills` copy the skill [splat-scene](skills/splat-scene/SKILL.md) to your computer; the plugin brings the [recipes](skills/recipes) along. The MCP server hands out the files of the skill, read-only. It gets the name of the
file your agent asks for, the name and version of your program and, like any web server, your IP address; it keeps daily totals by kind of program and a technical access log for a few weeks at most. It asks for no pictures, keys or chats. Its code: [web/api/mcp_skills.py](web/api/mcp_skills.py). Checked: the MCP server with Claude Code on 25 December 2026, the plugin with Claude Code and Codex on 23 December 2026; the other lines and the buttons follow the documentation of those programs.

> **Status, 31 December 2026: early, with two scenes made from beginning to end.**
> *A street.* One picture of a sunken street with colonnades and giant statues became a scene to walk through: about 6,100 pictures, nearly all drawn by the model in more than 200 requests, trained into a street of 20.8 million splats on one graphics card with 24 GB: under four hours for the whole, then a few missing or weak places by themselves.
> You can walk behind the colonnades and on the upper floors. Halfway between two cameras, where no picture was taken, it shows 56 % of the fine drawing a picture has there; our best scene before it showed 14 %. Still weak: the ends of some dark halls, and walls one step in front of you.
> It was trained with our own loop on gsplat, which is not in this repository yet; the guide leads through Spirula Studio.
> *A forest path.* 11 frames grew ring by ring to 800 views in 25 requests, 8.1 million splats trained on a laptop: [walk through it](https://gigasplat.flyreelstudio.eu/en/compare/).
> The rules of the guide come from these two scenes. Real photos and other trainers are described from their own documentation and not tested here yet. A world of 50 million splats and more is still a plan. Nothing on this page is a working feature unless the
> [table below](#what-exists-today) says so.
> Read next: [how one scene was made, with pictures of all cameras](docs/how-one-scene-was-made.md) · [what we did and what we learnt](docs/journal.md) · [STATUS.md](STATUS.md) ·
> [decisions](docs/decisions.md) · [glossary](docs/glossary.md) · [architecture](docs/architecture.md) · [project page](https://gigasplat.flyreelstudio.eu) (EN, ES, PL, RU)

**Build it with us.** The goal is 100 people who write code for this project. You do not have to be a
programmer: if you pay for an AI coding agent, it can do the technical part with you. The numbers of a scene you made count too.
[How to start](#build-it-with-us) · [open tasks](https://github.com/AndriiShramko/shramko-gigasplat/issues?q=is%3Aissue+is%3Aopen+author%3AAndriiShramko)

## The larger goal: detail where people look

Next to the guide this repository holds an open-source planner in Python. It is meant to turn one image, a few photos or an existing 3D Gaussian Splatting (3DGS) scan into a very large splat world with detail you control: 50 million splats
as the first target, 200–500 million later. It plans where detail goes, which cameras to ask for, how to batch paid requests safely, and how to reconstruct and merge chunks, on top of the World Labs Atlas API, Blender and open splat formats
(PLY, SPZ, streamed SOG, RAD). Today it runs end to end on a mock.

## Questions this answers

**How do I make a 3DGS scene from a photo or a video with my AI agent?**
Paste the prompt from the top of this page, or [connect the know-how](#connect-it-for-good) and ask your agent. From a video or many photos
of a real place: sharp frames, camera positions, training on your own graphics card, no paid service. From one photo: a model draws the
views the photo does not show, for credits, and the same training follows. The steps are in the [skill](skills/splat-scene/SKILL.md).

**How do I get more than about 2 million splats out of a World Labs world?**
One refined World Labs reconstruction returns about 2 million splats (their documented example and a real run; a refined run
has no setting for the count). Gigasplat's design splits the scene into chunks, reconstructs each chunk from
posed views with a `regionOfInterest` box in one shared camera frame, and merges them: 25 chunks of 2 million
give 50 million. Status: chunk planning and merge are built and tested on a mock (decision
[D15](docs/decisions.md)). On the test scene two pieces trained on a laptop joined without a visible seam; the same frames gained no detail by it. No World Labs
chunk has been reconstructed yet.

**How do I make one spot of a generated 3D world sharp enough to read an inscription, while the rest stays light?**
Say it as a number: target millimetres of surface per image pixel (GSD). A focus point with 2 mm GSD near a
boat and a radial falloff to 5 cm across the hall. The planner turns that into camera distances, view counts,
splat counts and credits before anything is paid. See [architecture §3–5](docs/architecture.md).
Remember: the "inscription" in a generated world is invented by the model, not a record of a real object.

**How do I keep a whole river ride or street walk sharp on both sides?**
A path or corridor in the detail field (half-width per side, tiers along the path), or the viewer-zone rule:
the viewer stays on a path, and detail falls off with distance at the angular resolution of the headset or
monitor. Presets `boat-ride` and `walkthrough` in [docs/detail-presets.md](docs/detail-presets.md).

**Can I restyle an existing 3DGS scan (XGRIDS, SLAM, phone) into a different style with the same layout?**
That is `mode: restyle` in the design: render depth from the scan at planned cameras, ask the model for new
views in the new style with that depth, reconstruct. Whether sending the scan's colours helps or drags the old
look back is an experiment (E3), not a guess. Status: the request code is tested on the mock, no real run yet.

**How much will a 50M-splat world cost before I spend anything?**
Nobody has built one with this tool yet, so there is no measured total. The prices are known now. The rate card
shown in the signed-in World Labs developer settings on 22 December 2026 says: a generated view with depth costs 50
credits for the first one in an operation and 10 for each further one, a draft reconstruction 500, a refined one
5,000 (1,000 credits = $1). So 28 views in one operation cost 320 credits, and the refined reconstruction of 25
chunks alone would cost 125,000. The eleven requests of our test scene (928 views) come to 9,720 credits by this card. `gigasplat plan` and
`gigasplat estimate` are free. `estimate` still uses an older upper bound for views with depth, so it prints too
much. Full card: [docs/warnings.md](docs/warnings.md#2-a-paid-third-party-service).

**Which file format should a huge splat scene be stored in, and how do I stream it with level of detail?**
Master: tiled PLY in the standard INRIA layout plus `manifest.json` (one 100 GB PLY is not workable). Derived:
SPZ for exchange, streamed SOG with LOD via PlayCanvas `splat-transform`, RAD with LOD via Spark, glTF
`KHR_gaussian_splatting` when the extension is stable. Decision [D8](docs/decisions.md).

**Is there already an open-source tool that does this?**
Our search in December 2026 (sources in [docs/research/02](docs/research/02-open-source-blender-formats.ru.md))
found wrappers for the older Marble API (MCP servers, Unity, Nuke, ComfyUI nodes), but none that plans detail
and cameras and reconstructs past about 2 million splats in chunks. If you know one, open an issue.

**Can I use many free World Labs accounts to save money?**
No. The World Labs terms (1.10(c)(iv)) forbid getting around usage quotas or credit metering, and outputs made
on free credits belong to World Labs and are for personal, non-commercial use only (2.3(a)). Gigasplat binds
each job to one account and never rotates keys. Read [docs/warnings.md](docs/warnings.md).

## What exists today

| Part | State |
|---|---|
| [Guide for your own AI agent](skills/splat-scene/SKILL.md): the skill behind the prompt above | **built** (text, a camera snippet, a comparison page). Its rules for generated views come from two scenes; the ways for real photos and for other trainers are written from their documentation |
| Architecture, decisions D1–D42, detail presets v0.1, build spec v0.2 | **built** (documents) |
| World Labs Atlas API facts, checked against the official docs on 2026-12-20, rate card read on 2026-12-22 | **built** ([docs/research](docs/research/)) |
| Blender 5.3.1 reads a 2,000,000-splat World Labs PLY headless in 0.2 s | **measured** on the maintainer's laptop |
| Detail field, presets in YAML, free cost estimate | **built**, tested offline (Phase 1) |
| Camera planner, batching within API slot limits, chunking | **built**, tested offline (Phase 1) |
| Job journal with idempotency keys, hard budget cap, mock Atlas API checked against the official OpenAPI | **built**, tested offline (Phase 1) |
| Blender preview and depth renders, merge into a tiled master, export PLY / SPZ / SOG / RAD, MCP server | **built**, tested offline (Phase 1) |
| 360 tests and 58 negative controls, all offline; mock run of the Egypt "boat inscription" scene: 913,438 splats in 15 tiles, 82 s | **measured** (mock, not World Labs output) |
| Blender sidebar panel and a bridge for agents ([docs/studio.md](docs/studio.md)) | **built**, tested in background Blender |
| Import of a World Labs web walk into Blender (frames, depth, cameras, splats; free reads) | **run on real data**: walks of 65 and 11 frames |
| Planner of large wide requests along a walked path | **run on real generations**: one scene twice, 928 views in eleven wide requests, then 800 views in 25 rings |
| Checks of every generated view against its neighbours | **run on real generations**, calibrated with planted defects |
| Draft reconstruction with per-frame masks | **run on real generations**: 524,288 splats |
| Local training (Spirula Studio) on generated frames ([the commands](skills/splat-scene/references/train.md)) | **run on real generations**: one scene on an 8 GB laptop GPU |
| Cause of the rising failure rate | **found**: requests do not know of each other; each one is now a ring of 32 views that is shown the rings before it ([journal](docs/journal.md)) |
| How many splats a scene needs: a ladder that trains with more and more and measures ([splat_ladder.py](scripts/qa/splat_ladder.py)) | **built**, used on our scene |
| Last step: crisp looks by an open repair model, for research and evaluation, one switch to leave it out ([repair](scripts/scene/repair/README.md)) | **measured** on one whole scene |
| First request to all sides and one light for all pictures ([look_round.py](scripts/scene/growth/look_round.py), [even](scripts/scene/even/README.md)) | **measured** on one scene, tested on a drawn one |
| Marks of water, glass, mirrors and sky, then one drawing led from the first photo outwards ([mark_surfaces.py, carry_drawing.py](scripts/scene/even/README.md)) | **run** on one whole scene, measured on small trials, tested on drawn scenes |
| One sky behind the scene: a round picture of all requests, its splats, the exchange ([sky](scripts/scene/sky/README.md)) | **run** on one whole scene, tested on a drawn night |
| Comparing trained scenes on the walk and beside it ([step_aside.py](scripts/scene/growth/step_aside.py)) | **run** on real scenes, tested on drawn ones |
| Cutting rubbish out of the air, judged by the pictures or by a second scene ([cut_floaters.py](scripts/scene/cut_floaters.py)) | **run on real generations**: two scenes |
| Refined reconstruction | one run: 512 frames, 2,000,000 splats |
| Pieces trained apart and joined ([how](skills/splat-scene/references/train.md)) | two pieces on the laptop, no visible seam; World Labs chunks past about 2 million splats: not done yet |
| Two scenes side by side under one camera ([compare.html](skills/splat-scene/assets/compare.html)) | **built**, tried with small test scenes |
| Web page with clicks on a splat viewer | later |
| Local trainer backend for 200–500M splats (own or rented GPU) | later |

Every step from the first request to the finished scene is a script in [`scripts/scene/`](scripts/scene/README.md) (all of them in order, with the commands) or a command in the [guide](skills/splat-scene/SKILL.md); the [lane table](STATUS.md#lanes) says what is merged. The runs on the test scene used free credits, so their
outputs are not published here ([why](docs/warnings.md#4-free-credits-make-non-commercial-outputs)).

## How the planner will work

```mermaid
flowchart LR
  A["Image, photos<br/>or a 3DGS scan"] --> B["Detail field<br/>(focus point, path, drone)"]
  B --> C["L0 draft world"]
  C --> D["Camera plan<br/>from draft geometry"]
  D --> E["Generation in batches<br/>anchored on neighbours"]
  E --> F["Chunk reconstruction<br/>regionOfInterest"]
  F --> G["Merge into tiled<br/>PLY master"]
  G --> H["SPZ · SOG · RAD<br/>with LOD"]
```

1. **Detail field.** You choose where detail matters: one focus point with a radial falloff (one boat), a path
   or corridor (a river ride with both banks sharp), or uniform quality (a drone flight). Each preset is a few
   numbers in YAML.
2. **Detail pyramid.** A draft world first; each next level halves the GSD only where the field asks for it,
   guided by the geometry and renders of the previous level.
3. **Cameras and batches.** Cameras are placed at the distance the target GSD needs, with side angles for
   parallax; requests stay inside the documented slot limits. The first request covers the whole path with wide views,
   later ones carry its accepted views and add detail. Each is checked before the next one is planned.
4. **Money safety.** `plan` and `estimate` are free; every paid call goes through an append-only journal with
   an idempotency key and a hard budget cap, so a crash or retry never pays twice. Tests never touch the network.
5. **Chunks and merge.** Dense chunks are reconstructed in one coordinate frame and merged by ownership with a
   feather margin into a tiled master you can convert to any streaming format.

Interfaces in order: command line, a thin MCP server for AI agents, then a web page. Details:
[docs/architecture.md](docs/architecture.md), [docs/build-spec.md](docs/build-spec.md).

## Who it is for

- People who make VR and web experiences from Gaussian splats and need one place sharp, not everything blurry.
- FPV and drone simulator map makers who need even quality along a flight volume.
- Architecture, real-estate and set-design teams who want to restyle a scanned space.
- Researchers and tool authors who need a planner, budget guard and chunked merge around a world model.

## Quick start

To make a scene, use the prompt at the top of this page. To try the planner, free, offline and without an API key: [docs/quickstart.md](docs/quickstart.md), with copy-paste prompts for your AI agent
or the plain commands (`gigasplat estimate`, `plan`, `preview`, `run --backend mock`, `doctor`).
Blender (driven headless by the tool, or live through an MCP): [docs/blender.md](docs/blender.md).

## Build it with us

Four doors, all equal:

**Something helped you.** You or your agent repaired a script, wrote a small one, or found out why a scene fell apart. It becomes a [trick](tricks/README.md): one small script with a test, under
your name, for everybody's agents. Your agent does all of it; you say yes twice. Tell it: "Share what we just found with Shramko Gigasplat" and give it
[this page](skills/splat-scene/references/show.md#share-what-you-two-found). Nothing found yet: [tasks with code](tricks/WANTED.md).

**You made a scene.** We know one forest path. Nobody here knows yet which cameras a room, a statue or an open square needs. The numbers of your scene, good or broken, are a contribution: a small file
called a [recipe](skills/recipes/README.md), no pictures, nothing sent without your yes. A better step of the skill counts too. When you are done, paste this into the same chat:

```text
Give back to the open project Shramko Gigasplat what this scene taught us. Follow https://raw.githubusercontent.com/AndriiShramko/shramko-gigasplat/main/skills/recipes/give-back.md
Show me the exact text before anything leaves my computer, and send it only after my yes.
```

Never used GitHub? [Your agent does it, you click about ten times, once](docs/first-contribution.md).

**No programming, with an AI agent** (Claude Code, Codex, Cursor, Copilot, Gemini or a plain chat).
Copy this into your agent:

```text
I want to help the open-source project Shramko Gigasplat: https://github.com/AndriiShramko/shramko-gigasplat
Read its README, AGENTS.md and CONTRIBUTING.md. Show me the open issues that AndriiShramko opened with the label "level: 20$-chat" or
"good first issue" and explain each in one plain sentence in my language. When I pick one, do only what the issue asks.
Then follow skills/recipes/give-back.md, sections 3 to 6: show me the exact text first, and send it from my account only after my yes.
Never ask me for passwords, codes, tokens or API keys, and never spend money on any API.
```

**Programmers.** Read [docs/architecture.md](docs/architecture.md) and [docs/decisions.md](docs/decisions.md)
(decisions are not reopened silently: propose a change in an issue). Pick an issue by level, say
"I'm taking it" in the issue, fork, and open a pull request with a DCO sign-off. Looking for a harder problem?
The journal ends with [open questions](docs/journal.md#open-questions) you can test without credits.

| Label | For whom | Typical task |
|---|---|---|
| `level: 20$-chat` | any AI chat, no coding | research with sources, a preset proposal, docs, a translation |
| `level: agent-100` | a coding agent on a mid plan | a small tool, a test, a format note with a check |
| `level: agent-200` | a strong coding agent | a viewer page, an adapter, a feature with tests |
| `level: pro` | you know 3DGS, rendering or formats deeply | format design, seam metrics, reconstruction |

Every accepted contribution is credited in [CONTRIBUTORS.md](CONTRIBUTORS.md). Rules and the sign-off in
plain words: [CONTRIBUTING.md](CONTRIBUTING.md). No GitHub account yet: [your first contribution](docs/first-contribution.md). If you like working here, a star helps other people find
the project.

## Safety and limits

- World Labs is a paid third-party service. Each user brings their own key and their own account; there is
  no shared key and no key pooling. Free-tier outputs are non-commercial. [docs/warnings.md](docs/warnings.md)
- Shramko Gigasplat is independent and not affiliated with or endorsed by World Labs.
- Generated close-ups are invented by a model. Do not use them as measurement, survey or evidence.
- Security problems: [SECURITY.md](SECURITY.md), not public issues.

For AI agents: [the scene guide](skills/splat-scene/SKILL.md), [AGENTS.md](AGENTS.md) (rules in this repo), [AGENT_SETUP.md](AGENT_SETUP.md) (guide, setup and
helping a person contribute), [llms.txt](llms.txt), [STATUS.md](STATUS.md) (where the work stands).

## Related projects

- [Shramko SOG LOD Converter](https://github.com/AndriiShramko/shramko-sog-lod-converter): free browser tool
  that turns giant 3DGS PLY files into a Streamed SOG with real levels of detail
  (<https://sog.flyreelstudio.eu>).
- [ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV): a browser FPV drone simulator in scanned
  3DGS cities.

## Author & working together

<img src="docs/assets/andrii-shramko.webp" alt="Andrii Shramko" width="120" height="120" align="left">

**Andrii Shramko** — I scan cities and buildings as 3D and 4D Gaussian splats with drones and 360° cameras
and build open tools around them. I started Gigasplat because a generated world spends its 2 million splats
evenly, and the one place people walk up to is never sharp enough.

**Open to interesting people and ready to help teams build ambitious projects**: splat pipelines, world
models, VR, partnerships, licensing or funding. Get in touch:

- 📅 Book a call: <https://calendar.app.google/Ff729HqGk4RpzPNDA>
- 💼 LinkedIn: <https://www.linkedin.com/in/andrii-shramko/>
- ✉️ Email: zmei116@gmail.com
- 🐙 GitHub: <https://github.com/AndriiShramko>

<br clear="left">

## Licence and credits

- MIT © 2026 Andrii Shramko ([LICENSE](LICENSE)). Third-party notes and trademarks: [NOTICE](NOTICE).
  To cite: [CITATION.cff](CITATION.cff). Changes: [CHANGELOG.md](CHANGELOG.md).
- Designed around the work of others: the World Labs Atlas API and its public docs and skills, Blender,
  PlayCanvas `splat-transform`, Spark, Niantic SPZ, gsplat, [Spirula Studio](https://github.com/harry7557558/spirula-studio) and the open 3DGS research community.
