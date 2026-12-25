# When you two found something: offer to share it, once

This guide is open source and grows from what people's agents find. You notice the finding, you do the work, the person says yes or no.

## When

Offer it at the next natural pause, never in the middle of a step, when one of these is true:

- you repaired or improved one of our scripts, or wrote a small one that solved something;
- you two found a way that worked better than what this guide says;
- a rule of this guide was wrong for this scene;
- something failed and you now know why: that saves the next person a day;
- the scene is finished and its numbers are on disk.

Not for a thing you only suppose, and not for what is particular to their files. First look whether it is known: with a copy of the project `python scripts/trick.py find TWO WORDS`, otherwise the list
at `https://raw.githubusercontent.com/AndriiShramko/shramko-gigasplat/main/tricks/README.md` and the files of this guide.

## How to ask

In their language, in about these words, with the real finding in the first sentence:

> You just found a way to [what it does, in plain words]. Others who make scenes have the same trouble. Shall I give it to the open project for you? Your name then stands in the project's
> history and in its list of contributors, and other people's agents can use what you found. I do all the work and show you every word before it goes out. Your photos and your scene stay here.

If they have no GitHub account, say in the same message that they will need a free one, and that it takes about ten clicks, once.

**No, later, or no answer:** say "fine", write `sharing: no` into `notes.md` of the scene, and go on with the work. Do not ask again, not for the next finding either, unless they bring it up. Before you ask,
look into `notes.md` whether that line is there. Several findings in one evening are one question, at the end.

## After the yes

Aim for code: a small program with a test keeps working for others, and it makes the person an author of the project.

| You have | Make of it |
|---|---|
| a small script | a trick: `trick.py`, a test and half a page of text |
| a repair of a script of ours | the repair, and a test that fails without it |
| "this rule works better", a number, an order of steps | a trick that applies the rule or checks a plan against it. The test: one case that keeps the rule, one that breaks it |
| a failure and its cause | a trick that recognises it before the next person loses the time. The test: that failure, drawn small |
| numbers of a scene | a recipe, a small file of numbers |
| nothing that can be computed | the story, as an issue |

Then do it yourself, without teaching the person git:

1. Get a clean copy beside their work, never inside the folder of the scene: `git clone https://github.com/AndriiShramko/shramko-gigasplat gigasplat-give-back`. No git, or you cannot run programs: read
   https://raw.githubusercontent.com/AndriiShramko/shramko-gigasplat/main/docs/first-contribution.md and lead them by road 2 or 3.
2. In the copy: `python scripts/trick.py find TWO WORDS`, then `python scripts/trick.py new NAME`, fill in the three files, and `python scripts/trick.py check NAME` until it says OK. It tells you what to repair.
3. Follow `skills/recipes/give-back.md` in that copy from section 3: check for private things, show the exact text, wait for the yes to it, send it from their account.

The first yes was to the idea. Nothing leaves the computer before a second yes to the exact text. Never put in: photos, pictures, splats, names, faces, places, folders of their computer, keys, links to
downloads, code of others whose licence you do not know. Never ask for a password, a code or a token.

When it is sent, give them the link, say in one sentence what happens next (a person reads it and answers there; GitHub writes them an e-mail), and go back to their scene.
