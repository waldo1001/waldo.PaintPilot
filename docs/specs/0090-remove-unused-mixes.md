---
issue: 90
title: Colour mixes that nothing uses can be removed
status: built
approved: 2027-01-01, by waldo in the chat with Claude, who asked "Do you approve the changed spec 0090 as written?": "Yes, approve 0090". The first text was approved the same day, to "Do you approve specs 0085, 0086, 0087 and 0090 as written?": "yes, approve all four and open the pull request"
depends: []
---

# 0090 Colour mixes that nothing uses can be removed

## 1. Why

A model that went through a few colour plans keeps every mix that was ever made. In one real project the list has 10 mixes and the model uses one, on 0.66% of its surface.
The nine others fill the row of colours in the page, the palette the AI reads and the list in PrusaSlicer. The user asked the AI about them, and it could only say that it cannot delete mixes.
Afterwards he can ask for it in the chat, or press a button in the *Print* tab.

## 2. Scope

A mix is **used** when something is painted with it, or when a setting in the project has it as its toolhead: of an object, a part, a modifier, a height range, a print mode, or the print settings. All other mixes are unused.

**In:** a tool for the AI and a button in the page that take all unused mixes out of the palette, as one step that Undo brings back; saying which mixes stay although nothing is painted with them.
**Out:** removing a mix that is still used somewhere; changing a toolhead setting of the project; removing one chosen mix; doing it without being asked, when saving or otherwise (section 9); toolheads, and the second colour of a toolhead; tidying a project in PrusaSlicer itself.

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

So mixes that nothing uses do not change the print, and a project without them is read, sliced and kept by PrusaSlicer. Nothing was printed.

**A mix as a toolhead**, on `origin/main` edbf66b, 2027-01-01. A cube of 20 mm on the XL 5T, project made by PrusaSlicer 3.0.0-beta1, with one mix (number 6, of toolheads 2 and 4) written by hand into one setting at a time, then sliced with the mix in `virtual_extruders` and without it. "Refuses" is `Some objects or settings use a disabled or non-existent extruder.` with the key.

| Where the number is in `PrusaSlicer3_project.json` | With the mix | Without it |
|---|---|---|
| `objects[].object_settings`: `extruder` or `perimeter_extruder` | slices, in toolheads 2 and 4 | refuses |
| `objects[].volumes[].volume_settings`: the same two, on a part | slices, in toolheads 2 and 4 | refuses |
| the same place with `extruder`, on a volume of type `ParameterModifier`, `NegativeVolume` or `SupportBlocker` | slices | refuses |
| `objects[].ranges[].configuration`: the same two | slices, 2 and 4 in the range | refuses |
| first container, `configuration.print_settings`: `perimeter_extruder`, alone or with `infill_extruder` and `solid_infill_extruder` | slices, in toolheads 2 and 4 | refuses |
| first container, `configuration.macro_overrides.<mode>.overrides`: the same three (a print mode) | PrusaSlicer itself crashes (`std::out_of_range`); with toolhead 3 there it slices | refuses |
| `infill_extruder` or `solid_infill_extruder` alone; `support_material_extruder`, `support_material_interface_extruder`, `wipe_tower_extruder` | refuses | refuses |
| `bed_temperature_extruder` | slices | slices, the same |
| a tool change to the mix in `custom_gcode` of the bed, modes 2 and 3 | slices as if it was not there | the same moves |

| Fact | Evidence |
|---|---|
| The setting counts also when another one goes over it or all paint covers it: print settings with the mix and the object on toolhead 1; object with the mix and its part on 1; either of them with the whole cube painted in 1 | All four slice with the mix, in toolhead 1 only, and are refused without it |
| PrusaSlicer's window offers the mixes as the toolhead of an object, so a user can get there without editing a file | `ExtruderDropdown` in `SidebarObject.cpp` at tag `version_3.0.0-beta1`, read only; not watched in the window |
| The keys that hold a toolhead are `extruder` and seven that end in `_extruder`; no other key of `print_settings` ends like that | `ConfigDefsFDM.cpp` at that tag, read only; the project that PrusaSlicer made |
| PrusaSlicer keeps the mix and the settings that name it when it saves with `--export-3mf` | Tried with an object, a height range, the print settings and a print mode at once |
| The code reads only the `extruder` of an object and of a `ModelPart`, as `Part.extruder`. `_own_settings` already collects the settings of objects, volumes of every type and height ranges | `_read` and `_own_settings` in `project3.py` |
| The page gets the toolhead of each part, and nothing about print settings | `state` in `web.py` |
| Section 5 works: for an object, a part, a height range and the print settings the cube with one named and one unused mix loses only the unused one, and after saving PrusaSlicer slices it. A modifier and a print mode keep their mix too | A throwaway version on top of commit 455dc4b, 2027-01-01 |
| `unused_mixes` and `toolhead_mixes` together take 7 ms on 1,920,000 triangles, next to 27 ms for `stats` | The same version, one run on a Mac |

## 5. Contract

**`palette.py`**

- `Palette.remove_mixes(self, numbers) -> None`: `self.mixes` without the mixes whose `id` is in `numbers`. A number that is no mix is ignored.

**`project3.py`**

- `_named(configuration: dict, objects: list[dict]) -> list[int]`: every number that a setting has as its toolhead, each once, in rising order.
  - Where: `print_settings`; the `overrides` of every entry of `macro_overrides`; and all that `_own_settings(objects)` gives. A place that is missing or `null` is skipped.
  - Which keys: `extruder`, and every key that ends in `_extruder`. Only whole numbers above 0; another value is skipped, not refused.
  - It does not matter whether PrusaSlicer accepts a mix in that setting, or whether another setting goes over it.
- `Project` gets a last field `named: list[int]`, empty by default. `_read` fills it with the configuration of the first container and **all** objects of the project, also those that are not shown.

**`session.py`**

- `_reread` also takes `named` from the file as it is now.
- `unused_mixes(self) -> list[int]`: the numbers of the mixes, of every kind, in rising order, that no whole triangle and no piece of a split triangle has as its state, and that are not in `project.named`.
- `toolhead_mixes(self) -> list[int]`: the numbers of the mixes, in rising order, that are in `project.named` and that no whole triangle and no piece of a split triangle has as its state. So these stay only because of a setting.
- `remove_unused_mixes(self) -> dict`, under the lock, after `_need_project()`:
  - None unused: `{"removed": [], "left": <number of mixes>, "note": "Every mix in the list is used."}`. No operation is added.
  - Otherwise: the palette of before is kept with `_palette_now()`, `palette.remove_mixes(...)` is called, and `_palette_operation(f"remove {n} unused mixes", -1, [], before)` adds the step. The answer, through `_told`: `{"operation": <number>, "removed": [...], "left": <number of mixes left>}`.
  - In both cases, when `toolhead_mixes()` is not empty, the answer also has `"kept_as_toolhead": [...]` with those numbers and `"why_kept": "Nothing is painted with these mixes, but an object, a part or a print setting has them as its toolhead, so they stay. To remove them, the user first chooses another toolhead there in PrusaSlicer."` Otherwise it has neither key.
- Undo puts the mixes back with their numbers and colours, and Redo takes them out again, by the palette of the operation as for a colour change.

**`mcp_server.py`**

- A tool `remove_unused_mixes() -> str`, that returns the answer as JSON. Its description: `Take the colour mixes that nothing uses out of the list. One undo step. Only when the user asks to tidy the colours: a mix that you made and did not paint with yet goes too. A mix that is the toolhead of an object, a part or a print setting stays; kept_as_toolhead in the answer lists those that are not painted.`
- In `INSTRUCTIONS`, under `Colours:`, after the line about `set_toolhead_color`: `- Mixes that nothing uses do not change the print. remove_unused_mixes takes them out of the list, only when the user asks. When its answer has kept_as_toolhead, tell the user which mixes stay and why.`

**`chat.py`**: in `STEPS`: `"remove_unused_mixes": "Tidying the colours"`.

**`web.py`**

- `operate` knows the op `remove_unused_mixes` and returns `session.remove_unused_mixes()`.
- `state()` of an open project has two more fields: `"unused_mixes": session.unused_mixes()` and `"toolhead_mixes": session.toolhead_mixes()`.

**`static/index.html`** and **`static/app.js`**

- In the *Print* tab, in the section *Real colours of the mixes*, above the button *Make a colour test*: `<div id="unusedMixes"></div>`.
- The page takes the numbers from `unused_mixes` and `toolhead_mixes` of the state and does not work them out itself. M is the number of entries of the palette with `components`. Drawn whenever the state is drawn, in this order:
  - With unused mixes, a paragraph `N of M mixes are not used on the model. They do not change the print.` (`1 of M mixes is not used on the model. It does not change the print.` for one).
  - With toolhead mixes, a paragraph `N mixes are not painted, but settings in PrusaSlicer use them as toolheads, so they stay.` (`1 mix is not painted, but a setting in PrusaSlicer uses it as a toolhead, so it stays.` for one).
  - With unused mixes, a button `Remove unused mixes`.
  - With neither, the element is empty.
- The button calls the op with `operate`, as the other buttons do, and is disabled while that runs. After it, the state is fetched as after every operation. An error shows as the errors of the other buttons do.

**Docs.** `CHANGELOG.md`, under Unreleased: `- Colour mixes that nothing uses can be removed: ask in the chat, or use *Remove unused mixes* in the Print tab. Undo brings them back. A mix that is the toolhead of an object, a part or a print setting stays.` Where the build already says "nothing is painted with" in `README.md` and `docs/TESTED.md`, it becomes "nothing uses". `docs/TESTED.md`, under *Known limits*, gets the three limits of section 9.

The same on macOS, Windows and Linux.

## 6. Acceptance criteria

1. Given three mixes of which one is painted, when `remove_unused_mixes` is called, then the palette has that one mix, under its own number, and the paint is the same.
2. Given that, when Undo is pressed, then the three mixes are back with their numbers and colours; Redo takes the two out again.
3. Given every mix is used, or there are no mixes, then nothing changes, no undo step is added, and the answer says `Every mix in the list is used.`
4. Given a mix that is only on a piece of a split triangle, then it counts as used and stays.
5. Given the project is saved after the removal and opened again, then it has the mixes that were left, and the paint is the same.
6. Given the *Print* tab and two unused mixes of three, then it says `2 of 3 mixes are not used on the model. They do not change the print.` with the button; after a press the text and the button are gone and the row of colours has two circles fewer.
7. Given the user asks in the chat to remove the unused mixes, then the AI has a tool for it, and the step shows as `Tidying the colours`.
8. Given no project is open, then the tool gives the error of `_need_project`.
9. Given a mix that nothing is painted with and that is the toolhead of an object, a part, a modifier, a height range, a print mode or a print setting, and another mix that nothing uses, when `remove_unused_mixes` is called, then only the other one goes, and the answer has the first under `kept_as_toolhead` with the reason.
10. Given that first mix is also painted somewhere, then it stays and the answer has no `kept_as_toolhead`.
11. Given the *Print* tab and one mix that only a setting uses, then it says `1 mix is not painted, but a setting in PrusaSlicer uses it as a toolhead, so it stays.`, with the button only when another mix is unused.
12. Given an object with a mix as its toolhead, when the unused mixes are removed and the project is saved, then PrusaSlicer slices it in the toolheads of that mix.

## 7. Tests

In `tests/test_palette.py`:

- `test_remove_mixes`: three mixes, `remove_mixes([7, 99])`: the ids left are 6 and 8.

In `tests/test_tools.py`, on `cube(cells=3)` opened with `open_mesh`:

- `test_unused_mixes_are_removed`: three mixes, `height_band` with the third: `remove_unused_mixes()` gives `removed` with the first two and `left` 1; `palette.mixes` has one, with the number of the third; `paint.states` is the same array as before.
- `test_undo_brings_the_mixes_back`: after that, `undo()`: three mixes with the same `id` and `components`; `redo()`: one.
- `test_nothing_to_remove_adds_no_step`: all mixes painted: `removed` is empty, the note is there, `operations` and `len(done)` are the same as before. The same with no mixes.
- `test_a_mix_on_a_split_triangle_stays`: a brush stroke with a mix that splits triangles and leaves no whole triangle in it: it is not in `unused_mixes()`.
- `test_the_project_keeps_the_mixes_that_are_left`: remove, `save()` to a temporary folder, `project3.read`: one mix with its number; a new `Session` that opens it has the same paint.
- `test_a_mix_that_is_a_toolhead_stays`, one case per place: `object_settings` with `extruder`, `object_settings` with `perimeter_extruder`, `volume_settings` of the part, `volume_settings` of an added volume of type `ParameterModifier`, `configuration` of a height range, `print_settings` with `perimeter_extruder`, and `overrides` of a print mode with `perimeter_extruder`. A project of `write_project3` with 6 written there before it is opened; then mixes 6 and 7 are made, nothing painted. `project.named` is `[6]`, `removed` is `[7]`, `kept_as_toolhead` is `[6]`, `why_kept` is there, `left` is 1. A second call removes nothing, adds no step and says `kept_as_toolhead` again.
- `test_a_painted_toolhead_mix_needs_no_reason`: the object on 6, `fill_all(6)`: the answer has no `kept_as_toolhead` and no `why_kept`, and `toolhead_mixes()` is empty.

In `tests/test_project.py`:

- `test_settings_without_a_toolhead_name_nothing`: `extruder` 0, `perimeter_extruder` as text, `macro_overrides` `null`: the project opens and `named` is empty.

In `tests/test_servers.py`:

- `test_the_page_removes_unused_mixes`: with `client`: the op `remove_unused_mixes` gives `removed`, and `/api/state` then has the shorter palette. Before it `unused_mixes` of the state has the unused one, after it none.
- `test_the_page_hears_which_mixes_are_toolheads`: with `client` and `session.project.named` set to a mix that is not painted: `/api/state` has it in `toolhead_mixes` and not in `unused_mixes`.
- `test_the_ai_can_remove_unused_mixes`: the tool `remove_unused_mixes` is in the list of tools over MCP, and `INSTRUCTIONS` holds `remove_unused_mixes takes them out of the list, only when the user asks`.

In `tests/test_slicer.py`, marked `slicer`:

- `test_the_slicer_keeps_a_project_without_the_unused_mixes`: the cube of the fixture with two more mixes that are not painted, removed and saved: `--export-3mf` gives a project with one mix under its number and the same paint.
- `test_the_slicer_accepts_what_is_left`: a cube made with `session.create` on `slicer.XL5`, unpainted, saved with a mix of 2 and 4; that number is then written as the `extruder` of its object in the file, and a new `Session` opens it and makes one more mix. After the removal and a save, the `tool_changes` of `slice_check` are for toolheads 2 and 4 only, and there is no error.

**Named mutation:** `unused_mixes` looks at whole triangles only: `test_a_mix_on_a_split_triangle_stays` fails. And one for the toolheads: `_named` leaves out `_own_settings(objects)`: the object, part, modifier and height range cases of `test_a_mix_that_is_a_toolhead_stays` fail.

## 8. Smoke

In headless Chrome, 1280 and 800 pixels wide, on a made-up cube with three mixes of which one is painted: the *Print* tab shows the sentence and the button; after a press both are gone and the row of colours has one circle; Undo in the page brings two circles and the sentence back. The same cube with a fourth mix as the toolhead of its object: the second sentence shows as well, and after a press it stays, without the button. No errors in the page.

## 9. Decisions

- A tool for the AI and a button in the page, over a tool only and over removing them at every save: waldo in the chat with Claude, 2027-01-01, to "who removes them?": "AI tool and button".

By waldo, 2027-01-01, after the review of the first build (commit 455dc4b) found that removing such a mix makes PrusaSlicer refuse the project:

- A mix counts as used, and stays, when an object, a part or a print setting has it as its toolhead, also when nothing is painted with it: "A", in the orchestrator session, to the question on issue 90.
- Height ranges, modifiers and print modes count too, and one rule for every toolhead setting: in the spec session, "Yes, all of them".
- PaintPilot says why such a mix stays, in the chat and in the page: in the spec session, "In the chat and the page".
- The third limit below is written down and not prevented: in the spec session, "Write it down as a limit".

Known limits:

- A removed mix frees its number, and a new mix can take it. Undo then brings the old mix back in place of the new one. Redo returns the new one, but it is lost when something is painted first.
- After such a reuse, undoing by hand to before the removal and then pressing *Take this back* on a later message can show old paint in the colour of the new mix. In 250 random histories with only Undo and Redo, the paint always kept its own colour (measured in the review of 455dc4b).
- A mix that is removed here and not saved, and is then given to an object in PrusaSlicer and saved there: PaintPilot remembers the removal when it opens the project again, and saving takes the mix out of the file. PrusaSlicer then refuses to slice. Undo before saving avoids it. Seen on a cube, 2027-01-01. Saving over the changed project without opening it again does the same (read in the code, not tried).

Proposed by Claude, approved with the spec:

- All unused mixes at once, and never one that is used. Choosing which one, or repainting what a mix is on, is another wish.
- Mixes of every kind, also one that was made in PrusaSlicer. Unused is unused, and Undo brings it back.
- It is an undo step without paint. So after it a message counts as having painted, and the pace Detailed looks at its work once more; the same holds for a colour change during the print (0063).
- The button is in the *Print* tab, in the section about the mixes, because that is where the page already deals with them.
- The program tells the page which mixes are unused and which stay as a toolhead, over the page counting them itself: so the rule is in one place, and the button never promises something else than the tool does.
- A tool change to a mix on the bed does not count, because PrusaSlicer does nothing with it (section 4).

## 10. Left for the maintainer

None.

## 11. Built

Built on branch `spec/0090-remove-unused-mixes`, 2027-01-01, in two rounds: first to the first text of this spec (commit 455dc4b), then to the text above.

**What was built**, as in section 5: `Palette.remove_mixes`; `_named` and `Project.named` in `project3.py`; `Session.unused_mixes`, `Session.toolhead_mixes` and `Session.remove_unused_mixes`, with `named` taken over by `_reread`; the tool with its description and its line in `INSTRUCTIONS`; the step `Tidying the colours`; the op of the page and the two new fields of its state; and `showUnused` with `<div id="unusedMixes">` in the *Print* tab. `CHANGELOG.md`, one sentence in `README.md`, and a row and the three known limits in `docs/TESTED.md` are changed.

- `index.html` also has one style rule: without it the new button and *Make a colour test* touched each other.
- The tests of the session are in `tests/test_tools.py`, as section 7 names it. That file had only tests of `tools/` before.
- One test is added to those of section 7, `test_a_toolhead_that_another_program_chose_is_seen_when_saving`: saving over a file that another program changed takes its toolhead settings, in both directions. It failed with `named` left out of `_reread`.
- `test_the_ai_can_remove_unused_mixes` also covers criterion 8 and the text of the step. It asks the server in the same process, not over stdio.
- The slicer test of the unused mixes works on a copy of the project of the fixture, which other tests use too. The slicer test of the toolhead mix asks `slicer.slice_check`, which is what the tool `slice_check` calls.

**Measured.** Both named mutations were applied. With `unused_mixes` on whole triangles only, `test_a_mix_on_a_split_triangle_stays` failed, and four other tests in the same file: a band of height splits triangles too. With `_named` without `_own_settings`, the object (both keys), part, modifier and height range cases of `test_a_mix_that_is_a_toolhead_stays` failed, and also `test_the_slicer_accepts_what_is_left`. The slicer tests passed with PrusaSlicer 3.0.0-beta1.

**Smoke**, section 8, in Playwright's headless Chromium, 1280 and 800 pixels wide, Claude Code as a stand-in. With three mixes: the sentence and the button showed, a press took them away and left one circle of a mix, Undo brought back three circles and the sentence. With a fourth mix as the toolhead of the object: both sentences showed, and after a press two circles and the second sentence stayed, without the button. No errors in the page; the console had only warnings of the graphics driver about speed. The shader error that one of the runs of the first round had did not come back in the four of this round.

**Known**, besides the limits of section 9:

- Section 4 says of Undo that mixes made since stay. A new mix that took the number of a removed one does not, which is the first limit of section 9.
- When the colour chosen to paint with by hand was one of the removed mixes, the next stroke says that the colour is not in the palette.
- In the history, a step that painted with a removed mix has a grey dot.
- When another program changes a toolhead setting while the project is open and the user presses *Check the print* without opening the file again, the sentence and button in the *Print* tab can stay out of date until the next paint step or save. A press then removes nothing wrongly.

**Not tested:** the request in the chat with the real Claude Code, which is not signed in on the machine of the build. The page in Chrome itself, Safari or Firefox. The real project of section 1. A print. Windows and Linux are left to CI. Times were not measured; another build ran on the same computer.
