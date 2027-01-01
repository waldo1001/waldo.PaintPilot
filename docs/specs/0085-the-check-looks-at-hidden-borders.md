---
issue: 85
title: A check of the whole model also looks at colour borders that are hard to reach, and says how much it really saw
status: built
approved: 2027-01-01, by waldo in the chat with Claude, who asked "Do you approve specs 0085, 0086, 0087 and 0090 as written?": "yes, approve all four and open the pull request"
depends: []
---

# 0085 A check of the whole model also looks at colour borders that are hard to reach, and says how much it really saw

## 1. Why

After a check of the whole model the user still finds wrong paint behind a belt, under a strap and in gaps, while the answer says that 97% was looked at up close.
`inspect` looks from 50 fixed directions and stops at 97% of what those reach; what is left is the surface that only one or two directions see, and that is where the mistakes are.
Afterwards the tour goes on with close-ups of the unseen surface beside a colour border, from 192 more directions, and the percentage is the share of the surface that can be seen at all.

## 2. Scope

**In:** extra close-ups at the end of the tour of `inspect`; a table of what 242 directions see; `looked_at_percent` as a share of what can be seen; when a detailed job goes on; the texts that name 95%.
**Out:** the 50 directions, the 97% and the 3 mm2 of the first part of the tour, which stay as they are; unseen surface that is far from any colour border; sharper close-ups; surface that no straight view reaches;
better views for `find_half_painted` and `find_patches` (0086); the limits of 5 rounds and 20 minutes of Detailed.

## 3. Safety

- Change or delete a file? No.
- Network or address? No.
- New reach? No.
- Dependency? No.
- Stored format? No. The tour is not kept in the memory, as now.
- **Usage:** a check of the whole model costs more pictures. On the real model of section 4: 34 calls of `inspect` instead of 14. Chosen by the maintainer (section 9).
  A detailed job can reach its limit of 5 rounds or 20 minutes sooner; *Finish in detail* then goes on where it stopped (0071).
- **Memory:** the table takes one bit per direction and triangle: 58 MB for 1.9 million triangles. It is made in groups of 48 directions, so that there is never an array of 242 directions times all triangles in bytes.

## 4. Verified

On `origin/main` f6f19d2, 2026-12-31 and 2027-01-01. The real model is a bust of 150 mm with 1,931,064 triangles, painted with PaintPilot; a copy outside the repository was used.
Its user marked 33 wrong spots in six messages; 31 of them still had the marked colour in the copy from before those messages, and those 31 are counted here.

| Fact | Evidence |
|---|---|
| The tour looks from 50 directions, and leaves out surface at a flatter angle than 0.4 | `angles()` and `SLANT` in `tour.py` |
| It stops at 97% of what those directions reach, or when the best close-up adds less than 3 mm2 | `plan()` in `tour.py`: `enough`, `smallest` |
| `looked_at()` divides by the surface the 50 directions reach, by way of `stops[-1]["covered"]`. Nothing else reads `covered` | `looked_at` in `parttools.py`; a search for `covered` in `src/paintpilot` |
| What stands on the bed is left out of the tour | `plan()`: `seen[:, (normals z < -0.99) & (centers z < low + 0.05)] = False` |
| `_visible` gives the same answer for a triangle at slant 0.4 as at slant 0.05 together with `cosine > 0.4`: the slant is only a test on the cosine before the depth test | `_visible` in `tour.py` |
| `hollows.directions(count)` gives directions spread evenly over the sphere | `directions` in `hollows.py` |
| `inspect` plans the tour when there is none or the width differs, and keeps it in `self.tour = (width, stops, first)`. Opening a model sets `self.tour = None` | `Session.inspect` in `parttools.py`; `Session.open` in `session.py` |
| `begin_tour()` empties `toured` and keeps the planned close-ups | `begin_tour` in `parttools.py` |
| A detailed job goes on with `inspect` only while `looked` is below 95, `left` is not 0, and `looked` rose by at least 1.0 since the round before | `_still_open` and `LOOKED` in `chat.py` |
| The instructions say: never say the model is checked while `looked_at_percent` is below 95 | Step 6e of `INSTRUCTIONS` in `mcp_server.py` |
| `leftovers._border` gives the triangles and the pieces of split triangles that touch another colour | `_border` in `leftovers.py` |
| `tests/test_recognition.py` asserts `looked_at_percent >= 97` on a made-up model, and `tests/test_chat.py` tests `_still_open` with 95 and with a rise of 1.0 | `test_recognition.py` line 84; `test_chat.py` lines 1117 to 1119 |

Measured on the bust, with close-ups of 30 mm. "Can be seen" is: in sight of one of the 242 directions at any angle above 0.05, and not on the bed; that is 86.3% of its surface, and the bed is 10.8%.

| Tour | Close-ups | Calls of `inspect` | Of what can be seen | Marked spots in a close-up |
|---|---|---|---|---|
| Now | 122 | 14 | 92.1% | 17 of 31 |
| 50 directions, no stop at 97%, smallest 3 mm2 | 219 | 25 | 94.6% | 24 of 31 |
| **This spec:** now, then unseen surface within 1 mm of a colour border, 50 and then 192 directions, smallest 1 mm2 | 301 | 34 | 93.6% | 28 of 31 |
| The same with 2 mm around a border | 349 | 39 | 94.2% | 29 of 31 |
| The same with smallest 0.3 mm2 | 459 | 51 | 93.7% | 28 of 31 |
| Everything, 50 and then 192 directions, smallest 1 mm2 | 455 | 51 | 96.5% | 29 of 31 |

With this spec 90.6% of the surface that can be seen and lies within 1 mm of a colour border is in a close-up. Looking from 50 directions took 2.9 s and from 192 directions 4.0 s, on a Mac with Apple silicon.

On the five models of `tests/scenes.py` (21 to 28 mm, close-ups of 12 mm), each object painted in one of five colours:

| Model | Close-ups now | Of what can be seen | Extra close-ups, 50 + 192 directions | Then seen | Near a border seen |
|---|---|---|---|---|---|
| rope | 16 | 97.3% | 6 + 0 | 98.3% | 99.5% |
| medallion | 16 | 97.3% | 6 + 1 | 99.4% | 99.8% |
| feathers | 16 | 97.1% | 5 + 2 | 98.2% | 99.2% |
| head | 15 | 97.2% | 8 + 1 | 99.4% | 99.5% |
| housing | 15 | 97.3% | 5 + 0 | 98.6% | 99.6% |

## 5. Contract

**`tour.py`**

- `DENSE = 192`, `FAR_SLANT = 0.05`, `GROUP = 48`, `NEAR_BORDER = 1.0` (mm), `SMALLEST_EXTRA = 1.0` (mm2).
- `all_directions() -> np.ndarray`: 242 unit vectors. First the 50 of `angles()`, in that order, made as `plan` makes them; then `hollows.directions(DENSE)`.
- `sights(mesh) -> np.ndarray`: what every direction sees, `uint8` of shape `(242, ceil(triangles / 8))`. Row `d` is `np.packbits` of `_visible(...)` for direction `d` with 1100 pixels and slant `FAR_SLANT`, with the triangles on the bed set to False by the rule of `plan`. Made in groups of `GROUP` directions.
- `seen_from(table, mesh, direction: int, slant: float) -> np.ndarray`: per triangle, the bit of that row and `mesh.normals @ all_directions()[direction] > slant`.
- `can_be_seen(table, count: int) -> np.ndarray`: per triangle, whether any row has its bit.
- `extra(mesh, width, first, stops, table, near) -> list[dict]`: more close-ups, appended to `stops`, and `first` is filled in place.
  - Two rounds: directions 0 to 49, then 50 to 241. In each: tiles as in `plan` (the same four grids, `0.92 * width`), made only of triangles that the direction sees at slant `SLANT` and that have `first < 0` and `near`.
  - The same choice as in `plan`: the tile with the largest unseen area first, looked at again until it stays the best. A round ends when the best tile adds less than `SMALLEST_EXTRA`.
  - A chosen tile becomes a stop `{"azimuth", "elevation", "center", "extra": True}`. For a direction `(x, y, z)`: azimuth is `degrees(atan2(x, -y))`, elevation is `degrees(asin(z))`. `center` as in `plan`.
  - `first` gets the number of the stop for every triangle of the tile, and also for every other triangle with `first < 0` that this direction sees at slant `SLANT` and that falls in the same tile: it was in the picture.
- `plan` itself does not change: for the same model and width it gives the same stops and the same `first` as before.

**`parttools.py`** and `session.py`

- `Session.tour_fixed: int = 0`, the number of stops that `plan` gave, and `Session.extra_at: tuple | None = None`. Opening a model sets both back.
- `_sights()`: the table of `tour.sights(self.mesh)`, kept in `self.part_labels["sights"]` like `_sight()`.
- `_near_border() -> np.ndarray`: per triangle, whether its middle is within `NEAR_BORDER` of the middle of a node that `leftovers._border` marks, with a `cKDTree`. Without any border: all False.
- `inspect`, after the tour is there and before `left` is worked out: when `self.toured` is empty and `self.extra_at != (width, self._place(), self.operations)`:
  the stops after `tour_fixed` are dropped, `first` is set to -1 where it was `tour_fixed` or higher, `tour.extra(...)` is called, and `extra_at` is set. A new plan by `plan` sets `tour_fixed` and `extra_at = None` first.
- So the extra close-ups follow the paint of the moment a tour starts. A repair during a tour does not move them, and never starts the tour again (0054).
- `looked_at()`: 0.0 without a tour or with nothing shown. Otherwise `100 * area(shown and visible) / area(visible)`, rounded to one decimal, where `shown = isin(first, toured)` and `visible = tour.can_be_seen(self._sights(), triangles)`. It does not read `covered` any more.
- `inspect` answers as now. `stops` and `left` count the extra close-ups too.

**`chat.py`**

- `_still_open(care, left_before, called, told)`: the first line is given when `care["left"] != 0` and (`left_before is None` or `care["left"] is None` or `care["left"] < left_before`). Its text stays. `LOOKED` is removed.
- `_go_on` keeps `care["left"]` of the round before in a local name and passes it. `tells` and the answer keep their fields.

**`mcp_server.py`**

- Description of the tool `inspect`, in full: `Nine close-ups of a tour that shows the surface that can be seen, straight on, from every side. At the end come close-ups of colour borders in places that are hard to reach. Each has a view id for the other tools (positions are those of the full 1000 pixel picture). Call it again until left is 0. looked_at_percent is the share of the surface that can be seen at all; deep gaps keep it below 100. width_mm in the answer is the width that was used. When all was shown and something was painted since, a new tour starts.`
- Step 6e of `INSTRUCTIONS`: the sentence `Never say the model is finished or checked while looked_at_percent is below 95; tell the user the number.` becomes `Never say the model is finished or checked while left is above 0. Tell the user looked_at_percent.`

**Docs**

- `CHANGELOG.md`, under Unreleased: `- A check of the whole model also looks at colour borders in places that are hard to reach, such as behind a belt. It takes longer. *Looked at N% up close* is now the share of all surface that can be seen, so it is lower than before and rarely reaches 100.`
- `docs/TESTED.md`: a row with the measurements of section 4 on the real model, and in *Known limits* the line about *Looked at N% up close* gets: `N is a share of the surface that one of 242 directions can see.`

The same on macOS, Windows and Linux.

## 6. Acceptance criteria

1. Given a model in one colour, when `inspect` plans a tour, then there are no extra close-ups and the stops are those of `plan`.
2. Given a painted model, when a tour starts, then every extra close-up shows at least 1 mm2 of surface within 1 mm of a colour border that no earlier close-up of the tour shows.
3. Given the same model and width, then the first `tour_fixed` stops and their triangles are the same as before this spec.
4. Given a tour was shown in full and something was painted, when a new tour starts, then the extra close-ups are planned again for the paint of then.
5. Given a message is being worked on and the AI repairs something, when it calls `inspect` again, then the stops do not change and no tour starts again.
6. Given all close-ups were shown, then `left` is 0 and `looked_at_percent` is at most 100, and equal to the share of the surface that can be seen which was in a close-up.
7. Given a detailed job for the whole model where `left` went down since the round before and is not 0, then the next round is told to go on with `inspect`, also when `looked` is above 95.
8. Given `left` is 0, or did not go down, then that line is not given.

## 7. Tests

In `tests/test_tour.py` (new), on `head` of `tests/scenes.py`, opened with `open_mesh`, and painted per true object in five colours with `fill_change` and `_commit`:

- `test_one_colour_has_no_extra_close_ups`: unpainted `head`, `inspect()`: `len(tour[1]) == tour_fixed`.
- `test_extra_close_ups_show_borders_that_were_not_seen`: painted `head`: at least one stop has `extra`; for each, the triangles with `first == its number` that are `_near_border()` have at least `SMALLEST_EXTRA` of area.
- `test_the_first_part_of_the_tour_is_unchanged`: the first `tour_fixed` stops and `first` below `tour_fixed` equal `tour.plan(mesh, width)`.
- `test_near_a_border_nearly_all_is_shown`: painted `head`, all stops: of the area that is `_near_border()` and can be seen, at least 98% has `first >= 0`.
- `test_what_a_direction_sees_is_the_same_at_both_slants`: for directions 0, 49, 50 and 241: `seen_from(table, mesh, d, 0.4)` equals the row of `_visible` at slant 0.4 for that direction, bed left out.
- `test_the_percentage_counts_what_can_be_seen`: `inspect` until `left` is 0: `looked_at_percent <= 100`, and equal to the formula of section 5 worked out in the test.
- `test_a_new_tour_plans_the_extras_again`: all shown, `fill_all(2)`, `begin_tour()`, `inspect()`: no stop has `extra`.
- `test_a_repair_in_a_tour_keeps_the_stops`: one `inspect()`, `fill_all(2)`, `inspect()`: the list of stops is the same object with the same length.

In `tests/test_chat.py`:

- `test_go_on_while_close_ups_are_left`: `_still_open` with `left` 20 and `left_before` 29 and `looked` 97.0 gives the line; with `left_before` 20 not; with `left` 0 not; with `left_before` None it does. This replaces the three assertions at lines 1117 to 1119.

`tests/test_recognition.py` stays as it is and has to stay green.

**Named mutation:** `extra` makes its tiles of all triangles with `first < 0`, without `near`: `test_one_colour_has_no_extra_close_ups` fails.

## 8. Smoke

On `head`, painted per object: save the sheets of the last two calls of `inspect` as pictures and look at them. Right: the extra close-ups show a border between two colours somewhere in the picture, in a gap or under an edge, and none is empty or shows only background.
Then one real run on a made-up model with the real Claude Code, pace Detailed, *Finish in detail*: note the calls of `inspect`, the time, `looked`, and whether a limit was reached.

## 9. Decisions

- Extra close-ups only for unseen surface near a colour border, over no stop at 97% and over everything that can be seen: waldo in the chat with Claude, 2026-12-31, to "how far should a whole-model check go on hard-to-reach surface?": "Near borders". He was told the cost: 34 calls instead of 14 on his model.

Proposed by Claude, approved with the spec:

- 1 mm around a border and 1 mm2 as the smallest gain. 2 mm gives one more marked spot for 5 more calls; 0.3 mm2 gives none for 17 more calls (section 4).
- `looked_at_percent` becomes the share of what one of 242 directions can see. So it drops: on the real model a full tour says 93.6 where it said 97.
- Because of that, "checked" is tied to `left` being 0 and no longer to 95%, in the instructions and in the rounds of Detailed.
- The first part of the tour stays exactly as it is, so that nothing changes for a model in one colour and the tests of 0050, 0054 and 0071 keep their meaning.
- Wrong paint needs two colours, so unseen surface far from every border is not shown. A whole hidden area in one wrong colour is found by its border, or by 0086.

Not tried: whether the AI notices a mistake in these close-ups. The measurement only says that the marked spots are in a picture.

## 10. Left for the maintainer

One check of the whole model on a real figure after this is built: does it find what he would have marked, and is the time acceptable.

## 11. Built

Built on branch `spec/0085-the-check-looks-at-hidden-borders`, 2027-01-01.

**What was built**, as in section 5. `tour.py` has `all_directions`, `sights`, `seen_from`, `can_be_seen` and `extra`; `plan` shares its tiles and its choice of the best tile with `extra`. `parttools.py` has `_sights`, `_near_border` and `_plan_extras`. `chat.py`, the tool description and step 6e, `CHANGELOG.md` and `docs/TESTED.md` are changed.

- When a new tour starts inside `inspect` by itself (all was shown, then painted), the extra close-ups are planned after that start. A test for this is added to those of section 7.
- `tour.extra` adds to `stops` and returns the added ones.
- `extra` takes the two directions across a picture from the camera of the stop, not from `hollows.axes` as `plan` does. For a steep direction `hollows.axes` turns a tile against the picture, and surface was then credited that was not in it. `plan` is not changed.
- The answer of `inspect` gives `azimuth` and `elevation` with one decimal. The stops keep their own numbers.
- In `tests/test_chat.py` two helpers changed too: the stand-in for `care` now has fewer close-ups left when more was looked at, and the made-up half looked tour credits half of the surface that can be seen, not half of all triangles.

**Measured with the built code** on the five models of `tests/scenes.py`, close-ups of 12 mm, object number modulo 5 plus 1 as the colour. The table of section 4 does not say which colours it used, so differences are expected.

| Model | Close-ups now | Of what can be seen | Extra close-ups, 50 + 192 directions | Then seen | Near a border seen |
|---|---|---|---|---|---|
| rope | 16 | 97.3% | 6 + 0 | 99.1% | 99.5% |
| medallion | 16 | 97.3% | 6 + 1 | 99.8% | 99.7% |
| feathers | 16 | 97.1% | 5 + 1 | 98.8% | 98.6% |
| head | 15 | 97.2% | 7 + 0 | 99.4% | 99.3% |
| housing | 15 | 97.3% | 4 + 0 | 98.7% | 99.6% |

`plan` gave the same stops and the same `first` as the code before, on all five models, at widths of 12 mm (smallest 3 mm2), 9 mm (0.3 mm2) and 20 mm (3 mm2).

The named mutation (tiles of all unshown triangles, without `near`) made `test_one_colour_has_no_extra_close_ups` fail, with 25 stops where the plan gives 15, and four other tests too.

**Looked at:** the sheets of the last two calls of `inspect` on `head`, painted per object. The seven extra close-ups each show a border between two colours, under the strap or at the edge of an ear; none is empty. Also one steep extra close-up (elevation 65) by itself: borders of the strap and of two beads.

**Seen while measuring**, on the five models at widths of 5, 9, 12 and 20 mm:

- No surface that an extra close-up is credited with has its middle outside the picture, and every extra close-up shows at least 1.02 mm2 near a border inside its picture.
- The close-ups of `plan` can be credited with surface just outside the picture, because the tiles of a steep direction are turned against it. This was so before this spec and is not changed here. At 12 mm it was 21.00 mm2 of 1180 on `head` and 0 on the other four; the most seen was 29.00 mm2 of 1140 (`medallion`, 20 mm).

**Known:** after a new tour has begun, and until the next `inspect`, `left` still counts the close-ups of the old plan, so a detailed job whose first round never called `inspect` can see no progress in its second round and stop.

**Not tested:**

- The real run of section 8 with the real Claude Code (*Finish in detail*): the command is not signed in on the machine of the build.
- The real model of section 4: not available to the build. Its numbers in `docs/TESTED.md` are those of the spec, not measured again.
- Time, memory and what falls inside the pictures on a large model with the built code.
- The page in a browser (it did not change), Windows and Linux (CI), and the tests that need PrusaSlicer.

