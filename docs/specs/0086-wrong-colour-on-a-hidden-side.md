---
issue: 86
title: The AI gets to see a part with another colour on a side that is hard to see
status: built
approved: 2027-01-01, by waldo in the chat with Claude, who asked "Do you approve specs 0085, 0086, 0087 and 0090 as written?": "yes, approve all four and open the pull request"
depends: [85]
---

# 0086 The AI gets to see a part with another colour on a side that is hard to see

## 1. Why

A belt that is brown in front and white at the back is not listed by `find_half_painted`: the tool counts a colour by how openly it can be seen, so a hidden back counts for almost nothing.
The user turns the model, sees the white and has to mark it by hand. And when a tool does point at a hidden place, its picture often looks at something that stands in front of it.
Afterwards such parts are in the list, marked as having a hidden side, and the picture is taken from the direction that shows most of the place.

## 2. Scope

**In:** `find_half_painted` also lists parts with another colour on a hidden side; a view from the best of 242 directions when the straight view does not show the place, for `find_half_painted`, `find_odd_parts`, `find_patches` and the doubtful places under an answer.
**Out:** repairing a hidden side without asking (section 9); how the main colour of a part is chosen, which stays by sight; `snap_to_parts`; the check after a message, which keeps skipping what is hardly seen (section 9);
islands between the tools (0087); colour that runs over an edge (0088).

## 3. Safety

- Change or delete a file? No.
- Network or address? No.
- New reach? No.
- Dependency? No.
- Stored format? No.
- **Usage:** the list of `find_half_painted` gets longer: on the real model of section 4 by 8 parts at medium and 12 at fine, one more call each.

## 4. Verified

On `origin/main` f6f19d2, 2026-12-31 and 2027-01-01, on the real model of 0085 (a bust of 150 mm, 1.9 million triangles, 31 marked spots that count).

| Fact | Evidence |
|---|---|
| The share of the main colour of a part is weighed by `_sight()`: "a hidden back must not outvote the front" | `_part_colors` in `parttools.py` |
| `half_painted` lists a part when it is at most `max_area` (80 mm2), has at least 0.2 mm2 in another colour and less than 97% in its main colour, all by that weighed share | `half_painted` in `parttools.py` |
| The picture of a row looks along the summed normal of the odd colour, at the piece nearest its middle. `visible` only says whether that one point is hit | `_aim` in `session.py` |
| `_aim` is used by `half_painted`, `odd_parts`, `patches` and `_doubts` | a search for `_aim(` in `src/paintpilot` |
| The table of 0085 tells for each of 242 directions which triangles it sees | Section 5 of 0085 |

Measured on the bust. "Spots" are marked spots that lie in a listed part whose main colour is another than the colour at the spot.

| `find_half_painted` | Parts listed now | Spots | With the rule of this spec | Spots |
|---|---|---|---|---|
| medium | 100 | 1 | 108 | 6 |
| fine | 156 | 0 | 168 | 5 |

Other bounds at medium: other colour of at least 1 mm2 gives the same 8; main colour below 95% by area gives 11 parts and 8 spots; parts up to 1000 mm2 give 11 parts and 6 spots.

The 8 extra parts at medium: four have a main colour of 97 to 100% by sight and 69 to 83% by area, so the other colour is on a hidden side (the belt of the issue is one: 190 mm2, 98% by sight, 69% by area).
The other four are parts of 92 to 371 mm2 with two colours in plain sight, which were only left out for being larger than 80 mm2.

How well a picture shows the place, for the 42 islands of 5 to 150 mm2 on the bust:

| View | Shows the place |
|---|---|
| Now: along the summed normal | the middle is hit for 24 of 42 |
| The direction that most of its triangles face most straight | at least half of the area for 24 of 42 |
| **This spec:** the direction of the 242 that sees the largest share of its area | at least half for 33 of 42, at least a tenth for 38, nothing for 1 |

For the odd colour of the four hidden-side parts the best direction shows 19%, 0%, 57% and 50%. So some hidden sides stay hard to show, and one cannot be shown at all.

## 5. Contract

**`tour.py`**

- `SEE_SLANT = 0.2`.
- `best_direction(table, mesh, triangles, weights) -> tuple[int, float]`: the number of the direction of `all_directions()` that sees the largest weighed share of `triangles` at slant `SEE_SLANT`, with `seen_from`, and that share, 0 to 1. `(-1, 0.0)` when no direction sees any of them. The lowest number wins a tie.

**`session.py`**

- `_aim(self, centers, areas, facing, roots=None)`. Without `roots`, or when the present view hits the place (`seen` is True): as now.
- Otherwise: `direction, share = tour.best_direction(self._sights(), self.mesh, roots, areas)`. When `share` is 0: as now. Else the first view is dropped from `cameras`, `styles` and `frames`; a new view is made with `look` along that direction, with the same zoom, aimed at the one of `centers` nearest to the weighed middle of those whose triangle that direction sees; `x`, `y` and `seen` are worked out for it as now.
- The four callers pass the triangle of every centre as `roots`: `half_painted`, `odd_parts`, `patches`, `_doubts`.

**`parttools.py`**, `half_painted(self, detail="medium", max_area=80.0, min_wrong=0.2, limit=9, skip=0)`:

- `plain`: per part, the area in its main colour over its area, every triangle counting by its area only. The main colour stays the one of `_part_colors`.
- `hidden`: parts that are not in `found`, not number 0, not `banded`, at most `max(400.0, max_area)` mm2, with `size * (1 - plain) >= 2.0` and `plain < 0.90`.
- One list: `found` and `hidden` together, sorted by how much is wrong, largest first: `size * (1 - share)` for a part of `found`, `size * (1 - plain)` for a part of `hidden`. `skip` and `limit` work on that list.
- Every row gets `"by_area_percent": round(plain * 100)`. A row of `hidden` also gets `"hidden_side": True`.
- `found` in the answer counts both; `wrong_mm2` adds `size * (1 - plain)` of the hidden ones.

**`mcp_server.py`**

- Description of `find_half_painted`, at the end: `hidden_side: the other colour is on a side that is hard to see, such as the back of a belt, or the part is a large one with two colours. by_area_percent is the share of the main colour when every side counts the same. visible false means that even the best direction shows little of it.`
- Step 6b of `INSTRUCTIONS`, at the end: `A row with hidden_side has the other colour on a side that is hard to see: give the part one colour, unless that side belongs to another thing, such as the back of an eyelet behind a belt.`

**Docs.** `CHANGELOG.md`, under Unreleased: `- The AI now also finds a part with another colour on a side that is hard to see, such as the back of a belt, and gets a picture from the direction that shows most of it.`

The same on macOS, Windows and Linux.

## 6. Acceptance criteria

1. Given a part whose front has one colour and whose hidden back has another on at least 2 mm2 and more than a tenth of its area, when `find_half_painted` is called, then the part is listed with `hidden_side`.
2. Given a part in one colour, or with less than 2 mm2 in another, then it is not listed by the new rule.
3. Given a part that was listed before, then it is still listed, without `hidden_side`, and with `by_area_percent`.
4. Given a banded or streaked part, then it is not listed, as now.
5. Given a place whose middle the straight view does not hit, and a direction of the 242 that sees part of it, then the row has a view along that direction.
6. Given a place that the straight view shows, then the view is the same as before this spec.

## 7. Tests

In `tests/test_parts.py`. A new made-up mesh `tucked()`: a box of 30 x 20 x 6 mm on the bed with a flat strap across it, 6 mm wide and 1.5 mm thick, that stands 1.2 mm clear of the box over 14 mm of its length, so that its underside only sees the box. Made in `tests/test_parts.py` with `scenes.box` and marching cubes, as `scenes.make` does; `SCENES` itself does not change.

- `test_a_hidden_back_in_another_colour_is_listed`: strap in colour 1, its underside in colour 2 by `fill_change` on the triangles with a normal that points down: `half_painted()` has a row with `hidden_side` for the part of the strap, and `by_area_percent` below 90.
- `test_a_small_hidden_spot_is_not_listed`: the same with less than 2 mm2 of the underside in colour 2: no row with `hidden_side`.
- `test_parts_that_were_listed_stay_listed`: on `string`, half a bead in another colour: the row is there as before, without `hidden_side`, with `by_area_percent`.
- `test_bands_stay_out`: the existing test for bands, with `max_area=1e6`: still 0 found.
- `test_the_view_comes_from_the_direction_that_shows_it`: for the underside of the strap: `_aim` with `roots` gives a view whose camera does not look straight up, and `best_direction` gives a share above 0.
- `test_a_place_in_plain_sight_keeps_its_view`: for a bead of `string`: `_aim` with and without `roots` give the same azimuth and elevation.

In `tests/test_tour.py`:

- `test_the_best_direction_sees_the_most`: on `head`: for the triangles of one ear, `best_direction` gives a direction whose share is at least that of every other direction, worked out in the test with `seen_from`.

The existing tests of `half_painted` in `test_parts.py`, `test_hollows.py` and `test_streaks.py` have to stay green without a change; if one cannot, the coder stops and reports it.

**Named mutation:** `hidden` uses `share` (by sight) instead of `plain`: `test_a_hidden_back_in_another_colour_is_listed` fails.

## 8. Smoke

On `tucked()` with the underside of the strap in another colour: save the sheet of `find_half_painted` and look at it. Right: the picture of the strap looks under it from the side, and the other colour is in the picture inside the magenta outline.

## 9. Decisions

- The app shows a hidden side to the AI and does not repaint it by itself: waldo in the chat with Claude, 2026-12-31, to "should PaintPilot repaint such a side by itself, or only show it to the AI?": "Show to the AI". On his model the back of an eyelet behind the belt had to become metal grey, not the brown of the belt.

Proposed by Claude, approved with the spec:

- At least 2 mm2 and below 90% by area, for parts up to 400 mm2. Section 4 has what other bounds give.
- The new rule also lists large parts with two colours in plain sight. They are half painted too, and the tool already says that a part can hold two things.
- The check after a message keeps skipping patches that are hardly seen. Dropping that was not measured: it needs the paint from before a job, and the two hidden islands the user marked were not made by the job that was checked.
- The best direction is chosen by the share of the area it sees. Voting by the direction each triangle faces was tried and is no better than now (section 4).

Not tried: the new rule together with the new view in one run, and whether the AI repairs the right side with such a picture.

## 10. Left for the maintainer

None.

## 11. Built

2027-01-01, branch `spec/0086-wrong-colour-on-a-hidden-side`. Built as section 5 says.

**Red.** Five of the new tests failed before the code was written: the hidden back was not listed (`assert [] == [2]`), `by_area_percent` was missing, and `roots` and `best_direction` did not exist.
`test_a_small_hidden_spot_is_not_listed` and `test_bands_stay_out` passed already: they guard what must not change.

**Mutation.** With `share` in place of `plain` in `hidden`, `test_a_hidden_back_in_another_colour_is_listed` failed, and no other test in `test_parts.py`.

**Smoke (section 8).** On `tucked()` the sheet of `find_half_painted` looks under the strap from the side (elevation -16), and the underside is inside the magenta outline, dark because it is in the shade.
It shows from other low views on the side of the strap too. From above, from below, from an end and from the far long side nothing of the other colour shows.

**Choices and deviations.**

- `tucked()`: the strap runs 1 mm from a long edge of the box, not over its middle. Over the middle the box is in the way of every direction below -12 degrees, and only 5% of the underside is seen at slant 0.2; 1 mm from the edge it is 54%.
- `best_direction` reads the bits of the given triangles itself instead of calling `seen_from` 242 times, which would unpack the whole model each time. The test compares its answer with `seen_from` in all directions.
- The new view is aimed at the centre nearest the weighed middle among those the direction sees, not among all centres.

**Not tested.**

- The real model of section 4: its numbers (8 and 12 extra parts, how often the new view shows a place) were not repeated.
- The time on a large model. The first view that misses its place now makes the table of the 242 directions, also in `find_half_painted`, `find_odd_parts`, `find_patches` and the check after a message, when no tour made it before.
- Whether the AI repairs the right side with such a picture.
- `odd_parts`, `patches` and the doubtful places with the new view on their own: the tests call `_aim` and `find_half_painted`; the other three only run in the existing tests.
- Windows and Linux: left to CI. PrusaSlicer: the tests marked `slicer` were not run.
