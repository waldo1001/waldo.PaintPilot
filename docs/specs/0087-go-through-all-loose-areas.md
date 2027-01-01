---
issue: 87
title: The AI can go through all loose areas of a colour, also the ones too large for the clean-up
status: built
approved: 2027-01-01, by waldo in the chat with Claude, who asked "Do you approve specs 0085, 0086, 0087 and 0090 as written?": "yes, approve all four and open the pull request"
depends: [86]
---

# 0087 The AI can go through all loose areas of a colour, also the ones too large for the clean-up

## 1. Why

A wrong island of 17 to 93 mm2, such as a white strip between the teeth or a blue stain at the foot of a backpack, survives a check of the whole model: `clean_up` stops at 5 mm2, and `find_patches` shows only its nine largest up to 20 mm2 and cannot go on.
The steps of a check do not name `find_patches` at all. Afterwards the AI can page through all loose areas in a range of sizes, and a check of the whole model does that for 5 to 150 mm2.

## 2. Scope

**In:** `skip` and `min_area_mm2` for `find_patches`; a step for it in the instructions.
**Out:** another order than largest first (section 9); repairing an island without the AI; the sizes of `clean_up` and of the check after a message; better pictures of hidden islands (0086).

## 3. Safety

- Change or delete a file? No.
- Network or address? No.
- New reach? No.
- Dependency? No.
- Stored format? No.
- **Usage:** a check of the whole model gets more calls: on the real model of section 4 there are 42 islands of 5 to 150 mm2, so 4 calls of 12.

## 4. Verified

On `origin/main` f6f19d2, 2026-12-31 and 2027-01-01, on the real model of 0085.

| Fact | Evidence |
|---|---|
| `patches()` takes `color`, `max_area` (20), `min_area` (0.05) and `limit` (9), sorts by size, largest first, and cuts at `limit` | `patches` in `session.py` |
| The tool `find_patches` passes `color`, `max_area_mm2` and `limit` (1 to 12). It has no `skip` and no smallest size | `find_patches` in `mcp_server.py` |
| `find_half_painted` and `find_odd_parts` have `skip` | `mcp_server.py` |
| Step 6 of the instructions names `finish_unpainted`, `find_half_painted`, `snap_to_parts`, `clean_up` with 5 mm2, `smooth_edges`, `find_odd_parts` and `inspect`, and not `find_patches` | `INSTRUCTIONS` in `mcp_server.py` |
| Islands in streaked parts are left out | `patches`: `wanted[label[self._streaked()[root]]] = False` |
| At most 12 views are kept | `FRAMES_KEPT` in `session.py` |

Measured on the bust: 116 islands of 0.05 to 150 mm2. 74 are below 5 mm2, 19 are 5 to 20 mm2, 23 are 20 to 150 mm2.
The user marked spots on four islands, of 16.9, 18.9, 23.6 and 93.2 mm2.

| Order | Place of the four marked islands |
|---|---|
| Now: up to 20 mm2, largest first | 2 and 1; the two larger ones are not in the list |
| **This spec:** 5 to 150 mm2, largest first | 25, 24, 21 and 6 of 42 |
| Tried and dropped: islands that fill no part of the shape first | 81, 80, 77 and 62 of 116 |

The last row: `leftovers.find` takes an island that fills half of a fine or raised part for a thing of its own. All four marked islands fill such a part, and so do 40 of the 42 islands of 5 mm2 and more. On this model that test does not tell a mistake from a button.

## 5. Contract

**`session.py`**: `patches(self, color=None, max_area=20.0, min_area=0.05, limit=9, skip=0)`.

- The rows are those of `found[skip : skip + limit]`. `patch` in a row is its place in the whole list, from 1: `skip + 1` for the first row.
- The answer gets `"skipped": skip`. `found` and `total_mm2` stay those of the whole list.
- A `skip` past the end gives no rows and no image, and is no error.

**`mcp_server.py`**

- `find_patches(color=None, max_area_mm2=20.0, limit=9, skip=0, min_area_mm2=0.05)`: `skip` is `Annotated[int, Field(ge=0, description="Go on after this many")]`; `min_area_mm2` is `Annotated[float, Field(gt=0)]`. A `min_area_mm2` above `max_area_mm2` gives the error `min_area_mm2 must be below max_area_mm2`.
- Its description, in full: `Find separate areas of one colour between two sizes, largest first, such as spots that were missed behind a rim. Each comes with a view that looks at it and its pixel there, ready for bucket_fill, lasso or brush. Wanted details show up too: look at the pictures and repair only the mistakes. found is how many there are: go on with skip. visible false means that little of it can be seen.`
- Step 6 of `INSTRUCTIONS`: a new step e, and `inspect` becomes f:
  `e. find_patches with min_area_mm2 5 and max_area_mm2 150: loose areas that are too large for clean_up. Go through all of them with skip, twelve at a time. Most are wanted details, such as buttons; repaint the ones that are a mistake.`

**`chat.py`**: nothing. `STEPS` has `find_patches` already.

**Docs.** `CHANGELOG.md`, under Unreleased: `- A check of the whole model also goes through loose areas of 5 to 150 mm2, which were too large for the clean-up and too small to stand out.` In `README.md`, where `find_patches` is named: add `, and with skip it goes through all of them`.

The same on macOS, Windows and Linux.

## 6. Acceptance criteria

1. Given 15 islands in range, when `find_patches` is called with `limit` 12 and then with `skip` 12, then the first call gives numbers 1 to 12 and the second 13 to 15, and no island is in both.
2. Given `min_area_mm2` 5, then no island below 5 mm2 is listed or counted in `found`.
3. Given a call without the new arguments, then the answer is as before, with `skipped` 0.
4. Given `skip` past the end, then there are no rows and no picture.
5. Given the instructions, then step 6 names `find_patches` with 5 and 150 before `inspect`.

## 7. Tests

In `tests/test_tools.py`, on a `cube(cells=12)` of 40 mm with 15 square islands of different sizes painted with `fill_change`, 3 of them below 5 mm2:

- `test_patches_go_on_with_skip`: `patches(max_area=150, limit=12)` and `patches(max_area=150, limit=12, skip=12)`: numbers 1 to 12 and 13 to 15, sizes going down over both, `found` 15 in both, `skipped` 0 and 12.
- `test_patches_from_a_smallest_size`: `patches(max_area=150, min_area=5)`: `found` is 12 and every `area_mm2` is at least 5.
- `test_a_skip_past_the_end_is_empty`: `skip=40`: no rows, no `image`.
- `test_patches_without_new_arguments_are_as_before`: the rows of `patches()` equal the first nine of `patches(limit=12)`.

In `tests/test_servers.py`:

- `test_the_check_goes_through_loose_areas`: `INSTRUCTIONS` holds `find_patches with min_area_mm2 5 and max_area_mm2 150`, before the step that starts with `f. inspect`.
- `test_find_patches_refuses_a_smallest_above_the_largest`: over MCP, `min_area_mm2` 30 with the default largest: the error text of section 5.

**Named mutation:** `patches` ignores `skip`: `test_patches_go_on_with_skip` fails.

## 8. Smoke

On the cube of the tests: save the sheets of both calls and look at them. Right: every picture has its number at an island, and the second sheet starts at 13.

## 9. Decisions

Proposed by Claude, approved with the spec:

- Largest first stays. Putting islands that fill no part of the shape first was measured and moves the marked islands to the end (section 4).
- 5 to 150 mm2 in the check. Below 5 mm2 `clean_up` works by itself; above 150 mm2 an area is a thing, and a wrong one is found by `find_half_painted` and `find_odd_parts`.
- The default sizes of the tool stay, so that nothing changes for who calls it as before.
- It depends on 0086 only for the order of building: both change step 6 of the instructions, and 0086 gives the pictures of hidden islands. Without 0086 the picture misses the middle of 18 of the 42 islands on the real model.

Not tried: how many of the 42 pictures the AI judges right, and how much longer a check takes with this step.

## 10. Left for the maintainer

None.

## 11. Built

2027-01-01, branch `spec/0087-go-through-all-loose-areas`. Built as section 5 says.

**Red.** Five of the six new tests failed before the code was written: `patches` had no `skip`, its answer had no `skipped`, step 6 did not name `find_patches`, and `min_area_mm2` 30 raised no error.
`test_patches_from_a_smallest_size` passed already: `patches` had `min_area` before this spec, and the test guards it.

**Mutation.** With `found[:limit]` in place of `found[skip : skip + limit]`, `test_patches_go_on_with_skip` and `test_a_skip_past_the_end_is_empty` failed, and no other test in `test_tools.py` and `test_servers.py`.

**Smoke (section 8).** On the cube of the tests the first sheet has the numbers 1 to 12 and the second 13 to 15. Every number is at an island.
`tools/smoke.py` is ok. `pytest -m "not slicer" -n auto` on macOS: 701 passed, 2 skipped.

**Choices and deviations.**

- The cube of the tests: on an even grid of 12 cells over 40 mm the smallest area that `fill_change` can paint is one triangle of 5.6 mm2, so no island can be below 5 mm2, and the squares are all as large.
  The tests move the grid lines, so that the 15 squares have 15 sizes from 2.25 to 92 mm2, 3 of them below 5 mm2. It is still a cube of 40 mm with 12 cells a side.
- `patches` takes a `skip` below 0 as 0, as it keeps `limit` in range. The tool refuses it.
- The section 4 facts were checked again on `bbeed01`, with 0085, 0086 and 0093 in: they hold.

**Not tested.**

- The real model of section 4: its numbers (42 islands, the places of the four marked ones) were not repeated.
- Whether the AI goes through all of them, which ones it repaints, and how much longer a check takes.
- Windows and Linux: left to CI. PrusaSlicer: the tests marked `slicer` were not run.
- Times were not measured on a quiet computer.
