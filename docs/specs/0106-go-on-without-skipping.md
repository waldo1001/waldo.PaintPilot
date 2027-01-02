---
issue: 106
title: The AI sees every loose area and every doubtful part, also when it repairs between two pages
status: built
approved: 2027-01-02, by waldo in the chat with Claude, who asked "Do you approve spec 0106 as written?": "Yes, approve 0106"
depends: []
---

# 0106 The AI sees every loose area and every doubtful part, also when it repairs between two pages

## 1. Why

In a check of the whole model the AI goes through three lists, at most twelve rows at a time: `find_half_painted`, `find_odd_parts` and `find_patches`. It goes on with `skip`, a number of rows.
What it repaired leaves the list, so the rows move up, and the next page jumps over as many rows as were repaired. The user then finds those wrong spots by hand.
Afterwards the program remembers which rows were shown. The AI says `go_on` and gets rows that it did not see yet, until `left` is 0, as it does with `inspect`.

## 2. Scope

**In:** `go_on` in place of `skip` in the three tools; `left` in their answers; when the memory is emptied; the steps in the instructions; `tools/case.py`, which pages through the same lists.
**Out:** what is in the lists, their order and their sizes; the default `limit` of each tool; `inspect`; whether the AI judges a picture right.

## 3. Safety

- Change or delete a file? No.
- Network or address? No.
- New reach? No.
- Dependency? No.
- Stored format? No. What was shown is kept in memory only, and is gone when a model is opened.
- **Usage:** a check can take a few more calls, for the rows that were jumped over before and for rows that a repair makes.

## 4. Verified

On `origin/main` eed8989, 2027-01-02, with scripts on made-up meshes only.

| Fact | Evidence |
|---|---|
| `patches` cuts its list with `found[skip : skip + limit]`, `half_painted` and `odd_parts` with `skip + min(limit, FRAMES_KEPT)`. Each makes its list anew at every call | `patches` in `session.py`; `half_painted` and `odd_parts` in `parttools.py` |
| `find_patches` and `find_odd_parts` describe `skip` as `Go on after this many`. `find_half_painted` adds `, for the ones you looked at and want to keep` | `mcp_server.py` |
| At most 12 pictures are kept, so a view of an earlier page is gone after the next one | `FRAMES_KEPT` in `session.py` |
| `_listed` in `tools/case.py` calls `half_painted` and `odd_parts` with `skip`. Nothing else in `src` or `tools` uses it | a search for `skip` |
| The numbers of parts depend on the shape and the detail, not on the paint | `_parts` in `parttools.py` |
| The chat calls `begin_tour()` for a new message, and not when *Finish in detail* goes on after a limit (`going_on`), all under `session.lock` | `Chat.send` in `chat.py` |

Measured: page 1 of twelve rows, then some of them repaired, then the other pages. "Missed" is: still in the list, and on no page.

| List | Rows before, after | Repaired | `skip` = all that was shown | `skip` = only what is kept |
|---|---|---|---|---|
| `find_patches`, the cube with 15 islands of `tests/test_tools.py` | 15, 11 | 4 | 3 missed | 0 missed |
| `find_half_painted`, `medallion`, detail fine | 63, 59 | 4 | 4 missed | 0 missed |
| `find_odd_parts`, `medallion`, detail fine | 22, 20 | 4 | 5 missed | 3 missed, 2 shown twice |

So all three lists have the problem when the AI counts what it saw. Counting only what it keeps is not enough for `find_odd_parts`: a repair there can make new rows, which come in between.

With a trial of section 5, outside the repository, and repairs on every page:

| List | Repaired on each page | Calls | Missed at the end | Shown twice |
|---|---|---|---|---|
| `find_patches` | 0, 4 | 2, 3 | 0 | 0 |
| `find_odd_parts` | 0, 1, 4, 8 | 2, 5, 8, 5 | 0 | 0 |
| `find_half_painted` | 0, 4, 12 | 6, 7, 7 | 0 | 0 |

Also tried: 36 areas of the same size came in three pages without a double; and when a repair joined a shown area with one that was not shown yet, the joined area was shown.

## 5. Contract

**`session.py`**

- `Session.rows_shown: dict[str, set] = {}`, set where `toured` is set when a model is opened.
- `_next_rows(self, tool: str, keys: list[tuple], limit: int, go_on: bool) -> tuple[list[int], int, int]`. `keys` has one key per row of the whole list, in its order.
  - Equal keys are told apart by how many times the key came before in `keys`: the entry that is remembered is `(key, times)`.
  - Without `go_on` the set `rows_shown[tool]` is emptied first.
  - It gives: the places in `keys`, from 0, of the first `limit` entries that are not in the set; how many such entries are left after those; and how many entries the set had before these were added. Then these are in the set.
- `patches(self, color=None, max_area=20.0, min_area=0.05, limit=9, go_on=False)`. `skip` and `"skipped"` are gone.
  - Key of an area: `(colour, round(area, 2), the lowest number of a triangle that it touches)`. `tool` is `"patches"`.
  - `patch` in a row goes on over the pages: the number of entries shown before, plus 1 for the first row of this page. The number in the picture is the same.
  - The answer gets `"left"`. `found` and `total_mm2` stay those of the whole list as it is now, with what was shown and kept.

**`parttools.py`**

- `half_painted(self, detail="medium", max_area=80.0, min_wrong=0.2, limit=9, go_on=False)`. Key: `(detail, part)`. `tool` is `"half_painted"`.
- `odd_parts(self, detail="medium", limit=9, go_on=False)`. Key: `(detail, part, other, reason)`. `tool` is `"odd_parts"`.
- Both still show at most `FRAMES_KEPT` rows, and get `"left"` in the answer, after `"found"`.

For all three: with nothing left to show there are no rows and no `image`, `left` is 0, and it is no error. A row that was shown is not shown again with `go_on`, also when its paint changed; an area that has another size or colour is another row.
Other arguments together with `go_on` are allowed: the list is then the one of those arguments, without what was shown since the last call without `go_on`.

**`chat.py`**, `Chat.send`: right after `self.agent.start(...)` gave the process, still under the lock: when not `going_on`, `self.session.rows_shown = {}`. So a new message starts at zero, the rounds of a detailed job go on, and a message that cannot start changes nothing.

**`mcp_server.py`**

- In the three tools `skip` is replaced by `go_on: Annotated[bool, Field(description="Only rows that were not shown since the last call without go_on")] = False`.
- In the description of `find_patches`: `found is how many there are: go on with skip.` becomes `Call it again with go_on until left is 0.`
- At the end of the descriptions of `find_half_painted` and `find_odd_parts`: ` Call it again with go_on until left is 0.`
- Step 6 of `INSTRUCTIONS` (line breaks as the coder likes, the rest of the step stays):
  - b: `Repair twelve at a time with one fill_parts call and go on until only wanted ones are left; then once more with detail fine.` becomes
    `Repair twelve at a time with one fill_parts call, then call it again with go_on, until left is 0; then once more with detail fine, the first time without go_on.`
  - d: `find_odd_parts: go through all with reason "runs on into", then the lookalikes.` becomes
    `find_odd_parts: go through all with go_on, until left is 0. First come those with reason "runs on into", then the lookalikes.`
  - e: `Go through all of them with skip, twelve at a time.` becomes `Go through all of them with go_on, twelve at a time, until left is 0.`

**`tools/case.py`**, `_listed`: the first call without `go_on`, then with it, until `left` is 0.

**Docs.** `CHANGELOG.md`, under Unreleased: `- In a check of the whole model the AI no longer jumps over spots when it repairs something between two pages of a list.`
`README.md`: `and with skip it goes through all of them` becomes `page by page until it saw all of them`.

The same on macOS, Windows and Linux.

## 6. Acceptance criteria

1. Given 15 areas and a first page of 12, when two of those are repaired and `find_patches` is called with `go_on`, then the other three are shown, with the numbers 13 to 15, and `left` is 0.
2. Given any repairs between the pages of one of the three lists, when it is called with `go_on` until `left` is 0, then every row that is in the list at that moment was shown, and no row twice.
3. Given a repair that joins a shown area with another one, when `go_on` is used, then the joined area is shown.
4. Given all rows were shown, when `go_on` is used, then there are no rows and no picture, and `left` is 0.
5. Given a call without `go_on`, then the list starts at its first row again, also after pages were shown.
6. Given a new message in the chat, then what was shown for an earlier message does not count. Given *Finish in detail* that goes on after a limit, then it does count.
7. Given the tools, then none has an argument `skip`.

## 7. Tests

In `tests/test_tools.py`, on `speckled` unless said otherwise, `max_area=150` and `limit=12`:

- `test_patches_go_on` (replaces `test_patches_go_on_with_skip`): two pages: numbers 1 to 12 and 13 to 15, sizes going down over both, `found` 15 in both, `left` 3 and then 0.
- `test_a_repair_between_two_pages_skips_nothing`: page 1, its first two rows repaired with `bucket_fill(view, x, y, 1)`, then `go_on`: numbers 13 to 15, `area_mm2` 4.41, 3.24 and 2.25, `found` 13, `left` 0.
- `test_after_the_last_page_there_is_nothing` (replaces `test_a_skip_past_the_end_is_empty`): after both pages, `go_on` once more: no rows, no `image`, `found` 15, `left` 0.
- `test_without_go_on_the_list_starts_again`: page 1 twice without `go_on`: the same areas, numbers 1 to 12, `left` 3.
- `test_patches_without_new_arguments_are_as_before`: stays, with `left` 6 in place of `skipped` 0.
- `test_areas_of_the_same_size_are_all_shown`: `cube(40, cells=12)` in colour 1, and on its top every square with an even column and an even row in colour 2 (36 squares): three pages, `left` 24, 12 and 0, numbers 1 to 36.
- `test_a_joined_area_is_shown`: the same cube in colour 1 with four areas on top, in squares `(column, row, columns, rows)`: `(0, 0, 3, 2)` in 2, `(3, 0, 1, 1)` in 3, `(6, 0, 2, 2)` in 2, `(6, 6, 2, 1)` in 2. `limit=2`: page 1, its first row refilled with colour 3, then `go_on`: colour and `area_mm2` are (3, 77.78) and (2, 22.22).
- The tests of `tools/case.py` stay as they are and stay green.

In `tests/test_parts.py`:

- In `test_a_hidden_back_in_another_colour_is_listed` the last line becomes: `half_painted(go_on=True)` has no parts, `found` 1 and `left` 0.
- `test_half_painted_goes_on_after_a_repair`: `medallion` in colour 1; in each part of detail fine larger than 3 mm2, except part 0, the triangles whose x is above the 60% quantile of that part in colour 2. `half_painted("fine", 1e9, limit=12)`, the first four rows to colour 1 with `fill_parts`, then `go_on` until `left` is 0. All parts that a fresh run through the list gives were shown, none twice.
- `test_odd_parts_go_on_after_a_repair`: `medallion` in colour 1; for every pair of `continuations` at detail fine without part 0, of which neither part was chosen yet, the part with the lower number in colour 2. `odd_parts("fine", 12)`, then in its first four rows the part in colour 2 to colour 1, then `go_on` until `left` is 0. As above, with `(part, other, reason)`.

In `tests/test_chat.py`:

- `test_a_new_message_sees_the_lists_from_the_start`: `rows_shown = {"patches": {1}}`, a message: then `{}`.
- `test_going_on_keeps_what_the_lists_showed`: the job of `limited`, `rows_shown = {"patches": {1}}`, then `pressed`: still `{"patches": {1}}`.
- `test_a_message_that_cannot_start_keeps_what_the_lists_showed`: `agent.start` raises `PaintError`: still `{"patches": {1}}`.

In `tests/test_servers.py`:

- `test_the_check_goes_through_loose_areas`: also, in step 6 before `f. inspect`, the texts of section 5 for b, d and e, and no `skip`. White space is made single before comparing.
- `test_the_lists_go_on_without_a_number`: of the tools that the server lists, `find_half_painted`, `find_odd_parts` and `find_patches` have `go_on`, and none of all tools has `skip`.

**Named mutation:** `_next_rows` takes the rows from the place `len(set)` on, in place of those that are not in the set: `test_a_repair_between_two_pages_skips_nothing` fails.

## 8. Smoke

On `speckled`: save the sheet of page 1, repair its first two rows, save the sheet of the `go_on` page, and look at both. Right: the second sheet has the numbers 13, 14 and 15, each at an island that is not on the first sheet.

## 9. Decisions

By waldo in the chat with Claude, 2027-01-02:

- To "How should it go on to the next page?": "Program remembers". Over telling the AI to count only what it keeps (misses rows when a repair changes the order, section 4), and over looking at all pages before the first repair (only 12 pictures are kept).
- To "Which lists should the fix cover?": "All three".
- To "When you send a new message, should that start at zero?": "Yes, start at zero", as with the close-ups (0054).

Proposed by Claude, approved with the spec:

- `skip` goes, so that there is one way of going on. Other AI programs read the list of tools when they connect.
- `patch` counts on over the pages, so that no two pictures of one run have the same number.
- This replaces the parts about `skip` in section 5 of 0087. That spec stays as it is.

There is no bar in this spec that was measured on a learning case (D21): it changes how the rows are gone through, not what is a flaw.
Not tried: whether the real AI calls `go_on` until `left` is 0. Two areas of the same colour and size (to 0.01 mm2) in the same lowest triangle can still be mixed up when one of them is repaired.

## 10. Left for the maintainer

None.

## 11. Built

2027-01-02, branch `spec/0106-go-on-without-skipping`, on `origin/main` f8673ab, which has spec 0107. Built as section 5 says. The facts of section 4 still held there.

**Red.** 13 tests failed before the code was written (13 failed, 221 passed, in `test_tools.py`, `test_parts.py`, `test_chat.py` and `test_servers.py`): the new tests for the three lists and for the instructions, the two tests that changed, and `test_a_new_message_sees_the_lists_from_the_start`.
`test_going_on_keeps_what_the_lists_showed` and `test_a_message_that_cannot_start_keeps_what_the_lists_showed` passed already: they guard what must not change.

**Mutation.** With the rows taken from the place `len(set)` on, `test_a_repair_between_two_pages_skips_nothing` failed (`[13] == [13, 14, 15]`), and so did `test_a_joined_area_is_shown`, `test_half_painted_goes_on_after_a_repair` and `test_odd_parts_go_on_after_a_repair` (4 failed, 80 passed).

**Smoke (section 8).** The two sheets on `speckled`: the first has areas 1 to 12, from 92.16 to 5.76 mm2, with `left` 3. After the repair of its first two rows the second has 13, 14 and 15, of 4.41, 3.24 and 2.25 mm2, each at an island that no row of the first sheet points at, with `left` 0.

**Checks on macOS.** `ruff check`, `check_text.py`, `check_specs.py` and `tools/smoke.py` pass. `pytest -m "not slicer" -n auto`: 750 passed, 2 skipped. With the PrusaSlicer 3.0 beta, `pytest -n auto`: 764 passed, 3 skipped.

**Choices and deviations.** In section 7, `test_patches_without_new_arguments_are_as_before` uses `max_area=150`, as the first line of that list says: only then is `left` 6. With the call as it was, without `max_area`, there are 10 areas and `left` would be 1.

**Not tested.**

- The real Claude Code: whether it calls `go_on` until `left` is 0.
- The table of section 4 was not run again.
- Windows and Linux: left to CI. PrusaSlicer 2.9 is not installed here.
