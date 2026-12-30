---
issue: 52
title: Open an STL or OBJ from the command line
status: built
approved: 2026-12-30, by waldo in the chat with Claude, who asked "Approve spec 0052?": "Approve and hand over"
depends: []
---

# 0052 Open an STL or OBJ from the command line

## 1. Why

`paintpilot app model.stl` stops with a Python traceback that ends in `is not a 3MF file`, while the page opens the same file. A typing mistake in a path gives a traceback too.
Afterwards an STL or OBJ on the command line does what *Open your own model...* does, and a file that cannot be opened gives one sentence.

## 2. Scope

**In:** the file given to `paintpilot app` and `paintpilot web`.
**Out:** options for the printer, layers or filament on the command line; `paintpilot mcp`; more than one file; opening the browser from `paintpilot web`; the page's own *Open...*.

## 3. Safety

- Change or delete a file? No. The project beside the STL is made by the same code as from the page, after the user pressed *Start painting* (D8, D9).
- Network or address? No.
- New reach? No. The page learns one path that the user typed himself, and opens it with the request it already has.
- Dependency? No.
- Stored format? No.

## 4. Verified

Tried on 2026-12-30 on a Mac, with a prototype of section 5 on `origin/main` (33cc964), a temporary `PAINTPILOT_DATA` and a copy of a real STL of 92k triangles.

| Fact | Evidence |
|---|---|
| `main` in `cli.py` gives the file straight to `keeper.open` or `session.open`, which only read a 3MF | `cli.py`; the traceback of the maintainer |
| `project_of(path, None)` gives the path of a 3MF back unchanged, gives the project beside an STL when there is one, gives `(None, False)` when the printer has to be asked, and raises `Needs` without PrusaSlicer | `web.py`; `test_an_stl_says_what_it_needs`, `test_an_stl_with_a_project_beside_it_needs_nothing` |
| `openProject(path)` in `app.js` shows the printer window or the PrusaSlicer window by itself | Tried: both windows came up with the name of the file |
| `refresh` runs again and again without a project, so the page has to remember that it already asked | Tried: after *Cancel* the window stays away; after a reload it comes back |
| *Start painting* made the project beside the STL, and the STL stayed the same byte for byte | Tried, `cmp` |
| `PaintError` and `ProjectError` are `ValueError`s | `errors.py`, `project3.py` |
| A missing 3MF, a damaged 3MF, an empty STL and a text file each gave one line and exit code 1 | Tried, with `app` and `web` |
| The existing tests pass with the prototype | `pytest -m "not slicer"`: 309 passed, 2 skipped |

## 5. Contract

**`cli.py`.** One new function, used by `app` with the keeper and by `web` with the session, in place of the two lines that open `options.project`:

```python
def _open(viewer, opener, given: str | None) -> str | None:
    """Open the file of the command line. Gives its full path back when the page has to ask something first."""
```

1. Nothing given: `None`.
2. `full = os.path.abspath(os.path.expanduser(given))`.
3. `full` does not exist: the error `<full> does not exist`. It is a folder: the error `<full> is a folder. Give a model or a project.`
4. `viewer.project_of(full, None)`. The path is `None`, or it raises `Needs`: give `full` back.
5. Else open that path with `opener.open`, put it in `viewer.recent` as now, and give `None` back.

An error of step 3, and every other `ValueError` or `OSError` of steps 4 and 5: its text on stderr as one line, and exit code 1. No traceback, no server, no browser. Other exceptions are not caught.
`Needs` is caught before `ValueError`, because it is one.

The help of `project` becomes `model or project to open: STL, OBJ or a PrusaSlicer 3.0 project`, for both commands.

**`web.py`.** `serve`, `_server` and `build` get a last parameter `asked: str | None = None` and pass it on. `start` does not change. `/api/state` without a project gets the field `"asked"`
with that value. With a project the field is not there.

**`static/app.js`.** A variable `askedOnce = false`. At the end of the branch without a project in `refresh`, after the recent projects: when `state.asked` is there and `askedOnce` is false, set
`askedOnce` to true and call `openProject(state.asked)`. No new texts.

macOS, Windows and Linux: the same.

**`README.md`**, under *Paint by chatting, beside the model*, after the sentence `You can open an STL, an OBJ or a PrusaSlicer 3.0 project.`: `Or give the file on the command line: ` followed by `paintpilot app model.stl` as code, and a full stop.

**`CHANGELOG.md`**, under Unreleased: `- You can give an STL or OBJ on the command line: "paintpilot app model.stl". A file that cannot be opened gives one sentence instead of a Python traceback.`

## 6. Acceptance criteria

1. Given an STL or OBJ without a project beside it, when he runs `paintpilot app` or `paintpilot web` with it and opens the page, then the window *Which printer is this for?* shows for that file.
2. Given that window, when he presses *Cancel*, then the start screen stays and the window does not come back by itself; after a reload it does.
3. Given `model-painted.3mf` beside `model.stl`, when he gives `model.stl`, then that project opens at once.
4. Given PrusaSlicer is missing, then the page shows *This model needs PrusaSlicer 3.0* for that file.
5. Given a file that does not exist, a folder, an empty STL or a damaged project, then the terminal shows one line, the exit code is 1, and no server starts.
6. Given a good project or no file at all, then both commands work as before.

## 7. Tests

New file `tests/test_cli.py`. `web.serve` is replaced by a function that keeps its arguments, `sys.argv` is set as in `test_the_command_says_it`, `web.RECENT` and the data folder are temporary.
Each runs for `app` and for `web`, except the last two:

- `test_a_model_waits_for_the_page`: `a.stl`, `slicer.available` true: `serve` gets `asked` with the full path, the session has no project, and the folder still holds only `a.stl`.
- `test_a_model_without_prusaslicer_waits_too`: the same with `slicer.available` false.
- `test_a_model_with_its_project_opens_it`: `a.stl` beside a project of `write_project3`: the session has `a-painted.3mf` open and `asked` is `None`.
- `test_a_project_opens_as_before`: a project of `write_project3`: it is open, `asked` is `None`, and it is the first of `web.recent()`.
- `test_a_file_that_cannot_open_gives_one_line`, for a missing STL, a missing 3MF, a folder, an empty STL and a 3MF with text in it: `SystemExit` with code 1, one line on stderr that starts with the
  full path, and `serve` was not called.
- `test_the_state_says_what_was_asked`: `web.build(Session(), asked="/x/a.stl")`: `/api/state` has `asked`; with a project open it has not.
- `test_the_page_asks_once`: `app.js` holds `state.asked && !askedOnce` and `openProject(state.asked)`.

**Named mutation:** `_open` skips `project_of` and opens `full` itself: `test_a_model_waits_for_the_page` fails.

## 8. Smoke

With a temporary `PAINTPILOT_DATA`, on another port, in a browser:

- `paintpilot app model.stl --no-browser`: the printer window; *Cancel*, wait five seconds, reload, *Start painting*: the model shows, and the project is beside the STL.
- `paintpilot web model.stl` with `PAINTPILOT_SLICER=/nowhere`, for a model without a project: the PrusaSlicer window.
- A path that does not exist: one line, and `echo $?` says 1.

## 9. Decisions

By waldo, in the chat with Claude on 2026-12-30:

- Both `app` and `web` accept a model.
- A file that cannot be opened: one line in the terminal, then stop. The start screen does not open.

From D9: the page asks for the printer, with the last choice filled in. The command line does not choose one silently.

Proposed by Claude while writing:

- A missing PrusaSlicer does not stop the command: the page already has a window for it with *Try again*.
- The sentence for a folder.
- After a reload without an open project the question comes back.

**Untried:** Windows and Linux, and the sentence for a folder.

## 10. Left for the maintainer

None.

## 11. Built

As written, with these notes.

- The line on stderr and exit code 1 are a small function `_stop` in `cli.py`.
- Section 4 was checked again after the fix for damaged project files (#48) and still holds.
- Seen in a browser on a Mac with a small cube of its own: the printer window, *Cancel* and a reload, *Start painting*, and the PrusaSlicer window through `paintpilot web`.
  The sentence for a folder was seen in the terminal.
- Not tested: Windows and Linux by hand, an OBJ, a real model of a user, *Try again* in the PrusaSlicer window, and the real Claude Code.
