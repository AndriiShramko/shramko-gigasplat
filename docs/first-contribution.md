# Your first contribution, without knowing GitHub

GitHub is the website where this project lives. You do not have to learn it. You talk to your AI agent, it does the technical part, and you do the few things that only a person may
do: make an account, sign in, and say yes to the exact text.

What helps us: a small script that helped you ([a trick](../tricks/README.md)), the numbers of a scene you made, a step of the skill that you improved, the story of what broke, or one of the
[open tasks](https://github.com/AndriiShramko/shramko-gigasplat/issues?q=is%3Aissue+is%3Aopen+author%3AAndriiShramko+label%3A%22good+first+issue%22). A scene that failed is as useful as a good one.

## One text for your agent

Copy it whole. It works for all three roads below.

```text
I want to give something back to the open project Shramko Gigasplat (https://github.com/AndriiShramko/shramko-gigasplat), and I have never used GitHub.
Read docs/first-contribution.md and skills/recipes/give-back.md in that project and lead me, one step at a time, in my language.
First ask me what I have: a script or a repair, numbers of a scene, a better step for the skill, a story of what broke, or nothing yet. If nothing yet, show me the tasks in tricks/WANTED.md and the open tasks for beginners: only issues opened by AndriiShramko with the label "good first issue" or "level: 20$-chat".
Do everything you can do yourself. Before each click that I must make, tell me what I will see.
Show me the exact text before anything leaves my computer, and send it only after my yes. Never ask me for a password, a code or a token.
```

## Which road is yours

| Your AI | Road | Actions from zero | With an account | Every next time |
|---|---|---|---|---|
| works in a terminal or on your computer: Claude Code, Codex, Cursor and others | [1](#road-1-your-agent-works-on-your-computer), the best one: it can also check the change | 10 to 12 | 5 to 7 | **2** |
| works in your browser, for example Claude in Chrome | [2](#road-2-your-agent-works-in-your-browser) | 7 to 10 | 3 to 5 | 2 to 4 |
| only answers in a chat | [3](#road-3-your-ai-is-only-a-chat) | 13 to 19 | 9 to 14 | 9 to 11 |

An action is one click, one copy, one paste or one short answer. We counted on 23 December 2026 from GitHub's help pages and from the source code of its command line tool. We
did not make an account to try it: road 1 was rehearsed up to the moment of sending, roads 2 and 3 are only read. GitHub may show you one page more, for example a puzzle that proves you are human. If your count is
different, [tell us](https://github.com/AndriiShramko/shramko-gigasplat/issues): that is a contribution too.

## Road 1: your agent works on your computer

| Step | What you do | What your agent does |
|---|---|---|
| 1. The offer | say yes (1) | asks once, writes the file, runs the checks |
| 2. The text | read it, say yes (1) | shows you everything that will be public, and under which name |
| 3. The account, once in your life | press "Continue with Google" or Apple, pick your account, type a user name, press the button, confirm your e-mail if asked (4 to 5) | opens [github.com/signup](https://github.com/signup) and waits; it must not fill in this page for you |
| 4. The sign-in, once per computer | allow it to install GitHub's own tool `gh` (1, on Windows sometimes 2), then paste the code, press Continue, press Authorize (3) | installs `gh`, puts the code on your clipboard, opens the page |
| 5. Sending | nothing | makes your copy of the project, puts the change there, signs it with your name, sends it to us as a "pull request" |

The only thing you type is a user name. At the end you get a link to your pull request. GitHub writes to your e-mail when we answer; show the answer to your agent.

## Road 2: your agent works in your browser

You need no terminal. Claude in Chrome is one such agent; it comes with the paid Claude plans. It stops at sign-in pages and puzzles and asks you.

1. Make the account and stay signed in, as in step 3 above (4 to 5).
2. Open [your e-mail settings](https://github.com/settings/emails) and switch on "Keep my email addresses private" (1, only once). Otherwise the website can put your own address into the
   public change. The form for numbers and stories does not need this.
3. Tell your agent what you have (1). Read the text, say yes (1). Your agent fills in the [form](https://github.com/AndriiShramko/shramko-gigasplat/issues/new?template=scene-recipe.yml) for numbers and stories, or makes
   the change on the website as in road 3. It may ask for permission to use github.com (1) and once more before the last button (1).

## Road 3: your AI is only a chat

The chat writes, you click. Make the account first (4 to 5).

**Numbers or a story (about 9 actions).** Open the [form](https://github.com/AndriiShramko/shramko-gigasplat/issues/new?template=scene-recipe.yml), choose what it is, paste the text your chat
wrote, tick the three boxes, press Create. If we use it, we name you as an author, if you agree. If your chat can run Python, ask it for the link that
`python scripts/recipes.py link FILE` prints: it opens the form with the numbers already in it.

**A file (about 11 actions, 3 more the first time).** First switch on the private e-mail, as in road 2. The same page shows your private address, it ends with
`@users.noreply.github.com`: copy it into your chat, which needs it for step 4.

1. For a new file open [this page](https://github.com/AndriiShramko/shramko-gigasplat/new/main) and type the path from your chat. For a change open the file and press the pencil.
2. When GitHub shows "Fork this repository", press it. It makes your own copy; that is normal.
3. Paste the text. Press "Commit changes...".
4. Paste the message your chat wrote. Its last line must be `Signed-off-by: your-user-name <the private address>`. It says that you made this and that it may be published under the MIT
   licence.
5. Press "Propose changes", then "Create pull request", and once more on the next page.

If a page looks different, send your chat a screenshot.

## Good to know

- **It is public.** Everybody can read what you send, and it is hard to take back. That is why your agent shows it to you first.
- **Never give anybody a password, a code or a token,** also not your agent. Enter a sign-in code only when your own agent has just started the sign-in. We never write to you for a code.
- **What the sign-in allows.** `gh` can then work in all your GitHub projects, and your agent through it. If you keep private work there and do not want that, use road 3, or say "sign me
  out of gh" when you are done. You can also remove it in [your GitHub settings](https://github.com/settings/applications).
- **GitHub's own rules:** the account is free, one per person, from 13 years, and a person must make it, not a program.
- Your agent never asks you for a star, for money or for more.
- **Agents that run in the cloud are not a road yet.** The one of GitHub Copilot is [read-only](https://docs.github.com/en/copilot/concepts/agents/cloud-agent/about-cloud-agent) in a project
  where you have no write access, and we give write access to nobody outside. Claude Code in the cloud can [open any public project](https://code.claude.com/docs/en/web-quickstart), but its
  help does not say how it sends a change to a project that is not yours. We have tried neither. The GitHub connector in the ordinary Claude chat
  [only reads](https://claude.com/docs/connectors/github).

Sources, read on 23 December 2026: [creating an account](https://docs.github.com/en/get-started/start-your-journey/creating-an-account-on-github),
[GitHub's terms, section B](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service),
[`gh auth login`](https://cli.github.com/manual/gh_auth_login), [editing files](https://docs.github.com/en/repositories/working-with-files/managing-files/editing-files),
[creating files](https://docs.github.com/en/repositories/working-with-files/managing-files/creating-new-files),
[private e-mail](https://docs.github.com/en/account-and-profile/how-tos/email-preferences/setting-your-commit-email-address),
[Claude in Chrome](https://support.claude.com/en/articles/12012173-getting-started-with-claude-in-chrome).

For agents: the exact steps are in [skills/recipes/give-back.md](../skills/recipes/give-back.md).
