# How to add an article

An article is one folder here with four files: `en.json`, `es.json`, `pl.json`, `ru.json`. No template, menu, sitemap or `llms.txt` is changed by hand: the build finds the folder.

1. Copy the newest folder and give the copy a name in small letters with hyphens. Write `en.json` first, then the other languages as natural texts with the same blocks and the same numbers.
2. Pictures go to `web/site/public/img/articles/` as `.webp`, up to 1920 px wide and under 1 MB; a second copy `<name>-960.webp` serves phones. `node tools/drawing.mjs scene public/img/articles/<name>.webp` makes both from one of our drawings (`src/js/art.js`).
3. In `web/site`: `node build.mjs --share` renders the share pictures (commit them too), then `npm test`, `python tools/serve.py 8787` and `node tools/check.mjs http://127.0.0.1:8787 --part=articles --links`.

| Field | What it is |
|---|---|
| `slug` | last part of the address in this language; never changed after the article is out |
| `published`, `updated` | dates like `2026-12-29`, the same in all languages; `updated` changes with the text |
| `title`, `metaTitle`, `description` | the headline on the page; the title for search; one or two sentences for search and for the list |
| `answer` | the first paragraph, 40 to 60 words: who, what, for whom, what the reader can do. Agents quote it |
| `share` | two short lines on the share picture |
| `cover` | the first picture: `picture`, `alt`, `caption` |
| `body` | the text, block by block (below) |
| `faq` | 4 or 5 questions, `q` and `a`, in the words people ask |

Blocks of `body`: `"## Heading"`, `"a paragraph"`, `{ "picture", "alt", "caption" }`, `{ "steps": [] }` (numbered), `{ "list": [] }`, `{ "prompt": "a sentence to copy" }`.
Inside a text: `**bold**`, `[words](/en/compare/)` for a page of the same language, `[words](@name)` for an outside address from `content/links.json`.

Never a picture of the generated world, also none of our own forest: it is shown only at `/compare/` ([why](../../../../docs/warnings.md)). Use the camera plans in `/img/scene/` or a drawing, and say in the caption that it is one. Where a text or a caption links to `/compare/`, the line "Made with World Labs Atlas…" appears under it by itself.

The build stops when a language or a picture is missing, when a paragraph is still in English, when a number differs from the English text, or when a link leads nowhere. Every number needs a source in `docs/`.
