---
issue: 90
title: Colour mixes that nothing is painted with can be removed
status: built
approved: 2027-01-01, by waldo in the chat with Claude, who asked "Do you approve specs 0085, 0086, 0087 and 0090 as written?": "yes, approve all four and open the pull request"
depends: []
---

# 0090 Colour mixes that nothing is painted with can be removed

## 1. Why

A model that went through a few colour plans keeps every mix that was ever made. In one real project the list has 10 mixes and the model uses one, on 0.66% of its surface.
The nine others fill the row of colours in the page, the palette the AI reads and the list in PrusaSlicer. The user asked the AI about them, and it could only say that it cannot delete mixes.
Afterwards he can ask for it in the chat, or press a button in the *Print* tab.

## 2. Scope

**In:** a tool for the AI and a button in the page that take all unused mixes out of the palette, as one step that Undo brings back.
**Out:** removing a mix that is still painted somewhere; removing one chosen mix; doing it without being asked, when saving or otherwise (section 9); toolheads, and the second colour of a toolhead; tidying a project in PrusaSlicer itself.

## 3. Safety

- Change or delete a file? No. The project file changes only when the user saves, as with every other change of the palette.
- Network or address? No.
- New reach? No.
- Dependency? No.
- Stored format? No. A project with fewer mixes is a project as PrusaSlicer writes it (section 4). The memory keeps undo steps with a palette already.

## 4. Verified

On `origin/main` f6f19d2, 2026-12-31 and 2027-01-01.

| Fact | Evidence |
|---|---|
| `Palette.define_mix` adds a mix or replaces the one with `mix_id`. Nothing removes one: no method, no tool, no button | `palette.py`; the tools in `mcp_server.py`; a search for `mix` in `static/app.js` |
| A mix keeps its own number in the project file: `virtual_extruders` is a list of mixes with an `id` | `read` and `write` in `project3.py` |
| An operation can carry the palette of before and after it, and Undo and Redo put it back; mixes that were made since stay | `Operation.palette`, `_palette_operation`, `_set_palette`, `undo`, `redo` in `session.py` |
| `_commit` takes an operation without paint changes | `_commit` in `session.py`: with `color` -1 the area is the sum over the changes |
| Which colours are painted: `paint.stats()` has a row per state that is in use; the page gets the same as `stats` in `/api/state` | `stats` in `session.py`; `get_state` in `web.py` |
| The page has the palette and the stats, and draws the row of colours from the palette | `strip` in `static/app.js` and `static/index.html` |
| The *Print* tab has a section *Real colours of the mixes*. Its colour test prints a block only for a mix that is painted, so it already leaves the unused ones out | `static/index.html`; `make` in `strip.py` |
| Open variations are dropped when an operation is added | `open_variations` in `aftercare.py`: `varied_at` holds `operations` |
| In the real project the nine unused mixes were unused already in the file from before the chat in which the user asked | The paint of that copy uses the states 1 to 5 and 8 only |

With PrusaSlicer 3.0.0-beta1 on a Mac, on a cube of 20 mm on the XL 5T, painted with toolheads 1 and 3 and one mix:

| Test | Result |
|---|---|
| One used mix, against the same with nine unused mixes | The same 18,921 lines of moves; only an id in the settings differs |
| Mixes 6, 7 and 8 with only 8 painted, against the same after 6 and 7 were taken out, so that the numbers have a gap | The same 18,921 lines of moves. The project reads back with mix 8 |
| That project with the gap, saved again by PrusaSlicer with `--export-3mf` | Mix 8 is kept under its number, and the paint is the same |

So unused mixes do not change the print, and a project without them is read, sliced and kept by PrusaSlicer. Nothing was printed.

## 5. Contract

**`palette.py`**

- `Palette.remove_mixes(self, numbers) -> None`: `self.mixes` without the mixes whose `id` is in `numbers`. A number that is no mix is ignored.

**`session.py`**

- `unused_mixes(self) -> list[int]`: the numbers of the mixes, of every kind, that no whole triangle and no piece of a split triangle has as its state, in rising order.
- `remove_unused_mixes(self) -> dict`, under the lock, after `_need_project()`:
  - None unused: `{"removed": [], "left": <number of mixes>, "note": "Every mix in the list is used."}`. No operation is added.
  - Otherwise: the palette of before is kept with `_palette_now()`, `palette.remove_mixes(...)` is called, and `_palette_operation(f"remove {n} unused mixes", -1, [], before)` adds the step. The answer, through `_told`: `{"operation": <number>, "removed": [...], "left": <number of mixes left>}`.
- Undo puts the mixes back with their numbers and colours, and Redo takes them out again, by the palette of the operation as for a colour change.

**`mcp_server.py`**

- A tool `remove_unused_mixes() -> str`, that returns the answer as JSON. Its description: `Take the colour mixes that nothing is painted with out of the list. One undo step. Only when the user asks to tidy the colours: a mix that you made and did not paint with yet goes too.`
- In `INSTRUCTIONS`, under `Colours:`, after the line about `set_toolhead_color`: `- Mixes that nothing is painted with do not change the print. remove_unused_mixes takes them out of the list, only when the user asks.`

**`chat.py`**: in `STEPS`: `"remove_unused_mixes": "Tidying the colours"`.

**`web.py`**: `operate` knows the op `remove_unused_mixes` and returns `session.remove_unused_mixes()`.

**`static/index.html`** and **`static/app.js`**

- In the *Print* tab, in the section *Real colours of the mixes*, above the button *Make a colour test*: `<div id="unusedMixes"></div>`.
- The page works it out from the state it has: the entries of the palette with `components`, and of those the ones whose `id` is not a `color` in `stats`. Drawn whenever the state is drawn.
  - No mixes at all, or none unused: the element is empty.
  - Otherwise a paragraph `N of M mixes are not used on the model. They do not change the print.` (`1 of M mixes is not used on the model. It does not change the print.` for one), and a button `Remove unused mixes`.
- The button calls the op with `operate`, as the other buttons do, and is disabled while that runs. After it, the state is fetched as after every operation. An error shows as the errors of the other buttons do.

**Docs.** `CHANGELOG.md`, under Unreleased: `- Colour mixes that nothing is painted with can be removed: ask in the chat, or use *Remove unused mixes* in the Print tab. Undo brings them back.`

The same on macOS, Windows and Linux.

## 6. Acceptance criteria

1. Given three mixes of which one is painted, when `remove_unused_mixes` is called, then the palette has that one mix, under its own number, and the paint is the same.
2. Given that, when Undo is pressed, then the three mixes are back with their numbers and colours; Redo takes the two out again.
3. Given every mix is painted, or there are no mixes, then nothing changes, no undo step is added, and the answer says `Every mix in the list is used.`
4. Given a mix that is only on a piece of a split triangle, then it counts as used and stays.
5. Given the project is saved after the removal and opened again, then it has the mixes that were left, and the paint is the same.
6. Given the *Print* tab and two unused mixes of three, then it says `2 of 3 mixes are not used on the model. They do not change the print.` with the button; after a press the text and the button are gone and the row of colours has two circles fewer.
7. Given the user asks in the chat to remove the unused mixes, then the AI has a tool for it, and the step shows as `Tidying the colours`.
8. Given no project is open, then the tool gives the error of `_need_project`.

## 7. Tests

In `tests/test_palette.py`:

- `test_remove_mixes`: three mixes, `remove_mixes([7, 99])`: the ids left are 6 and 8.

In `tests/test_tools.py`, on `cube(cells=3)` opened with `open_mesh`:

- `test_unused_mixes_are_removed`: three mixes, `height_band` with the third: `remove_unused_mixes()` gives `removed` with the first two and `left` 1; `palette.mixes` has one, with the number of the third; `paint.states` is the same array as before.
- `test_undo_brings_the_mixes_back`: after that, `undo()`: three mixes with the same `id` and `components`; `redo()`: one.
- `test_nothing_to_remove_adds_no_step`: all mixes painted: `removed` is empty, the note is there, `operations` and `len(done)` are the same as before. The same with no mixes.
- `test_a_mix_on_a_split_triangle_stays`: a brush stroke with a mix that splits triangles and leaves no whole triangle in it: it is not in `unused_mixes()`.
- `test_the_project_keeps_the_mixes_that_are_left`: remove, `save()` to a temporary folder, `project3.read`: one mix with its number; a new `Session` that opens it has the same paint.

In `tests/test_servers.py`:

- `test_the_page_removes_unused_mixes`: with `client`: the op `remove_unused_mixes` gives `removed`, and `/api/state` then has the shorter palette.
- `test_the_ai_can_remove_unused_mixes`: the tool `remove_unused_mixes` is in the list of tools over MCP, and `INSTRUCTIONS` holds `remove_unused_mixes takes them out of the list, only when the user asks`.

In `tests/test_slicer.py`, marked `slicer`:

- `test_the_slicer_keeps_a_project_without_the_unused_mixes`: the cube of the fixture with two more mixes that are not painted, removed and saved: `--export-3mf` gives a project with one mix under its number and the same paint.

**Named mutation:** `unused_mixes` looks at whole triangles only: `test_a_mix_on_a_split_triangle_stays` fails.

## 8. Smoke

In headless Chrome, 1280 and 800 pixels wide, on a made-up cube with three mixes of which one is painted: the *Print* tab shows the sentence and the button; after a press both are gone and the row of colours has one circle; Undo in the page brings two circles and the sentence back. No errors in the page.

## 9. Decisions

- A tool for the AI and a button in the page, over a tool only and over removing them at every save: waldo in the chat with Claude, 2027-01-01, to "who removes them?": "AI tool and button".

Proposed by Claude, approved with the spec:

- All unused mixes at once, and never one that is painted. Choosing which one, or repainting what a mix is on, is another wish.
- Mixes of every kind, also one that was made in PrusaSlicer. Unused is unused, and Undo brings it back.
- It is an undo step without paint. So after it a message counts as having painted, and the pace Detailed looks at its work once more; the same holds for a colour change during the print (0063).
- The button is in the *Print* tab, in the section about the mixes, because that is where the page already deals with them.
- The page counts the unused mixes itself from the palette and the stats it has, so no new question to the program is needed.

## 10. Left for the maintainer

None.

## 11. Built

Built on branch `spec/0090-remove-unused-mixes`, 2027-01-01.

**What was built**, as in section 5: `Palette.remove_mixes`, `Session.unused_mixes` and `Session.remove_unused_mixes`, the tool with its line in `INSTRUCTIONS`, the step `Tidying the colours`, the op of the page, and `showUnused` with `<div id="unusedMixes">` in the *Print* tab. `CHANGELOG.md`, one sentence in `README.md` and a row in `docs/TESTED.md` are changed.

- `index.html` also has one style rule: without it the new button and *Make a colour test* touched each other.
- The tests of the session are in `tests/test_tools.py`, as section 7 names it. That file had only tests of `tools/` before.
- `test_the_ai_can_remove_unused_mixes` also covers criterion 8 and the text of the step. It asks the server in the same process, not over stdio.
- The slicer test works on a copy of the project of the fixture, which other tests use too.

**Measured.** The named mutation (`unused_mixes` looks at whole triangles only) made `test_a_mix_on_a_split_triangle_stays` fail, and four other tests in the same file: a band of height splits triangles too.

**Smoke**, section 8, in Playwright's headless Chromium, 1280 and 800 pixels wide, Claude Code as a stand-in: the sentence and the button showed, a press took them away, Undo brought them back and Redo took them away. The row of colours went from 8 circles to 6: five toolheads stay, and the mixes went from 3 to 1. "One circle" in section 8 is the one mix. In the first of four runs the console had one `THREE.WebGLProgram: Shader Error` of the line material. It did not come back in the three runs after it, nor in two loads each of this branch and of `main`.

**Known:**

- Taking mixes out frees their numbers, and a new mix takes the lowest free one. When a mix is made after the removal and then the removal is undone, the old mix has that number again, and the new one is gone until Redo. This differs from "mixes that were made since stay" of section 4. Paint with the new mix is an undo step of its own and is undone first.
- When the colour chosen to paint with by hand was one of the removed mixes, the next stroke says that the colour is not in the palette.
- In the history, a step that painted with a removed mix has a grey dot.

**Not tested:** the request in the chat with the real Claude Code, which is not signed in on the machine of the build. The page in Chrome itself, Safari or Firefox. The real project of section 1. A print. Windows and Linux are left to CI. Times were not measured; another build ran on the same computer.
