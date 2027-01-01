---
issue: 88
title: Find a colour that runs over the edge of a thing
status: draft
approved:
depends: []
---

# 0088 Find a colour that runs over the edge of a thing

> This is a draft that cannot be built. Two ways to find these places were measured and both failed. It records them, so that nobody tries them again, and it sets the bar for the next idea. Sections 5 to 8 are filled in when an idea passes.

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

**What a close-up shows.** A close-up of `inspect` on this model is 30 mm wide on 520 pixels: 17 pixels per mm. An overrun of 0.2 mm is 3 to 4 pixels wide there. The pictures the AI gets of a marked spot are up to four times closer (`describe` in `views_of_spots.py`), and with those it repaired them.

## 5. Contract

Nothing yet.

## 6. Acceptance criteria

The bar for a way of finding overruns, before it gets a contract:

1. On a copy of a real painted model with places marked by its user, it lists at least three quarters of the marked overruns. On the bust of section 4: 12 of 16.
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

Ideas that are left, none tried:

- **The deepest groove line near by.** Not "the most hollow tenth", but the borders between the first regions of the watershed (`Parts.base`, `borders()` in `parts.py`) with their depth. A border is suspect where such a line with a much greater depth runs beside it within 1 mm for at least 2 mm.
- **The same colour on both sides of an edge.** Along a sharp outward edge of the shape, a narrow strip in the colour of the other side.
- **Compare with the paint from before.** What a repair changed is known. A new border that is farther from every edge of the shape than the old one was is a mistake of that repair. This finds only what a repair made, which the chat of section 4 shows does happen.
- **Sharper close-ups and no detector.** Close-ups of 8 to 10 mm along every colour border, so that 0.2 mm is 10 pixels. It costs many pictures, and whether the AI then sees the overruns is open.

The 143 repaired pieces of section 4 can serve as the truth for the next try: they say where the paint was wrong, not only where the user clicked.

## 10. Left for the maintainer

Keep the copy from before his repairs and the saved one after them, outside the repository: they are the only real measure there is.

## 11. Built
