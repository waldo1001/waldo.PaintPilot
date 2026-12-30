---
issue: 31
title: PaintPilot helps to set up Claude Code
status: built
approved: 2026-12-30, by waldo in the chat with Claude, who asked "Approve spec 0031?": "Approve"
depends: [38]
---

# 0031 PaintPilot helps to set up Claude Code

## 1. Why

The chat needs Claude Code, installed and signed in. Now a window says so with a sentence and a link, and the user has to find his way in a terminal.
Somebody who paints models and never used a terminal stops there. Afterwards that window takes him through it and sees by itself when each step is done.

## 2. Scope

**In:** three steps (install, sign in, ready) in the window of spec 0038 for Claude Code, on macOS, Windows and Linux; a way to open it from the start screen; `not signed in` in the list there.
**Out:** installing Claude Code by PaintPilot itself; a sign-in page of PaintPilot; keys; other AI programs; choosing how to pay (spec 0032); updating Claude Code; the window for PrusaSlicer.

## 3. Safety

- Change or delete a file? No. Claude Code keeps its own sign-in. PaintPilot writes one small script in the temporary folder, which removes itself.
- Network or address? No. Claude Code itself goes to Anthropic.
- New reach? The page can ask to open a terminal window with one fixed command. Nothing from the page is in that command. Allowed by waldo in the chat, 2026-12-30 (section 9).
- Dependency? No.
- Stored format? No.
- **Sign-in data:** PaintPilot never asks for, reads, keeps or passes on a password, code, token or key. From `claude auth status` it reads `loggedIn` only.

## 4. Verified

| Fact | Evidence |
|---|---|
| The check finds Claude Code and reads only `loggedIn`; its rows go to the page through `/api/check` | `_claude` in `src/paintpilot/check.py`, `checked` in `web.py` |
| The window is `<dialog id="needBox">`; parts with `data-need` show for one program. `showNeed(what, text, retry, file, byItself)` opens it, `dismissNeed` closes it and ends the round, *Try again* calls `need.retry` | `app.js`, `index.html` |
| It opens for `claude` when a message is sent without Claude Code, and by itself when an answer failed and the check says it is not fine | `chat`, `askClaude` in `app.js` |
| In the example, a sentence is played when Claude Code is not ready; no window opens | `clickSentence` in `app.js`, spec 0037 |
| The list on the start screen shows `not found` for every row that is not fine, so also for a Claude Code that is signed out | `$('what').onclick` in `app.js` |
| Signed out, `claude auth status` gives `{"loggedIn": false, "authMethod": "none", ...}` and ends with 1. Signed in it holds more, such as the kind of account | Tried with Claude Code 2.1.356 and an empty settings folder, 2026-12-30 |
| `claude auth login` signs in from a terminal | `--help` of Claude Code 2.1.356 |
| Install: `curl -fsSL https://claude.ai/install.sh \| bash` (macOS, Linux), `irm https://claude.ai/install.ps1 \| iex` (Windows PowerShell) | https://code.claude.com/docs/en/setup, read 2026-12-30 |
| It lands in `~/.local/bin/claude`, where PaintPilot already looks | same page; `Claude.find` in `chat.py` |
| Allowed: a user who signs in to the unmodified Claude Code with his own subscription. Not allowed: a Claude.ai login in an own program, handling its tokens, or sending requests through subscriptions on behalf of users | https://code.claude.com/docs/en/legal-and-compliance, read 2026-12-29 |
| "Claude Code" may be named in plain text, not used in a product or feature name | same page |

## 5. Contract

**`check.py`.** `claude_state(claude: Claude | None = None) -> str`: `"missing"`, `"signed out"`, `"ready"`, or `"unknown"` when the status cannot be read. `_claude` uses it. Its texts and `ok` stay (`unknown` is `ok`), and its row gets
`"state"` with that word. The other rows have no `state`.

**New `claude_setup.py`.** `install_command() -> str`: the literal command of section 4 for this system.

`sign_in(claude: Claude) -> None` opens a terminal window that runs `<full path of claude> auth login`. When Claude Code is not found: `PaintError("Claude Code was not found.")`.

- macOS and Linux: a script `sign-in.command` in a new folder of `tempfile.mkdtemp`, mode 0700: `#!/bin/sh`, `rm -- "$0"`, then `export CLAUDE_CONFIG_DIR=<value>` only when PaintPilot itself has that variable, then
  `exec <program> auth login`. Value and program go through `shlex.quote`. A new terminal window does not get the variables of PaintPilot; without that line he would sign in for another settings folder than the chat uses.
- macOS: `open <script>`. Linux: the first that `shutil.which` finds of `x-terminal-emulator -e <script>`, `gnome-terminal -- <script>`, `konsole -e <script>`, `xterm -e <script>`.
- Windows: `subprocess.Popen([program, "auth", "login"], creationflags=subprocess.CREATE_NEW_CONSOLE)`, without a shell.
- No terminal, or it cannot be started: `PaintError('Open a terminal, type "claude auth login" and press Enter.')`.

No output is read or logged.

**`web.py`.** Only when there is a chat, as the routes of the chat: `GET /api/setup`: `{"state": ..., "command": ..., "system": "mac" | "windows" | "linux"}`. `POST /api/setup` with exactly `{"do": "sign in"}` gives `{}`; anything else is an error and starts nothing.

**`index.html`, `#needBox` for `claude`.** The title stays. The paragraph for `claude` becomes: `It is the AI that paints, a program by Anthropic that runs on your computer with your own account there. Anthropic charges you for its use; PaintPilot gets none of that money and never sees your password.`
and, only when a message waits: `Your message is kept.` In the place of `#needText`, which stays empty for `claude`, comes `<ol id="setup" data-need="claude">`:

1. `Install Claude Code`. The command in a read-only field, a button `Copy`, and `Open Terminal, paste this and press Enter.` (Windows: `Open PowerShell, paste this and press Enter.`) A link `What does this do?` to https://code.claude.com/docs/en/setup.
2. `Sign in`. A button `Open the sign-in`, and `A terminal window opens. Follow the steps there, and come back here.` An error of `sign_in` shows in `#needNote`.
3. `Ready`. `You can chat now.`

A done step has a check mark and shows only its title; the first that is not done is open; later ones show only their title. `missing` opens 1, `signed out` 2, `ready` 3. `unknown` opens 2, with
`PaintPilot cannot see whether you are signed in. If you are, press Start.`

Buttons for `claude`: `#needAgain` says `Start` and shows only with `ready` and `unknown`; it does what *Try again* does now, so it sends the kept message once. Without one it closes the window. `#needHand` stays, `Paint by hand`.
For `prusaslicer` nothing changes.

**`app.js`.** While the window is open for `claude` it asks `/api/setup`: at once, and again 3 seconds after each answer. It stops when the window closes, and an answer that comes later is dropped, with the `round` that is there.
When a step gets done, the focus stays where it is, unless that element disappeared: then it goes to `#needTitle`. A failed request leaves the window as it is. When the state becomes `ready`, `claudeReady` becomes true, so that the example uses the real AI.

The list behind `What does PaintPilot need?`: a row with `state` `signed out` shows `not signed in` in the place of `not found`, in the same style, from a second template. When the state is `missing` or `signed out` the row ends with a button
`Set up the chat`, which opens the window without a message. In `paintpilot web` nothing of this shows.

**`README.md`**: step 2 of *Install and start* becomes `For the chat you need Claude Code, with your own account at Anthropic. PaintPilot helps you to install it and sign in when you send your first message.` and keeps its link.
**`CHANGELOG.md`**: `- Setting up the chat is easier: the window shows how to install Claude Code, opens the sign-in for you, and sees when it is ready.`

## 6. Acceptance criteria

1. Given no Claude Code, when PaintPilot starts, then no window opens. When he sends his first message, the window shows step 1 with the command for this system.
2. Given it gets installed meanwhile, then step 1 is done within 5 seconds after the check can see it, without a restart.
3. Given he is signed out and presses the button, then a terminal runs `claude auth login`. After signing in, step 3 shows by itself.
4. Given it became ready in the window, then `Start` sends the kept message once, also with a double click.
5. Given `Paint by hand` or Escape, then painting by hand works, his message is still in the text field, and nothing asks for the state any more.
6. Given a signed out Claude Code, then the list on the start screen says `not signed in`, and its button opens step 2.
7. Given the example without Claude Code, then a sentence is played and no window opens, as before.
8. Given any path, then no answer to the page and no log holds the account's e-mail address, its kind or a token.

## 7. Tests

In `tests/test_claude_setup.py`, with a stand-in for Claude Code as in `tests/test_check.py`:

- `test_states`: the four states, in `claude_state` and in the row; `ok` is false for the first two only.
- `test_command_per_system`: the literal commands.
- `test_sign_in_per_system`: `subprocess` replaced; a path with a space, a quote and an accent; the script text and its mode; no `shell`.
- `test_the_same_settings_folder`: with `CLAUDE_CONFIG_DIR` the script exports it, without it the line is not there.
- `test_the_script_runs_and_is_gone` (not on Windows): run the script with a stand-in; it got `auth login`, and the file is gone.
- `test_no_terminal`: the text; also when Claude Code is missing.
- `test_nothing_personal`: a status with an e-mail address and a kind of account; neither is in an answer of `/api/setup` or `/api/check`.
- `test_only_the_known_request`: another `do`, or a second field, gives an error and starts nothing. Without a chat both addresses give 404.
- `test_the_page_has_the_steps`: `index.html` holds the literal texts of the three steps, `not signed in` and `Set up the chat`.

**Named mutation:** `/api/setup` returns the whole status: `test_nothing_personal` fails.

## 8. Smoke

With a stand-in, on a temporary `PAINTPILOT_DATA` and another port, in a browser at 1280 and 800 pixels wide: a screenshot of each step, the change from step to step, the focus, Escape, a double click on `Start`, the list, the example, and `paintpilot web`.
On a Mac once for real with an empty `CLAUDE_CONFIG_DIR`: the terminal opens and `claude auth login` starts; stop there, without signing in. The maintainer's own sign-in stays untouched.

## 9. Decisions

- A button opens a terminal with `claude auth login`: waldo in the chat with Claude, 2026-12-30: "Button opens a terminal (Recommended)". The list says `not signed in`: part of the same question.
- The window opens at the first message and not at the start: waldo in the chat, 2026-12-29, together with spec 0038.
- D4 stays: the user's own Claude Code, no keys.
- Postponed by waldo on 2026-12-30, in a comment on the issue, and picked up again by him the same day with the approval. PaintPilot stays free, which ends the open question whether a paid PaintPilot may use this sign-in.

Proposed by Claude, approved with the spec:

- PaintPilot shows the install command and does not run it, so that nothing is installed behind the user's back.
- The steps come in the window of spec 0038, not in a second one.

**Untried:** `claude auth login` in a window opened this way, on all three systems.

## 10. Left for the maintainer

Watch one person without terminal experience go through the window. Somebody on Windows and on Linux who presses the button.

## 11. Built

As written, with these notes.

- The script for the sign-in sets no `PATH`, as section 5 says. A Claude Code from npm may then not find `node` in the new window, mostly on Linux.
- The script removes itself; its empty folder, for this user only (0700), stays.
- The list on the start screen is not looked at again when the window closes: it stays as it was until it is folded and unfolded.
- New texts beside those of section 5: the button says `Copied`, or `Press Cmd+C` / `Press Ctrl+C` when the clipboard is refused.
- While the window is open, `claude auth status` is started every 3 seconds, after each answer.
- Seen on a Mac with a stand-in for Claude Code, at 1280 and 800 pixels wide: the steps and the changes between them, Escape, *Paint by hand*, a double click on *Start*, the list, the example and `paintpilot web`.
- Tried for real on a Mac with an empty `CLAUDE_CONFIG_DIR`: *Open the sign-in* starts `claude auth login` in a terminal. It was stopped there, without signing in.
- Not tested: signing in to the end, Windows and Linux for real, the PowerShell wording in a browser, the text for a refused clipboard, Safari, Firefox and a screen reader.
