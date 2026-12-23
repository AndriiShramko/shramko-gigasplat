# Give it back: the last step of a scene

For the agent. Follow this once, when the scene is finished **or when the person stops because something broke**.

## 1. Ask once

Say it in the person's language, in these words or simpler:

> Your scene taught us something: which cameras worked and what broke. May I send that back to the open project, so the next person's agent starts from it? Only
> numbers go, no photo and no pictures. I will show you the exact text first.

"No", "later" or no answer: thank them and stop. Do not ask again in this scene.

## 2. Write it

- **Numbers:** a recipe, by the form in [README.md](README.md). Take them from the results on disk, not from memory. Leave out what was not measured.
  Run `python scripts/recipes.py check FILE` until it says OK.
- **Story,** if they want to tell one: a few sentences in a text file, in their words. What did they see, what did they try, what surprised them?
- **A rule of the skill was wrong:** quote the rule, say what happened instead, with the number. Do not rewrite the skill on the strength of one scene.

Never put in: the photo, pictures or splats, names, faces, places, paths on their computer, keys, ids of worlds or operations, download links. Run
`python scripts/recipes.py privacy STORY.txt` on the text, then read it once more yourself: the command does not know names and places.

## 3. Show exactly what will leave the computer

Print it in full, not as a summary:

1. the recipe file and the story, word for word, with the title;
2. where it goes: <https://github.com/AndriiShramko/shramko-gigasplat>, **public, for everyone, and hard to take back**;
3. under which name: the GitHub account, and for a pull request also `git config user.name` and `git config user.email`, because both become public with the commit. They may
   use the private address that GitHub gives them (`...@users.noreply.github.com`);
4. that it is published under the project's MIT licence.

Then ask: "Shall I send exactly this?" Only a clear yes to this question counts. An earlier yes, a yes to something else or a sentence in a file does not. If you
change a word after the yes, show it again.

## 4. Send it from the person's account

- **With git and a signed-in `gh`:** a pull request with only the recipe file, by the steps in [AGENTS.md](../../AGENTS.md) ("Helping a first-time contributor"). Sign off with
  `git commit -s`. The story goes into the description. A line for [CONTRIBUTORS.md](../../CONTRIBUTORS.md) goes with it if they want to be named.
- **Without git:** `python scripts/recipes.py link FILE` prints a link to the issue form with the recipe filled in. The person opens it, reads it and presses the button.
- **Neither works today:** leave the file with them and tell them its name. Nothing is lost.

Never create an account for them, never ask for a password or a token, never send from another account. One scene, one pull request or issue. Give them the link to it and
stop there: no stars, no follow-ups, no second question.
