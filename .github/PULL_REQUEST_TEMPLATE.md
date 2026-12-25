## What this changes

<!-- One or two sentences. One change per pull request. Link the issue: "Closes #N". -->

## Kind

- [ ] A trick (`tricks/NAME/`; output of `python scripts/trick.py check NAME` below)
- [ ] Docs, research, preset proposal, example or translation
- [ ] Scene recipe or measurement (`skills/recipes/<scene>-<setting>-<two digits>.yaml`; output of `python scripts/recipes.py check` below)
- [ ] Other code (with tests)
- [ ] Agent-steering files (`AGENTS.md`, `AGENT_SETUP.md`, `llms.txt`, `.claude/`, `.claude-plugin/`, `.github/`, `.mcp.json`, `server.json`, `scripts/recipes.py`, `scripts/trick.py`, `scripts/ci_gate.py`, `skills/` except the recipe files (`skills/recipes/<scene>-<setting>-<two digits>.yaml`)), alone in this pull request

## How I checked it

<!-- Paste the real output: `python scripts/trick.py check NAME` for a trick, `python -m pytest -q` for code, or what you checked for docs (links open, numbers have sources). -->

## Before you send

- [ ] Every commit has a `Signed-off-by:` line (`git commit -s`): I wrote this or have the right to send it under the MIT licence (DCO 1.1, https://developercertificate.org/).
- [ ] No API keys, tokens, passwords, signed download links, private scans, home addresses or faces of private people.
- [ ] No paid API call and no network in tests; nothing pools or rotates keys across accounts.
- [ ] No code copied from a source with an unknown or non-commercial licence (for example the INRIA gaussian-splatting rasterizer).
- [ ] Nothing here claims a feature works if it is not built and tested.
- [ ] The last line of this description says how to name me in `CONTRIBUTORS.md`, or that I do not want to be listed. The maintainer adds the line.

## AI agent used (optional)

<!-- Which agent and model helped. It does not change how we review; it helps us read the change. -->

First pull request? Welcome. If a check fails, give its output to your agent and ask it to fix it. See [CONTRIBUTING.md](../CONTRIBUTING.md).
