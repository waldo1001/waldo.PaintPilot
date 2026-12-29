---
issue: 7
title: Open in PrusaSlicer helps on Windows and Linux
status: built
approved: 2026-12-29, by waldo in the chat with Claude, before the night: "Also Windows and Linux", for the file window, finding PrusaSlicer and the start check
depends: [5, 6]
---

# 0007 Open in PrusaSlicer helps on Windows and Linux

## 1. Why

On a Mac the button saves the paint and opens the project through the menu of PrusaSlicer. On Windows and Linux it only gives an error with a long path in it. Afterwards the paint is saved there too, and the user gets the project into
PrusaSlicer with one paste.

## 2. Scope

**In:** on Windows and Linux, and on a Mac when the menu way fails: save, show what to do, a button that copies the path, a button that shows the file in its folder.
**Out:** driving the menu of PrusaSlicer on Windows or Linux; starting PrusaSlicer there; handing it the file.

## 3. Safety

- Change or delete a file? It saves the open project, as the button does now, with the same copy beside the first time.
- Network or address? No.
- New reach? The page can ask to show the open project in the file manager. No path comes from the page: only the project that is open. The program is started without a shell.
- Dependency? No.
- Stored format? No.

## 4. Verified

| Fact | Evidence |
|---|---|
| The beta ignores a file given at the start, and loses colours and mixes with `--single-instance`; only File, Open project works | `src/paintpilot/slicer.py`, `show`; tried on a Mac on 3.0.0-beta1 |
| `show()` raises `SlicerError` when not on a Mac; `in_slicer` in `web.py` puts "The paint is saved." in front | `slicer.py`, `web.py` |
| The open windows of Windows and GTK take a full path in the name field (GTK: after Ctrl+L or by typing `/`) | documented behaviour of both; not tried with the beta |
| `explorer /select,<path>` shows a file, and ends with exit code 1 also when it worked | known behaviour of Explorer |
| A page may write to the clipboard after a click on `http://127.0.0.1`, which browsers treat as secure | Clipboard API, secure contexts |

## 5. Contract

**`slicer.py`.** `class ByHand(SlicerError)`: PrusaSlicer has to be used by hand. `show()` raises it when not on a Mac, and everywhere it now adds `by_hand`. Its text says only what went wrong, and is empty when not on a Mac; the path and the
steps are no longer in it.

`reveal(path: str) -> None`: macOS `open -R <path>`; Windows the one string `explorer /select,"<path>"` without a shell (a Windows path cannot hold a quote; as a list Python puts the quotes in the wrong place), exit code ignored; Linux `xdg-open <folder>`. Not there or failed:
`SlicerError("The folder could not be opened. The file is {path}")`. It waits 10 seconds at most and lets the program go on after that.

**`web.py`.** `POST /api/slicer` answers for `ByHand` with code 200: `{"by_hand": true, "path": <full path>, "saved": bool, "trouble": <text or "">}`. Other errors as now. `_shown` for the colour test gives, for `ByHand`, its text and then
`Open {path} in PrusaSlicer with File, Open project.` `POST /api/reveal` with `{}`: `reveal` on the path of the open project; without a project the usual error.

**Page.** New `#handBox`, `role="dialog"`, in the style of `#printerBox`:

- Title `Open it in PrusaSlicer 3.0`. When `saved`: `The paint is saved.` When there is `trouble`: that text.
- Steps, as a numbered list: `Copy the path.` `In PrusaSlicer 3.0, choose File, Open project.` `Paste the path as the file name and press Enter.` On Linux the last one: `Press Ctrl+L, paste the path and press Enter.`
- The path in a read-only text line that selects itself on focus. `Copy the path` (after it: `Copied`), `Show in folder`, `Close`. Escape closes. When the clipboard refuses, the path is selected and the button says `Press Ctrl+C` (Mac: `Cmd+C`).
- A last line: `Do not double-click the file and do not drag it into PrusaSlicer: this beta then loses the colour mixes.`
- The system comes from the server: `by_hand` answers have `"system": "mac" | "windows" | "linux"`.

**README.** The part about the button says how it goes on Windows and Linux, and that nobody tried it there with a real PrusaSlicer yet.

## 6. Acceptance criteria

1. Given paint that is not saved, on Windows or Linux, when the user presses the button, then the project is saved and the window shows its path and the steps.
2. Given he presses Copy the path, then the clipboard has the full path.
3. Given he presses Show in folder, then the file manager is asked for the open project, with spaces, commas and accents in the path.
4. Given a Mac where the menu way works, then nothing changes. Where it fails, the window shows the reason and the steps.
5. Given a request to `/api/reveal` with a path in it, then that path is ignored.

## 7. Tests

In `tests/test_slicer_window.py`:

- `test_by_hand_on_windows_and_linux`: both platforms; saved, path, system, no trouble; no program was started.
- The existing `test_says_so_when_the_file_did_not_arrive` follows the new answer: code 200, `by_hand`, `trouble` has the told text, `saved` true, and no path in `trouble`.
- `test_shows_the_file_in_its_folder`: the three platforms, `subprocess` replaced; the command for `a, b é.3mf`; a path in the body is ignored; exit code 1 of Explorer is no error.
- `test_no_file_manager`: `FileNotFoundError` gives the text with the path.
- `test_the_colour_test_says_where_it_is`: `trouble` names the file and File, Open project.

**Named mutation:** `in_slicer` does not save first: `test_by_hand_on_windows_and_linux` fails.

## 8. Smoke

On the Mac with `slicer.sys.platform` made `win32`, then `linux`, by a small start script outside the repository, a temporary `PAINTPILOT_DATA` and a made-up model: paint, press the button, look at a screenshot, copy the path. Do not open or quit any
PrusaSlicer window.

## 9. Decisions

By Claude, within the maintainer's yes of 2026-12-29:

- No keystrokes on Windows or Linux: nobody could try them here, and keys that land in another program do harm.
- PrusaSlicer is not started there: it would open a second window when one is open already.

## 10. Left for the maintainer

Try the steps once with the beta on a real Windows computer.

## 11. Built

2026-12-29, branch `spec/0007-open-by-hand`.

**Deviations**

- On a Mac the last step is `Press Cmd+Shift+G, paste the path and press Enter twice.`, not the text of section 5: that is what `OPEN_PROJECT` in `slicer.py` does,
  and the script was seen to work. Decided by the writer of the spec.
- On Windows `explorer.exe` is started by its full path (`SystemRoot`), so that a program of that name in the current folder is not run. The command line
  is the one of section 5.
- `open -R` or `xdg-open` that ends with another code than 0 counts as failed.
- On a Mac without PrusaSlicer the window says `PrusaSlicer 3.0 cannot be started from here.`, the text that was there.
- The window also closes when another project is loaded, or when the file or printer window opens, so that it does not show an old path.
- `open -a` that fails stays an error, as before: it is not the menu way.

**Measured**, on a Mac:

- The named mutation makes `test_by_hand_on_windows_and_linux` fail, for both systems.
- The page in headless Chrome, with the system made up as Windows, Linux and a Mac without PrusaSlicer, at 1280 and 800 pixels wide: paint, the button,
  Copy the path (pasted back: the full path), Show in folder (the command was recorded, not run), Escape, Close, and a clipboard that refuses.

**Not tested**

- A real Windows or Linux computer, a real PrusaSlicer window, and a real file manager.
- Pasting by hand in the open window of macOS after Cmd+Shift+G. The script goes the same way, but fills the field without the clipboard.
