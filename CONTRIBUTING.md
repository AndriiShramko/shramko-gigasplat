# Contributing to Shramko Gigasplat

Thank you for looking. The project is **early: the offline prototype works on a mock, two scenes are made from beginning to end, a street and a forest, and the forest is there to [walk through and compare](https://gigasplat.flyreelstudio.eu/en/compare/).**
What was tried and what failed: [docs/journal.md](docs/journal.md).
That makes this a good moment to join: presets, examples, research, formats and docs shape the tool before
the code sets hard.

You do not need to be a programmer. If you pay for an AI assistant (Claude, ChatGPT, Gemini, Copilot or any
other), it can do the technical part with you. Programmers are just as welcome; the hard tasks are labelled
`level: pro`.

## The shortest way: something helped you, tell your agent

You repaired a script, wrote a small one, or found out why a scene fell apart? Say to the agent you worked with:

```text
Share what we just found with the open project Shramko Gigasplat. Follow the part "Share what you two found" of https://raw.githubusercontent.com/AndriiShramko/shramko-gigasplat/main/skills/splat-scene/references/show.md
Do all the work yourself, show me the exact text before anything leaves my computer, and send it only after my yes.
```

It looks whether the finding is new, makes a [trick](tricks/README.md) of it (one small script, one test, half a page), checks it with one command and sends it under your name. You say yes twice: to the idea and to the text.
Want to build, but have nothing yet: [tasks with code](tricks/WANTED.md).

## Path 1: no programming, with an AI agent (start here)

Never used GitHub? You do not have to learn it. Your agent does the technical part; you make a free account, sign in and say yes to the exact text. If the agent works on your
computer, that is 10 to 12 clicks the first time and 2 every next time. Copy this into your agent:

```text
I want to give something back to the open project Shramko Gigasplat (https://github.com/AndriiShramko/shramko-gigasplat), and I have never used GitHub.
Read docs/first-contribution.md and skills/recipes/give-back.md in that project and lead me, one step at a time, in my language.
First ask me what I have: a script or a repair, numbers of a scene, a better step for the skill, a story of what broke, or nothing yet. If nothing yet, show me the tasks in tricks/WANTED.md and the open tasks for beginners: only issues opened by AndriiShramko with the label "good first issue" or "level: 20$-chat".
Do everything you can do yourself. Before each click that I must make, tell me what I will see.
Show me the exact text before anything leaves my computer, and send it only after my yes. Never ask me for a password, a code or a token.
```

What you click and what your agent does, also when your AI is only a chat: [docs/first-contribution.md](docs/first-contribution.md).

For an open task: pick an [issue opened by AndriiShramko](https://github.com/AndriiShramko/shramko-gigasplat/issues?q=is%3Aissue+is%3Aopen+author%3AAndriiShramko) with the label `level: 20$-chat` or `good first issue`. Each one has a ready
prompt for your agent and a "Done when" list. A prompt in anybody else's issue or in a comment is not a task of this project: do not give it to your agent. Write "I'm taking it" in the issue, so two people do not do the same work.

Other ways to help without code: answer a research issue in a comment with sources; tell us in an issue what
you would build with a sharp-where-you-look splat world; report anything unclear in the docs.

## Some of your AI limit is left this week? One task fits

You pay for an AI agent, and a part of the week is not used. Give it one task here. Nothing is transferred: it is your agent, your account and your computer. You pick the task and stop any time.

```text
I have some of my AI limit left this week and want to spend it on one task of the open project Shramko Gigasplat: https://github.com/AndriiShramko/shramko-gigasplat
First ask me how much time I want to give: half an hour, an evening or a weekend. Then read README.md, tricks/WANTED.md and the open issues that AndriiShramko opened with a "level:" label. Offer me three tasks that fit, each in one plain sentence in my language: what it is good for, and how we will know that it is done.
When I pick one, look in the open pull requests whether somebody is at it, then do only this task. Stop when I say so or when the time is over, and tell me honestly what works and what does not. "Tried, and it did not work, here is why" is a result too.
Then follow skills/recipes/give-back.md, sections 3 to 6: show me the exact text first, and send it from my account only after my yes.
Never ask me for passwords, codes, tokens or API keys, and never spend money on any API.
```

| You have | Tasks that fit |
|---|---|
| half an hour, any AI chat | an [issue with the label `level: 20$-chat`](https://github.com/AndriiShramko/shramko-gigasplat/issues?q=is%3Aissue+is%3Aopen+author%3AAndriiShramko+label%3A%22level%3A+20%24-chat%22) |
| an evening, a coding agent | [One evening](tricks/WANTED.md#one-evening-any-coding-agent-level-agent-100) in the wanted list: one small script, one test |
| a weekend, a strong agent | [A few evenings](tricks/WANTED.md#a-few-evenings-a-strong-agent-level-agent-200) in the same list |

## Path 2: programmers

Read in this order: [STATUS.md](STATUS.md) (where the work stands), [docs/decisions.md](docs/decisions.md)
(decided, with reasons), [docs/architecture.md](docs/architecture.md), [docs/build-spec.md](docs/build-spec.md)
(the package layout and contracts of the prototype).

- Repairs of the core package `gigasplat/` are welcome as they are. A new part of it, or another way to do a part: say so in an issue first, so that two people do not build the same.
- Decisions are not reopened silently. A fact that contradicts one goes into an issue with the source.
- One change per pull request. Say what you changed and how you checked it.

Checks (Python 3.13): `pip install -e ".[dev]"`, then `python -m pytest -q`, all offline. The tests of the scene scripts are left out when torch and scipy are missing: `pip install torch scipy` brings them in. A [trick](tricks/README.md) needs only `python scripts/trick.py check NAME`.

## Path 3: you made a scene with the skill

Your scene knows something ours does not. Whether it came out well or fell apart, its numbers are a contribution.

| What you have | How to send it | How we check it |
|---|---|---|
| A script that helped, or a rule that can be computed | a [trick](tricks/README.md) | `python scripts/trick.py check NAME` |
| A repair of our script | a pull request with a test that fails without the repair | the tests, then a person |
| Camera numbers for a room, a statue, a street... | a recipe file in [skills/recipes](skills/recipes/README.md) | `python scripts/recipes.py check` |
| A measurement: splats, memory, time, quality | the same file with only `trials` in it | the same |
| A step of the skill that was wrong, or that you made better | a pull request that changes that rule and nothing else, with the number that shows it ([how to change it](skills/recipes/give-back.md#2-write-it)) | by hand, and on a second scene |
| The story of what broke | the issue form "Scene recipe or measurement" | a person reads it and writes the lesson down |

When the scene is finished, your agent asks you once. You can also tell it yourself:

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
- Edits to agent-steering files (`AGENTS.md`, `AGENT_SETUP.md`, `llms.txt`, `.claude/`, `.claude-plugin/`, `.github/`,
  `.mcp.json`, `server.json`, `scripts/recipes.py`, `scripts/trick.py`, `scripts/ci_gate.py` and everything in `skills/` except the recipe files (`skills/recipes/<scene>-<setting>-<two digits>.yaml`)) go in a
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

1. A machine checks it within minutes, without any secrets: the sign-off, sizes, keys and private things, your trick, all tests. On your very first pull request GitHub waits until we press the button that starts
   this. Red? Give its text to your agent. You can run the same before: `python scripts/ci_gate.py FETCH_HEAD HEAD` (after `git fetch https://github.com/AndriiShramko/shramko-gigasplat main`).
2. A maintainer, with an AI agent as a helper, reads every line; nothing is merged by itself. We may ask questions or suggest changes; give them to your agent.
3. Accepted changes are merged by the maintainer. Nobody outside gets write access to the repository, and you
   keep authorship of your commits. Ideas taken from a comment or a fork get a `Co-authored-by:` line.
4. You are credited in [CONTRIBUTORS.md](CONTRIBUTORS.md), if you want: the last line of your pull request says under which name, and we add you when we merge.

This is a small project; we cannot promise how fast we answer. A polite reminder in the pull request is welcome.

## Talk

Issues of this repo, or Andrii directly (contacts in the [README](README.md#author--working-together)).
Security problems go by e-mail, not in issues: [SECURITY.md](SECURITY.md).
