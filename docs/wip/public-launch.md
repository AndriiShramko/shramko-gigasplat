# WIP: public launch (branch `public-launch`)

Goal: make the public GitHub surface ready for users and contributors (owner's brief 2026-12-20: open source,
SEO and GEO, target 100 code contributors). This branch does not touch `STATUS.md`, `gigasplat/`, `tests/`,
`pyproject.toml`, `docs/build-spec.md` or `docs/wip/build-v01.md` (they belong to the build branch `build-v01`).
The lead merges it into `main`; this branch never merges itself.

## Status

- [x] 1. Contributor and agent files: README (SEO/GEO, honest status), NOTICE, CITATION.cff, CHANGELOG.md,
      CONTRIBUTING.md (DCO), CONTRIBUTORS.md, AGENTS.md, AGENT_SETUP.md, llms.txt, SECURITY.md,
      docs/warnings.md, .github issue forms, PR template, CODEOWNERS, author photo.
- [x] 2. Public-surface checklist 1–9 and `gh_precheck.py`, then push the branch.
      `gh_precheck.py`: 12 findings read, all false positives (the words token, password, secret in rules text;
      the author photo, 12.8 KB, same SHA-256 as in shramko-sog-lod-converter). Checklist: 1 (no downloads),
      2 (no ports, scene files are data), 3 (no binaries), 4 (no CI yet), 6 (no site or form), 7, 8, 9 OK.
      **5 not OK: `main` has no branch protection** (checked 2026-12-20). shramko-million-moves has: 1 review by
      a code owner, no force-push, no deletion, admins exempt. Not changed here: a security setting is the
      lead's call; one `PUT /repos/AndriiShramko/shramko-gigasplat/branches/main/protection` mirrors it.
      Also removed: a private planning line from `docs/research/03-*.ru.md` (it stays in `main` history).
- [x] 3. Repo settings over the API: `level:` labels, topics, description.
      Done 2026-12-20: labels `level: 20$-chat`, `level: agent-100`, `level: agent-200`, `level: pro`; 18 topics;
      description ends "Early: design done, prototype being built." (`gh_repo.py verify --expect-public`: exit 0).
- [x] 4. First issues (at most 12, one per minute, different texts) and a "Start here" issue.
      Created 2026-12-20 16:06–16:18, 65 s apart: #1 preset FPV track, #2 preset interior tour, #3 display
      pixels per degree, #4 README translations, #5 glossary, #6 example scene proposals (all `level: 20$-chat`);
      #7 density calibration, #8 scan formats as restyle input (`level: agent-100`); #10 Spark viewer for a tiled
      master (`level: agent-200`); #9 glTF KHR export design, #11 seam metric (`level: pro`); #12 "Start here".
      None touches stages S1–S9: proposals and research live in `docs/`, tools in `tools/calibration/`, the
      viewer in `viewer/`. GitHub writes today: 4 labels, 1 topics, 1 description, 12 issues.

## Open for the lead

- Protect `main` (checklist item 5), see step 2.
- Pin #12 "Start here" in the repo (a GraphQL write, not done here).
- After merging this branch, the links in #1–#12 to CONTRIBUTING.md, AGENTS.md and docs/warnings.md answer.
- Vault: hub row R12/R15 (README and first issues done on this branch, waiting for the merge).

## Notes for the merge into main

- README keeps a `## Quick start` section reserved for build stage S8: at merge, S8's commands replace its body.
- Issues and forms link to files on `main` (CONTRIBUTING.md, AGENTS.md...): those links answer 404 until this
  branch is merged.
