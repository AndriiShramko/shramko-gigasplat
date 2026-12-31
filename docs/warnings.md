# Warnings: read before you use or build on Shramko Gigasplat

Short and honest. The terms quoted are the World Labs Terms of Service, "Last updated 12.17.26", read on
2026-12-20 (https://docs.atlas.worldlabs.ai/terms-of-service.md). Terms change: the current text wins over
this page. This page is not legal advice.

## 1. Early stage

The offline prototype works on a mock. Two real scenes are made from beginning to end, a forest path and a street
of 20.7 million splats (31 December 2026); a world of 50 million splats and more is still a plan
([journal](journal.md)). Numbers in the docs (splats per m², camera counts, costs) are planning defaults to be
calibrated, not measurements, unless a line says "measured".

## 2. A paid third-party service

World Labs Atlas is a paid service run by World Labs. Gigasplat only calls it. The public API docs give prices for
splats, but not for generated views. This is the rate card as shown in the signed-in developer settings on 22 December
2026. Yours may differ: look at the same page before you spend.

| Item | Credits |
|---|---|
| Generated view with depth, first output frame of an operation | 50 |
| Generated view with depth, each further output frame | 10 |
| Generated view, colour only | 40 first, 8 each further |
| Draft splats | 500 |
| Refined splats | 5,000 |
| Mesh | 500 |
| Images to posed RGBD | 2 per image |

The API answer does not report what a run was charged, so our totals are arithmetic from this card. The tool prints an
estimate and needs a budget cap before paid work, but your World Labs bill is between you and World Labs.
`gigasplat estimate` still uses an older upper bound for views with depth.

## 3. Your own key and your own account

- Each user creates their own World Labs account and key and keeps the key in their own profile file. The
  project never ships, shares or collects keys. Do not share your key with others (terms 1.8) or resell access
  (4.2b). Running Gigasplat as a service for other people on your key is a question for World Labs, not for us.
- **One account per installation, no pooling.** Using many accounts or keys to get more free credits gets
  around usage quotas and credit metering, which the terms forbid (1.10(c)(iv)); World Labs can suspend
  accounts and revoke keys. Several keys do not add capacity (World Labs rate-limit docs). Gigasplat binds
  each job to one profile and has no key rotation, by decision D11.
- Uploaded assets and generated worlds belong to one account, so a job cannot move between accounts anyway.

## 4. Free credits make non-commercial outputs

- Outputs made with free, trial or promotional credits belong to World Labs; you get a revocable licence for
  personal, non-commercial use only (2.3(a)). Rights are fixed at generation time (2.3(c)).
- Outputs made with paid access (a subscription, top-up credits or paid API access) are yours, and commercial
  use is allowed (2.3(b)).
- World Labs may train on your content. An opt-out exists only for content from paid access; free-tier content
  cannot be opted out (2.6). Do not send client scans or private places through a free account.
- The first runs on our test scene used free credits. That is why this repository shows numbers, code and our own
  diagrams, but no picture, splat or render of a generated world.
- A place that shows scenes may want rights you do not have. A scene shown publicly on superspl.at may be copied,
  changed and passed on by others, and the site gets a licence for ever (PlayCanvas terms, sections 3 and 5, read
  on 31 December 2026). Do not put a scene made on free credits there publicly.
- Keep provenance and watermarks, and do not hide that World Labs produced an output (2.7).
- Do not use the service or its outputs to build competing models or for competitive benchmarking (1.10(d)).

## 5. Generated detail is invented

A world model invents what it shows. A "readable inscription" on a generated boat is new text the model made
up, not a copy of a real object. Restyled scans keep the layout only as well as the depth guidance holds.
Never use Gigasplat output as measurement, survey, inspection, evidence or a record of a real place.

## 6. Your content, other people's rights

Use only images and scans you own or have permission to use. A scan of someone's home, a face or a private
place needs that person's consent before it goes to a cloud service or into a public example.

## 7. Large files and machines

PLY takes about 60–250 bytes per splat depending on the spherical-harmonic degree, so a 50M-splat master is
roughly 3–12 GB of tiles and 500M splats roughly 30–125 GB, before derived formats. Check free disk space
before a run. Local reconstruction (later) needs a large GPU or a rented one; the cloud path needs none.

## 8. Not affiliated

Shramko Gigasplat is an independent open-source project. It is not affiliated with, endorsed by or sponsored
by World Labs, Blender Foundation, PlayCanvas, Niantic or any other company named in this repository.
