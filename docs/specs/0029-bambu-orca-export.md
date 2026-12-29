---
issue: 29
title: Save a painted model for Bambu Studio and OrcaSlicer
status: draft
approved:
depends: []
---

# 0029 Save a painted model for Bambu Studio and OrcaSlicer

## 1. Why

PaintPilot only writes PrusaSlicer 3.0 projects. People with a Bambu Lab printer, or who use OrcaSlicer, cannot use the paint. Afterwards one button
gives them a 3MF with the model and its paint, which they open in their own slicer with their own printer and settings.

## 2. Scope

**In:** a button, an MCP tool and a 3MF with the meshes, names, places and paint. A list of which filament number needs which colour.
**Out:** printer, process and filament settings; real colour mixes and filling in the colours (spec 0030); opening the other slicer; reading a Bambu
or Orca project; supports, seams and fuzzy skin; slicing or time estimates for these slicers; starting without PrusaSlicer.

An STL still needs PrusaSlicer 3.0 to become a project first. Spec 0034 takes that away.

## 3. Safety

- Change or delete a file? Only the file he asks to export. The open project and its unsaved state do not change.
- Network or address? No.
- New reach? The page can write one new file beside the open project. No path comes from the page.
- Dependency? No. The slicers are AGPL: their source was read to learn the format, no code of it is used.
- Stored format? No. The export is a new kind of file that PaintPilot does not read back.

## 4. Verified

Bambu Studio is the source of `v02.09.02.65`, OrcaSlicer that of `v2.5.5`. "Tried" is OrcaSlicer 2.5.5 on a Mac with `--inspect-paint`, on files from
a throwaway script.

| Fact | Evidence |
|---|---|
| Both keep paint in the attribute `paint_color` of `<triangle>` | `MMU_SEGMENTATION_ATTR` in `src/libslic3r/Format/bbs_3mf.cpp` of both |
| The split tree is the same as in PrusaSlicer | `TriangleSelector::serialize()` of PrusaSlicer 2.9.3 and both others, compared |
| Paint arrives exactly: a skull of 1,960,382 triangles, 34,690 of them split, 8 colours, has the same mm2 for each colour as in PaintPilot | Tried, against `Session.stats()`, to 0.001 mm2 |
| Numbers 1 to 16 have the same text everywhere. PaintPilot writes 17 and up as `..EC`. The others write 17 as `EC`, and 18 and up as `F` then a digit | `_leaf_text` in `codec.py`; `serialize()` of both |
| Numbers up to 32 arrive in Orca, 33 does not | Tried with 1, 2, 3, 15 to 19, 32 and 33 |
| More parts, more objects, a mirrored part, names with `&` and an accent arrive. Orca gives all parts the name of the object | Tried |
| Neither gives an unpainted triangle another filament than 1 for a file of another program, unless settings say so | the block after "filament_settings_id" in both `bbs_3mf.cpp` |
| Both add filaments until the highest painted number exists, in colours of their own | `add_missing_filaments` in Bambu's `Plater.cpp`; "add extruder for BBS or Other model" in Orca's |
| Bambu then says: "The 3mf is not from Bambu Lab, load geometry data and color data only." | `Plater.cpp` |
| The writing takes 3 s for that skull, and the file is 38.6 MB | Tried on a Mac with Apple silicon |

## 5. Contract

**`codec.py`.** `encode_bambu(tokens) -> str`: as `encode`, with these leaves: 0 to 2 as now; 3 to 17 `_HEX[n - 3] + "C"`; 18 to 32 `_HEX[n - 18] + "FC"`;
above 32 `ValueError("Bambu Studio and OrcaSlicer take at most 32 colours")`.

**New `bambu.py`.** The only file that knows this format.

`write(target: str, project: Project, paint: dict[int, dict[int, np.ndarray]], numbers: dict[int, int]) -> None`: `paint` holds the tokens per volume id and
triangle; `numbers` maps a colour number of PaintPilot to a filament number. Written to a temporary file in the same folder and then moved, as `project3.write` does.

- Entries: `[Content_Types].xml`, `_rels/.rels`, `3D/3dmodel.model`. Nothing else.
- `Application` is `PaintPilot-<version>`. It never claims to be another slicer.
- One 3MF object per mesh with its name escaped, one object with components per object of the project, one build item each. Coordinates `.9g`.
- Place: the whole project is moved so that the middle of its box is at x = 128, y = 128 and its lowest point at z = 0.
- **Unpainted** triangles and unpainted leaves of split triangles get the filament of their part, unless that is filament 1.

**Filament numbers.** Toolheads keep their number, also unused ones. Mixes that are used follow, in the order of their number, without gaps: each gets a
filament of its own until spec 0030 is built. More than 32 in total: `PaintError("Bambu Studio and OrcaSlicer take at most 32 colours, this model has {n}.")`.

**`session.py`.** `export_bambu(path: str | None = None) -> dict`: the paint as it is now, also when it is not saved. Default path: the project name
without `-painted`, plus `-bambu.3mf`, in the same folder. It writes over an earlier export of the same name, and never over the open project:
`PaintError("Choose another name than the open project.")`. A path must end in `.3mf`. Answer: `{"file": path, "filaments": [{"number": 1, "color": "#E8D5AD",
"filament": "PLA", "was_mix": false}]}`, only filaments that are used.

**`mcp_server.py`.** `export_for_bambu(path: str | None = None)`: "Write a copy for Bambu Studio and OrcaSlicer: the model and its paint, without printer
settings. The open project stays as it is. Tell the user which colour belongs to which filament number." It joins `NOT_ALLOWED` in `chat.py`: the page has a button.

**`web.py`.** `POST /api/export` with `{}` gives the answer of `export_bambu()`. A path in the body is ignored. `POST /api/reveal` takes `{"what": "export"}` for
the last export of this project; without one: `PaintError("Nothing was exported yet.")`.

**Page.** Beside *Open in PrusaSlicer* a button `For Bambu / Orca`, title `Saves a copy for Bambu Studio or OrcaSlicer`. Then `#exportBox`, in the style of `#handBox`:

- Title `Saved for Bambu Studio and OrcaSlicer`, then the file name.
- Steps: `Open the file in Bambu Studio or OrcaSlicer.` `Choose your own printer.` `Give the filaments these colours:`
- One line per filament: a swatch, `{number}: {color}` and the filament name. For a mix also `(was a mix: give it a filament of its own)`.
- A last line: `Printer settings do not come along. The message that the file is not from Bambu Lab is normal.`
- `Show in folder`, `Close`. Escape closes.

**Docs.** README: the button, and what does not come along. Changelog. `docs/TESTED.md`: only what was really tried.

## 6. Acceptance criteria

1. Given a painted project, when he presses the button, then the file is there, and the project and its unsaved state are as before.
2. Given that file in OrcaSlicer, then each colour covers the same area as in PaintPilot, within 0.1%.
3. Given a part that prints unpainted with toolhead 3, then its bare surface has filament 3 in the export.
4. Given colours 1 to 5 and mixes 7 and 9, then the mixes become 6 and 7, and the window says that they were mixes.
5. Given 33 colours in use, then nothing is written and the message says why.
6. Given a full disk or a crash, then there is no half file.

## 7. Tests

In `tests/test_bambu.py`, on made-up meshes:

- `test_leaf_texts`: `encode_bambu` of 0, 1, 2, 3, 16, 17, 18, 32 gives `0`, `4`, `8`, `0C`, `DC`, `EC`, `0FC`, `EFC`; 33 raises.
- `test_split_triangles_keep_their_tree`: a brushed sphere; the texts, read with a small reader in the test, give the same areas per colour.
- `test_bare_surface_gets_the_toolhead_of_its_part`: whole triangles and leaves; filament 1 stays without attribute.
- `test_mixes_get_the_next_numbers`: criterion 4.
- `test_two_objects_and_a_mirrored_part`: places, names with `&`, middle at 128, lowest point at 0.
- `test_the_project_stays_as_it_is`: bytes, path, `unsaved()` and undo steps.
- `test_never_over_the_open_project`, `test_too_many_colours`, `test_no_half_file` (`os.replace` raises).
- `test_the_page_gives_no_path`, in `tests/test_servers.py`.

**Named mutation:** `encode_bambu` calls `encode`: `test_leaf_texts` fails.

## 8. Smoke

`OrcaSlicer --datadir <temporary> --inspect-paint <export>` on a made-up model and on a copy of a real one outside the repository: same mm2 per colour as
`paint_stats`. Then open it once in the window of Bambu Studio and of OrcaSlicer: colours in the right places from two sides, on the plate, no error.

## 9. Decisions

- Bambu Studio and OrcaSlicer may be supported: waldo, 2026-12-29 (D16).
- No settings of a printer in the file: proposed by Claude and not contradicted.

**Open, for the maintainer:**

1. One file for both slicers (recommended), or one each?
2. The name `-bambu.3mf` beside the project (recommended), or ask for a name each time?
3. **Bambu users without PrusaSlicer.** Now an STL needs it, so this button alone only helps people who have both. Recommended: build spec 0034 right after
   this one, and announce Bambu support only when both are there.

**Untried:** the windows of both slicers. All above comes from their source and the command line of Orca. Try them before approval.

## 10. Left for the maintainer

Print one exported model on a Bambu Lab printer, or have somebody do it, and send a photo.

## 11. Built
