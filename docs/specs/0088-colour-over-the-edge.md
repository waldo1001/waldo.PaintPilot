---
issue: 88
title: Find a colour that runs over the edge of a thing
status: draft
approved:
depends: []
---

# 0088 Find a colour that runs over the edge of a thing

> This is a draft that cannot be built. Four ways to find these places were measured and failed. A fifth finds more than half of the marked places and proposes the right colour, but lists too much. This records them, so that nobody tries them again, and it sets the bar for the next idea. Sections 5 to 8 are filled in when an idea passes.

## 1. Why

The red of a coat runs a little onto the edge of a brown strap, or the blue of a backpack onto the strap across it. It is no island: the wrong paint is one piece with the whole coat.
The user sees a shifted or ragged border and marks it. No tool lists it, and a repair by the AI at one place has made new ones beside it.
Afterwards PaintPilot should find the borders that do not follow the shape, show them, and repair the ones that are certain.

## 2. Scope

**In, for now:** what was measured, the bar for a way of finding them, and the ideas that are left.
**Out:** everything that changes the program, until an idea passes the bar. Islands (0087), hidden sides (0086) and the tour (0085) are other specs.

## 3. Safety

- Change or delete a file? No.
- Network or address? No.
- New reach? No.
- Dependency? No.
- Stored format? No.

Nothing is built from this draft.

## 4. Verified

On `origin/main` f6f19d2, 2026-12-31 and 2027-01-01, on the real model of 0085: a bust of 150 mm with 1.9 million triangles, 33 spots marked by its user in six messages, 31 of which count.

**What the marks are.** 15 of the 31 lie on an island of at most 150 mm2. The other 16 lie in a connected area of their colour of 268 to 15,256 mm2: these are the overruns.
For those 16 the nearest other colour is 0.03 to 0.33 mm away for 14, and 0.92 and 1.21 mm for 2. So an overrun is a border that lies a few tenths of a millimetre to one millimetre beside where it should be.

**What the six messages repaired,** from the paint before them and the saved paint after them, not counting two colours that were added on purpose: 15,239 whole triangles, 390 mm2, and 82 mm2 more in triangles that became split or whole. That is less than 1% of the surface.
They form 143 pieces of at least 0.05 mm2: 117 below 1 mm2, 18 of 1 to 5 mm2, 5 of 5 to 25 mm2 and 3 above 25 mm2 (the largest 194 mm2). By colour: white to brown 110 mm2, red to brown 104, red to blue 102, blue to brown 57.

**Why the present tools are silent.**

| Tool | Evidence |
|---|---|
| `clean_up`, `find_patches`, the check after a message | They work on loose islands (`_specks`, `patches` in `session.py`; `find` in `leftovers.py`); an overrun is no island |
| `find_half_painted` | The part under a marked overrun is 0.3 or 0.6 mm2 and 91% or 79% in the wrong colour, or it is part 1 of 10,626 mm2. The tool looks at parts up to 80 mm2, and takes the most common colour for the right one |
| `snap_to_parts` | The same parts: below `min_part` 0.5 mm2, or already mostly the wrong colour |
| `smooth_edges` | It makes a border even (`smooth.py`). It does not move it |
| The parts themselves | At detail medium the strap and the coat are one part at the marked places, and at fine the edge of the strap is a row of parts below 1 mm2. So the shape that the tools know has no edge of the strap there |

**A repair made new ones.** In the chat of that model the AI wrote, after its own second look: "I had put thin red lines on both sides of the front strap while cleaning the coat", and one message later: "a hair-thin red line my own cleanup had left on the side of one strap". Both were found only by the second round of the pace Detailed.

**First idea that failed: a border belongs in a groove.** Hollowness per triangle is `Parts.height` in `parts.py`; a groove was taken as the most hollow 10% or 20% of the surface.

| Measure | Result |
|---|---|
| Share of all colour borders that lies in a groove | 24% (most hollow 10%), 35% (most hollow 20%) |
| Of the border outside a groove, how much has a groove within 1 mm | 37% and 33% |
| Of the border outside a groove, how much has a groove within 0.5 mm | 25% and 23% |

So "a border that runs beside a groove without lying in it" is true for a third of all borders outside a groove. At the 16 marked overruns the groove is 0.00 to 1.15 mm from the border, no different from the rest. It does not tell a wrong border from a right one.

**Second idea that failed: an overrun is a thin piece of its colour.** A piece was called thin when none of it is farther than a radius from another colour and it is farther than one and a half times that radius from the wide part of its own colour.

| Narrower than about | Surface marked as thin | Marked overruns on it | Marked island spots on it |
|---|---|---|---|
| 0.4 mm | 139 mm2 | 0 of 16 | 1 of 15 |
| 0.6 mm | 162 mm2, in 522 pieces of at least 0.05 mm2 | 2 of 16 | 2 of 15 |
| 0.9 mm | 232 mm2 | 3 of 16 | 2 of 15 |
| 1.2 mm | 362 mm2 | 2 of 16 | 3 of 15 |

An overrun hangs on to its colour along its whole length. It is the rim of the coat, not a sliver.

**The paint steps replayed.** The history that `memory.py` keeps of a project holds every paint step with what it changed. Replaying the 134 steps of that chat backwards from the saved file gives the copy from before the chat for all 1,931,064 triangles. So it is known for every triangle which step painted it last and with which tool. The measures below use this, with one colour per triangle (the colour of most of its area).
By this count the six messages repaired 425 mm2, of which 269 mm2 lay in an area of its old colour of more than 150 mm2: the overruns, in 94 pieces of at least 0.05 mm2. 18 of the marked spots lie on such an area; the count above, made before the replay, gave 16.
The repairs were 97 strokes of the lasso (half of them below 0.12 mm2, 11 changed nothing), 10 calls of `fill_parts`, 4 of `fill_regions` and 4 checks by the app. The overruns got their last colour from `fill_regions` for 188 mm2, from `fill_parts` for 41, from the lasso for 37 and from a check by the app for 3.

**Third idea that failed: what a repair broke.** Of the 439 mm2 that the repair steps painted, a later step painted 5.9 mm2 again, and 5.0 mm2 of that went back to the colour from before: 15 pieces of at least 0.05 mm2, the largest 2.1 mm2. Of what the lasso painted 7% was painted again, of `fill_parts` 1%, of `fill_regions` nothing.
So a repair does make new flaws, as the chat says, but they are 1% of the work. A check that only looks at what a repair changed finds little.

**Fourth idea that failed: a small region that joins a large one of another colour.** The watershed of `parts.py` starts from 107,102 regions on this model (`Parts.base`) and joins them in the order of the depth of the groove between them (`Parts.joins`). Taken as suspect: a region of at most S mm2 that joins, over a groove of at most L, a larger one whose main colour is another. There are 1,290 such joins with S up to 6 mm2.

| Setting | Result |
|---|---|
| The best of 24 settings (L 0.08 to 0.4, S 0.5 to 5 mm2) | 7 of 18 marked overruns, in 265 pieces |
| Share of the 269 mm2 that the best settings list | 7% to 10% |

Where it listed something that was repaired, the repair went to the colour it proposed (34.9 mm2 against 2.2 mm2 in one setting). It finds too little.

**An idea that gives a signal: a region along bends with a second colour.** `Session._labels(angle)` cuts the surface at bends of more than an angle; `show_regions` and `fill_regions` use it. Taken as suspect: a region in which one colour has at least 75% of the area and less than 99.5%. Everything in it that has another colour is listed, with the main colour as the proposal.

| Angle, size of a region | Regions | Listed | Repaired to the proposed colour | Repaired to another | Not repaired | Pieces of the 94 | Marked overruns of 18 |
|---|---|---|---|---|---|---|---|
| 20 degrees, 5 to 2000 mm2 | 57 | 350 mm2 | 163.9 mm2 | 0.5 mm2 | 185.6 mm2 | 52 | 10 |
| 30 degrees, 1 to 2000 mm2 | 45 | 257 mm2 | 153.9 mm2 | 1.0 mm2 | 102.4 mm2 | 47 | 8 |
| 40 degrees, 1 to 20000 mm2 | | 3,559 mm2 | | | | | 12 |

What it proposes is right: of what it listed and the user had repaired, 99.7% went to exactly the proposed colour. It does not reach the bar of section 6: 10 of 18, and it lists as much that was left alone as that was repaired.
Of the 57 regions at 20 degrees, the second colour was repaired for at least 80% in 14 and for at most 20% in 41. The nine largest of those 41 were looked at in pictures: most are a flag, where a stripe of another colour crosses one smooth piece of cloth, and the others a strap against skin and the underside. So this way does not tell a painted pattern from an overrun (criterion 5). Nine regions were judged by eye, not all 41.

**What a close-up shows.** A close-up of `inspect` on this model is 30 mm wide on 520 pixels: 17 pixels per mm. An overrun of 0.2 mm is 3 to 4 pixels wide there. The pictures the AI gets of a marked spot are up to four times closer (`describe` in `views_of_spots.py`), and with those it repaired them.

## 5. Contract

Nothing yet.

## 6. Acceptance criteria

The bar for a way of finding overruns, before it gets a contract:

1. On a copy of a real painted model with places marked by its user, it lists at least three quarters of the marked overruns. On the bust of section 4: 12 of 16, or 14 of 18 by the count of the replay.
2. It lists at most 50 places on that model in total, or at most three for every marked one it finds.
3. On the five models of `tests/scenes.py`, each object painted in one colour, it lists nothing.
4. On the same five with one border moved by 0.5 mm over 5 mm of its length, it lists that place.
5. Painted patterns, bands and streaks are not listed (D7).
6. A repair that it proposes is judged from pictures of more than one side, as `AGENTS.md` asks.

## 7. Tests

None yet. Criteria 3 and 4 become the first two tests.

## 8. Smoke

None yet.

## 9. Decisions

- This stays a draft with the findings and a bar, over sharper close-ups along borders and over leaving the issue alone: waldo in the chat with Claude, 2026-12-31, to "both ways I tried to detect this failed on your bust. What should the spec be?": "Draft with findings".

Ideas, and where each stands:

- **The deepest groove line near by.** Not "the most hollow tenth", but the borders between the first regions of the watershed (`Parts.base`, `borders()` in `parts.py`) with their depth. A border is suspect where such a line with a much greater depth runs beside it within 1 mm for at least 2 mm. Not tried in this form; the fourth idea of section 4 used the same regions another way and failed.
- **The same colour on both sides of an edge.** Along a sharp outward edge of the shape, a narrow strip in the colour of the other side.
- **Compare with the paint from before.** What a repair changed is known. A new border that is farther from every edge of the shape than the old one was is a mistake of that repair. This finds only what a repair made. Measured as the third idea of section 4: that is 5 mm2 of 439, so it is not worth a check of its own.
- **Sharper close-ups and no detector.** Close-ups of 8 to 10 mm along every colour border, so that 0.2 mm is 10 pixels. It costs many pictures, and whether the AI then sees the overruns is open. Not tried.
- **The shape of the second colour in a region along bends.** The next to measure. The regions of section 4 find the places; what is missing is telling a stripe of a pattern from a lip along one edge of the region. To try: how far the second colour reaches from the edge of the region, and whether its border with the main colour is straight over a long stretch.
- **The regions along bends as the repair, not as the finder.** Whatever finds an overrun, the main colour of its region along bends is the colour to propose: it agreed with 164 of 164.4 mm2 of the repairs of the user.

The repaired pieces of section 4 are the truth for the next try: they say where the paint was wrong, not only where the user clicked. All of section 4 comes from one model, so a way that passes the bar there can still be fitted to it.

## 10. Left for the maintainer

Keep the copy from before his repairs, the saved one after them and the history of the project, outside the repository: they are the only real measure there is. Issue 93 asks for a way to save such a case and to score a check against it.

## 11. Built
