---
issue: 31
title: PaintPilot helps to set up Claude Code
status: draft
approved:
depends: [38]
---

# 0031 PaintPilot helps to set up Claude Code

## 1. Why

The chat needs Claude Code, installed and signed in. Now the start screen gives one sentence with a link, and the user has to find his way in a terminal.
Somebody who paints models and never used a terminal stops there. Afterwards a window takes him through it and sees by itself when each step is done.

## 2. Scope

**In:** a window with three steps (install, sign in, ready) on macOS, Windows and Linux, and a way to open it later.
**Out:** installing Claude Code by PaintPilot itself; a sign-in page of PaintPilot; keys; other AI programs; choosing how to pay (spec 0032); updating Claude Code.

## 3. Safety

- Change or delete a file? No. Claude Code keeps its own sign-in.
- Network or address? No. Claude Code itself goes to Anthropic.
- New reach? The page can ask to open a terminal window with one fixed command. Nothing from the page is in that command.
- Dependency? No.
- Stored format? No.
- **Sign-in data:** PaintPilot never asks for, reads, keeps or passes on a password, code, token or key. From `claude auth status` it reads `loggedIn` only.

## 4. Verified

| Fact | Evidence |
|---|---|
| The start check already finds Claude Code and reads `loggedIn` | `_claude` in `src/paintpilot/check.py` |
| The start screen shows only the sentences of what is missing | `post_check` in `web.py`, `showMissing` in `app.js` |
| `claude auth login` signs in from a terminal; `claude auth status` answers in JSON | `--help` of Claude Code 2.1.356 |
| Install: `curl -fsSL https://claude.ai/install.sh \| bash` (macOS, Linux), `irm https://claude.ai/install.ps1 \| iex` (Windows PowerShell) | https://code.claude.com/docs/en/setup, read 2026-12-29 |
| It lands in `~/.local/bin/claude`, where PaintPilot already looks | same page; `Claude.find` in `chat.py` |
| Allowed: a user who signs in to the unmodified Claude Code with his own subscription | https://code.claude.com/docs/en/legal-and-compliance, read 2026-12-29 |
| Not allowed: offering a Claude.ai login in an own program, handling its tokens, or sending requests through subscriptions on behalf of users | same page |
| "Claude Code" may be named in plain text, not used in a product or feature name | same page |

## 5. Contract

**`check.py`.** `claude_state(claude: Claude | None = None) -> str`: `"missing"`, `"signed out"`, `"ready"`, or `"unknown"` when the status cannot be read. `_claude` uses it;
its texts stay.

**New `setup.py`.** `install_command() -> str`: the literal command of section 4 for this system.

`sign_in(claude: Claude) -> None` opens a terminal window with `<full path of claude> auth login`:

- macOS: a `.command` file in a new temporary folder, mode 0700, opened with `open`. The path is quoted with `shlex.quote`.
- Windows: `subprocess.Popen([program, "auth", "login"], creationflags=CREATE_NEW_CONSOLE)`, without a shell.
- Linux: the first of `x-terminal-emulator`, `gnome-terminal`, `konsole`, `xterm` that is there.
- Not possible: `PaintError('Open a terminal, type "claude auth login" and press Enter.')`.

The environment is that of the user. No output is read.

**`web.py`.** `GET /api/setup`: `{"state": ..., "command": ..., "system": "mac" | "windows" | "linux"}`. `POST /api/setup` with `{"do": "sign in"}`; anything else is an error.

**Page.** `#setupBox`, in the style of `#printerBox`. It takes the place of `#needBox` of spec 0038 for `claude`, and opens at the same moments: when he sends a message and
Claude Code is missing, and after an answer that failed because he is not signed in. Never at the start. His message, with its spots and pictures, is kept.
`Set up the chat` is in the list behind `What does PaintPilot need?`, and on the chat tab while the state is not `ready`. While it is open it asks for the state every 3 seconds.

- Title `Set up the chat`. `PaintPilot paints with Claude Code, a program by Anthropic that runs on your computer. You need an account there, and Anthropic charges you for
  its use. PaintPilot gets none of that money and never sees your password.`
- Step 1 `Install Claude Code`: the command in a read-only line, `Copy`, and `Open Terminal, paste this and press Enter.` (Windows: `Open PowerShell, ...`). A link `What does this do?` to the setup page.
- Step 2 `Sign in`: button `Open the sign-in`, and `A terminal window and your browser open. Follow the steps there.`
- Step 3 `Ready`: `You can chat now.` and `Start`, which closes the window and sends the message that was kept, if there is one.
- Done steps get a check mark; the first that is not done is open. `Later` closes; painting by hand works without it.
- State `unknown` shows step 2 and `PaintPilot cannot see whether you are signed in. Try a message in the chat.`

**Docs.** README: the part about installing Claude Code points to this window.

## 6. Acceptance criteria

1. Given no Claude Code, when PaintPilot starts, then no window opens. When he sends his first message, the window shows step 1 with the command for this system.
2. Given it gets installed meanwhile, then within 5 seconds step 1 is done, without a restart.
3. Given he is signed out and presses the button, then a terminal runs `claude auth login`. After signing in, step 3 shows.
4. Given all is ready, when he sends a message, then no window opens. Given it became ready in the window, then `Start` sends the kept message once.
5. Given `Later`, then painting by hand works, his message is still in the text field, and the window only comes back when he sends or asks for it.
6. Given any path, then no answer to the page and no log holds the account's e-mail address or a token.

## 7. Tests

In `tests/test_setup.py`, with a stand-in for Claude Code as in `tests/test_check.py`:

- `test_states`: the four states.
- `test_command_per_system`: the literal commands.
- `test_sign_in_per_system`: `subprocess` replaced; a path with a space, a quote and an accent; no shell.
- `test_no_terminal`: the text.
- `test_nothing_personal`: status with an e-mail address; it is in no answer.
- `test_only_the_known_request`: another `do`, or a command in the body, gives an error and starts nothing.

**Named mutation:** `/api/setup` returns the whole status: `test_nothing_personal` fails.

## 8. Smoke

With a stand-in, on a temporary `PAINTPILOT_DATA`: screenshots of each step at 1280 and 800 pixels wide. Then once for real with a new `CLAUDE_CONFIG_DIR`, so
that the maintainer's own sign-in stays untouched.

## 9. Decisions

- PaintPilot shows the install command and does not run it: proposed by Claude, so that nothing is installed behind the user's back.
- D4 stays: the user's own Claude Code, no keys.
- The window opens at the first message and not at the start: waldo in the chat, 2026-12-29, together with spec 0038.

**Open, for the maintainer:**

1. **Selling PaintPilot.** The page of Anthropic allows the sign-in, but also forbids sending requests through subscriptions "on behalf of" users. Whether a *paid*
   program that starts Claude Code falls under that is not clear. Ask Anthropic in writing before it is sold. For a free PaintPilot nothing changes from today.

**Untried:** `claude auth login` in a window opened this way, on all three systems.

## 10. Left for the maintainer

Ask Anthropic the question above. Watch one person without terminal experience go through the window.

## 11. Built
