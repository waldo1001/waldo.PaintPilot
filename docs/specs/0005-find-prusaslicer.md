---
issue: 5
title: PaintPilot finds PrusaSlicer on every system and says what is missing
status: built
approved: 2026-12-29, by waldo in the chat with Claude, before the night: "Also Windows and Linux", for the file window, finding PrusaSlicer and the start check
depends: []
---

# 0005 PaintPilot finds PrusaSlicer on every system and says what is missing

## 1. Why

PaintPilot looks for PrusaSlicer at one fixed Mac path. On Windows and Linux nothing is found; on a Mac a newer beta is not found. A new user hears
that something is missing only when an action fails. Afterwards PrusaSlicer 3.0 is found where people put it, and one command and the start screen
say what is missing and what to do.

## 2. Scope

**In:** finding PrusaSlicer 3 on macOS and Windows; its settings folders per system; Claude Code in the folder of its own installer; `paintpilot check`;
the same report on the start screen.
**Out:** installing anything; the Flatpak on Linux (a later issue); opening a project in PrusaSlicer (spec 0007); choosing a file (spec 0006).

## 3. Safety

- Can it change or delete a file of the user? No. The check writes one temporary file in PaintPilot's own data folder and removes it.
- Network call or other address? No. `claude auth status` is a local command of the user's own Claude Code.
- New reach for the page or the AI? The page can ask for the report (POST, local only). It holds the paths of PrusaSlicer and nothing about the account.
  The AI gets no new tool.
- Dependency? No.
- Stored format? No.

## 4. Verified

| Fact | Evidence |
|---|---|
| The path is the constant `APP`, the settings folder the constant `SETTINGS` | `src/paintpilot/slicer.py:17-18` |
| The last choice in PrusaSlicer is read from one Mac path | `src/paintpilot/printers.py:16` |
| The Mac app is `/Applications/PrusaSlicer-3.0.0-beta1.app`, its `Info.plist` has `CFBundleVersion` = `PrusaSlicer-3.0.0-beta1`. PrusaSlicer 2.9.8 is `PrusaSlicer.app` with `PrusaSlicer-2.9.8` | `plutil -p` on both |
| The Windows download is a zip with one folder `PrusaSlicer-3.0.0-beta1` that holds `PrusaSlicer.exe`, and no console program. "Extract all" adds one more folder of the same name | `unzip -l` of the release file |
| The betas keep their settings in `PrusaSlicer3-dev`: macOS `~/Library/Application Support`, Windows `%APPDATA%`, Linux `$XDG_CONFIG_HOME` or `~/.config` | source of 3.0.0-beta1, read before |
| On Linux 3.0 comes as a Flatpak only | release page: a dmg and a zip |
| The installer of Claude Code puts it at `~/.local/bin/claude`, on Windows `%USERPROFILE%\.local\bin\claude.exe`, and that folder is not always in PATH | https://code.claude.com/docs/en/troubleshoot-install |
| `claude auth status` answers JSON with `loggedIn` | run on 2.1.358 |

## 5. Contract

**`slicer.py`.** `APP` and `SETTINGS` go. In their place, looked up at every use, so that a program installed meanwhile is found:

- `find() -> str | None`: the value of `PAINTPILOT_SLICER` when that is set and not empty, also when nothing is there. Otherwise the newest PrusaSlicer 3 of
  `_installed()`, or None.
- `_installed() -> list[tuple[tuple, str]]`: version key and program.
  - macOS: every `PrusaSlicer*.app` in `/Applications` and `~/Applications`; the version from `CFBundleVersion` in `Contents/Info.plist` (`plistlib`); the
    program is `Contents/MacOS/PrusaSlicer`. An unreadable plist is skipped.
  - Windows: `PrusaSlicer-3*\PrusaSlicer.exe` and `PrusaSlicer-3*\PrusaSlicer-3*\PrusaSlicer.exe` in `%ProgramFiles%`, `%ProgramFiles%\Prusa3D`,
    `%LOCALAPPDATA%\Programs`, `%USERPROFILE%\Downloads`, `%USERPROFILE%\Desktop`, `%OneDrive%\Desktop`, `%USERPROFILE%`. The version from the name of the folder that
    holds the program. A variable that is not set, or a folder that cannot be read, is skipped.
  - Linux: nothing.
- `_version(text) -> tuple | None`: from `PrusaSlicer-(\d+)\.(\d+)\.(\d+)(?:-(alpha|beta|rc)(\d*))?`: (major, minor, patch, stage, number); stage alpha 0,
  beta 1, rc 2, none 3; a missing number is 0. None when it does not match. Only major 3 counts.
- `settings_folder() -> str`: `PAINTPILOT_SLICER_DATA` when set; else macOS `~/Library/Caches/paintpilot/slicer` (as now), Windows
  `%LOCALAPPDATA%\PaintPilot\slicer`, Linux `$XDG_CACHE_HOME` or `~/.cache` + `/paintpilot/slicer`.
- `available() -> bool`: `find()` gives a file that may be run.
- `missing() -> str`: the text when it is not available:
  - `PAINTPILOT_SLICER` set: `PAINTPILOT_SLICER says {path}, but there is no program there.`
  - macOS: `PrusaSlicer 3.0 was not found. Get the dmg from {page} and drag it to Applications.`
  - Windows: `PrusaSlicer 3.0 was not found. Get the zip from {page} and extract it in Downloads, or set PAINTPILOT_SLICER to PrusaSlicer.exe.`
  - Linux: `PrusaSlicer 3.0 was not found. On Linux, set PAINTPILOT_SLICER to the program. The Flatpak does not work with PaintPilot yet.`
  - `{page}` is `https://github.com/prusa3d/PrusaSlicer/releases/tag/version_3.0.0-beta1`.
- `run()` raises `SlicerError(missing())` when it is not available. Everything that used `APP` uses `find()`; `.github/workflows/slicer.yml` too.

**`printers.py`.** `LAST_USED` stays a module constant (the tests replace it), with the folder of the system as in section 4.

**`chat.py`.** `Claude._find()` becomes `Claude.find()`. New step between PATH and the shell question: when the command has no path in it, `~/.local/bin/claude`
(`claude.exe` on Windows) if it is a file that may be run.

**New `check.py`.** `look(chat: bool = True, claude=None) -> list[dict]`, rows `{"what": str, "ok": bool, "text": str}` in this order:

1. `PrusaSlicer 3.0`: ok: the path. Not: `missing()` + ` It is needed for STL and OBJ files, exact mix colours and the print check.`
2. `Claude Code`, only with `chat`: ok: `found, signed in`. Not found: `Claude Code was not found. It is needed for the chat. Install it from https://code.claude.com/docs/en/setup and
   start "claude" once to sign in.` Found, and `claude auth status` answers JSON with `loggedIn` false: not ok, `Claude Code is not signed in. Start "claude" in a terminal once and follow the steps.`
   Any other answer, an error or more than 20 seconds: ok, `found`. `claude` is a `chat.Claude`, made when not given. The answer of the command is never printed or passed on: it holds the e-mail address.
   The call uses `encoding="utf-8", errors="replace"`, `stdin=DEVNULL`, and PATH with the folder of the program in front, as `Claude.start` does.
3. `Data folder`: ok: `library.FOLDER`. Not: `PaintPilot cannot write in {folder}. Set PAINTPILOT_DATA to a folder where it can.` Tried with a temporary file in it; the folder is made when it is not there.

**`cli.py`.** `paintpilot check` prints one line per row, `ok       {what}: {text}` or `missing  {what}: {text}`, and ends with exit code 0, or 1 when a row is not ok. Help text:
`say what is installed and what is missing`. It starts no server.

**`web.py`.** `POST /api/check` answers `{"missing": [text, ...]}` with the texts of the rows that are not ok, with `chat` true only when this server has a chat.

**Page.** In `#start`, above `#recent`, a `<div id="missing">`: one `<p>` per text; web addresses in it are links that open in a new tab (`rel="noopener"`), built with DOM nodes, never with
`innerHTML`. Asked once, the first time the start screen shows; a failed request shows nothing.

## 6. Acceptance criteria

1. Given beta1 and beta2 on a Mac or in Windows folders, when PaintPilot looks, then it takes beta2; 2.9.8 is never taken; 3.0.0 wins from 3.0.0-rc1.
2. Given the zip was extracted with "Extract all" in Downloads, then the program one folder deeper is found.
3. Given `PAINTPILOT_SLICER` points nowhere, then it is not replaced by another one, and the text names that path.
4. Given nothing is installed, when `paintpilot check` runs, then it says for each thing what to do and ends with 1; with everything there it ends with 0.
5. Given nothing is installed, when the page opens without a project, then the same texts are on the start screen.
6. No output has the e-mail address or organisation of the Claude account.

## 7. Tests

`tests/test_check.py`, new. Made-up folders in `tmp_path`, with `slicer.sys.platform`, `Path.home` and the variables replaced; programs are empty files that may be run. On a Windows runner the Mac
cases run too, and the other way round, so the code may not depend on `os.sep` for the lookup.

- `test_newest_three_wins_on_a_mac`: 2.9.8, beta1, beta2 as `.app` with a plist. `find()` is beta2. The folder `/Applications` comes from a module constant `APPLICATIONS` that the test replaces.
- `test_newest_three_wins_on_windows`: beta1 in Program Files, beta2 double in Downloads. `find()` is beta2.
- `test_versions_in_order`: alpha15 < beta1 < beta10 < rc1 < 3.0.0 < 3.0.1; `PrusaSlicer` gives None.
- `test_own_path_is_never_replaced`: criterion 3, with a beta installed as well.
- `test_claude_from_its_own_installer`: PATH empty, a program in `~/.local/bin`; `Claude().find()` finds it.
- `test_what_is_missing`: nothing there; three rows; the first two not ok; the texts per system name the right file (dmg, zip, PAINTPILOT_SLICER).
- `test_signed_in_or_not`: a stand-in for `claude` (see `stand_in` in `tests/test_chat.py`) that answers `{"loggedIn": false, "email": "a@b.c"}`, then true, then rubbish. Not ok, ok, ok; `a@b.c` in no text.
- `test_the_command_says_it`: `cli.main` with `check`: lines and exit code for both cases (`check.look` replaced).
- `test_the_page_gets_only_what_is_missing`: `POST /api/check`; a GET gives 405; a foreign Origin gives 403.

**Named mutation:** drop `stage` from the key of `_version`: `test_versions_in_order` fails.

## 8. Smoke

`uv run paintpilot check` on the Mac: three times ok. With `PAINTPILOT_SLICER=/nowhere`: missing, exit code 1. The page with `PAINTPILOT_SLICER=/nowhere` and a temporary `PAINTPILOT_DATA`: the text is on
the start screen and readable, the link works. `uv run pytest -m slicer` still finds the beta without a variable.

## 9. Decisions

By Claude, within the maintainer's yes of 2026-12-29:

- Looked up at every use, not at the start: a user can install PrusaSlicer while the page is open.
- Linux gets no guess: the Flatpak runs apart from the normal files, which needs its own work and a try.
- The check warns; it blocks nothing. Painting an existing project needs neither PrusaSlicer nor Claude Code.

## 10. Left for the maintainer

Somebody has to try it on a real Windows computer.

## 11. Built

2026-12-29, branch `spec/0005-find-prusaslicer`.

**Deviations**

- `_installed()` lists only programs that may be run, so that a half-copied newer beta does not hide a working one. Decided by the writer of this spec after
  the first review.
- `claude auth status` does not run through `subprocess.run`: on Windows the limit would not hold with `claude.cmd`, which starts another program. The answer
  goes to a temporary file that is deleted, and after the limit (`check.LIMIT`, 20 seconds) everything it started is ended. The answer is read as UTF-8 with
  `errors="replace"`, as asked.
- `paintpilot check` replaces a letter that the output cannot show, instead of stopping.
- Also changed: `tests/test_mixing.py` and `tests/test_slicer_window.py`, which used `APP` and `SETTINGS`.
- Tests beyond section 7: the settings folder per system, a half-copied newer beta, a child that holds the output, a letter outside the code page.

**Measured**, on a Mac with 3.0.0-beta1:

- The whole suite, the tests with PrusaSlicer included: 248 passed, none skipped.
- The named mutation makes `test_versions_in_order` fail.
- `paintpilot check`: three times ok and exit code 0; with `PAINTPILOT_SLICER=/nowhere`, missing and exit code 1.
- The start screen, looked at in headless Chrome: the texts are readable, the addresses are links that open in a new tab and both answer.

**Not tested**

- A real Windows or Linux computer: those cases ran with made-up folders.
- A Claude Code that is really signed out: only a stand-in.
- Opening in a real PrusaSlicer window.
- With two betas installed, only a window of the newest one is recognised (section 5: everything that used `APP` uses `find()`).
