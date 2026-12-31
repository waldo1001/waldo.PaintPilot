---
issue: 63
title: More solid colours than toolheads, with a colour change during the print
status: built
approved: 2026-12-31, by waldo in the chat with Claude, who asked "Do you approve spec 0063 with these four choices?": "yes, approve 0063, merge it and build #60 and #63 first"
depends: [60]
---

# 0063 More solid colours than toolheads, with a colour change during the print

## 1. Why

A model has at most as many solid colours as the printer has toolheads, and a mix shows stripes on a large area (0060). A toolhead that is only needed high up is idle below.
Afterwards such a toolhead can print two colours: the printer stops once, the user loads the other filament, and the print goes on. PaintPilot finds where that is possible, shows both colours, and writes the change into the project.

## 2. Scope

**In:** one colour change per toolhead, on printers where every toolhead has its own nozzle; suggestions by the AI; both colours on the page and in the pictures; saving and opening; a list of the stops and a check of the G-code in the *Print* tab.
**Out:** two or more changes on one toolhead; an MMU3 and other printers that feed one nozzle; a button to add a change by hand; rafts, variable layer height and printing objects one by one; a mix with the second colour; Bambu Studio and OrcaSlicer (0029, 0030); looks of a kit.

## 3. Safety

- Change or delete a file? Only what the user saves, as now. Pauses and other custom G-code in the project stay.
- Network or address? No.
- New reach? No.
- Dependency? No.
- Stored format? Yes. The project gets the `custom_gcode` of PrusaSlicer itself. The memory gets a field `later`; an old memory without it loads as an empty list.
- **Print:** a change in the wrong toolhead spoils a print. So the height is always a layer (section 5), and the G-code is checked.

## 4. Verified

On 2026-12-31 on a Mac, with PrusaSlicer 3.0.0-beta1 and the XL 5T profile: a cube of 20 mm, and a copy of a painted bust of the maintainer (87 mm high, 1.9 million triangles, layers of 0.2 mm). The prototype ran on `origin/main`.

| Fact | Evidence |
|---|---|
| A change is `config_containers[0].beds[0].custom_gcode` = `{"mode": 3, "gcodes": [{"gcode": {"type": 0, "print_z": 13.2, "extruder": 4, "color": "#8A5A2B", "extra": ""}}]}`; without one it is `null`. `extruder` counts from 1 | Written, sliced, and kept by PrusaSlicer after `--export-3mf` |
| `type` 0 is a colour change; 1 pause, 2 tool change, 3 template, 4 custom. `mode` 3 is a print with more toolheads; with another mode the change is ignored | Public source of PrusaSlicer: `Domain/CustomGCode.hpp`, `ToolOrdering::assign_custom_gcodes` |
| The G-code gets `;COLOR_CHANGE,T3,#1B1B1D` and then `M600`; T counts from 0 | Sliced |
| **At a height that is no layer the change comes in the wrong toolhead**: 48.5 came out at 48.6 with toolhead 5 active instead of 4 | Sliced, bust |
| At 45.0, 48.4, 48.6, 55.6, 55.8 and 56.0 it came once, at that height, with toolhead 4 active, also where toolhead 4 prints nothing else on that layer | Sliced, bust |
| Two changes on one layer: one of them is dropped without a word. On layers next to each other both come | Sliced, cube |
| Belts in toolhead 4 up to 41.5 mm and black in it from 55.6 mm: no triangle crosses the change | Measured, bust |
| Paint number 252 for the second colour of toolhead 4 works in the paint, the statistics and undo; turning it into 4 to save and back afterwards gives the same digest, and so does opening the file and splitting it by height | Prototype |
| Paint numbers go up to 255, and the colour tables of the pictures have 256 places | `codec.MAX_STATE`, `view._lookup` |
| `moment()` is given as keywords to `as_it_was`, `restore` and `check` | `session.py`, `web.py`, `chat.py` |
| `single_extruder_multi_material` is in `printer_settings`, `raft_layers`, `layer_height` and `complete_objects` in `print_settings`, `first_layer_height` in both print and toolprint settings | The project of the bust |

## 5. Contract

**Words.** The *first* colour of a toolhead is what is loaded at the start: `palette.colors`, as now. The *later* colour is loaded during the print. Its paint number is `256 - toolhead`: 255 for toolhead 1, 251 for toolhead 5.

**`palette.py`.** `Palette` gets `later: list[dict]`, a last parameter with default `None`. Each is `{"toolhead": int, "color": "#RRGGBB", "z": float | None}`, at most one per toolhead. `entries()` gives them after the mixes as
`{"id": 256 - toolhead, "kind": "later", "color": ..., "toolhead": ..., "z": ...}`. `define_mix` refuses a number that a later colour could have. `tools` does not change.

**`project3.py`.**

- `Project` gets `later` (same rows) and `can_change: str`, empty when colour changes are possible, else the reason, the first that fits:
  1. `single_extruder_multi_material` is true, or fewer than 2 toolheads: `This printer feeds one nozzle; colour changes are only supported with separate toolheads.`
  2. `raft_layers` above 0: `Not with a raft.`
  3. `complete_objects` is true: `Not when objects are printed one by one.`
  4. More than one colour change for a toolhead, or more than one bed or printer with one: `The project has colour changes that PaintPilot does not know. They stay as they are.`
- `write` gets a last parameter `later: list[dict] | None = None`. `None` leaves `custom_gcode` alone. Otherwise the items of `type` 0 are replaced, all others stay, the list is sorted by `print_z`, and `mode` is 3; an empty list becomes `null`.

**`session.py`.** The heights are those of the corners of the painted triangles and leaves. Unpainted surface counts as the first colour of the toolhead that prints it, and a mix as the first colour of each of its toolheads.

```python
def color_change_options(self, z_from: float, z_to: float) -> dict:
    """Toolheads that could print something between these heights in an extra colour."""

def add_color_change(self, toolhead: int, color: str, extra: str) -> dict:
    """Give a toolhead a second colour. extra: 'first' loads the new colour at the start, 'later' during the print."""

def remove_color_change(self, toolhead: int) -> dict:

def color_changes(self) -> list[dict]:
    """Per change: toolhead, z, from, to, and trouble."""
```

1. **The height.** `low` is the highest corner of the first colour, `high` the lowest corner of the later colour. The change is on a layer: `first_layer_height + n * layer_height`, rounded to 3 decimals, with `z >= low + layer_height` and `z <= high`.
   A stored `z` stays when it fits. Else it is the layer nearest the middle of `low` and `high`. It is never on the height of another change or of other custom G-code: then the nearest free layer that fits. Without paint in one of the two colours, there is no change to write.
2. **Trouble.** When no layer fits: `Toolhead 4 needs #6B3F22 up to 57.0 mm and #1B1B1D from 55.6 mm. One colour must be finished before the other starts.` When a mix causes it, `(mix 8)` comes after the first height.
3. `color_change_options` gives for each toolhead without a later colour `{"toolhead", "color", "used_from", "used_to", "extra": "first" | "later" | null, "blocked_by"}`. `"first"` when `z_to` is far enough below `used_from`, `"later"` when `z_from` is far enough above `used_to`, by rule 1.
   `blocked_by` lists the colours and mixes that are in the way, with their mm2 and heights. When `can_change` is not empty, it gives only `{"reason": can_change}`.
4. `add_color_change` is one operation, with undo. With `"first"`, the paint of that toolhead moves to the later number, and the toolhead gets the new colour; the present colour becomes the later one. With `"later"` nothing is repainted. It gives the entry of the new colour,
   and `mixes_that_change` with the mixes of that toolhead. A toolhead that has a later colour, or a `can_change` that is not empty, is a `PaintError`.
5. `remove_color_change` is a `PaintError` while the later number is painted: `Repaint the areas in <colour> first.`
6. **Saving** turns later numbers into their toolhead in the file and leaves the open paint alone. With trouble, `save` is a `PaintError` with the text of rule 2, and no file is written. `write_copy` does the same.
7. **Opening** gives a triangle or leaf of a toolhead the later number when its middle is above the change. A change made by hand in PrusaSlicer that crosses paint is shown that way, keeps its height, and is reported in `warnings`. It can be saved as long as neither the paint of that toolhead nor its change is touched.
8. `moment`, `restore`, `as_it_was`, `check`, `Operation.palette`, the variations and the memory carry `later` beside `colors` and `mixes`. The memory reads it with `[]` as default.

**`slicer.py`.** `print_report` and `slice_check` give `"changes_of_colour": [{"toolhead", "z", "color", "active"}]`, one per `M600`, from the `;COLOR_CHANGE` line before it and the last `T` line. `active` is the toolhead that was active.

**`mcp_server.py`.** Three tools:

- `color_change_options(z_from, z_to)`: `Which toolheads could print something between these heights (mm) in an extra colour, by changing their filament during the print. Paints nothing.`
- `add_color_change(toolhead, color, extra)`: `Give a toolhead a second colour. The printer stops once and the user changes the filament. Only after the user agreed. Returns the palette number to paint with.`
- `remove_color_change(toolhead)`: `Take the second colour of a toolhead away. Repaint what has it first.`

`paint_stats` gives `color_changes`, and every paint tool gives `color_change_trouble` when its result has trouble. In `INSTRUCTIONS`, under `Colours:`

```
- More solid colours than toolheads: a toolhead can print one colour below a height and another above it. The printer stops there and the user changes the
  filament. When a large thing needs a colour that no toolhead has, call color_change_options with the heights of that thing. When a toolhead fits, PROPOSE it in one
  sentence: which toolhead, which two colours, at about what height. Call add_color_change only after he says yes. Never put it in by yourself.
- When a mix is in the way, say which thing that is, and propose a plain colour for it.
- After that, look at color_changes in paint_stats: trouble must be empty.
```

**The page.** Under *Paint with*, a later colour is a row of its own: `Toolhead 4, from 48.6 mm`; the first colour is then `Toolhead 4, up to 48.6 mm`. The *Print* tab gets a section *Colour changes* above *Time and filament*, only when there are any:

- Per change: `At 48.6 mm: toolhead 4 from <swatch> to <swatch>. The printer stops and waits for you.` Trouble shows in place of it.
- Above them: `Load at the start:` and per toolhead its first colour.
- After *Check the print*, when each change came once, at its height and with its own toolhead active: `Checked: the change is in the G-code, in the right toolhead.` Else: `Do not print this. PrusaSlicer puts the colour change in the wrong place. Please report it.`

macOS, Windows and Linux: the same.

**`CHANGELOG.md`**, under Unreleased: `- More solid colours than toolheads: a toolhead can print one colour below a height and another above it. PaintPilot proposes it in the chat, shows both colours, and lists in the Print tab when to change the filament. For printers with separate toolheads.`

## 6. Acceptance criteria

1. Given a toolhead that is only used from 55.6 mm, when something below 41.5 mm needs a new colour, then the AI proposes that toolhead and adds nothing before a yes.
2. Given a yes, then the page and all pictures show both colours in the right places.
3. Given that model saved, when PrusaSlicer slices it, then there is one `M600`, on a layer between the two colours, with that toolhead active.
4. Given paint that makes the two colours overlap in height, then the tool that painted it says so, and saving is refused with the heights.
5. Given a mix that uses the toolhead above the change, then it counts as in the way.
6. Given a saved project with a change, when it is opened again, then it looks the same and undo still works.
7. Given a project with a pause made in PrusaSlicer, when it is saved, then the pause is still there.
8. Given a printer with one nozzle, then nothing is proposed, and the reason is available to the AI.

## 7. Tests

New file `tests/test_color_changes.py`, on `cube(20, cells=20)` with toolhead 4 below 6 mm and above 13 mm, unless said otherwise:

- `test_a_toolhead_that_is_free_below_is_found`: 4 only above 13: `color_change_options(0, 6)` gives 4 with `"first"`.
- `test_a_toolhead_that_is_free_above_is_found`: 4 only below 6: `color_change_options(13, 20)` gives 4 with `"later"`.
- `test_a_mix_is_in_the_way`: the first test with a mix of 2 and 4 at 3 to 5 mm: `extra` is `null` and `blocked_by` names the mix.
- `test_adding_keeps_what_was_painted`: `"first"`: the old paint has number 252 and its old colour; undo brings back paint and colours.
- `test_the_change_is_on_a_layer`: layers of 0.2 and of 0.15 with a first layer of 0.2: `z` is a layer, and lies between the colours.
- `test_two_changes_are_not_on_one_layer`: toolheads 3 and 4 with the same gap: two heights.
- `test_overlap_is_refused_when_saving`: `PaintError` with both heights; the file is the same byte for byte.
- `test_a_saved_change_opens_the_same`: same digest, same entries; the file holds only toolhead numbers.
- `test_other_custom_gcode_stays`: a pause at 5 mm is still there, also after `remove_color_change`.
- `test_a_change_across_paint_from_elsewhere_opens`: a warning, and the height stays.
- `test_one_nozzle_says_why`, also for a raft, objects one by one, and two changes on one toolhead.
- `test_an_old_memory_loads`: a memory without `later`.
- `tests/test_slicer.py`, marked `slicer`, `test_the_colour_change_is_in_its_own_toolhead`: the cube, sliced: one change, at its height, `active` 4.
- `tests/test_servers.py`: the three tools are listed.

**Named mutation:** the height is the middle of the gap without going to a layer: `test_the_change_is_on_a_layer` fails.

## 8. Smoke

With a temporary `PAINTPILOT_DATA` and the real Claude Code, a model from `tests/scenes.py` of about 60 mm on the XL 5T profile, with black only in its upper half:

- Ask for a new colour on something large below. Right: a proposal with toolhead and height, and no paint yet. Say yes. Right: both colours, from two sides.
- Save, *Check the print*: the line that starts with `Checked`. Open the file in PrusaSlicer and look at the preview: both colours, and the mark on the layer slider.
- Paint something above the change in the first colour. Right: it is told, and *Save* refuses.

## 9. Decisions

By waldo, in the chat with Claude on 2026-12-31: PaintPilot uses colour changes to get more solid colours than toolheads. He agreed to start from "suggest, never add by itself".

Proposed by Claude, approved by waldo in the chat on 2026-12-31:

1. **One change per toolhead.** On five toolheads that is up to ten colours. More changes make the page and the checks harder.
2. **Only printers with separate toolheads.** On a printer that feeds one nozzle, PrusaSlicer writes a pause and a message instead of `M600`. That needs its own test.
3. **Saving is refused while the colours overlap.** The other choice is to save with a warning, but then the file prints something else than the page shows.
4. **It is built after 0060**, because both change the colour rules.

**Untried:** a real print with a colour change on an XL; variable layer height; other printers than the XL; how well the AI proposes. The check of the G-code is there for what we do not know.

## 10. Left for the maintainer

- One real print with a colour change, small, before a large model.

## 11. Built

Built as in section 5: a second colour per toolhead, its height on a layer, three tools and the rules for the AI, both colours on the page and in the pictures, the change in the project as the
custom G-code of PrusaSlicer, and the check of the G-code in the *Print* tab.

**Different from this spec.**

- The height is rounded to 6 decimals, not 3. Rule 1 of section 5 was wrong: with layers of 0.15 and a first layer of 75 percent the layer is at 9.5625, and at 9.562 the change came in the wrong toolhead.
- Heights are those of the file, so what is below the bed is ignored. The check slices with `--no-ensure-on-bed`, as PrusaSlicer's window keeps an object where the project has it. That was read in the source of PrusaSlicer,
  not watched in its window. On the bed the command line gives the same with and without it; floating, sunk and partly under the bed differ. Only a model entirely under the bed slices as before;
  this is recognised by the English text "outside of the print volume" of PrusaSlicer.
- The flat bottom on the bed counts as printed, and "first" and removing work on all paint, also under the bed.
- The height of the first layer is the lowest `toolprint_settings.first_layer_height` of the toolheads that print; the print setting is ignored when those exist.
- Refused on the safe side, on top of rule 3 of section 5: more than one print bed, another layer height on an object, a volume or a height range (and a variable layer height), and copies of an object at different heights.
  A raft set on an object counts as a raft.
- The first colour painted nowhere while the second is painted: saving is refused. Rule 1 would have printed those areas in the first colour.
- After another program moved the model, no colour change is added or saved until the file is opened again.
- "first" also moves the bare surface that the toolhead prints, and is not offered when a mix uses the toolhead.
- "Checked" only shows when the sliced copy and the file say the same; a height that moves on opening has to be saved.
- The *Print* tab also shows what was found about the changes of the file on opening. The page showed no warnings before.
- `plain` of `match_color` does not know second colours. Looks leave them out.

**New texts.**

- "Not with more than one print bed." "Not with copies at different heights." "Not with different layer heights in one print."
- "Toolhead N has nothing left in FIRST, so LATER would come out as FIRST. Paint something in FIRST, or repaint the areas in LATER."
- "REASON Repaint the areas in COLOUR first." when changes became impossible after the colour was added.
- "The model was moved or resized in the file since it was opened. Open the file again before saving: a toolhead has a second colour, and its height would be wrong."
- "Save first: your file does not have this yet. Then check the print again."
- On opening: "The colour change of toolhead N is at X mm in the file, which does not fit. PaintPilot puts it at Y mm. Save to have that in the file." (or "It is taken out when you save.");
  "Toolhead N changes colour at X mm, through paint. It is shown as it prints. It can be saved as long as the paint of that toolhead stays as it is.";
  "Toolhead N changes colour at X mm, and a mix that uses it goes higher. Above the change the mix prints another colour, which PaintPilot does not show.";
  "The file has a colour change that PaintPilot does not show. REASON It stays in the file as it is."
- From the tools: "Toolhead N has a colour change already, and it can have one." "Toolhead N has no colour change." "Number N is a mix already, so toolhead T cannot have a second colour." "no free number left for a mix"
  "z_to must not be below z_from" "extra is 'first' (the new colour is loaded at the start) or 'later' (during the print)"

**Measured, on a Mac with PrusaSlicer 3.0.0-beta1.**

- One conversation with the real Claude Code (Sonnet), on a head of 60 mm from `tests/scenes.py` on the XL 5T: a proposal with toolhead and height and nothing painted; after "yes" both colours, the change at 39.0 mm.
  *Check the print* gave the "Checked" line, the G-code has one `M600` there with that toolhead active, and `--export-3mf` keeps the change.
- Random runs on the final code: 171 of 171 combinations that had a change were right (layer height, first layer, toolhead, size, sunk, floating, flat bottom, copies).
- The page was looked at with a stand-in at 1280 and 800 pixels wide.

**Review.** Three rounds: FIX, FIX, then LAND on `e3ac3cd`. Open follow-ups:

- A: an underside that alone has the first colour can print in the second when that starts less than about 0.5 mm above it (see `docs/TESTED.md`). The formula of rule 1 is the cause: an underside should count one layer higher.
- B: after a move by another program, opening again can lose unsaved paint. `self.moved` should be set from the comparison each time, and the text should say that unsaved paint may not come back.
- C: the text under "Do not print this" blames PrusaSlicer also when another program added the change.

**Not tested:** the PrusaSlicer window and its preview; a real print (a small one first, by waldo, section 10); a second conversation with the AI, and the AI's answer to trouble; a file really changed or copied in PrusaSlicer's
window; variable layer height from a real project; other printers than the XL; Safari and Firefox; the page on Windows and Linux.
