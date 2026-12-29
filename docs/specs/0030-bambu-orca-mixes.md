---
issue: 30
title: Colours and mixes come along to Bambu Studio and OrcaSlicer
status: draft
approved:
depends: [29]
---

# 0030 Colours and mixes come along to Bambu Studio and OrcaSlicer

## 1. Why

After spec 0029 the user sets every filament colour himself, and each mix takes a filament of its own. A model with 5 filaments and 3 mixes then needs 8
spools. Both slicers can mix colours themselves, so the export should tell them how.

## 2. Scope

**In:** filament colours and static mixes of 2 or 3 filaments, for recent versions of both slicers. Older versions still get what spec 0029 gives.
**Out:** mixes that change with height; how a mix looks in those slicers; layer settings that make mixes finer; more than 3 filaments in a mix.

## 3. Safety

- Files, network, reach, dependency, stored format: no change from spec 0029.

## 4. Verified

Same versions as in spec 0029.

| Fact | Evidence |
|---|---|
| Bambu Studio takes colours and mixes from a file of another program: `filament_colour`, `filament_type` and `mixed_filament_definitions` in `Metadata/project_settings.config` (JSON) | `_extract_external_mixed_from_archive` in `bbs_3mf.cpp` |
| That exists since 2.9.2: `ExternalMixedFilament.cpp` is in tag `v02.09.02.62`, not in `v02.09.01.70` | the files of both tags |
| Only when the file is opened as a project on an empty plate, and with at least one valid mix. **Without a mix the colours do not come along** | `replace_filaments` and `apply_external_mixed_filaments` in `Plater.cpp` |
| Rows are `a,b,enabled,custom,percent of b`, separated by `;`. Three filaments: also `g123` (or `g1/10/12`), `w50/30/20` and `m0` | `parse_row`, `convert_row` |
| A mix gets number "filaments + 1 + its place in the list", without gaps. At most 32 filaments and 64 mixes | same file; `MAX_*_FILAMENT_COUNT` in `Model.hpp` |
| OrcaSlicer has another way since 2.5.0, its "Publish 3MF": metadata `orca_published`, `orca_published_keys`, `orca_published_material_keys`, `orca_published_config` in the model file | `bbs_3mf.hpp` of `v2.5.0`; not in `v2.4.2` |
| There each entry has a `slot`, counted from 0, with `publish_color` and `color`. A mix is an entry whose `keys` name the `filament_mixed_*` settings, with the values in `orca_published_config` | `PresetBundle.cpp` 6940 to 7430, `Plater.cpp` 9150 to 9262 |
| Orca puts a mix on another number when the user's own list is longer, and moves the paint along | `mixed_slot_relocations` |
| A file with both sets of data still opens in Orca with all paint right | Tried, `--inspect-paint` |
| The key `filament_is_mixed` with texts in `project_settings.config` makes Orca refuse the file (code 187) | Tried; so that key stays out of that file |

## 5. Contract

**`bambu.py`**, `write(..., colors: list[str], types: list[str], mixes: list[list[tuple[int, int]]])`. A mix is a list of filament and whole percent.

For Bambu Studio, only when there is a mix, `Metadata/project_settings.config` with exactly these three keys. `filament_colour` and `filament_type` hold the
toolheads only. Per mix:

- two filaments: `{a},{b},1,1,{percent of b}`
- three: `{a},{b},1,1,50,g{ids},w{percents},m0`; ids without separator when all are below 10, else with `/`.

For OrcaSlicer, always, in the metadata of the model file:

- `orca_published` = `1`; `orca_published_keys` = `[]`.
- `orca_published_material_keys`: per toolhead `{"slot": i, "material": {"filament_type": type}, "keys": [], "full": false, "full_keys": [], "publish_type": false,
  "type": "", "publish_color": true, "color": "#RRGGBB"}`; per mix the same with `"publish_color": false`, `"color": ""` and `"keys": ["filament_is_mixed",
  "filament_mixed_components", "filament_mixed_sublayer_ratios"]`.
- `orca_published_config`, one line per setting, one value per slot: `filament_is_mixed`, `filament_mixed_components` (`"1,2"`),
  `filament_mixed_sublayer_ratios` (`"0.5,0.5"`), `filament_colour`.

**Types.** The word before the first space of the filament name when it is PLA, PETG, ABS, ASA, TPU, PA or PC, else `PLA`.

**Which mixes.** `fullspectrum` with 2 or 3 filaments. A `gradient` becomes a filament of its own as in spec 0029; the window then says `(changes with height: give
it a filament of its own)`. Real filaments come first, so such a colour gets the number right after the toolheads, and the mixes follow it.

**Window.** For a mix that comes along: `{number}: {color}, a mix of {a} and {b}`. When there are mixes, the first step is: `Start Bambu Studio or OrcaSlicer with
an empty plate and choose File, Open Project.` Added: `Colours and mixes come along from Bambu Studio 2.9.2 and OrcaSlicer 2.5. In an older version, set them
yourself.` Without mixes, for Bambu Studio: `Bambu Studio chooses its own colours: set them as below.`

## 6. Acceptance criteria

1. Given 5 toolheads and 3 mixes, opened as a project in Bambu Studio 2.9.2 or later, then there are 5 filaments and 3 mixes in the right colours and shares.
2. Given the same in OrcaSlicer 2.5 or later, then the same.
3. Given an older version, then the file opens with the paint, as in spec 0029.
4. Given no mixes, then Orca has the right colours, and the window says what to do in Bambu Studio.
5. Given a mix that changes with height, then its paint is there with a number of its own.

## 7. Tests

In `tests/test_bambu.py`:

- `test_rows_for_two_and_three`: the literal rows, also with filament 10.
- `test_only_three_settings`: the keys of `project_settings.config`; no such file without mixes.
- `test_orca_metadata`: parsed back; slots from 0; one value per slot in each line.
- `test_gradient_becomes_a_filament`: criterion 5, and the numbers of the mixes after it.
- `test_shares_add_up`: thirds become 34, 33, 33.

**Named mutation:** slots counted from 1: `test_orca_metadata` fails.

## 8. Smoke

Open one export in the windows of Bambu Studio 2.9.2 and OrcaSlicer 2.5, once on an empty plate and once with a model already there. Compare numbers,
colours and shares with PaintPilot, and slice it. A picture of each beside PaintPilot's own.

## 9. Decisions

- Mixes were left out of the first version: proposed by Claude, 2026-12-29.

**Open, for the maintainer:**

1. Use Orca's publish data (recommended: colours and mixes come along by themselves)? It is young and made for Orca's own files, so a new version can break it.
2. The colour of a mix on the screen comes from PrusaSlicer and will look different there. Only say so in the README (recommended), or in the window too?

**Untried:** that the windows really take over colours and mixes. It follows from the source only. This has to be tried **before** approval; if one of the two
does not work, that half goes out of this spec.

## 10. Left for the maintainer

Print the same mix from PrusaSlicer and from Bambu Studio or Orca, and compare.

## 11. Built
