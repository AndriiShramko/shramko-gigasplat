# One rulebook for the cameras

One place owns every rule about where cameras stand: `skills/splat-scene/references/generated-views.md`, section 4. The map (`SKILL.md`), the READMEs and the programs point to it.
Two branches: `one-rulebook-tools` (programs, tests, docs; merge first) and `one-rulebook` (the guide; it names `what_came.py`, so that has to be on main before).

## Status
- [x] 1. what the bought views gave: `scripts/scene/growth/what_came.py`, test, README; table for 1,481 views (47 requests; the last two of the running round were not home)
- [x] 2. programs: `even_cover.py` has one rule for "known" (1.5 times, 37 degrees), plans no jumps, counts on the share that came home
- [x] 3. list of contradictions (below)
- [x] 4. guide rewritten (branch one-rulebook)
- [x] 5. local skill of the lead
- [x] 6. reader test, search for old numbers, tests
- [x] 7. table once more when the running round is home

## What tells beforehand whether a view comes home whole

See the table in `scripts/scene/growth/README.md`, "After every round". One street with halls and galleries, 47 requests. Causes that are mixed there: the halls of the upper floor are at once less known, deeper inside and
drawn over by older far pictures; later requests went to harder places than earlier ones. Inside one request the known share still tells (65 % against 50 % for chance), so it is a cause of its own.

## Contradictions: what argued, what is right, why, where it was replaced

"Guide" is `skills/splat-scene/references/generated-views.md`, "section 4" its rules for cameras. "Local" is the lead's own skill, not in this repository. Numbers in brackets are evidence from the scenes named there, not rules.

| # | Statements that argued | Right | Evidence | Replaced in |
|---|---|---|---|---|
| 1 | a view must know half **from within 15°** (guide, local) / a spot is shown **within 35°** (guide) / 37° or 60° (`even_cover.py`, by switch) | one word, "known": 37° and at most 1.5 times as far | 1,481 views: from 8 to 60° the share of whole views is flat (76 %), within 8° 89 %, over 120° 58 % | section 4, `even_cover.py`, `what_came.py`, local growth |
| 2 | 15° kept as a rule for everything | 15° only for the sides of things and the step of a ring: the fine drawing has to fit | same fine lines in both pictures: 49 to 60 % at 8 to 16°, 34 to 37 % at 16 to 35° (what-works) | "Then go round every thing", growth README |
| 3 | `even_cover.py` without switches 1.6 times and 60°, with them 1.5 times and 37° | one rule; the old one only by `--old-rule` | two numbers for one question were compared by mistake | the program, its test, README |
| 4 | "no camera jumps into the unknown" (`even_cover.py`) / it took first the camera that shows most new, that is the least known one | a camera is planned only when it knows half by then; the rest is named "needs a jump" | under half known: 63 % whole, 9 % lost; half and more: 80 and 3 % | `even_cover.py: grow`, test |
| 5 | the known share of a request on average decides / every view decides | every view; more than about 4 of 32 under half: wait | average and whole share hardly go together (rank correlation 0.1); four and more under half 56 % whole, else 76 % | section 4, step 4 |
| 6 | first scene: walk and three rings, 1,300 to 2,000 credits / the gate wants a near picture for 80 % of what cameras can show | count by kind of place, half on top | three rings leave every thing with one side; the gate would say NOT READY | sections 1, 2, 4 of the guide |
| 7 | one view for each place to stand is enough for 60 % / a room needs rounds and rings, far more than its few places | two counts, the larger one is right: by kind for small places, by places for large ones | street count; the room has 8 places but 2 or 3 things with all their sides | step 2 |
| 8 | ring of 32 from three stands every 0.4 of the reach / round of 31 every 0.5 to 1 (`look_round.py`) | the round of the program; halve the step when less than two thirds come home whole | 792 of 800 at 0.4, 273 of 310 at 0.6 to 1.5, at twice the price for the same way | section 4; the three stands stay only as code for an agent that cannot run programs |
| 9 | things first, one after the other (local, "the unit is the thing") / the path first (guide) / coverage by one score (planner) | round at the photo, rounds along the way, then every kind gets its share, every third request to the kind that gained least | one score always bought the street; halls and upper floors stood still for a whole account | step 3, local growth and things |
| 10 | halls only from pictures taken inside / also from outside | by what a picture shows, not where it stood: unhidden and near; grow from the edge | inside pictures: 94 % of the points agree; halls of the ground floor with mixed context 75 % whole, like the open way | step 4, what-works |
| 11 | a view that older pictures deny is bad / a ring that corrects old drawings counts whole | look whether the request agrees with itself; far old pictures of one request are one voice | three hall requests judged again: 24 to 60 whole of 96 | section 7, "Then go round every thing" |
| 12 | context at most 11 frames (local pilot) / 94 nearest / 90 by angle | up to 90, by the nearest angle | five of six pictures of one end of an arc were left out when chosen by distance; the number between 45 and 90 did not matter | section 5; local pages moved to history |
| 13 | one request at a time / every second band first / two chains at once / the whole plan in one go | batches of at most a third of the money; neighbours wait, far ones go together | the later plan came from what really came home; forecast of the first batch was too bright | step 5, growth README, message of `even_cover.py` |
| 14 | count again after every second request / after a few / after every one | after every batch: look, vote, `what_came.py`, gate, trial training, new plan | | step 5, SKILL.md |
| 15 | forecast counts every view / "two thirds of the promise" / a third gets lost | the share that came home whole, two thirds at most | promised gain against real gain: 7 of 11 points; with halls a little over half | `even_cover.py: kept`, README, what-works |
| 16 | buy half as many again / a reserve for the end not named | half on top; it pays for lost views and for the last batch | 71 % of the views whole | step 2, step 6 |
| 17 | train only after the gate / "do not wait for the last picture, train on what is there" | small trial after every batch, full training after the gate or when the money ends | | step 6, what-works, local SKILL.md |
| 18 | a yes for every request / a sum for the scene is the yes for all inside | one yes to a sum; it is the cap | the same page said both | hard rule in SKILL.md, section 6 |
| 19 | show the plan to the person and wait / plans are not shown | the yes is to the price, the agent decides on cameras. In the guide a stranger pays with their own money, so they agree to the sum first. The project's own credits are given to the work already, so there nobody is asked again: another payer, no contradiction | | SKILL.md, section 6, local SKILL.md |
| 20 | "the first request" is the walk of ten views / the round at the photo | walk first and short, only where the photo shows the way; it gives `look_round.py --along` its path; none for one object | the program places rounds between the photos of the walk | section 3, SKILL.md |
| 21 | paid only for a critical question, as few views as possible (local) / spend the budget on cover | a pilot is for questions about the method; views of the scene come in batches | | local SKILL.md |
| 22 | tested on one scene (SKILL.md, top) / two scenes (section 8); "no real street, no request really sent" (growth README) / sent in two places (guide) | two places; a room only the first round; a single object never | journal | SKILL.md, guide, growth README |
| 23 | new pictures twice as often / three times as often in the training | two or three times | both were tried once, with few and with fewer new pictures among the old | what-works |
| 24 | ten looks at each picture / 80 to 130 looks at a ring picture | ten when going on from a finished scene, 80 to 130 for rings in a scene from nothing | what-works; things README | what-works |
| 25 | hand over a compressed file and keep the `.ply` / three files | four files: full PLY, SOG, archive with levels of detail, archive with the COLMAP data | decision of the lead | show.md, SKILL.md |
| 26 | several pages explain where cameras stand (guide, README of growth, three old schemes and four others in the local skill) | section 4 only; the rest points to it | | all; old schemes in the local `history.md` |
| 27 | a place that failed is asked again at once (local pilot: "a failed view may pass the second time") / find out first why | first the cause: which old pictures quarrel there; leave them out of the context | same known share, same kind of place: 32 of 32 in a new hall, 9 of 32 where one had failed | step 5 |

Looked at and left as they are: `plan_growth.py` and `plan_rings.py` count 15° (row 2, stricter on purpose, said in the README); `plan_growth.py --views 384` plans twelve requests at once, but they are sent in batches;
`vote.py` trusts at 12 % outvoted and 30 % confirmed, the same as the guide; the number of splats is found by the ladder everywhere; training steps differ because one is a scene from nothing and one goes on.

## Reader test

Three questions, answered only from the guide.

1. **A room of 5 x 4 m from one photo.** 9 or 10 requests, about 255 to 290 views, 2,900 to 3,300 credits. Photo; walk of five views to the far end; rounds of 31 at the photo, in the middle, at the far end; a ring round each of the two or three things (24 cameras every 15°, 8 higher); gate; reserve for the murky places. In batches of at most a third.
   *Was missing:* how the round gets to the middle of the room without a walk. The walk had been left out for rooms, and the program needs its path. Corrected.
2. **A street with arcades.** Round at the photo, rounds every 0.5 to 1 reach, rings round things, one passage request for each 25 m, side and floor, from the open edge inwards; every batch holds a request for each kind that is behind. 25 m: 12 or 13 requests, 4,100 to 4,400 credits. *Was double:* passages had a section of their own after section 5. Removed.
3. **An object on a table.** Round at the photo, a closed ring with 8 cameras higher, a second request for the top and what is seen from below, two in reserve: 5 requests, about 160 views, 1,800 credits. *Was missing:* what the gate is for one object. Corrected: the table of `plan_rings.py`.

The reader was the same agent that wrote the text: an agent with a fresh head has not read it yet.

## Not checked

- The bill for a room and an object is arithmetic; nobody has bought one from the first request to the last.
- `even_cover.py` with the new growth rule ran on drawn halls only, not on a large real scene: its speed there and whether 80 % is reached are open.
- `vote.py` still gives every picture a voice. One voice for each request looked better in the lab; it is written down as a weakness, not built in.
- "Whole" is the word of the older pictures, so the table favours places where nothing was known.
- The program that makes trained levels of detail is not in the repository; show.md says so.

## Cost notes
- Most turns went into reading: the same rules stood in nine pages, three of them long. Now one section holds them. The table was cheap once the bodies of the requests were found: they name the context pictures by asset, `known.json` gives the names.
