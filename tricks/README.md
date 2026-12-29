# Tricks: small things that helped somebody

A trick is one small script that does one thing for a splat scene, with half a page of text and one test. It is the easiest way to become an author of this project: your trick has its own folder, so it
cannot break anything and nobody has to understand the rest.

| Trick | What it does |
|---|---|
| [sharp-frames](sharp-frames/README.md) | from the frames of a video, keep the sharpest of every few neighbours |

They run with Python 3.10 or newer; some need `pip install numpy pillow`. Use them from the `main` branch, where a person has read them, not from an open pull request.

## Add yours

You do not have to do this by hand. Tell your AI agent:

```text
I found something that helps with splat scenes. Turn it into a trick for the open project https://github.com/AndriiShramko/shramko-gigasplat
Read tricks/README.md and skills/recipes/give-back.md there. Look first whether it exists already.
Do all the work yourself, show me the exact text before anything leaves my computer, and send it only after my yes.
```

What happens then, in a copy of the project:

```bash
python scripts/trick.py find blurry frames      # is it there already?
python scripts/trick.py new sharp-frames        # makes the folder with three files to fill in
python scripts/trick.py check sharp-frames      # says OK, or what to repair
```

| File | What is in it |
|---|---|
| `trick.py` | one file, up to 300 lines, Python with numpy and Pillow at most. It reads files and writes to a new folder. No network, no other programs, it deletes nothing |
| `test_trick.py` | a case with a known answer for every function, `main()` too, made of small data that the test draws itself. The check empties the functions one after another and runs the test each time: then it must fail |
| `README.md` | when somebody needs it, how to run it, what it was checked on. "Only on the data of the test" is a fair answer |

Then add your line to the table above, in the order of the alphabet. How it is sent: [give-back.md, section 3](../skills/recipes/give-back.md#3-prepare-a-clean-copy-and-check-it).

**It does not fit?** A repair of a script in `scripts/` or `gigasplat/` is a normal pull request with a test in `tests/`. A bigger idea starts as an issue.

**Nothing found yet, but you want to build?** [WANTED.md](WANTED.md) has tasks with code, from one evening to hard.
