---
issue: 34
title: Start from an STL or OBJ without PrusaSlicer
status: draft
approved:
depends: []
---

# 0034 Start from an STL or OBJ without PrusaSlicer

## 1. Why

PaintPilot lets PrusaSlicer 3.0 turn an STL into a project. Somebody with a Bambu Lab printer has to install a slicer he never uses, and on Linux
the Flatpak of PrusaSlicer does not work with PaintPilot yet. Afterwards he opens an STL, says how many filaments he has, and paints.

## 2. Scope

**In:** reading STL (binary and text) and OBJ; an own project file without printer settings; the choice *Another printer* in the page and in MCP;
clear words where PrusaSlicer is still needed.
**Out:** plain 3MF files; colours or textures in an OBJ; inches; repairing a broken mesh; more or fewer filaments after the start; turning such a
project into a PrusaSlicer project later; slicing; the file for Bambu Studio and OrcaSlicer (spec 0029).

Useful for Bambu and Orca only together with spec 0029: without its button the paint cannot leave PaintPilot. Build spec 0029 first or together.
For people with a Prusa printer nothing changes.

## 3. Safety

- Change or delete a file? No. The model never changes (D8). The project is a new file and never replaces one.
- Network or address? No.
- New reach? PaintPilot now reads STL and OBJ files itself. They come from the internet, so sizes in the file are checked against the real size
  before memory is taken, and a `mtllib` line in an OBJ is not followed.
- Dependency? No, numpy does it. No code of PrusaSlicer.
- Stored format? Yes: a project made by PaintPilot, and one new key in `printer.json`. Existing projects and choices keep working.

## 4. Verified

Tried on a Mac with Apple silicon, PrusaSlicer 3.0.0-beta1, with throwaway scripts. "Hidden" is `PAINTPILOT_SLICER` pointing to nothing.

| Fact | Evidence |
|---|---|
| Painting, a mix, saving and opening again work on a project that PrusaSlicer did not make, with PrusaSlicer hidden | Tried on a made-up ball in the layout of `write_project3` in `tests/conftest.py`: same mm2 per colour afterwards |
| Without PrusaSlicer, mix colours are an estimate | `match_color` answers `colors_from: own estimate`; `mixing.py` |
| A binary STL of 1,960,382 triangles is read and its corners joined in 3 s. PrusaSlicer needs 4 to 5 s for its project | Tried, mesh of a real model written as STL outside the repository |
| Our triangles have the same order as those of PrusaSlicer, to 0.00001 mm | Tried on that mesh, a ball of 1,280 and one of 1,310,720 triangles |
| PrusaSlicer splits a few corners more: 979,943 against 979,901 | The same mesh |
| Writing that project takes 5 s and opening it 3 s; the file is 35 MB | Tried |
| Both drop a triangle with two equal corners | Tried: 322 in the file, 321 in both |
| An OBJ face with four corners becomes two triangles from its first corner; negative numbers and `1//1` work | Tried in PrusaSlicer with a box |
| PrusaSlicer refuses a project without full settings: "The loaded project is empty." Adding only a bed does not help | Tried on its command line |
| Paint on such a project can move to a real one: same triangles, same mix number with the same number of toolheads, and it slices | Tried on the ball with 5 toolheads |
| 2, 16 and 32 filaments open, paint, mix and save. Finding a mix takes 0.4 s with 16 and 3.2 s with 32 | Tried |
| The print check, the colour test and *Open in PrusaSlicer* need full settings | `slicer.print_report`, `printers.same_as`, `slicer.show` |

## 5. Contract

**New `models.py`.** `read(path: str) -> tuple[np.ndarray, np.ndarray]`: corners (float64, n x 3) and triangles (int32, m x 3), in the order of the file.

- STL is binary when the count at byte 80 fits: `84 + 50 * count <= size`, and exactly equal when the file starts with `solid`. Else it is text when it
  starts with `solid`. Else `PaintError("{name} is damaged or not complete.")`.
- Equal corners (same three float32 values, -0 is 0) become one, numbered by first appearance. Normals and colour bytes are ignored.
- OBJ: `v` and `f` lines; `a/b/c` takes `a`; negative counts back; a face with more corners becomes a fan from its first. All objects become one part.
- A triangle with two equal corners is dropped.
- Nothing left: `PaintError("{name} has no triangles.")`. A number that is not finite, or a corner that does not exist: the message for damaged.

**New `ownproject.py`.** `create(mesh: str, project: str, filaments: int, scale: float = 1.0) -> dict`: 2 to 16, else
`PaintError("Choose 2 to 16 filaments.")`. Written to a temporary file in the same folder, then put in place only when the name is still free.

- The layout `project3.read` reads: `[Content_Types].xml`, `_rels/.rels`, `3D/3dmodel.model`, `Metadata/PrusaSlicer3_project.json`.
- `Application` is `PaintPilot-<version>`. One object, one part, named after the file without its ending, escaped. Coordinates `.9g`.
- The middle of the box is at x = 0, y = 0 and the lowest point at z = 0, through the transform of the build item.
- `config_name` is `{n} filaments, no printer`; every material is `PLA`; the part prints unpainted with filament 1.
- Colours, the first n of: `#FFFFFF #1A1A1A #D62828 #1D5FBF #F2C230 #2E8B45 #F07A1A #7A4A2A #8C8C8C #7B3FA0 #F29CB7 #35B5C9 #E8D5AD #7A1F2B #9BC53D #22335C`.

**`project3.py`.** `Project` gets `own: bool`: `Application` starts with `PaintPilot-`. Such a file gives no "tested with" warning.

**`printers.py`.** `OTHER = "other"`.

- `options(printer)`: always has `{"name": "other", "title": "Another printer (Bambu Lab and others)"}` as last row. For it the answer has
  `"counts": [2, ..., 16]` and `"count"` (the last choice, else 4), and no `layers` or `filaments`.
- PrusaSlicer missing: `other` is the only row and is chosen; no error.
- `create(..., count: int | None = None)`: with `other` it calls `ownproject.create` and keeps `{"printer": "other", "count": n}` in `printer.json`.

**`session.py`.** `create` passes `count` on. `info()["project"]` and the state for the page get `"own": bool`.

**`mcp_server.py`.** `create_project` gets `filaments: int | None = None`: "For a printer that is not from Prusa, or without PrusaSlicer: printer 'other' and
the number of filaments, 2 to 16." `list_printers` shows `other` too.

**What still needs PrusaSlicer.** For an own project `/api/slicer`, `/api/print`, the operation `colour_test` and the MCP tool `slice_check` give
`PaintError("This project has no printer settings, so PrusaSlicer cannot open it.")`, before anything is saved or started.

**Page.**

- `#printerBox`: with *Another printer*, `Layers` and `Filament` make place for `Filaments`, a list of 2 to 16. Under it:
  `Choose how many filaments your printer can use in one print. You cannot change this number later.` The sentence about PrusaSlicer is then hidden.
- An own project: *Open in PrusaSlicer*, the print check and the colour test are hidden. The print tab says
  `Time and filament use are in your own slicer.` Finding thin details stays.
- Message after the start, added to the one that is there: `Do not open that file in a slicer: the paint is not visible there. Use For Bambu / Orca.`

**`check.py`.** Without PrusaSlicer: `It is needed for Prusa printers, exact mix colours and the print check. For another printer you can start without it.`

**Docs.** README: the requirement in step 3, *Another printer*, the module list. Changelog. `docs/TESTED.md`: only what was really tried.
On approval a new decision in `docs/DECISIONS.md` that adds to D2 and D9: a project for another printer is made by PaintPilot itself.

## 6. Acceptance criteria

1. Given no PrusaSlicer, when he opens an STL, then he only chooses the number of filaments and can paint.
2. Given a painted own project, when he saves and opens the STL again, then the same paint is back.
3. Given PrusaSlicer and a Prusa printer, then making a project goes as before.
4. Given a damaged, empty or cut-off model, then a message says so and there is no new file.
5. Given an own project, then the page has no button that needs PrusaSlicer, and a direct request gets the message and saves nothing.
6. Given an existing `<name>-painted.3mf`, then that one opens and is not replaced.
7. Given a full disk or a crash, then there is no half project.

## 7. Tests

In `tests/test_models.py` and `tests/test_ownproject.py`, on made-up meshes, with PrusaSlicer hidden:

- `test_binary_and_text_stl_are_the_same`; `test_a_binary_file_that_starts_with_solid`.
- `test_corners_are_joined`: a ball of 1,280 triangles has 642 corners, triangles in the order of the file, -0 equals 0.
- `test_obj_faces`: four corners, negative numbers, `a/b/c`, two objects; a `mtllib` to a missing file does not matter.
- `test_damaged_files`: cut off, a count that is far too high, not finite, a corner that does not exist, no triangles.
- `test_paint_save_open`: criterion 2, with a mix, for 2, 4 and 16 filaments.
- `test_place_and_name`: middle, lowest point, a name with `&`.
- `test_never_over_a_file`, `test_no_half_project` (the last step raises).
- `test_options_without_prusaslicer`, `test_the_choice_is_remembered`, `test_an_old_printer_json`, in `tests/test_printers.py`.
- `test_own_projects_stay_out_of_prusaslicer`: the three requests and the tool; the unsaved paint is still unsaved.

**Named mutation:** `models.read` does not join equal corners: `test_corners_are_joined` fails.

## 8. Smoke

With `PAINTPILOT_SLICER` pointing to nothing, in the browser: open a made-up STL, choose 4 filaments, paint two parts and a mix, save, open the STL
again, look from two sides. With spec 0029: export it and check it as in its section 8. Then once with PrusaSlicer and a Prusa printer.

## 9. Decisions

- STL without PrusaSlicer gets a spec: waldo, 2026-12-29 ("yes, write the spec for STL without PrusaSlicer").
- The model never changes, the paint goes beside it: D8.

**Open, for the maintainer:**

1. *Another printer* always in the list (recommended: many people have more than one printer), or only without PrusaSlicer?
2. 2 to 16 filaments, 4 at first (recommended: one AMS holds 4), or up to 32? With 32, finding a mix takes 3 s.
3. **The number is fixed at the start.** Recommended for now, because mixes are numbered after the filaments. Somebody who picks too few starts over.
   The other way: make changing it part of this spec, which means renumbering the paint of all mixes.
4. **The file is a `.3mf` that no slicer shows with paint.** Recommended: keep the name `<name>-painted.3mf` (D8) and warn. The other way: also write
   the paint for Bambu and Orca in this file, so one file does both. That may make the button of spec 0029 unnecessary here, but nobody tried it.
5. From such a project to a Prusa printer later: a spec of its own (recommended). The table shows that it can work.

**Untried:** a text STL of a real size (slower than binary, not measured), an OBJ of a real size, Windows and Linux, the window of PrusaSlicer with such
a file, and how mix colours look from the estimate. Real downloads: only one real mesh was tried, and it was written as STL by a script.

## 10. Left for the maintainer

Try three STL files that you really downloaded, one of them text, and say whether anything looks wrong.

## 11. Built
