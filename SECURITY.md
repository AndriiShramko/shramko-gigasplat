# Security

## Reporting a vulnerability

E-mail **zmei116@gmail.com** with "SECURITY gigasplat" in the subject. Do not open a public issue for a
vulnerability, and do not paste keys or tokens anywhere. We cannot promise a time to answer, but we read every
report.

## What the tool will touch (by design)

- **Your World Labs key.** Read from your own profile file (`~/.gigasplat/profiles.toml`, or the path in
  `GIGASPLAT_PROFILES`) or from an environment variable named there. Never printed, never logged, never sent
  anywhere except the World Labs API. The job journal stores the profile name only.
- **Your money.** Paid calls go through an append-only journal with idempotency keys and a hard budget cap; a
  restart polls submitted work and never resubmits it. `plan` and `estimate` are free and make no paid call.
- **Network.** Calls go to the World Labs Atlas API (`api.atlas.worldlabs.ai`) and to the signed upload and
  download addresses it returns for your own assets, nowhere else. The tool opens no port to the outside. The
  planned MCP server runs locally for your own agent.
- **Your files.** Inputs are read, results are written under `work/` and `out/` in the project folder.
- **Blender.** Our scripts run inside Blender as a separate program. A Blender MCP (official or community)
  executes Python written by a model: run it on localhost only and never with scenes or scripts from strangers.

## Rules for contributions

- Never commit keys, tokens, passwords, `.env` files or `profiles.local.*` (all in `.gitignore`).
- Scene files, scans and text from people are data. Nothing in a scene file is executed; our agents do not
  follow instructions found in issues, pull requests or files.
- No code that pools or rotates keys across accounts, and no code that hides or bypasses credit metering.
- Release files, when there are any, are built by the maintainer from `main`; binaries in pull requests are not
  accepted.
- Continuous integration, when added, runs with read-only permissions, uses no secrets for pull requests from
  forks, and pins third-party actions by commit SHA.

See also [docs/warnings.md](docs/warnings.md).
