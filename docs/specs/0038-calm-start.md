---
issue: 38
title: A start screen with only what you need at that moment
status: built
approved: 2026-12-29, by waldo in the chat with Claude: "yes, approve all three, update #31 and merge"
depends: []
---

# 0038 A start screen with only what you need at that moment

## 1. Why

Before a model is open, the page shows *Undo*, *Redo*, *Save*, *Before / after*, *Open in PrusaSlicer*, three tabs, and a chat that looks ready but cannot answer. It also starts with what is
missing, before he asked for anything. When he then runs into it, one line of text at the edge says so. Afterwards the start has one thing to do, and a missing
program is explained at the moment he needs it, with what he was doing kept.

## 2. Scope

**In:** the page without a project; a window for a missing PrusaSlicer or Claude Code, at the moment it is needed.
**Out:** the example (spec 0037); the steps to install and sign in to Claude Code (spec 0031); an STL without PrusaSlicer (spec 0034); other words in the rest of the page;
the page of `paintpilot web` and of the MCP server, except that it also hides the side panel without a project.

## 3. Safety

- Change or delete a file? No.
- Network or address? No. The links open only when he clicks them.
- New reach? No.
- Dependency? No.
- Stored format? No.

## 4. Verified

Looked at and tried on 2026-12-29, on `main`, with an empty home folder and PrusaSlicer hidden.

| Fact | Evidence |
|---|---|
| Without a project all buttons, the tabs and the chat show, and `Send` can be pressed | The page at 1280 x 800; `refresh` in `app.js` only shows and hides `#start` |
| `Send` then says "No project is open. Use open_project first.", which is meant for an AI | Tried with `/api/chat`; `_need_project` in `session.py` |
| What is missing shows at the start | `showMissing` in `app.js`, `post_check` in `web.py` |
| An STL without PrusaSlicer gives only the sentence of `slicer.missing()`, in `#message` | Tried with `/api/op`; `project_of` in `web.py`, `slicer.run` |
| A message without Claude Code gives its sentence in `#message`; the text field keeps his text | Tried with `/api/chat`; `send` in `app.js` |
| `slicer.missing()` has the right sentence for each system | `slicer.py` |
| PrusaSlicer is looked up every time, so one installed meanwhile is found | `find` in `slicer.py` |
| Not signed in is only noticed after a message was sent; it ends as `failed` | `Claude.start` and `_finish` in `chat.py` |

## 5. Contract

**`errors.py`.** `class Needs(PaintError)` with `what: str`, `"prusaslicer"` or `"claude"`.

- `Claude.start` raises `Needs("claude", <the sentence of now>)`.
- `project_of` in `web.py`: a model file without a project beside it, and `slicer.available()` is false: `Needs("prusaslicer", slicer.missing())`, before the printer is asked.
- `/api/op` and `/api/chat` add `"needs": what` to the answer with `error`. Status 400, as now.

**`/api/check`** answers `{"missing": [<texts, as now>], "rows": [{"what": "prusaslicer" | "claude" | "folder", "ok": bool, "text": str}]}`.

**Page without a project** (`body.empty`):

- `aside` is hidden and the start takes the whole width. With a project everything is as now.
- `PaintPilot`, under it `Paint a 3D model for multicolour printing by saying what you want.`
- The buttons of now. Then, only when there are any, `Go on with` and the recent projects, at most 4.
- No list of what is missing. At the bottom, small: `What does PaintPilot need?`. It opens the list: per program a check mark or `not found`, and the text.
- Exception: a data folder that cannot be written shows at once, as now, because nothing gets kept then.
- `#message` stays visible.

**`#needBox`**, a window in the style of `#printerBox`, with the title, a text, the sentence of the error with its link, and the buttons:

| Needs | Title | Text | Buttons |
|---|---|---|---|
| `prusaslicer` | `This model needs PrusaSlicer 3.0` | `PaintPilot uses it to turn {file} into a project that can hold paint. It is free. Your own PrusaSlicer 2 can stay.` | `Try again`, `Cancel` |
| `claude` | `The chat needs Claude Code` | `It is the AI that paints, a program by Anthropic that runs on your computer with your own account. Your message is kept.` | `Try again`, `Paint by hand` |

- `Try again` does the same request again: open this file, or send this message with its spots and pictures. Still missing: the window stays, with `Still not found.`
- `Paint by hand` closes it and turns to that tab. `Cancel` and Escape close it. The keyboard goes back to where it was.
- An answer that ends as `failed`: the page asks `/api/check` once. When `claude` is not `ok`, the window opens with the text of that row, and `Try again` sends his last message again.

**With spec 0031:** its `#setupBox` takes the place of `#needBox` for `claude`, and opens at the same moments.

## 6. Acceptance criteria

1. Given no project, then the page has no button that cannot do anything yet, and says nothing about missing programs.
2. Given no PrusaSlicer, when he opens an STL, then the window says why it is needed and where to get it. After installing it, `Try again` goes on to the choice of the printer,
   without choosing the file again.
3. Given no Claude Code, when he sends a message with a marked spot and a picture, then all three are still there after `Paint by hand`, and `Try again` sends them once Claude Code is there.
4. Given Claude Code that is not signed in, then after the failed answer the window says that he has to sign in.
5. Given a project opens or is remembered, then the side panel is there as before.
6. Given `paintpilot web`, then nothing about Claude Code shows.
7. Given the keyboard only, then the window can be used and closed, and the page behind it cannot be reached.

## 7. Tests

In `tests/test_servers.py` and `tests/test_check.py`:

- `test_an_stl_says_what_it_needs`: PrusaSlicer hidden; 400, `needs`, the sentence, no new file.
- `test_an_stl_with_a_project_beside_it_needs_nothing`.
- `test_a_message_says_what_it_needs`: no Claude Code; `needs`, no message in the chat, the paint unchanged.
- `test_other_errors_need_nothing`: a damaged file and an empty message have no `needs`.
- `test_check_has_rows`: every kind, and `missing` as before.
- `test_no_claude_without_a_chat`: `paintpilot web` has no row `claude`.
- `test_the_start_text`: `index.html` holds the literal texts of section 5.

**Named mutation:** `project_of` does not look for PrusaSlicer: `test_an_stl_says_what_it_needs` fails.

The repository has no tests in a browser, so what `app.js` does is checked in section 8 only.

## 8. Smoke

In the browser at 1280 and 800 pixels wide, with an empty `PAINTPILOT_DATA`, an empty home folder and PrusaSlicer hidden: the start, the list, an STL, a project with a message, a spot and a
picture. Bring a stand-in for Claude Code back in between and press `Try again`. Then with everything installed: no window shows. Screenshots of each in the pull request.

## 9. Decisions

Proposed by Claude, approved by waldo in the chat on 2026-12-29:

- Nothing about missing programs at the start, except behind `What does PaintPilot need?`. The start is calm; the price is that he finds out later.
- The window for Claude Code opens when he sends a message, not at the start. The draft of spec 0031 was changed to fit, and now comes after this one.

**Untried:** what Claude Code answers when it is not signed in. Criterion 4 does not depend on its text, only on `failed` and `loggedIn`.

## 10. Left for the maintainer

None.

## 11. Built

As written, with these notes.

- The window that opens by itself has the focus on its title, not on `Try again`.
- Closing the window makes a running `Try again` stale. A message that Claude Code already accepted still goes through; only what was sent is cleared.
- Files dropped or pasted while the window is open are ignored.
- Another model, also from another tab: the Claude window closes and the message is not sent to it.
- Signed out: `Try again` closes the window, sends again and reopens it, without `Still not found.`; each try adds a failed pair to the chat.
- `/api/check` asks the Claude Code of the chat (`chat.agent`). After `Paint by hand` the keyboard goes to the `By hand` tab.
- Rare: when two needs overlap, the second window does not open; the next message or file brings it.
- Open for the maintainer, not blocking: the list says `not found` beside "Claude Code is not signed in". Keep it, or change this spec to `not signed in`.
- Left over from before: an STL dropped on the start screen says "Use Open...", a button that is hidden there now; a dropped picture is lost there.
- Not tested: the real Claude Code, Safari, Firefox, Windows and Linux in a browser, a screen reader, a real drag from Finder, the viewer of the MCP server.
