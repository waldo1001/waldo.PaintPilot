---
issue: 71
title: Only near pictures count as looked at up close, and Finish in detail goes on after a limit
status: built
approved: 2026-12-31, by waldo in the chat with Claude, who asked "Do you approve spec 0071 as written, including the one real run on your Claude account?": "yes, approve 0071, including the real run"
depends: [50]
---

# 0071 Only near pictures count as looked at up close, and Finish in detail goes on after a limit

## 1. Why

"Looked at 97% up close" only says that the surface was in a picture. The AI chooses how wide a picture is, so the sentence can be untrue, and Detailed can stop without a close look.
When *Finish in detail* stops at a limit, the page tells the user to send "go on". That goes out in the pace of the project, often Quick, which does not look closely. Afterwards the sentence is true, and one click goes on with the rest.

## 2. Scope

**In:** a maximum width for the close-ups of `inspect`, in every pace and for other AI programs too; `inspect` keeps its width within a tour; *Finish in detail* under an answer that stopped at a limit; going on where it stopped.
**Out:** the default width; the limits of 5 rounds and 20 minutes; recognising the words "go on"; going on after *Stop* or after PaintPilot was closed; a message in the pace Detailed that is typed, which starts at 0% as now;
forgetting pictures of what was painted after they were made; `inspect` that shows nothing on a second check in other paces (#54).

## 3. Safety

- Change or delete a file? No.
- Network or address? No.
- New reach? No.
- Dependency? No.
- Stored format? No. What was looked at is not kept in the memory, as now. An answer with a `limit` from an older memory gets the button too, and then starts at 0%.
- **Usage:** a small model needs more close-ups than with the widths that the AI chose before (section 4), so a job can take more of the user's plan. One click is again at most five rounds.

## 4. Verified

On `origin/main` 236e17d, 2026-12-31.

| Fact | Evidence |
|---|---|
| `inspect` takes any `width_mm` above 2. The default is a fifth of the largest size, and at least 12 mm | `Session.inspect` in `parttools.py`; `inspect` in `mcp_server.py` |
| Another width makes a new tour, so what was looked at is lost. A call without `width_mm` means the default, not the width of the tour that is going on | `Session.inspect` |
| Both real jobs of 0050 used 30 and 35 mm on a chest of 61 mm, and passed 95% in one round | Section 11 of 0050; `docs/TESTED.md` |
| A picture of a close-up is 520 pixels wide on the sheet: 26 pixels per mm at 20 mm, 10 at 50 mm | `inspect`: `resize((520, 520))` |
| Every detailed message calls `begin_tour()`, so a second job starts at 0% | `Chat.send` |
| `Session._place()` with `operations` tells whether paint changed, also by Undo; `show_variations` uses them in this way. Changing a filament colour or a mix changes neither | `varied_at` in `aftercare.py`; `undo`, `define_mix`, `set_toolhead_color` in `session.py` |
| `_finish` runs after the check that follows a message, so its repairs are in `operations` by then | `Chat._work`, `Chat._finish` |
| `looked` is only in the answer of a job for the whole model. The limits `rounds` and `time` only happen there; `trouble` also happens in a small job | `Chat._go_on` |

Close-ups, and calls of nine, measured with `plan` in `tour.py` on the five models of `tests/scenes.py`, scaled so that the largest size is as given, and on the made-up chest:

| Largest size | Default | 20 mm or a fifth (this spec) | 35 mm or a fifth |
|---|---|---|---|
| 21 to 28 mm | 15 to 17, 2 calls | 5 to 9, 1 call | 4 to 5, 1 call |
| 60 mm | 56 to 87, 7 to 10 calls | 24 to 37, 3 to 5 calls | 11 to 15, 2 calls |
| the chest, 61 mm | 89, 10 calls | 39, 5 calls | 16, 2 calls |
| 150 mm | 56 to 87, 7 to 10 calls | the same as the default | 44 to 65, 5 to 8 calls |
| 250 mm | 56 to 87, 7 to 10 calls | the same as the default | the same as the default |

## 5. Contract

**`parttools.py`**

- `NEAR = 20.0`, with the comment `# mm; a wider close-up does not show a border well enough, except on a large model`.
- `Session.inspect(start=None, width_mm=None)`. With `largest` as now:
  - `near = max(largest / 5, NEAR)`;
  - the wanted width is `width_mm` when given; otherwise the width of the tour that is going on, when something of it was looked at (`self.tour` is not None and `self.toured` is not empty); otherwise the default as now;
  - the width that is used is `min(wanted, near)`. A wider one is no error.
- The result gets `"width_mm": round(width, 1)`, the width that was used.

**`mcp_server.py`**, tool `inspect`

- The description of `width_mm`: `Width of one close-up. At most 20, or a fifth of a large model: a wider one is made that. Leave out to go on with the width of this tour`
- At the end of the description of the tool: `width_mm in the answer is the width that was used.`

**`chat.py`**

- `Chat.unfinished: tuple | None`. `_clear` sets it to None.
- `_stand(self) -> tuple`: `(self.session.opened, self.session._place(), self.session.operations)`.
- `_finish`, under the lock: `self.unfinished = self._stand()` when the answer is not stopped and has both `limit` and `looked`; otherwise None. So every later answer clears it.
- `send`: `going_on = whole and self.unfinished == self._stand() and self.session.looked_at() > 0`, worked out before the agent starts. With `going_on`, `begin_tour()` is not called. In all other cases it is called as now.
- With `going_on` the line in front is `[{DETAILED_NOTE} {WHOLE_NOTE} {GO_ON_NOTE}]`, where `{looked}` is `looked_at()` without decimals:

```python
GO_ON_NOTE = "This goes on with the last job, which stopped at a limit. You looked at {looked}% of the surface up close already, and inspect goes on with the rest: leave width_mm out."
```

- The rounds, the measuring, the limits, and what a lost conversation is told stay as they are. A continued job has its own 5 rounds and 20 minutes, and its answer shows the percentage of both jobs together.

**Page**, `app.js`

- `LIMITS.rounds` becomes `Stopped after 5 rounds.` and `LIMITS.time` becomes `Stopped after 20 minutes.` `LIMITS.trouble` stays.
- *Finish in detail*, with the same title and the same request, is under the last answer when that is `done`, not taken back, nothing is being worked on, and one of these holds:
  - pace `quick` and `painted`, as now;
  - it has a `limit` and `looked`, whatever its pace and whether it painted or not.

**Docs**

- `README.md`, in the line about the paces, after "does that with the draft.": `When it stops at a limit, press it again to go on.`
- `CHANGELOG.md`, under Unreleased: `- *Looked at N% up close* only counts near pictures, and *Finish in detail* appears again when it stopped at a limit, to go on where it was.`
- `docs/TESTED.md`, known limits: the line about *Looked at N% up close* becomes `- *Looked at N% up close* counts what was in a picture of at most 20 mm wide, or a fifth of a large model. It does not say that the paint there is good, and surface that was painted after its picture was made still counts.` The line about "go on" is removed.

The same on macOS, Windows and Linux.

## 6. Acceptance criteria

1. Given a model of 60 mm, when the AI asks for close-ups of 1000 mm, then it gets close-ups of 20 mm and is told so.
2. Given a model of 250 mm, when it asks for 1000 mm, then it gets 50 mm.
3. Given it asks for 9 mm, then it gets 9 mm.
4. Given a tour of 9 mm that is going on, when it calls `inspect` without a width, then the tour goes on with 9 mm and nothing that was looked at is lost.
5. Given an answer for the whole model that stopped at a limit, then *Finish in detail* is under it, and no text asks for "go on".
6. Given he presses it and nothing was painted since, then what was looked at still counts, and the AI is told how much.
7. Given something was painted, undone or taken back since, then the new job starts at 0%.
8. Given a detailed job that ended without a limit, or was stopped, or a typed message in the pace Detailed, then the next detailed job starts at 0%.
9. Given PaintPilot was closed after a limit, when he opens the project again and presses the button, then the job starts at 0%, without an error.
10. Given a small job in Detailed whose extra round failed, then there is no button.

## 7. Tests

In `tests/test_parts.py`, with the made-up models that are there:

- `test_a_close_up_is_near`: a cube of 60 mm: `inspect(width_mm=1000)["width_mm"]` is 20.0, `inspect(width_mm=9)["width_mm"]` is 9.0; a cube of 250 mm: `inspect(width_mm=1000)["width_mm"]` is 50.0.
- `test_a_tour_keeps_its_width`: `inspect(width_mm=9)` and then `inspect()`: the same `stops`, `width_mm` 9.0, `left` went down. After `begin_tour()`, `inspect()` uses the default.

In `tests/test_chat.py`, with the stand-in, `painting` and `measuring` as the other tests of the rounds. The stand-in does not call `inspect`, so these tests set `session.tour` and `session.toured` themselves:

- `test_finish_in_detail_goes_on_after_a_limit`: a whole job that ends with `limit` `rounds`; again `whole`: `toured` is not empty when the agent starts, and the text starts with `DETAILED_NOTE`, `WHOLE_NOTE` and `GO_ON_NOTE` with the percentage.
- `test_going_on_after_time_and_trouble`: the same for the other two limits.
- `test_painting_in_between_starts_again`: after the limit, once `fill_all`, once `undo`: `toured` is empty when the agent starts, and `GO_ON_NOTE` is not told.
- `test_only_a_limit_is_gone_on_with`: after a job without a limit, after *Stop*, after another message in between, and for a typed message with pace `detailed` after a limit: `toured` is empty.
- `test_another_project_is_not_gone_on_with`: a limit in project A, open B, `whole`: `toured` is empty.

In `tests/test_memory.py`:

- `test_a_limit_from_the_memory_starts_again`: an answer with `limit` and `looked` in the memory, open it, `whole`: the agent starts, without `GO_ON_NOTE`.

**Named mutation:** `send` always calls `begin_tour()` for a detailed message: `test_finish_in_detail_goes_on_after_a_limit` fails.

## 8. Smoke

In headless Chrome, 1280 and 800 pixels wide, with a stand-in: the button under an answer that stopped at each of the three limits, in the pace Quick and in the pace Detailed; not under a small job with `trouble`, not after *Take this back*, not while working. `node --check` on `app.js`.

With the real Claude Code, on the maintainer's account (he said yes, see section 9; only the run named here): the made-up chest, a quick draft and then *Finish in detail*, on Sonnet, **once**, with the wish of 0050. Write rounds, time, steps, the widths that were used, `looked`, `bare` and what changed in
`docs/TESTED.md`, also when it disappoints. Right is: every close-up that counts was at most 20 mm wide. A limit is not forced with the real program.

## 9. Decisions

- Only near pictures count, and *Finish in detail* appears again after a limit: waldo in the chat with Claude, 2026-12-31: "yes to both, write the small spec for Detailed".
- 20 mm, or a fifth of a large model: waldo, same chat, chosen over 35 mm or a fifth (which Claude recommended) and over 35 mm for every size.
- The second press goes on where it stopped, and starts at 0% when anything was painted in between: waldo, same chat.

Proposed by Claude, approved with the spec:

- A width that is too large is made smaller instead of refused: a refusal costs the AI a call and gives nothing.
- The maximum counts in every pace and for other AI programs, because `inspect` is the same tool everywhere.
- `inspect` without a width goes on with the width of the tour. Otherwise the second job would start at 0% because of another width.
- The button also comes after the limit `trouble`, when the job was about the whole model.
- Changing a filament colour in between does not start again: the borders are where they were.
- One real job on his account (section 8): waldo, same chat: "including the real run".

**Untried:** whether closer pictures make the AI find more mistakes. The chest was clean after a quick draft, so it will hardly show that.

## 10. Left for the maintainer

- One real figure, quick and then finished in detail. It answers the same question as in 0050: is it worth the time and usage?

## 11. Built

Built as in section 5, with one difference. Review: LAND on 21ca4ec, in the first round.

**Different from this spec** (agreed before the review). A width equal to the rounded width of the tour, after something was looked at, counts as that tour. On a model of 263.7 mm the answer says 52.7 while the tour is 52.74 mm wide: giving 52.7 back started a new tour.

**Tests beyond section 7:** `start` with a kept width; a default that is not a round number; the width of the answer given back; Undo and then Redo goes on; *Take this back*; a message that cannot start; a limit after which nothing was looked at; a lost conversation when going on; another project when nothing was painted.

**Measured** (the made-up chest, a quick draft and then *Finish in detail*, once, `docs/TESTED.md`): 1 round, 47 s, against 29 and 26 s in 0050. `inspect` used 12.2 mm and then, on the AI's own request, 20 mm. It looked at 97.1% and changed nothing. The maximum cut nothing off and no limit was reached. The chest is too easy to show a gain.

**Worth knowing.**

- When all was shown already, going on gives no pictures, although the note says that `inspect` goes on with the rest.
- What another program looked at between the two jobs counts too.
- A width of 2.01 to 2.04 mm is told as 2.0, which the tool refuses when it is given back. Harmless.
- Two test runs on a Mac aborted inside numba, one of them without the slicer tests; run again, both passed. Cause, shown under load afterwards: numba's workqueue layer may not be entered by two threads at once, and a job thread that one test left behind did so beside the next test; the tests now wait for their job threads.

**A job that goes on and fails at once.** As built here, for example because the plan is used up, the button is gone and the next job starts at 0%. waldo, 2026-12-31, in the chat with Claude: "yes, keep the button and the progress". Spec 0054 builds that.

**Not tested.** With the real Claude Code: going on after a limit, a second round, *Stop*, a lost conversation, and a large or sculpted figure. The page has no automatic test; it was checked in headless Chrome with a throwaway script and a stand-in. A real mouse, Safari, Firefox, and the page on Windows or Linux.
