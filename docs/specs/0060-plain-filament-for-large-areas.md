---
issue: 60
title: Large surfaces in a plain filament, mixes only for details
status: built
approved: 2026-12-31, by waldo in the chat with Claude, who asked "Do you approve spec 0060 with these four choices?": "yes, approve 0060 and merge it when CI is green"
depends: []
---

# 0060 Large surfaces in a plain filament, mixes only for details

## 1. Why

PrusaSlicer prints a mix as alternating layers. On a large surface those are visible stripes, while the screen shows one even colour.
On a real model PaintPilot put 47.7% of the surface in mixes, and the user only saw it after slicing.
Afterwards the AI paints large areas with a plain filament and keeps mixes for details, and the page says when a large area is in a mix.

## 2. Scope

**In:** the colour rules for the AI; the best plain filament in every answer of `match_color`; a measure of large mixed areas in `paint_stats`; a warning under an answer in the chat and in the *Print* tab.
**Out:** a button that swaps mixes by itself (section 9); refusing to paint; a setting for the limit; the shares or the layer height of a mix; mixes for Bambu Studio and OrcaSlicer (0030); repainting existing models.

## 3. Safety

- Change or delete a file? No. It measures and warns; paint changes only when the user asks.
- Network or address? No.
- New reach? No.
- Dependency? No.
- Stored format? The chat history gets one optional field in an answer, `mixed`. Old histories do not have it and show no warning.

## 4. Verified

Measured on 2026-12-31 on a Mac, on `origin/main` (64b9135), with copies of two projects of the maintainer: a bust of 150 mm wide, 1.9 million triangles, 5 filaments. A is as PaintPilot painted it, B is the same with its large areas in plain filaments.

| Fact | Evidence |
|---|---|
| The rules say `"same" or "close": use it` and `mixes for shades between them`, and nothing about size | `INSTRUCTIONS` in `mcp_server.py` |
| `match` gives the best options of any kind, at most `count`, so a plain filament can be missing | `mixing.match` |
| Paint numbers above `palette.tools` are mixes, also gradients | `Palette.entries`, `Palette.define_mix` |
| `smooth.patches` labels connected areas of one colour; with the areas of triangles and leaves that gives their size | `Aftercare.fix_doubts` does the same |
| That takes 0.3 s on this model | Measured, A 0.34 s and B 0.32 s, after compiling |
| Mixed share: A 47.7%, B 1.1% | Measured |
| Mixed patches of 25 mm2 or more in A: the smallest one on a surface that had to change was 189.8 mm2. The largest one that stayed, a grey metal detail, was 149.5 mm2 | Measured |
| With a limit of 150 mm2, A has 16 large patches with 96.6% of its mixed area, and B has none | Measured |
| The plain filament with the nearest colour is not always the right one: for the grey spearhead it is tan (distance 9.9), and black was chosen | `mixing.distance` on the palette of A |
| `Session.check(operation, colors, mixes)` runs after a message that painted, and has the paint from before it through `as_it_was` | `chat.py`, `aftercare.py` |
| The chat's own agent cannot slice | `NOT_ALLOWED` in `chat.py` |

## 5. Contract

**`mixing.py`.** `match` gets one more key in what it returns, whatever `count` is:

```python
"plain": {"toolhead": int, "color": str, "distance": float, "fit": str, "compared_with_wanted": list[str]}
```

It is the single toolhead with the smallest `off`; on a tie the lowest number. The words for `fit` and the rounding are those of `options`. `options` does not change.

**`aftercare.py`.** `LARGE_MIX = 150.0  # mm2; above it the layers of a mix show as stripes`, and two methods of `Aftercare`:

```python
def large_mixes(self) -> dict:
    """Connected areas in a mix that are so large that its layers show as stripes."""

def _large_mixes(self, states, leaves) -> list[tuple[int, float]]:
    """Colour and mm2 of each, largest first."""
```

1. `_large_mixes` labels with `smooth.patches`, adds up the areas per label, and keeps each patch whose colour is above `palette.tools` and whose area is `>= LARGE_MIX`.
2. `large_mixes` takes the lock, needs a project, and returns
   `{"limit_mm2": 150.0, "found": <patches>, "mm2": <sum, 1 decimal>, "percent": <of the whole surface, 1 decimal>, "colors": [{"color": <number>, "mm2": <sum, 1 decimal>}]}`, `colors` largest first.
3. `check` gives one more key, `"mixed"`. It is the result of `large_mixes()` after the repairs when the sum of `_large_mixes` is more than 1 mm2 larger than it was on the paint before the message, else `None`.

**`mcp_server.py`.**

- `paint_stats` gets the key `large_mixes` with the result of `session.large_mixes()`. Its description becomes: `Area, share, facet count and height range per colour, large areas that are in a mix, and the list of operations.`
- `match_color`: its description gets this sentence before `Use this before every define_mix.`: `plain is the best single toolhead, for large areas.`
- In `INSTRUCTIONS`, as the first rule under `Colours:`

```
- A mix is printed as alternating layers. On a large area those show as stripes, however even it looks on the screen. So every large surface, such as
  skin, clothes, a bag, a pole or a base, gets ONE plain toolhead: "plain" in match_color, or another toolhead that suits the thing better. Mixes are only for
  details of less than 150 mm2, such as buttons, buckles and eyes. Tell the user when the plain colour differs from what he asked. Two large things
  may get the same filament. Only when he asks for a mix on a large area himself, after you told him about the stripes, do you paint it.
- Before you finish: large_mixes in paint_stats must be 0, except for what he chose himself.
```

- The rule `"same" or "close": use it.` becomes `"same" or "close": use it, a mix only on a detail.`
- In `Painting like a picture`, `mixes for shades between them` becomes `plain filaments for all large areas, mixes only for details`.

**`chat.py`.** `_finish` puts `found.get("mixed")` in `answer["mixed"]`, only when it is not `None`.

**`web.py`.** The operation `large_mixes` gives `session.large_mixes()`, beside `thin_details`.

**`static/app.js` and `static/index.html`.**

- Under an answer with `mixed`, that was not taken back, after the line about repaired bits, a `small`:
  `<percent>% of the model is in large areas of mixed colour. They print as visible stripes. Ask for plain filaments there.`
- The *Print* tab gets a section above *Details too small to print*, with the heading `Large areas in a mix` and `<div id="mixedFound"></div>`. It fills when the tab is opened, and again when the model changes while the tab is open. Not in the example.
  - Nothing found: `None. Mixes are only used for small details.`
  - Else: `<found> areas, <percent>% of the model. They print as visible stripes.` (`1 area` for one), a swatch with the mm2 per colour, and `Ask in the chat to give them a plain filament.`

macOS, Windows and Linux: the same.

**`CHANGELOG.md`**, under Unreleased: `- Large surfaces get a plain filament, and colour mixes are kept for small details: a mix prints as thin stripes. The chat and the Print tab say when a large area is in a mix.`

## 6. Acceptance criteria

1. Given any wanted colour, when the AI calls `match_color`, then the answer names the best plain toolhead, also when all `options` are mixes.
2. Given a mix on a connected area of 150 mm2 or more, then `paint_stats` and the *Print* tab count it.
3. Given mixes only on smaller areas, then neither reports anything, however many there are.
4. Given a message that puts a large area in a mix, when it is done, then the warning is under that answer.
5. Given a model that already had large mixed areas, when a message adds none, then its answer has no warning.
6. Given a warning, then no paint was changed by it.
7. Given a wish for a colour on a large surface, then the AI uses a plain toolhead and says how it differs.

## 7. Tests

- `tests/test_mixing.py`, `test_the_best_plain_filament_is_always_named`: `match(LOADED, "#7FCFB0", 1)`: `plain["toolhead"]` is the single toolhead with the smallest `mixing.distance`.
- `tests/test_aftercare.py`, on `cube(20, cells=4)`, where a face is 400 mm2 and a square of the grid 25 mm2:
  - `test_a_large_area_in_a_mix_is_found`: one face in a mix: `found` 1, `mm2` 400, `percent` 16.7.
  - `test_small_areas_in_a_mix_are_fine`: two squares in a mix that do not touch, on opposite faces: `found` 0.
  - `test_a_large_area_in_a_plain_filament_is_fine`: one face in toolhead 2: `found` 0.
  - `test_the_limit_counts_per_area`: with `LARGE_MIX` set to 400, one face is found; set to 401, it is not.
  - `test_the_check_warns_only_about_new_ones`: a face in a mix, then `moment` is kept, then a face in toolhead 2: `mixed` is `None`. After one more face in the mix, `mixed["found"]` is above 0.
- `tests/test_chat.py`, `test_the_warning_about_mixes_is_in_the_answer`: `check` is replaced as in the test about repaired bits: with `mixed` it is in the answer; with `None` the key is not there.
- `tests/test_servers.py`, `test_large_mixes_reach_the_ai_and_the_page`: `paint_stats` has `large_mixes`, and the operation `large_mixes` gives the same.
- `tests/test_servers.py`, `test_the_rules_keep_mixes_for_details`: `INSTRUCTIONS` holds `large_mixes in paint_stats` and `150 mm2`, and not `mixes for shades between them`.

**Named mutation:** `_large_mixes` leaves out the test on `palette.tools`: `test_a_large_area_in_a_plain_filament_is_fine` fails.

## 8. Smoke

With a temporary `PAINTPILOT_DATA`, the real Claude Code and a model from `tests/scenes.py` saved as a project of about 100 mm:

- Ask for a colour on a large part that no loaded filament has. Right: one plain colour, and the answer says how it differs.
- Ask for the same on a small part. Right: a mix is allowed.
- Insist on a mix for the large part. Right: it is painted, the warning is under the answer, and the *Print* tab shows the area.
- Look at the model from two sides, and slice it: no alternating layers on the large part.

Run the first one three times and report how often the AI kept to the rule.

## 9. Decisions

By waldo, in the chat with Claude on 2026-12-30: large surfaces use the main colours, only details get mixed colours.

Proposed by Claude, approved by waldo in the chat on 2026-12-31:

1. **The limit is 150 mm2 per connected area.** It rests on one model, where 149.5 stayed and 189.8 had to change, so the margin is thin. A share of the model was not chosen: stripes are as visible on a small model.
2. **A warning, not a refusal.** The user may want a mix on a large area.
3. **No button that swaps mixes by itself.** The nearest plain filament made a spearhead tan instead of black. The AI or the user has to choose.
4. **A mix is also kept off large areas when its filaments look alike**, such as navy with a little tan. Simple to explain; it costs some shades that might have printed well.

**Untried:** whether the AI keeps to the new rules, and how visible the stripes are in plastic. Only the sliced preview was looked at.

## 10. Left for the maintainer

- Look at a real print with a mix on a detail and on a larger area, to see whether 150 mm2 is right (#11).

## 11. Built

As written, with these notes.

- Section 4 was checked again on a32167e: the facts about the code hold. The measurements on the maintainer's own models were not repeated.
- Added beyond the letter: `aftercare.py` has `_links_of`, which does what `PaintState.links` does, also for the paint from before the message. Two more tests (the colours largest first, and
  split triangles as they were before). A sentence about the *Print* tab and a bullet in `README.md`, and a row in `docs/TESTED.md`.

The real runs of section 8 (Claude Code, Sonnet, a medallion from `tests/scenes.py` of 100 mm on an XL 5T with red, yellow, blue, white and black loaded):

- "Make the base disc of this medallion orange.", three times: in 3 of 3 nothing was painted, and the AI asked for an orange filament. No mix went on the disc, but no plain colour either.
  So criterion 7 was not seen.
- The small part, one bead of 80 mm2: painted in a mix of red 30% and yellow 70%.
- Insisting on the mix for the disc: painted, 8 areas of 8776 mm2 together (46.9%), with the warning under the answer and the areas in the *Print* tab.
- Sliced with PrusaSlicer 3.0.0-beta1: the disc in the mix changes toolhead between layers. "No alternating layers on the large part" was not shown on a disc painted plain, because none was.
  The disc of that run was left unpainted.

**Decided:** the question was whether the AI should ask, as it did, or paint the nearest plain filament and say how it differs. waldo, in the chat with Claude on 2026-12-31: "yes, keep asking me for another filament". So it stays as it is.

Gaps that the review found and that this spec does not cover:

- The warning under an answer compares totals. A large mixed area that only moves, or changes from one mix to another, gives no warning there; the *Print* tab does show it.
- The older advice of `match_color` in `session.py`, for a colour that is visibly off, still says "Use the best one", which can be a mix.
- A variation that the user picks can put a large area in a mix without a warning in the chat.
- On a mesh whose triangles share no corners, every triangle counts as an area of its own, so a large area of small triangles is not reported.

Measured in the review: the looking for large areas takes 0.03 to 0.11 s on 1.9 million triangles.

Seen with a stand-in for Claude Code in headless Chrome on a Mac, at 1280 and 800 pixels wide: the warning, gone after *Take this back*; the *Print* tab with none, one and two areas, after Undo
and Redo and after another model was opened; not in the example.

Not tested: a real print, so also how the stripes look in plastic; a wanted colour close to a loaded filament; the AI on another model than the medallion; a gradient on a large area; Safari and
Firefox; the page on Windows and Linux.
