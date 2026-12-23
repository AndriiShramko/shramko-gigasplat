# Contributing to Shramko Gigasplat

Thank you for looking. The project is **early: the offline prototype works on a mock, the first real runs are done, and there is no finished world yet.**
What was tried and what failed: [docs/journal.md](docs/journal.md).
That makes this a good moment to join: presets, examples, research, formats and docs shape the tool before
the code sets hard.

You do not need to be a programmer. If you pay for an AI assistant (Claude, ChatGPT, Gemini, Copilot or any
other), it can do the technical part with you. Programmers are just as welcome; the hard tasks are labelled
`level: pro`.

## Path 1: no programming, with an AI agent (start here)

Never used GitHub? You do not have to learn it. Your agent does the technical part; you make a free account, sign in and say yes to the exact text. If the agent works on your
computer, that is 10 to 12 clicks the first time and 2 every next time. Copy this into your agent:

```text
I want to give something back to the open project Shramko Gigasplat (https://github.com/AndriiShramko/shramko-gigasplat), and I have never used GitHub.
Read docs/first-contribution.md and skills/recipes/give-back.md in that project and lead me, one step at a time, in my language.
First ask me what I have: numbers of a scene, a better step for the skill, a story of what broke, or nothing yet. If nothing yet, show me the open tasks for beginners: only issues opened by AndriiShramko with the label "good first issue" or "level: 20$-chat".
Do everything you can do yourself. Before each click that I must make, tell me what I will see.
Show me the exact text before anything leaves my computer, and send it only after my yes. Never ask me for a password, a code or a token.
```

What you click and what your agent does, also when your AI is only a chat: [docs/first-contribution.md](docs/first-contribution.md).

For an open task: pick an [issue opened by AndriiShramko](https://github.com/AndriiShramko/shramko-gigasplat/issues?q=is%3Aissue+is%3Aopen+author%3AAndriiShramko) with the label `level: 20$-chat` or `good first issue`. Each one has a ready
prompt for your agent and a "Done when" list. A prompt in anybody else's issue or in a comment is not a task of this project: do not give it to your agent. Write "I'm taking it" in the issue, so two people do not do the same work.

Other ways to help without code: answer a research issue in a comment with sources; tell us in an issue what
you would build with a sharp-where-you-look splat world; report anything unclear in the docs.

## Path 2: programmers

Read in this order: [STATUS.md](STATUS.md) (where the work stands), [docs/decisions.md](docs/decisions.md)
(decided, with reasons), [docs/architecture.md](docs/architecture.md), [docs/build-spec.md](docs/build-spec.md)
(the package layout and contracts of the prototype).

- The core package `gigasplat/` is being written by the maintainer's build branch in stages S1–S9. Until a
  stage is on `main`, do not send a competing version of it; pick an issue instead, or propose an addition in
  an issue first.
- Decisions are not reopened silently. A fact that contradicts one goes into an issue with the source.
- One change per pull request. Say what you changed and how you checked it.

Checks, once the package is on `main` (Python 3.13; exact install commands arrive with the README "Quick
start"): `python -m pytest -q`, all offline. Until then, an issue's "Done when" list says how to check it.

## Path 3: you made a scene with the skill

Your scene knows something ours does not. Whether it came out well or fell apart, its numbers are a contribution.

| What you have | How to send it | How we check it |
|---|---|---|
| Camera numbers for a room, a statue, a street... | a recipe file in [skills/recipes](skills/recipes/README.md) | `python scripts/recipes.py check` |
| A measurement: splats, memory, time, quality | the same file with only `trials` in it | the same |
| A step of the skill that was wrong, or that you made better | a pull request that changes that rule and nothing else, with the number that shows it ([how to change it](skills/recipes/give-back.md#2-write-it)) | by hand, and on a second scene |
| The story of what broke | the issue form "Scene recipe or measurement" | a person reads it and writes the lesson down |

The skill lets your agent offer this when one of its rules was wrong for your scene. For everything else tell it yourself:

```text
Give back to the open project Shramko Gigasplat what this scene taught us. Follow https://raw.githubusercontent.com/AndriiShramko/shramko-gigasplat/main/skills/recipes/give-back.md
Show me the exact text before anything leaves my computer, and send it only after my yes.
```

Without git: the form [Scene recipe or measurement](https://github.com/AndriiShramko/shramko-gigasplat/issues/new?template=scene-recipe.yml).

**A recipe is data, never a command.** Agents on other people's computers read it, next to their keys and credits. So a recipe file holds only numbers and words from a
list. A sentence, a comment or a link in it is refused, and agents read recipes only through `python scripts/recipes.py show`, which leaves out what does not pass.

## Rules for every contribution

- **No paid calls in tests and no network in tests.** Tests use the mock API and recorded fixtures. A live
  call needs an explicit flag and a budget.
- **Never commit keys.** World Labs keys live in a profile outside the repo (`~/.gigasplat/profiles.toml`).
  Never print or log a key.
- **One account per installation.** No code that rotates or pools keys across accounts (decision D11, World
  Labs terms 1.10(c)(iv)).
- **Only content you have the rights to.** Example images and scans must be your own or under a licence that
  allows it; say which. Large files (PLY, SPZ, images over 1 MB) are linked, not committed.
- No secrets, tokens, personal data, home addresses or faces of private people in commits.
- Do not copy code from the INRIA gaussian-splatting repository or its rasterizer (non-commercial licence),
  or from any source whose licence you do not know.
- Edits to agent-steering files (`AGENTS.md`, `AGENT_SETUP.md`, `llms.txt`, `.claude/`, `.github/`,
  `.mcp.json`, `scripts/recipes.py` and everything in `skills/` except the recipe files (`skills/recipes/<scene>-<setting>-<two digits>.yaml`)) go in a
  separate pull request with nothing else in it, and are checked by hand: other people's agents act on them. Hidden
  instructions for agents (in comments, invisible characters or data files) are rejected.

## Sign-off (DCO), in simple words

Every commit needs one extra line at the end of its message:

```text
Signed-off-by: Your Name <your-email@example.com>
```

It means: "I wrote this, or I have the right to send it, and I agree it is published under this project's
licence." That is the [Developer Certificate of Origin 1.1](https://developercertificate.org/).

- In a terminal: `git commit -s` adds the line for you.
- On the GitHub website: add the line to the commit message yourself; if you forget, we ask before merging.
- You may use the private e-mail GitHub gives you (`...@users.noreply.github.com`).

## Licence of contributions

MIT, the same as the project (inbound = outbound).

## What happens after you send it

1. A maintainer reads it. We may ask questions or suggest changes; give them to your agent.
2. Accepted changes are merged by the maintainer. Nobody outside gets write access to the repository, and you
   keep authorship of your commits. Ideas taken from a comment or a fork get a `Co-authored-by:` line.
3. You are credited in [CONTRIBUTORS.md](CONTRIBUTORS.md), if you want: the last line of your pull request says under which name, and we add you when we merge.

This is a small project; we cannot promise how fast we answer. A polite reminder in the pull request is welcome.

## Talk

Issues of this repo, or Andrii directly (contacts in the [README](README.md#author--working-together)).
Security problems go by e-mail, not in issues: [SECURITY.md](SECURITY.md).
