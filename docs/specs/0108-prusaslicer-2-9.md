---
issue: 108
title: PaintPilot also paints PrusaSlicer 2.9 projects, with colour changes only
status: built
approved: 2027-01-01 and 2027-01-02, by waldo in the chat with Claude. To the result of the investigation with the proposed design (2.9 beside 3.0, no mixes): "yes, write the design and implement it". To the proposal to bring it to public main by a pull request: "yes, port it onto origin/main and open a pull request". He said yes to the design, not to this text: this spec was written after the build, and the pull request is where he reads it
depends: []
---

# 0108 PaintPilot also paints PrusaSlicer 2.9 projects, with colour changes only

## 1. Why

PrusaSlicer 3.0 is a beta. Most people who print in several colours use 2.9, the stable version, and cannot use PaintPilot at all: it
refuses their projects and only makes 3.0 projects. 2.9 has no colour mixes, but painting with the loaded filaments works the same way.
After this a user of 2.9 opens a project or an STL, paints by chatting or by hand, and opens the result in 2.9.

## 2. Scope

**In:**

- Opening a PrusaSlicer 2.x project (2.7 to 2.9) to paint in, and saving it as a 2.x project. Only the paint, the painting version and the
  colours of the toolheads change in the file.
- Making a 2.9 project from an STL, OBJ or plain 3MF, with a printer, layer height and filament of 2.9. The user chooses 3.0 or 2.9 in the
  printer window; the AI with `create_project(slicer=...)`.
- The print check (`slice_check`, *Check the print*, *Make the G-code*) of a 2.x project with PrusaSlicer 2.9.
- *Open in PrusaSlicer* for a 2.x project: on a Mac it opens in the 2.9 app, elsewhere the steps by hand.
- In a 2.x project: no colour mixes and no colour changes during the print. The page and the tools say so.

**Out:**

- Turning a 2.x project into a 3.0 project or back. `import_v2_paint` stays as it is.
- Colour changes during the print (D20) in a 2.x project.
- Finding PrusaSlicer 2.9 by itself on Windows and Linux, and making a 2.9 project there. `PAINTPILOT_SLICER2` names the program; making a
  project needs the layout of the Mac app.
- The row "PrusaSlicer 3.0" of `paintpilot check` and of *What does PaintPilot need?*: they still look at 3.0 only.
- Other 2.x based slicers.

## 3. Safety

- Can it change or delete a file of the user, other than what he asked to save? No. Saving goes through a temporary file and a replace, as
  for 3.0. PrusaSlicer 2.9 gets a settings folder of PaintPilot's own, never the user's.
- Does it add a network call, or listen on another address than 127.0.0.1? No.
- Does it let a web page or the AI reach files or programs that it could not reach before? Yes: PrusaSlicer 2.9 is started as a separate
  program, in the same three cases as 3.0 (D2), and *Open in PrusaSlicer* starts its window. Allowed by D22.
- Does it add a dependency? No.
- Does it change a stored format (memory, library, project file)? `printer.json` gets a field `slicer` ("3.0" or "2.9"). A file without it
  loads as before. A look from the library that has a mix is used in a 2.x project with the nearest toolhead in place of the mix.

## 4. Verified

With PrusaSlicer 2.9.8 on a Mac with Apple silicon, 2027-01-01, unless it says otherwise.

| Fact | Evidence |
|---|---|
| A 2.x project keeps its paint as an attribute `slic3rpe:mmu_segmentation` on a triangle in `3D/3dmodel.model`, in the same strings as 3.0 | 121 projects saved by 2.7.1 to 2.9.4 read with `codec.py`, written back: all paint equal |
| PrusaSlicer writes that attribute before `fuzzy_skin` | 8 of those 121 differed by bytes until the writer did the same; after that an unchanged save gives the same bytes for all 121 |
| 2.9 refuses only a painting version above 1; 0 and 1 read alike | Read in the 3MF reader of PrusaSlicer 2.9 (`src/libslic3r/Format/3mf.cpp`); a project written with version 1 opens and slices |
| A project painted by PaintPilot keeps its paint in 2.9 | A painted figure of 328,000 triangles, opened and exported again by 2.9.8 on the command line: the paint strings are equal |
| With an empty settings folder 2.9 knows no printer | `--query-printer-models` answers "Configuration wasn't found" |
| With the profiles of the app copied into that folder, and every model switched on in `PrusaSlicer.ini`, it lists them | 128 profiles that can change filament |
| `--export-3mf` of 2.9 writes no printer settings | The made file has no `Metadata/Slic3r_PE.config`; `--save` with the three profiles gives them as a flat list |
| 2.9 leaves the model at the corner of the bed | Seen in the made file; `--center` with the middle of `bed_shape` puts it right |
| For some printers `--save` gives `wiping_volumes_matrix = 0`, and slicing then stops with exit code 139 at the first tool change | XL 5T without Input Shaper. With the matrix filled in from `multimaterial_purging` and `filament_purge_multiplier` it slices |
| The two `--query-` calls of 2.9 end with exit code 1 also when they worked | The answer file is complete; export, slice and save end with 0 |
| 2.9 has no `--tool-print-profile` | `--help` of 2.9.8 |
| A 2.9 project made, painted in two colours and sliced has tool changes | MK4S MMU3, MK3S+ MMU3, CORE One MMU3, CORE One INDX 4T, XL 2T and XL 5T Input Shaper, by hand; XL 5T in `test_made_painted_and_sliced_with_the_real_2_9` |
| The public code calls `slicer.available`, `find`, `missing` and `settings_folder` without an argument, and many tests replace them by functions without one | `grep -rn "slicer, \"available\"" tests` on main |

## 5. Contract

A **generation** is 3 (PrusaSlicer 3.0) or 2 (PrusaSlicer 2.x). To the user they are named "3.0" and "2.9".

**`project2.py`**, beside `read_v2`, which stays:

- `read(path) -> project3.Project` with `generation=2`, `mixes=[]` and `can_change = "Not in a PrusaSlicer 2.9 project."`. Every part has
  its own vertices and `Part.first`, the place of its first triangle in the mesh of its object. Colours: `extruder_colour`, where that is
  empty `filament_colour`, else `#808080`. Errors, as `ProjectError`: "`<path>` is not a 3MF file"; "`<path>` is not a PrusaSlicer project:
  it has no printer settings. Make a project from it with create_project."; "Painting version N is newer than this program knows"; "The
  project has no model parts to paint". A damaged file gives the text of `project3.damaged`.
- `write(source, target, parts, paint, colors=None)`: copies every entry, and changes in the model only the paint attribute of each
  triangle (before `fuzzy_skin`) and the painting version (1 when there is paint), and in the settings only the line `extruder_colour`.
  Without a change the model has the same bytes. "PrusaSlicer 2.9 cannot hold this paint: it uses a colour number above 16".

**`projects.py`** (new), the one place that knows both kinds:

- `generation(path) -> int`: 3, 2, or 0 for something else. `read(path)`, `write(project, target, paint, mixes=None, colors=None,
  later=None)`, `same_content(one, other)`. Writing mixes or colour changes during the print into a 2.x project: "A PrusaSlicer 2.9 project
  cannot hold colour mixes or colour changes during the print".

**`project3.py`**: `Part.first: int = 0`, `Project.generation: int = 3`.

**`palette.py`**: `Palette(..., can_mix=True)`. `define_mix` without `can_mix` raises `ValueError` with `NO_MIXES`: "This project is for
PrusaSlicer 2.9, which cannot mix colours: paint with the toolheads. For mixes, make the project for PrusaSlicer 3.0."
`mixing.match(colors, wanted, count=5, mixes=True)` compares only toolheads without `mixes`.

**`slicer.py`**: the functions for 3.0 keep their name and take no argument. Beside them `find2()`, `settings_folder2()`, `available2()`,
`missing2()`, and `has(generation)`, `why_not(generation)`, `generation_of(project)`. `run(arguments, output, timeout, generation=3)`.
`create_project2(mesh, output, printer, print_profile, material, scale=1.0)`.

- macOS: the newest app in the usual places whose version starts with 2.9. Settings in the cache folder of PaintPilot, `slicer2`.
- Windows and Linux: only `PAINTPILOT_SLICER2`. `missing2()` says: "PrusaSlicer 2.9 is only looked for on a Mac for now. Set
  PAINTPILOT_SLICER2 to the program of PrusaSlicer 2.9."
- Every system: `PAINTPILOT_SLICER2` names the program and `PAINTPILOT_SLICER2_DATA` the settings folder.
- `show(project)` of a 2.x project: on macOS `open -a <the 2.9 app> <project>`; elsewhere, or without 2.9, `ByHand`.

**`printers.py`**: `printers(generation=3)`, `settings(printer, generation=3)`, `generation_for(wanted)`, `options(printer=None,
slicer_version=None)`, `create(..., scale=1.0, slicer_version=None)`. `options` also returns `slicer` and `slicers`, a list of `{name,
title, installed}` with the titles "PrusaSlicer 3.0 (beta), with colour mixes" and "PrusaSlicer 2.9, colour changes only". Which
generation: the one asked for; else the one in `printer.json`; else 2.9 when only 2.9 is installed; else 3.0. Another name: "There is no
PrusaSlicer 'X' here; choose 3.0 or 2.9." The proposed layer height for 2.9 is 0.20mm SPEED, never a profile for a soluble or breakaway
interface.

**Session and tools**: `Session.create(..., slicer=None)`. `info()` and `open_project` also give `slicer` and `colour_mixes`. The tools
`create_project` and `list_printers` take `slicer: "3.0" | "2.9" | None`. `match_color` in a 2.x project adds the note "This project is for
PrusaSlicer 2.9, which cannot mix colours: only the toolheads are compared."

**Page**: `/api/state` has `colour_mixes`. Without mixes the section *Mix a colour* is headed *Match a colour* and its button reads *Find
the closest filament*. The printer window has a choice *For* with the two titles above; changing it lists the printers of that version. The
ops `printer_options` and the opening of a model take `slicer`. The steps by hand name PrusaSlicer 2.9 for a 2.x project.

## 6. Acceptance criteria

1. Given a project saved by PrusaSlicer 2.9 with two parts and paint, when it is opened, then printer, colours, place, parts and paint are
   as in the file, `slicer` is "2.9" and `colour_mixes` is false.
2. Given that project, when one triangle is painted and it is saved, then only that triangle differs in the model, and a save without a
   change gives a model with the same bytes.
3. Given a 2.x project without paint, when it is painted and saved, then the painting version in the file is 1; and a changed colour of a
   toolhead is in `extruder_colour`.
4. Given a 2.x project, when a mix is defined, then it is refused with the text of `NO_MIXES`, and matching a colour proposes toolheads only.
5. Given a file with painting version 2, or a 3MF without printer settings, when it is opened, then it is refused with its own sentence.
6. Given both versions installed and nothing remembered, when the printers are asked for, then 3.0 is proposed; after making a project for
   2.9, 2.9 is proposed.
7. Given a 2.x project, when the print is checked, then PrusaSlicer 2.9 slices it; *Open in PrusaSlicer* on a Mac opens the 2.9 app.
8. Given PrusaSlicer 2.9.8 installed, when a project is made from an STL for the XL 5T, painted in two colours, saved and checked, then the
   G-code has tool changes.
9. Given a 3.0 project, then everything works as before.

## 7. Tests

All in `tests/test_project2.py`, on made-up cubes and spheres in a temporary folder.

- `test_reads_printer_colours_place_and_parts`: a 2.x file of two parts; open; printer, colours, bounds, parts, paint, `slicer`.
- `test_only_the_paint_changes_on_save`: paint one triangle, save; the other triangles and entries are equal, the order before
  `fuzzy_skin`, and an unchanged save equals the original.
- `test_painting_version_and_colours_are_written`: version 0 without paint; paint, change a colour, save; version 1 and the colour line.
- `test_no_colour_mixes_in_a_2_9_project`: `define_mix` refused, `match_color` toolheads only with the note, a look with a mix lands on a
  toolhead.
- `test_a_newer_painting_version_and_a_plain_3mf_are_refused`: the two sentences.
- `test_choosing_the_slicer_for_a_new_project`: stand-ins for both programs; proposed, asked for, remembered, a wrong name, `_usual`.
- `test_purge_volumes_are_filled_in_when_2_9_leaves_them_out`: settings with a matrix of 0; filled in, 0 on the diagonal.
- `test_the_page_is_told_that_there_are_no_mixes`: `/api/state` for a 2.x and a 3.0 project.
- `test_a_2_9_project_is_sliced_and_opened_by_2_9`: a stand-in for `run`; generation 2 is passed; `show` on a made-up Mac.
- `test_made_painted_and_sliced_with_the_real_2_9` (marked `slicer`, skipped without 2.9): criterion 8.

**Named mutation:** in `project2._repainted`, return every triangle as it was (skip writing the attribute). Then
`test_only_the_paint_changes_on_save` and `test_painting_version_and_colours_are_written` fail.

## 8. Smoke

Start the app with `PAINTPILOT_DATA` on an empty folder, open an STL, choose *PrusaSlicer 2.9, colour changes only* in the printer
window: the list of printers changes to those of 2.9. *Start painting*: the side panel offers the toolheads only, under *Match a colour*.
Paint two parts, save, and open the file in PrusaSlicer 2.9: the colours are where they were painted.

## 9. Decisions

By waldo, in the chat with Claude:

- PaintPilot also supports PrusaSlicer 2.9, without colour mixes, only colour changes between toolheads: 2027-01-01, "Investigate if we
  could make the PaintPilot also compatible with 2.9 (the current stable) version of Prusaslicer. That would mean: no color mixing, only
  color changing.", and after the result "yes, write the design and implement it". This is D22.
- It comes to main by a pull request from a port: 2027-01-02, "yes, port it onto origin/main and open a pull request".

By Claude, not asked one by one. Each is open to a no in the review of the pull request:

- A project stays the kind it is. A 2.x project is saved as 2.x, a 3.0 project as 3.0; nothing is converted.
- For a new project the last used version is proposed, and 3.0 when nothing is remembered and both are installed, so that nothing changes
  for who uses PaintPilot today.
- The functions for 3.0 in `slicer.py` keep their form and the ones for 2.9 stand beside them with a 2 behind the name, over one function
  with a generation: the tests replace the 3.0 functions in dozens of places by functions without an argument.
- The settings folder of 2.9 is filled with the profiles that come inside the app, with every printer model switched on. No download.
- PrusaSlicer 2.9 is only looked for on a Mac, because that is the only place where it could be tried.
- No colour changes during the print in a 2.x project: the way PaintPilot writes and checks them was only measured with 3.0.
- `paintpilot check` is left as it is; a 2.9 only user sees "PrusaSlicer 3.0: missing" there. That is a wish of its own.
- Spec and code are in one pull request, and the spec was written after the code. That is not the order of D12.

## 10. Left for the maintainer

- Read this spec and say yes or no to it; the `approved` line says what he said yes to so far. The issue has no label `approved` yet.
- Open a painted 2.9 project in the window of PrusaSlicer 2.9 and look at the colours; press *Open in PrusaSlicer* on a 2.x project.
- A print.
- Whether Windows and Linux get 2.9 too, and the row in `paintpilot check`.

## 11. Built

Built on branch `spec/0108-prusaslicer-2-9`, 2027-01-01 and 2027-01-02. It was first written on an older copy of the code and then brought
over by hand to main as of `eed8989`.

**What was built**, as in section 5. Also touched: `aftercare.py` (the copies of the palette keep `can_mix`), `library.py` (a look with a
mix), `cli.py`, `folders.py` and `__init__.py` (texts that said "PrusaSlicer 3.0 project"), the text of the `slicer` marker in
`pyproject.toml`, and in existing tests: `tests/conftest.py` (the quiet fixture also hides 2.9) and two quoted texts in
`tests/test_folders.py` and `tests/test_servers.py`.

**Deviations:** the order of D12 (see section 9). No review by another agent was done before the pull request was opened.

**Measured**, on a Mac with Apple silicon, PrusaSlicer 2.9.8 and 3.0.0-beta1:

- `uv run pytest -m "not slicer" -n auto`: 729 passed, 2 skipped. `uv run pytest -m slicer`: 15 passed, of which one with 2.9.
- The named mutation: the two named tests fail, 7 pass.
- 121 projects of other people, saved by 2.7.1 to 2.9.4: all read; after a save without a change the same bytes; in 6 with several parts
  one part was filled and the others kept their paint. These stay on that computer (D21).
- By hand, with the built code before the port: projects made, painted and sliced for six printers (section 4).
- The page, in the browser of the session on a Mac, with a temporary data folder: the choice of version, 128 printers for 2.9, a project
  for the XL 5T Input Shaper made from a made-up knob, and the side panel without mixes.

**Not tested:** *Open in PrusaSlicer* with a real window of 2.9; a print; Windows and Linux with a real 2.9; PrusaSlicer 2.7 and 2.8 as
programs (only files they saved).
