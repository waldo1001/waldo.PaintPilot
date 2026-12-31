---
issue: 80
title: PaintPilot makes the print file when a toolhead changes colour
status: built
approved: 2026-12-31, by waldo in the chat with Claude, who asked "Do you approve spec 0080 as written?": "I want to test PaintPilot, so yes, I DO want to create the file with paintpilot when it's fixed"
depends: [63]
---

# 0080 PaintPilot makes the print file when a toolhead changes colour

## 1. Why

The window of PrusaSlicer 3.0.0-beta1 deletes the colour changes of a print with more toolheads. Whoever slices there gets a print in the wrong colours, without a warning, while PaintPilot said "Checked".
Afterwards PaintPilot makes the G-code itself, checks that very file, and says that this model must not be sliced in the window.

## 2. Scope

**In:** a button that makes a checked G-code of a project with colour changes; warnings on the page and by the AI.
**Out:** projects without colour changes: those go through PrusaSlicer as now; sending to the printer; repairing PrusaSlicer; writing the change in another form that its window keeps; bringing back changes in a project that was saved in the window.

## 3. Safety

- Change or delete a file? It makes one new G-code beside the project. It never writes over a file: when the name is taken, it adds a number.
- Network or address? No.
- New reach? Writes in the folder of the project, where *Save* writes too.
- Dependency? No.
- Stored format? No.
- **Print:** a G-code that fails the check is not kept.

## 4. Verified

On 6bcd9dc, 2026-12-31, on a Mac with PrusaSlicer 3.0.0-beta1, with a painted bust of the maintainer on the XL 5T.

| Fact | Evidence |
|---|---|
| The project has two changes, and so has the backup that the window made just after opening it | `custom_gcode` in both files |
| The G-code exported from the window has no `M600` | Read |
| The command line gives two `M600`, at 50.8 and 57.2 mm, with toolheads 4 and 3 active. All settings at its end are the same as in the file from the window, except text or binary | `slicer.slice_check` on a copy; both files compared |
| When the preview loads, the window erases all colour changes unless the print has one toolhead, and writes the emptied list back to the project | Public source, 3.0.0-beta1 and `master` of 2026-12-16: `DoubleSliderForLayers::set_mode_and_only_extruder`, `PreviewRenderModule::on_slider_layers_ticks_changed` |
| *Check the print* already slices on the command line and compares toolhead, height and colour, but throws the G-code away | `PrintCheck._run` in `web.py`, `print_report` in `slicer.py` |

## 5. Contract

**`slicer.py`.** `print_report(project, keep=None)`: with `keep`, a path, the G-code is moved there when the report is made. Without it, as now.

**`web.py`.** `POST /api/print` takes `{"keep": true}` beside the empty body of now.

- With `keep`: a `PaintError` without a colour change to write (`This project has no colour changes. Slice it in PrusaSlicer.`), and with unsaved work (`Save first.`).
- It slices as *Check the print* does. Only when `changes_right` is true and the saved file is what was sliced, the file is put beside the project: `<name of the project>.gcode`, else `<name> 2.gcode`, and so on, made in a way that never replaces a file. It is written under a temporary name first, so that a broken off run leaves no half G-code.
- The result gets `"file": <path>`. When the check fails, no file is left and `file` is missing.
- `POST /api/reveal` with `{"what": "gcode"}` shows the last file made here. Nothing from the page is used as a path.

**The page**, section *Colour changes* in the *Print* tab, only with a change that has a height:

- `Do not slice this model in the PrusaSlicer window. PrusaSlicer 3.0 beta 1 deletes the colour changes there, and it would print in the wrong colours.`
- Button `Make the G-code`. While it works: `Slicing in the background...` as now.
- After that: `Checked and ready: <name>.gcode. Copy it to the printer as it is.` with a button `Show in folder`.
- When the paint or the colours changed since: `This G-code is older than your paint. Make it again.`
- The line `Checked: the change is in the G-code, in the right toolhead.` of 0063 becomes `Checked: the colour changes work when PaintPilot makes the G-code.`

**Open in PrusaSlicer** still opens the model, to look at it. With colour changes the answer on the page ends with `Only look there: do not slice, export or save. Make the G-code in the Print tab.` The box for opening by hand gets the same line.

**The AI.** `add_color_change` and `save_project` return `"print_with"` when there are changes: `Tell the user to use Make the G-code in the Print tab. The PrusaSlicer window deletes the colour changes.` The same sentence goes in `INSTRUCTIONS` under the rules for colour changes.

**Docs.** The README and `CHANGELOG.md`, under Unreleased: `- PaintPilot makes the G-code of a model with colour changes itself, and checks it. The window of PrusaSlicer 3.0 beta 1 deletes them.`

macOS, Windows and Linux, with the Flatpak too: the same.

## 6. Acceptance criteria

1. Given a saved project with colour changes, when he presses *Make the G-code*, then there is a G-code beside it with each change once, at its height, in its own toolhead.
2. Given a G-code of that name exists, then it stays byte for byte, and the new one gets a number.
3. Given the check of the new G-code fails, then no file is left and the page says `Do not print this`, as now.
4. Given unsaved paint, then no file is made and the page says `Save first.`
5. Given a project without colour changes, then the page has no new button or warning.
6. Given a project with colour changes, when he opens it in PrusaSlicer from the page, then he reads that he must not slice or save there.
7. Given the AI added a colour change, then it tells him where to make the G-code.

## 7. Tests

- `tests/test_print_file.py`, with a stand-in for the slicing: `test_the_file_is_beside_the_project`, `test_an_existing_file_stays`, `test_a_wrong_change_leaves_no_file`, `test_a_failed_slice_leaves_no_file`, `test_unsaved_work_is_refused`, `test_without_changes_it_is_refused`, `test_reveal_takes_no_path_from_the_page`.
- `tests/test_slicer.py`, marked `slicer`: `test_the_kept_file_has_the_change`: the cube of 0063, one `M600` in the file that was kept.
- `tests/test_servers.py`: `print_with` is there with a change and not without.
- The page in headless Chrome, 1280 and 800 pixels wide, with and without changes.

**Named mutation:** the file is kept before the check: `test_a_wrong_change_leaves_no_file` fails.

## 8. Smoke

A model of `tests/scenes.py` on the XL 5T with one change: *Save*, *Make the G-code*, *Show in folder*. Count `M600` in the file and compare its height with the page. No real conversation is needed.

## 9. Decisions

- This goes before the other work: waldo in the chat with Claude, 2026-12-31: "Make sure this fix goes in first".

Proposed by Claude, approved with the spec:

- **PaintPilot makes the G-code**, because that way is proven. The other way is to write the change as custom G-code that the window keeps. Then its preview still shows the first colour, and whether the printer changes the right toolhead is not known.
- **Text G-code, not binary**, because the check reads text. The file is larger.
- **Opening in PrusaSlicer stays possible**, with a warning, because he may want to look at the model there.
- **The warning does not depend on the version**, until a version of PrusaSlicer is shown to keep the changes.

**Untried:** a real print of such a file; whether the printer shows a picture of the model for it.

## 10. Left for the maintainer

- One small real print with a colour change, as in 0063.
- Whether to report the cause to Prusa.

## 11. Built

Built as in section 5: *Make the G-code* puts a checked text G-code beside the project and never replaces a file, the warnings on the page and by the AI, and `print_with`.

**Different from this spec.**

- A G-code that is kept, and *Check the print* with colour changes to check, never put the object on the bed. Where the command line refuses the object as it is in the file ("outside of the print volume"), its error is shown and no file is made. Without changes the slicing on the bed stays, as in 0063.
- On a project whose changes PaintPilot leaves alone, the refusal is the note that opening the file already gives, not "This project has no colour changes".
- Unsaved work is refused before "no colour changes".
- When the file was saved with other paint while it was being sliced, no file is kept and the page says "This G-code is older than your paint. Make it again."
- The answer of `/api/print` also has `"keep": true`. `keep` and `file` are left out once another model is open; the G-code still goes beside the project that was sliced.
- On a disk without hard links the name is given by renaming: on Windows that never replaces; elsewhere the name is first taken as a new empty file, and only that one is replaced.

**New text.** "No G-code has been made yet." (the answer of `/api/reveal` before any file).

**Wrong in section 4.** *Check the print* compares toolhead and height, not colour.

**Measured, on a Mac with PrusaSlicer 3.0.0-beta1.**

- A head of 60 mm from `tests/scenes.py` on the XL 5T, pressed in headless Chrome at 1280 and 800 pixels wide: `head.gcode` and then `head 2.gcode`, 6.9 MB each, each with one `M600` at the 27 mm the page shows. After unsaved work: "Save first." and no file. Without changes: no section, button or warning.
- A cube of 250 mm on the XL 5T that floats at 120 mm, with a change at 160 mm: no file and PrusaSlicer's error, from *Make the G-code* and from *Check the print*.
- *Show in folder* and *Open in PrusaSlicer* ran with stand-ins: no file manager and no window were started.
- The full tests with PrusaSlicer: 624 passed, 2 skipped (one is for Linux, one for Windows).

**Review.** First round: FIX on `a5d1583`. A model that the command line refused as it is in the file was sliced again on the bed, while the colour change stayed at its height. The check passed, and a wrong G-code was kept as "Checked and ready". Repaired, with two smaller points: the refusal for changes that are left alone, and a page that stopped asking when a run ended while it asked.

**Open.**

- A project whose changes PaintPilot leaves alone gets no warning, and the window deletes those too. A question for the maintainer.
- Repaired afterwards: the `slice_check` tool of the AI. With `gcode_path`, or when the file has colour changes, also ones left alone, it no longer puts the object on the bed. `gcode_path` must be a new file: it slices into a temporary folder and names the result as *Make the G-code* does, without replacing.
- "This G-code is older than your paint" also shows after *Save* without any change.
- *Check the print* after *Make the G-code* takes the "Checked and ready" line and its button away. The file stays.
- When PaintPilot is stopped while it copies, a hidden `.paintpilot-*.part` can stay beside the project. It is never a half `.gcode`.

**Not tested:** a real print of such a file; the PrusaSlicer window; Windows, Linux and the Flatpak beyond what CI runs; a real disk without hard links; a real file manager; a conversation with the AI; Safari and Firefox.
