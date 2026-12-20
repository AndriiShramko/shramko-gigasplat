# WIP: public launch (branch `public-launch`)

Goal: make the public GitHub surface ready for users and contributors (owner's brief 2026-12-20: open source,
SEO and GEO, target 100 code contributors). This branch does not touch `STATUS.md`, `gigasplat/`, `tests/`,
`pyproject.toml`, `docs/build-spec.md` or `docs/wip/build-v01.md` (they belong to the build branch `build-v01`).
The lead merges it into `main`; this branch never merges itself.

## Status

- [x] 1. Contributor and agent files: README (SEO/GEO, honest status), NOTICE, CITATION.cff, CHANGELOG.md,
      CONTRIBUTING.md (DCO), CONTRIBUTORS.md, AGENTS.md, AGENT_SETUP.md, llms.txt, SECURITY.md,
      docs/warnings.md, .github issue forms, PR template, CODEOWNERS, author photo.
- [ ] 2. Public-surface checklist 1–9 and `gh_precheck.py`, then push the branch.
- [ ] 3. Repo settings over the API: `level:` labels, topics, description.
- [ ] 4. First issues (at most 12, one per minute, different texts) and a "Start here" issue.

## Notes for the merge into main

- README keeps a `## Quick start` section reserved for build stage S8: at merge, S8's commands replace its body.
- Issues and forms link to files on `main` (CONTRIBUTING.md, AGENTS.md...): those links answer 404 until this
  branch is merged.
