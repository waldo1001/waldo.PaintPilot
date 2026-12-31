---
issue: 54
title: A new check looks at the whole model again
status: approved
approved: 2026-12-31, by waldo in the chat with Claude, who asked "Do you approve spec 0054 as written?": "yes, approve 0054"
depends: [71]
---

# 0054 A new check looks at the whole model again

## 1. Why

`inspect` never forgets what it has shown. When the user asks for a second check of the whole model, the AI gets no pictures, while it is told that 97% was looked at, even when everything was painted again since.
Only the pace Detailed starts again (0050). Afterwards every message starts its own check, in every pace, and other AI programs can check a second time too.

## 2. Scope

**In:** a new message starts at 0% looked at; for programs without messages, a new tour when all was shown and something was painted since.
**Out:** forgetting only the close-ups of what was repainted; the rounds and limits of Detailed; the maximum width (0071); a check that goes on over two messages, other than *Finish in detail* after a limit (0071).

## 3. Safety

- Change or delete a file? No.
- Network or address? No.
- New reach? No.
- Dependency? No.
- Stored format? No.
- **Usage:** a second check costs pictures again. That is what was asked for.

## 4. Verified

On `origin/main` d70281c, 2026-12-31, before 0071 is built. Check this again when it is.

| Fact | Evidence |
|---|---|
| After a full tour, `inspect` gives no views and no picture, also after everything was painted again | Issue #54, on the five models of `tests/scenes.py`; `test_a_new_tour_starts_at_zero` in `tests/test_parts.py` shows the first half |
| `toured` is emptied only for another model, for another width, and by `begin_tour()` | `Session.inspect` and `begin_tour` in `parttools.py`; `session.py` |
| `send` calls `begin_tour()` only for a message in the pace Detailed | `Chat.send` |
| 0071 leaves that call out when *Finish in detail* goes on after a limit | Section 5 of 0071 |
| A repair during Detailed must not start the tour again: the app measures `looked` after each round and stops when it does not rise | `_still_open` and `Chat._go_on` |
| `_place()` with `operations` tells whether paint changed, also by Undo | `varied_at` in `aftercare.py` |

## 5. Contract

**`chat.py`**

- `send` calls `begin_tour()` for a message in **every** pace, just before the agent starts, except when it goes on after a limit (`going_on` of 0071).
- While a message is being worked on, `self.session.in_message` is True: set in `send`, in the same place, and set back to False in `_finish` and in `_clear`. When the agent does not start, it is False again.

**`parttools.py`** and `session.py`

- `Session.in_message = False`, and `Session.shown_at: tuple | None = None`. Opening a model sets `shown_at` to None and leaves `in_message` alone.
- `inspect`: when it shows the last close-up that was left, `shown_at = (self._place(), self.operations)`.
- `inspect` without `start`, when nothing is left, `in_message` is False and `shown_at != (self._place(), self.operations)`: `begin_tour()` first, so that this call gives the first nine close-ups again.
- `begin_tour()` also sets `shown_at` to None.
- In all other cases `inspect` works as now: nothing left and nothing painted since gives no pictures.

**`mcp_server.py`**, at the end of the description of the tool `inspect`: `When all was shown and something was painted since, a new tour starts.`

**Docs.** `CHANGELOG.md`, under Unreleased: `- A second check of the whole model looks at everything again. Before, the AI got no pictures any more after the first one.`

The same on macOS, Windows and Linux.

## 6. Acceptance criteria

1. Given a message in Normal that looked at the whole model, when he sends another message, then `inspect` starts at 0% and gives pictures.
2. Given *Finish in detail* goes on after a limit, then what was looked at still counts.
3. Given a message is being worked on and all was shown, when the AI repairs something and calls `inspect` again, then no new tour starts.
4. Given another AI program without the chat, when all was shown and something was painted or undone since, then the next `inspect` starts a new tour.
5. Given the same, but nothing was painted since, then there are no pictures and `left` is 0, as now.

## 7. Tests

In `tests/test_chat.py`, with the stand-in; the tests set `session.tour` and `session.toured` themselves:

- `test_every_message_starts_a_new_check`: for `quick`, `normal` and `detailed`: `toured` is empty when the agent starts.
- `test_in_message_while_working`: True while the stand-in waits; False after a good end, after *Stop*, after a failed run, when the agent cannot start, and after another project was opened.

The test of 0071 for going on after a limit has to stay green without a change.

In `tests/test_parts.py`, on `string`:

- `test_a_second_check_after_painting`: `inspect` until `left` is 0, `fill_all(2)`, `inspect()`: an image, and `looked_at_percent` is lower than before. The same after `undo()`.
- `test_no_second_check_without_painting`: the same without painting: no image, `left` is 0.
- `test_a_repair_in_a_message_does_not_start_again`: as the first, with `in_message` True: no image, `left` is 0.

**Named mutation:** `send` calls `begin_tour()` only for the pace `detailed`, as before: `test_every_message_starts_a_new_check` fails.

## 8. Smoke

No page changes. No real conversation is needed: what the AI is told does not change, other than one sentence in the description of a tool.

## 9. Decisions

- Fix this after 0071: waldo in the chat with Claude, 2026-12-31: "yes, fix #54 after 0071".
- Start again at each new message; for programs without messages, when all was shown and something was painted since: waldo, same chat, chosen over forgetting only what was repainted, and over starting again whenever all was shown.

Proposed by Claude, approved with the spec:

- Within one message a repair never starts the tour again, in no pace. Otherwise Detailed might not come to an end.

## 10. Left for the maintainer

None.

## 11. Built
