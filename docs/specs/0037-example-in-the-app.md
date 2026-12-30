---
issue: 37
title: Try PaintPilot on an example, without a model of your own
status: built
approved: 2026-12-29, by waldo in the chat with Claude: "yes, approve all three, update #31 and merge"
depends: [36]
---

# 0037 Try PaintPilot on an example, without a model of your own

## 1. Why

The start screen only asks for a file. A new user has to find a suitable one, and an STL does not open without PrusaSlicer. Afterwards the first click always works:
a treasure chest opens, with three sentences to click. With Claude Code they are really painted; without it he sees the recorded answers of spec 0036.

## 2. Scope

**In:** the button, the example project, sentences to click, playing the recording when Claude Code is not there.
**Out:** more examples; playing a recording on another model; printing the example; explanations that point at buttons; the MCP server; setting up Claude Code (spec 0031).

## 3. Safety

- Change or delete a file? Only its own `Treasure chest.3mf`, in the data folder of PaintPilot. A damaged one gets the ending `.damaged`, and is not deleted.
- Network or address? No.
- New reach? No. The page cannot say where the example is.
- Dependency? No.
- Stored format? A message in the memory of a project can have `recorded`. An older PaintPilot ignores it.

## 4. Verified

| Fact | Evidence |
|---|---|
| The start screen has one button, for a file | `#start` in `index.html`; looked at on 2026-12-29 |
| Without PrusaSlicer an STL gives an error, and an existing project opens | Tried with `/api/op`, PrusaSlicer hidden |
| The chest opens, paints and saves without PrusaSlicer | Section 4 of spec 0036 |
| Without Claude Code, a message gives "Claude Code is not installed. ..." and nothing is painted | Tried with `/api/chat`; `Claude.start` in `chat.py` |
| PrusaSlicer refuses a project without full settings | Section 4 of spec 0034 |
| The chat, undo and unsaved paint of a project come back by its path | `place` and `recall` in `memory.py` |
| *Take this back* needs `before` in the message, the operation and colours of that moment | `Chat.back`, `Session.restore` |
| Paint can be put in as one undo step | `_commit` in `session.py` with a `Change` |
| Whether Claude Code is there and signed in is known | `_claude` in `check.py`; it can take seconds |

## 5. Contract

**`example.py`** gets:

- `place() -> str`: `library.FOLDER / "example" / "Treasure chest.3mf"`.
- `ready() -> str`: makes it when it is not there, and gives the path. When `project3.read` cannot read it, it is renamed to `Treasure chest.3mf.damaged` (replacing an older one) and made again.
- `is_open(session) -> bool`: the open project is `place()`.

**`session.py`.** `Session.put_paint(text: str, states, trees, colors, mixes) -> dict`: replaces all paint as one operation, and sets the colours and mixes. It checks the
number of triangles first: `PaintError("That paint does not fit this model.")`.

**`chat.py`.** `Chat.play(step: int) -> dict`, `step` from 0:

- Only in the example, else `PaintError("Only the example has recorded answers.")`. Not while busy: the text that `send` has for that.
- Adds his message with `before`, and an answer with the state `done`, `recorded: true` and `text`, `seconds` and `steps` from the recording. Then `put_paint(f"Recorded: {say}", ...)`.
- Adds the note `The user played a recorded answer. You did not paint that yourself. Look at the model before you go on.`
- The check after a message does not run.

**`web.py`.**

- `/api/op` with `{"op": "example"}`: the same as `open` for `example.ready()`, `leave` included. It does not go into `recent.json`.
- The state gets `"example": null`, or `{"sentences": [<the three texts>]}` when the example is open.
- `/api/chat` with `{"do": "play", "step": n}`.
- In the example, `/api/slicer`, `/api/print` and the operation `colour_test` give `PaintError("The example has no printer settings. Open a model of your own to print.")`, before anything
  is saved or started.

**Page.**

- `#start`, above the button for a file: `Try it with a treasure chest`, as the main button. Below it, not a main button any more: `Open your own model...`, with
  `STL, OBJ or a PrusaSlicer 3.0 project` in small letters.
- In the example the sentences are buttons above the text field, instead of *Colour plan* and the two others, until each was used once. The first has the orange border.
- A click: when `/api/check` said that Claude Code is ready, the sentence is sent as a message. Else it is played.
- A recorded answer has, in place of `{n} s, {n} steps`: `Recorded: with Claude this took {n} s.`
- After the third sentence, once: `That is how it works. Open your own model, or go on with this one.` with the button `Open your own model...`.
- In the example, *Open in PrusaSlicer* is off, with the title `The example has no printer settings`. The print tab shows only the text of the error above.
- The line with the file name says `Example: treasure chest`.

**`mcp_server.py`.** `slice_check` gives the same error in the example. No new tool.

**README.** `Your browser opens with PaintPilot. Press *Try it with a treasure chest* first.`

## 6. Acceptance criteria

1. Given no PrusaSlicer and no Claude Code, when he starts and presses the button, then the chest shows within 3 seconds, and each sentence paints it.
2. Given Claude Code is signed in, when he clicks a sentence, then it is really sent, and nothing recorded is shown.
3. Given a played sentence, when he presses *Take this back* or *Undo*, then the model is as before it, colours included.
4. Given he closes PaintPilot and presses the button again, then his paint and the chat are back.
5. Given the example, then nothing in the page can start PrusaSlicer or a print check, and a direct request gets the message.
6. Given unsaved paint in his own project, then the example does not open before he saw the warning that is there now for *Open...*.
7. Given a recorded answer, then it always says so.

## 7. Tests

In `tests/test_example.py`, `tests/test_chat.py` and `tests/test_servers.py`, with PrusaSlicer hidden and a stand-in for Claude Code:

- `test_ready_makes_it_once`: the second call does not change the file.
- `test_a_damaged_example`: renamed, a new one made.
- `test_play_and_take_back`: all three steps, back to the first; states, split triangles, colours and mixes as before.
- `test_play_is_one_undo_step`.
- `test_play_only_in_the_example`, `test_play_while_busy`.
- `test_played_after_painting_by_hand`: the paint of the step replaces it; undo brings it back.
- `test_the_note_for_claude`: the next real message holds it.
- `test_recorded_is_remembered`: after `memory.write` and `recall` the answer still has `recorded`.
- `test_put_paint_that_does_not_fit`: nothing changed.
- `test_the_example_stays_out_of_prusaslicer`: the three requests and the tool; the unsaved paint is still unsaved.
- `test_not_in_recent`.

**Named mutation:** `play` keeps the colours of now: `test_play_and_take_back` fails.

## 8. Smoke

With an empty `PAINTPILOT_DATA`, in the browser. Once with an empty home folder and PrusaSlicer hidden: three clicks, take back, undo, close, start, press the button again. Once with
Claude Code: the first sentence for real. Look at the chest from the front and the back.

## 9. Decisions

Proposed by Claude, approved by waldo in the chat on 2026-12-29:

- With Claude Code there, a sentence is painted for real, because that is the product. It takes about half a minute and uses the user's own Claude account.
- The example cannot be printed: that needs printer settings, so PrusaSlicer.
- Opening the example again brings back the old paint and chat, as with every project.

**Next to spec 0034:** both write a project without PrusaSlicer. Whoever is built second uses the writer of the first.

**Untried:** `put_paint` with split triangles and mixes from another session.

## 10. Left for the maintainer

Watch one person who never saw PaintPilot, from the double-click to his first own model, without helping.

## 11. Built

As written, with these notes.

- `Operation` has a field `palette`, because *Undo* must bring back the colours (criterion 3). Undo and Redo each keep what was there at
  that moment. A colour changed by hand between them is replaced by Redo and comes back with the next Undo.
- The memory file keeps `palette` per operation, beside the `recorded` of section 3. Older versions open such a file, but *Undo* of a
  played answer does not restore colours there; *Take this back* does. When an older version saves the memory again, those colours are
  gone for *Undo*.
- Choices this spec did not cover: a sentence counts as used once its answer did not fail, also after *Take this back*, so without
  Claude Code the three cannot be played again; the last text stays under the third answer; the orange border is on the first sentence
  still offered; new text `There is no such recorded answer.`
- `paintpilot web` opens the chest for painting by hand, without the sentences, because it has no chat.
- A copy saved under another path (`save_project`) is an ordinary project, so `slice_check` works on it.
- Not tested: Safari, Firefox, Windows and Linux in a browser, a screen reader, a start through uvx, and the second and third sentence
  with the real Claude Code.
