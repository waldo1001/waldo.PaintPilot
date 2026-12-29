---
issue: 26
title: Start PaintPilot on Windows with a double-click
status: built
approved: 2026-12-29, by waldo in the chat with Claude: "Can you make a bat file so at least people on windows pc can click it and start the app"
depends: []
---

# 0026 Start PaintPilot on Windows with a double-click

## 1. Why

On Windows somebody has to install uv, open a terminal and paste a long command. Many people who print have never done that. Afterwards they download
one file and double-click it.

## 2. Scope

**In:** `PaintPilot.bat`: installs uv when it is missing, after asking, and starts the released package. It is attached to every release.
**Out:** installing Claude Code or PrusaSlicer (the start screen says when they are missing); an installer, an icon, a start menu entry; signing; dropping a
model on the file.

## 3. Safety

- Can it change or delete a file of the user? It installs uv for this user, only after Y.
- Network call? Yes, asked for by the maintainer: the official installer of uv from astral.sh after Y, and the package from our own release.
- New reach for the page or the AI? No.
- Dependency? No, uv is needed already.
- Stored format? No.

## 4. Verified

| Fact | Evidence |
|---|---|
| The official install command for Windows is `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 \| iex"` | https://docs.astral.sh/uv/getting-started/installation/ |
| It puts `uvx.exe` in `%USERPROFILE%\.local\bin`, which a window that is open already does not have in PATH | [run 52483921026](https://github.com/waldo1001/waldo.PaintPilot/actions/runs/52483921026), step "Yes installs uv and starts PaintPilot" |
| `choice` gives 1 for Y, 2 for N, and 0 or 255 when it is stopped or fails | documentation of `choice` |

## 5. Contract

- `PaintPilot.bat`, plain ASCII with CRLF line ends, stored that way in git (`.gitattributes`), so that a download from the GitHub page has them too. Without arguments it runs `paintpilot app`, else `paintpilot <arguments>`.
- Only Y installs. Every end with an error waits for a key, so that the text can be read.
- The package is the wheel of the release that the README names. `PAINTPILOT_PACKAGE` takes its place, for tests.
- `release.yml` attaches the file, and stops when it or the README names another version than the tag.

## 6. Acceptance criteria

1. Given Windows without uv, when the user double-clicks and presses Y, then uv is installed and PaintPilot starts.
2. Given he presses N, then nothing is installed and he reads why PaintPilot does not start.
3. Given uv is there, then PaintPilot starts without a question.
4. Given a folder with spaces and `&` in its name, then it works as well.

## 7. Tests

- `tests/test_tools.py`, `test_the_click_file_fits_the_release`: ASCII, CRLF, and the same package address as the README.
- `.github/workflows/windows-start.yml` on a real Windows: criteria 1, 2, 3 and 4, with the real installer, until the page answers.

**Named mutation:** another version in the address of the file: `test_the_click_file_fits_the_release` fails.

## 8. Smoke

The workflow of section 7. Windows shows its own warning for a downloaded file; that has to be seen by a person.

## 9. Decisions

By Claude: a question before uv is installed, because a file from the internet should not install things in silence.

## 10. Left for the maintainer

A double-click on a real Windows computer, and a yes for the release that has the file.

## 11. Built

As written. All four criteria passed on a real Windows in [run 52483921026](https://github.com/waldo1001/waldo.PaintPilot/actions/runs/52483921026). That run used the package built from the commit through
`PAINTPILOT_PACKAGE`, not the one of the release. The first run failed: started from PowerShell 7, the installer of uv did not find its modules, so the file
clears `PSModulePath`. Not tested: the blue SmartScreen window of Windows, and a virus scanner.
