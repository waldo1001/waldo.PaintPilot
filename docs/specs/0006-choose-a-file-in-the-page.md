---
issue: 6
title: Choose a model in the page on Windows and Linux
status: built
approved: 2026-12-29, by waldo in the chat with Claude, before the night: "Also Windows and Linux", for the file window, finding PrusaSlicer and the start check
depends: []
---

# 0006 Choose a model in the page on Windows and Linux

## 1. Why

*Open...* uses the open window of macOS. On Windows and Linux it answers "Type the full path of the project", and there is no place to type it. Only a path on the command line works there. Afterwards every
user can choose a file.

## 2. Scope

**In:** a file window in the page with folders and STL, OBJ and 3MF files, a line for a path, and shortcuts; used on Windows and Linux, and on a Mac when its own window fails.
**Out:** the Mac window stays as it is; making, renaming or deleting files or folders; dragging a model into the page; previews; searching.

## 3. Safety

- Change or delete a file? No, it only lists.
- Network or address? No.
- New reach? Yes: the page can ask for the names of folders and model files on this computer. Allowed by the maintainer's yes for a file picker in the page. The limits: only through `OnlyLocal` with a JSON POST, as
  `/api/op`, which opens any path already; names and sizes only, no contents; no other files are named; no MCP tool, so the AI does not get it.
- Dependency? No.
- Stored format? No. It starts in the folder of the last opened project (`recent()`), so nothing new is kept.

## 4. Verified

| Fact | Evidence |
|---|---|
| `choose_file()` raises "Type the full path of the project." when not on a Mac | `src/paintpilot/web.py`, `choose_file` |
| `/api/choose` answers `{"path": ...}`, null when cancelled | `web.py`, `post_choose` |
| The page opens files in `pickProject` and names them with `path.split('/').pop()`, which gives the whole path on Windows | `src/paintpilot/static/app.js` |
| `openProject(path)` takes STL, OBJ and 3MF and asks for the printer when needed | `web.py`, `project_of` |
| A POST without JSON or from another site is refused | `web.py`, `OnlyLocal` |
| Drives: `os.listdrives()` on Windows since Python 3.12, and 3.12 is the lowest version here | Python docs; `pyproject.toml` |

## 5. Contract

**New `folders.py`.** `look(path: str | None) -> dict`:

- `path` empty or null: the folder of the first of `web.recent()` (given in by the caller as `path`), else the home folder. `~` is expanded. Quotes around the path (Windows "Copy as path") and spaces at the ends are removed.
- `path` is a file with kind `.stl`, `.obj` or `.3mf` (any case): `{"file": <full path>}`. Another file: `PaintError("Choose an STL, an OBJ or a PrusaSlicer 3.0 project (3MF).")`.
- Not there: `PaintError("{path} does not exist")`. No permission: `PaintError("{path} cannot be opened: no permission.")`.
- A folder: `{"folder": <full path>, "up": <full path or null at the top>, "folders": [{"name", "path"}], "files": [{"name", "path", "size"}], "more": <bool>, "places": [{"name", "path"}]}`. Sorted without regard to
  capitals. Names that start with a dot are left out; on Windows also entries with the hidden attribute. An entry that cannot be read is left out. At most 1000 folders and 1000 files; `more` is true when something was cut
  off. A relative path is taken from the home folder.
- `places`: Home, Downloads, Documents, Desktop as far as they exist (Windows: also those in `%OneDrive%` when set, named `OneDrive Desktop` and `OneDrive Documents`), then on Windows every drive (`C:\`), on Linux
  `/media/<user>` and `/mnt` when they exist and are not empty.

**`web.py`.** `POST /api/folder` with `{"path": str | null}` answers `look`; errors as the other routes (400 with `error`). `choose_file()`: not on a Mac, or when the Mac window fails for another reason than cancelling, it gives
`None` for the path and `post_choose` answers `{"path": null, "browse": true}`. Cancelled stays `{"path": null}`.

**Page.** New `#browseBox`, `role="dialog"`, `aria-labelledby`, in the style of `#printerBox`, 560 px wide at most, the list at most 50% of the window high and scrolling:

- Title `Open a model`. A text line with the folder (label `Folder or file`); Enter goes to that folder, or opens that file.
- Shortcuts as buttons. An `Up` button, off when `up` is null.
- The list: folders first (`📁` in front, `aria-hidden`), then files with their size in MB with one decimal. One button per row, so that the keyboard works. A click on a folder goes there, on a file opens it through `openProject` and
  closes the window.
- Empty: `No STL, OBJ or 3MF files here.` Cut off: `There is more here than fits. Type the path above.` An error shows in the window, and the list stays.
- `Cancel`, and Escape, closes it. The focus starts in the text line and goes back to the button that opened it.
- `pickProject`: when the answer has `browse`, show this window. The text "Choose a file in the window that opens" goes away then. The question about paint that is not saved stays as it is, before the window.
- Names are put in with DOM nodes (`element`), never `innerHTML`.
- New helper `nameOf(path)`: the part after the last `/` or `\`. It replaces every `split('/').pop()` on a path in `app.js`.

**README.** Say how to open a file on Windows and Linux.

## 6. Acceptance criteria

1. Given Windows or Linux, when the user presses Open, then he sees folders and model files, and a click on an STL asks for the printer or opens its project.
2. Given a folder with a `secret.txt` and `a.stl`, then only `a.stl` is named.
3. Given a path is pasted with quotes, then it works.
4. Given a folder without permission, then a message says so and the window still works.
5. Given a page of another site, then `/api/folder` refuses.
6. Given Windows paths, then the page shows file names, not whole paths.
7. On a Mac nothing changes, unless its own window fails.

## 7. Tests

`tests/test_folders.py`, new:

- `test_shows_folders_and_models_only`: `a.STL`, `b.obj`, `c.3mf`, `d.txt`, `.hidden/`, `Sub/`. Names, order, sizes, `up`.
- `test_a_file_and_a_pasted_path`: `"<path>"` with quotes and spaces gives `file`; `d.txt` and a missing path give the error texts.
- `test_no_permission`: `os.scandir` replaced by one that raises `PermissionError`.
- `test_many_files_are_cut_off`: the limit is a constant `MOST`, made 3 in the test.
- `test_places_on_windows`: platform, `os.listdrives` (`raising=False`) and `OneDrive` replaced.
- `test_the_page_may_ask_and_others_may_not`: 200 with JSON; 403 with a foreign Origin and without JSON; the start is the folder of the last project.
- `test_the_mac_window_or_ours`: `choose_file` per platform: not a Mac gives `browse`; a Mac that fails gives `browse`; cancelled does not (`subprocess.run` replaced).
- `test_the_ai_cannot_look_around`: no tool in `mcp_server.build(session)` has `folder` or `browse` in its name, and none answers `/api/folder`.

**Named mutation:** list all files, not only models: `test_shows_folders_and_models_only` fails.

## 8. Smoke

Start the app with a temporary `PAINTPILOT_DATA` and `web.sys.platform` made `linux` (a small start script outside the repository). In a browser: press Open, go up and down, paste a path, open a small STL, press Escape. Look at a
screenshot of the window at 1280 and at 800 pixels wide.

## 9. Decisions

By Claude, within the maintainer's yes of 2026-12-29:

- A window in the page and not one from Tk or PowerShell: Tk is missing in many Linux installations and opens behind the browser; a page works everywhere the same.
- An upload field of the browser does not fit: it hides where the file is, so the paint could not be saved beside it.
- The Mac keeps its own window: it knows iCloud, tags and favourites.

## 10. Left for the maintainer

None.

## 11. Built

Built as written, with these deviations and additions:

- Quotes and spaces around a path are removed only when the path as given does not exist, so that a folder whose name ends in a space opens. On Windows,
  where no name ends in a space, they are always removed.
- When the folder of the last project cannot be opened, the window starts in the home folder.
- A name that is not UTF-8 (possible on Linux) is left out; it cannot be sent to the page.
- The Linux shortcuts are named by their path (`/media/<user>`, `/mnt`), as the Windows drives are.
- A Mac window that times out, or an `osascript` that cannot start, also gives the window in the page.
- After the review: while `/api/folder` has not answered after 300 ms, the window says `Looking...`.
- Also added: a test for the hidden attribute on Windows, a line in the CHANGELOG, `folders.py` in the file table of the README.

Measured: in headless Chrome on a Mac with `web.sys.platform` set to `linux`, at 1280 and 800 pixels wide: open, shortcuts, up and down, a pasted path, the messages, Escape, and a small STL opened as a new project.

Not tested: a real Windows or Linux computer (only CI), the `/media` and `/mnt` shortcuts, the real Mac window failing, and the page script has no automated test.
