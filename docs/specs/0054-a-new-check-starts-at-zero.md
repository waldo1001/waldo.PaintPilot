---
issue: 54
title: A new check looks at the whole model again
status: built
approved: 2026-12-31, by waldo in the chat with Claude, who asked "Do you approve spec 0054 as written?": "yes, approve 0054". The part about a job that fails at once was added after his answer in the same chat, to "Should PaintPilot keep the button and the progress when a continued job fails before it painted anything?": "yes, keep the button and the progress"
depends: [71]
---

# 0054 A new check looks at the whole model again

## 1. Why

`inspect` never forgets what it has shown. When the user asks for a second check of the whole model, the AI gets no pictures, while it is told that 97% was looked at, even when everything was painted again since.
Only the pace Detailed starts again (0050). Afterwards every message starts its own check, in every pace, and other AI programs can check a second time too.

## 2. Scope

**In:** a new message starts at 0% looked at; for programs without messages, a new tour when all was shown and something was painted since; *Finish in detail* and what was looked at stay when a job that goes on fails before it painted anything.
**Out:** forgetting only the close-ups of what was repainted; the rounds and limits of Detailed; the maximum width (0071); a check that goes on over two messages, other than *Finish in detail* after a limit (0071).

## 3. Safety

- Change or delete a file? No.
- Network or address? No.
- New reach? No.
- Dependency? No.
- Stored format? An answer in the memory can get one more field, `goes_on`. Without it the page shows no button, as now.
- **Usage:** a second check costs pictures again. That is what was asked for.

## 4. Verified

On `origin/main` d70281c, 2026-12-31, and for what 0071 changed on 5e77b7a.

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

- When the agent does not start, `toured` is put back as it was before this message, so that an earlier *Finish in detail* can still go on.
- A job that goes on after a limit (`going_on`), whose answer ends as `failed` while `session.operations` is the same as in `before`: `unfinished` stays as it was, and the answer gets `"goes_on": True`. In all other cases `_finish` works as now.

**`app.js`**: *Finish in detail* is also under the last answer when that is `failed` and has `goes_on`, is not taken back, and nothing is being worked on. The other conditions stay.

**`parttools.py`** and `session.py`

- `Session.in_message = False`, and `Session.shown_at: tuple | None = None`. Opening a model sets `shown_at` to None and leaves `in_message` alone.
- `inspect`: when it shows the last close-up that was left, `shown_at = (self._place(), self.operations)`.
- `inspect` without `start`, when nothing is left, `in_message` is False and `shown_at != (self._place(), self.operations)`: `begin_tour()` first, so that this call gives the first nine close-ups again.
- `begin_tour()` also sets `shown_at` to None.
- In all other cases `inspect` works as now: nothing left and nothing painted since gives no pictures.

**`mcp_server.py`**, at the end of the description of the tool `inspect`: `When all was shown and something was painted since, a new tour starts.`

**Docs.** `CHANGELOG.md`, under Unreleased: `- A second check of the whole model looks at everything again. Before, the AI got no pictures any more after the first one.` The line of 0071 about *Finish in detail* stays as it is.

The same on macOS, Windows and Linux.

## 6. Acceptance criteria

1. Given a message in Normal that looked at the whole model, when he sends another message, then `inspect` starts at 0% and gives pictures.
2. Given *Finish in detail* goes on after a limit, then what was looked at still counts.
3. Given a message is being worked on and all was shown, when the AI repairs something and calls `inspect` again, then no new tour starts.
4. Given another AI program without the chat, when all was shown and something was painted or undone since, then the next `inspect` starts a new tour.
5. Given the same, but nothing was painted since, then there are no pictures and `left` is 0, as now.
6. Given a job stopped at a limit, he presses *Finish in detail*, and Claude Code fails at once, then the button is there again, and pressing it goes on with what was looked at.
7. Given the same, but the failed job painted something, or was stopped by him, then it is as now: no button, and the next job starts at 0%.
8. Given a message that cannot start, then what was looked at before it still counts.

## 7. Tests

In `tests/test_chat.py`, with the stand-in; the tests set `session.tour` and `session.toured` themselves:

- `test_every_message_starts_a_new_check`: for `quick`, `normal` and `detailed`: `toured` is empty when the agent starts.
- `test_in_message_while_working`: True while the stand-in waits; False after a good end, after *Stop*, after a failed run, when the agent cannot start, and after another project was opened.

- `test_a_job_that_fails_at_once_can_go_on_later`: a limit, then a `whole` job whose first run fails: `goes_on` is there, `toured` is kept, and a third `whole` job starts with it and with `GO_ON_NOTE`. Twice in a row too.
- `test_a_failed_job_that_painted_starts_again`: the same, but the failed run painted: no `goes_on`, `toured` is empty in the next job. The same for one that he stopped.
- `test_a_message_that_cannot_start_keeps_the_check`: for `quick`, `normal` and `detailed`: `toured` is as before.

The test of 0071 for going on after a limit has to stay green without a change.

In `tests/test_parts.py`, on `string`:

- `test_a_second_check_after_painting`: `inspect` until `left` is 0, `fill_all(2)`, `inspect()`: an image, and `looked_at_percent` is lower than before. The same after `undo()`.
- `test_no_second_check_without_painting`: the same without painting: no image, `left` is 0.
- `test_a_repair_in_a_message_does_not_start_again`: as the first, with `in_message` True: no image, `left` is 0.

**Named mutation:** `send` calls `begin_tour()` only for the pace `detailed`, as before: `test_every_message_starts_a_new_check` fails.

## 8. Smoke

In headless Chrome, 1280 and 800 pixels wide, with a stand-in: the button under a failed job that went on, and not under other failed answers. No real conversation is needed: what the AI is told does not change, other than one sentence in the description of a tool.

## 9. Decisions

- Fix this after 0071: waldo in the chat with Claude, 2026-12-31: "yes, fix #54 after 0071".
- Start again at each new message; for programs without messages, when all was shown and something was painted since: waldo, same chat, chosen over forgetting only what was repainted, and over starting again whenever all was shown.

- The button and what was looked at stay when a job that goes on fails before it painted anything: waldo, same chat: "yes, keep the button and the progress".

Proposed by Claude, approved with the spec:

- Within one message a repair never starts the tour again, in no pace. Otherwise Detailed might not come to an end.

## 10. Left for the maintainer

None.

## 11. Built

Built as in section 5. The facts of section 4 still held after 0063 and 0080.

**Different from this spec.**

- A message that cannot start puts `shown_at` back too, not only `toured`. With `toured` alone, another program would take a model that was seen in full for one that was never shown, and start a new tour although nothing was painted.
- `in_message` is set back by `_finish` only for the job that is still the running one. A job of a project that was closed can end after the next message has started, and must not end that one's.
- A test of 0071, `test_only_a_limit_is_gone_on_with`, said that what was looked at stays after a Quick message. That is what this spec changes. It now says that such a message leaves nothing to go on with. The test of 0071 for going on after a limit is unchanged.

**Tests beyond section 7:** a job of a closed project that ends late; a first *Finish in detail* that fails has no button; `start` on a tour that was shown in full does not count as having seen new paint.

**Measured.** 627 tests passed and 2 were skipped without PrusaSlicer, and the 11 slicer tests passed, on a Mac. The named mutation broke `test_every_message_starts_a_new_check` for `quick` and `normal`. In headless Chromium, 1280 and 800 pixels wide, with a stand-in: the button was there under a job that went on and failed, once and twice in a row; not after *Take this back*, while working, after *Stop*, under a first job that failed, or under a typed message that failed. No errors in the page. In the first of the browser runs the model was not drawn at 1280 pixels; a second run of the same steps drew it.

**Worth knowing.**

- A filament colour that was changed is not paint: it starts no new tour for another program.
- While the chat works on a message, another program that uses the same tools gets no new tour either.
- The button under a failed job is kept with the chat. After PaintPilot was closed it starts at 0%, as the button after a limit does (0071).
- When he paints by hand after such a failure, the button stays and the job starts at 0%, as after a limit.

**Not tested.** With the real Claude Code: a run that fails, and a second check of the whole model. A real mouse, Safari, Firefox, and the page on Windows or Linux. The button after PaintPilot was closed and opened again.
