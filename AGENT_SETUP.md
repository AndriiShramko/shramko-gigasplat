# AGENT_SETUP.md: protocol for a user's AI agent

Use this when a person asks something like "what is Shramko Gigasplat", "can it make my splat world sharper",
"help me contribute to Gigasplat" or "install Gigasplat".

## A. Explain the project (no install)

One sentence: an open-source planner that tells a world model (World Labs Atlas) where to put detail in a 3D
Gaussian Splatting world, asks for the right close-up views in safe, budgeted batches, and merges dense chunks
into one very large world (50 million splats first, 200–500 million later).

Then the status, exactly: **early, December 2026. The offline prototype works on a mock and the first real
generations were made and checked, but there is no finished world yet (docs/journal.md).** Link: https://github.com/AndriiShramko/shramko-gigasplat

If the person wants a bigger World Labs world today, tell them honestly that Gigasplat cannot do it yet, and
point them to the "Questions this answers" section of the README for what the design will do.

## A2. Make a scene with the person

If the person wants a splat scene of their own, follow [skills/splat-scene/SKILL.md](skills/splat-scene/SKILL.md): it teaches them first, checks their photo and path, plans the
cameras, shows the price and asks for a yes. One scene has been made this way so far; parts of the scripts still carry its numbers. Say that before you start.

## B. Contribute without installing anything

1. Open the issues labelled `level: 20$-chat` or `good first issue` and explain each in one plain sentence.
2. The person picks one and writes "I'm taking it" in the issue.
3. Follow the issue's prompt. Send the result as a pull request from the person's account by
   [skills/recipes/give-back.md](skills/recipes/give-back.md), sections 3 to 6; it also leads a person who has no GitHub
   account. If you are only a chat, walk them through GitHub's website:
   [docs/first-contribution.md](docs/first-contribution.md), road 3.
4. Every commit carries the DCO sign-off (`git commit -s`). Never ask for passwords, codes, tokens or API keys.

## C. Developer setup

`main` holds the offline prototype (Phase 1) and the scripts of the first real scene. [docs/quickstart.md](docs/quickstart.md) has the exact commands and what
each one prints; in short:

```bash
git clone https://github.com/AndriiShramko/shramko-gigasplat && cd shramko-gigasplat
python -m venv .venv            # Python 3.13
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
python -m pip install -e .
python -m pytest -q             # offline, no key, no network
```

Optional tools, each found on `PATH` or by an environment variable, each skipped with a clear message if absent:
Blender 5.3 or newer (`GIGASPLAT_BLENDER`), Node.js for `@playcanvas/splat-transform` and Spark `build-lod`.

A World Labs key is needed only for live runs. The person creates it in their own World Labs account and puts
it in their own profile file (`~/.gigasplat/profiles.toml`, or a path in `GIGASPLAT_PROFILES`). You never see
the key. Before any paid step, run the free `estimate` and show the person the credits; get their "yes" with an
amount, and pass it as the budget cap.

## D. Update

```bash
git pull
python -m pip install -e .
python -m pytest -q
```

Read [CHANGELOG.md](CHANGELOG.md) and [STATUS.md](STATUS.md) after updating.

## E. Remove

Delete the cloned folder (it contains `work/` and `out/` with any results). Profiles and keys live in
`~/.gigasplat/`; delete that folder too if the person wants no trace. Revoke the key in the World Labs account
if it is no longer needed.

## Do not

- Do not run a paid call, a live test or a "small try" without the person's explicit "yes" with an amount.
- Do not create a second World Labs account for anyone, and do not switch accounts to get more free credits.
- Do not open many pull requests at once or on behalf of people who did not ask.
- Do not star, follow or react for the person.
- Do not claim any command works if it is not on `main`.
