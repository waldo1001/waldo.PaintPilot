---
issue: 107
title: A Detailed job goes on as long as it sees new close-ups, and can always be finished
status: built
approved: 2027-01-02, by waldo in the chat with Claude, who asked "Do you approve spec 0107 as written?": "Yes, approve 0107"
depends: []
---

# 0107 A Detailed job goes on as long as it sees new close-ups, and can always be finished

## 1. Why

A Detailed job for the whole model works in rounds, until all close-ups of `inspect` were looked at. It stops when the number of close-ups left did not go down in a round.
That number can also stay or go up while the AI does its work, or come from an older check. The job then stops with a small part looked at, and the page does not offer *Finish in detail*.
Afterwards a round counts as progress when it showed new close-ups, a check that has not begun is not taken for one that is stuck, and a job that does get stuck can be gone on with.

## 2. Scope

**In:** what counts as progress between two rounds; `left` while the new check has not begun; a limit `stuck` with its line on the page.
**Out:** the 5 rounds and the 20 minutes; the texts that the AI gets; what `inspect` shows and answers; the other reasons for a round (bare surface, half painted parts); the one extra round of a small Detailed job.

## 3. Safety

- Change or delete a file? No.
- Network or address? No.
- New reach? No.
- Dependency? No.
- Stored format? No.
- **Usage:** a job that stopped too early now goes on, up to 5 rounds or 20 minutes. When the AI never takes a close-up, that is up to 3 more rounds than now. Chosen by the maintainer (section 9).

## 4. Verified

On `origin/main` eed8989, 2027-01-02, with the chat, the real `inspect` and a stand-in for Claude Code, on made-up meshes.

| Fact | Evidence |
|---|---|
| The line that sends the AI on with `inspect` is given when `left` is not 0 and (`left_before` is None, or `left` is None, or `left < left_before`) | `_still_open` in `chat.py` |
| `care()` gives `left` None only when there is no tour at all. `begin_tour()` empties `toured` and keeps the tour, so after it `left` is the length of the old one | `care` and `begin_tour` in `parttools.py` |
| `inspect` with another width makes a new tour and empties `toured`; the first `inspect` of a check plans the extra close-ups again for the paint of then | `inspect` and `_plan_extras` in `parttools.py` |
| Without any line the job ends and `tells` gets no `limit`. `_finish` keeps `unfinished` only with a `limit` and `looked` | `_go_on` and `_finish` in `chat.py` |
| The page shows the button for a quick draft that painted, for an answer with `limit` and `looked`, and for one that failed with `goes_on`. The line for a limit comes from `LIMITS` | `app.js`, `LIMITS` and `more` |

When the job stops too early. `left` is what was measured after each round; "one sheet" is one call of `inspect`. In every run the AI had looked for half painted parts and nothing was bare, so no other line kept the job going.

| Model | Before the job | In the job | `left` per round | How it ended |
|---|---|---|---|---|
| `head` | a check, begun or complete | never `inspect` | 15, 15 | **after 2 rounds, 0% looked at, no button** |
| `head` | no check | never `inspect` | None, 5 times | after 5 rounds, with the button |
| `head` | a check in one colour | round 1 paints blocks in four colours; from round 2 one sheet a round | 15, 16 | **after 2 rounds, 86.8%, no button** |
| `head`, 4 times as large | a check with close-ups of 20 mm | same paint; from round 2 one sheet a round, at the usual width | 62, 75 | **after 2 rounds, 16.8%, no button** |
| `head` | any | round 1 one sheet; round 2 one sheet with close-ups of 7 mm | 6, 27 | **after 2 rounds, 42.3%, no button** |
| `head` | a check | same paint; from round 2 one sheet a round | 15, 6, 0 | right, all looked at |

So there are two causes, and each ends the job after a round in which the AI did, or could still do, its work:

1. The check has not begun when the round ends, and `left` comes from the check before. The next round looks like no progress when it does not call `inspect`, or when the new tour has so many more close-ups that `left` is not below the old number.
2. The AI takes narrower close-ups than in the round before. There are then more of them, and `left` goes up. This also happens without an older check.

The page then shows, for example, `Looked at 0% up close, 0.0% has no paint`, without a reason and without *Finish in detail*.

With a trial of section 5, outside the repository, on the same cases: the rows 1 and 2 end after 5 rounds with the button, the blocks in four colours give `left` None, 16, 7, 0, and the narrower close-ups 6, 27, 18, 9, 0. Row 4 gives None, 75, 66, 57, 48: it ends after 5 rounds at 62.0%, with the button.

## 5. Contract

**`session.py`** and **`parttools.py`**

- `Session.close_ups: int = 0`, set where `toured` is set when a model is opened: how many close-ups `inspect` has shown since then. `inspect` adds 1 for each stop that was not in `toured` yet, right before it adds the stop. `begin_tour()` and a new tour do not set it back.
- `care()` gives `{"looked", "left", "close_ups", "bare"}`. `left` is None when there is no tour, and also when nothing of the tour was shown yet (`toured` is empty) while it has stops. A tour without any stop gives 0, as now.

**`chat.py`**

- `_still_open(care, shown_before: int | None, called, told)`: the line about `inspect` is given when `care["left"] != 0` and (`shown_before is None` or `care["left"] is None` or `care["close_ups"] > shown_before`). Its text and the other two lines stay.
- `_go_on`: `left_before` becomes `shown_before`, None at first, and `care["close_ups"]` after each measurement.
  When there are no lines and `care["left"] != 0`, `tells["limit"] = "stuck"` before the loop ends. When there are no lines and `left` is 0 there is no limit, as now.
- Nothing else changes: with a `limit`, `_finish` keeps `unfinished`, and *Finish in detail* goes on where the job stopped (0071).

**`static/app.js`**: `LIMITS` gets `stuck: 'Stopped with close-ups left.',`. The button follows by itself.

**Docs.** `CHANGELOG.md`, under Unreleased: `- A Detailed job no longer stops too early when the AI starts its close-ups late or makes them narrower. When it does stop with close-ups left, the page says so and offers *Finish in detail*.`

The same on macOS, Windows and Linux.

## 6. Acceptance criteria

1. Given a model that was checked before, when the AI never calls `inspect` in a detailed job for the whole model, then the job goes on to 5 rounds or 20 minutes, ends with that limit, and *Finish in detail* is offered. The same as for a model that was never checked.
2. Given the AI calls `inspect` for the first time in round 2, then the job goes on, however many close-ups the older check had.
3. Given a round with narrower close-ups than the round before, then the job goes on.
4. Given the check has begun and close-ups are left, when a round shows no new one and there is no other reason for a round, then the job ends, the page says `Stopped with close-ups left.` and offers *Finish in detail*, and pressing it goes on with the close-ups that are left.
5. Given no close-ups are left, then there is no limit, and the page shows neither that line nor the button for it.

## 7. Tests

In `tests/test_chat.py`, on the cube of `app`. Where `painting` is named, its functions call `inspect` on the session at the start of a round, and `told.jsonl.all` holds `call_find_half_painted`; the cube is in one colour first (`fill_all(1)`):

- `test_a_check_that_has_not_begun_is_not_stuck`: `inspect()` until `left` is 0 before the job; no round calls `inspect`: 5 starts, `limit` is `rounds`, `looked` is 0.
- `test_a_check_that_begins_late_goes_on`: one `inspect(width_mm=5)` before the job; rounds 1 and 2 nothing, from round 3 one `inspect(width_mm=5)` a round: 5 rounds, no `limit`, `looked` above 90.
- `test_narrower_close_ups_are_progress`: round 1 `inspect(width_mm=5)`, round 2 `inspect(width_mm=3)`, round 3 `inspect()` until `left` is 0: 3 starts, no `limit`, `looked` above 90; and the `left` of round 2 was above that of round 1.
- `test_a_job_that_is_stuck_can_be_gone_on_with`: round 1 `inspect(width_mm=5)`, then nothing: 2 starts, `limit` is `stuck`; then `pressed`: 9 close-ups were looked at when the agent started, and the text has `GO_ON_NOTE`.
- `test_no_progress_ends_it`: `limit` is `stuck` in place of no `limit`.
- `test_go_on_while_close_ups_are_left`: `_still_open` with `left` 20, `close_ups` 30: with `shown_before` 21 the line, with 30 not, with None it does; with `left` None and `shown_before` 30 it does; with `left` 0 and `shown_before` 21 not.
- The made-up `care` of other tests gets `close_ups`: in `measuring` it is `int(looked)`; in `test_all_looked_at_is_not_told_again` 0; in `test_only_a_limit_is_gone_on_with` 0, and `left` there is 0 when `looked` is 95 or more, otherwise 5.

In `tests/test_parts.py`:

- `test_a_new_tour_starts_at_zero`: after `begin_tour()`, `care()` is `looked` 0.0, `left` None, `close_ups` the number of stops that were shown, `bare` 100.0; after the next `inspect()` `left` is a number again.
- `test_care_and_repainted`: the first `care()` also has `close_ups` 0.
- `test_close_ups_count_what_is_new`: `inspect()`, then `inspect(start=0)`: `close_ups` does not change the second time.

**Named mutation:** `care()` gives `left` None only without a tour, as before: `test_a_new_tour_starts_at_zero` and `test_a_check_that_has_not_begun_is_not_stuck` fail.

## 8. Smoke

The page in a browser with a stand-in for Claude Code that calls no `inspect` after one sheet: under the answer stand `Looked at N% up close`, `Stopped with close-ups left.` and the button *Finish in detail*. Look at 1280 and 800 pixels wide.

## 9. Decisions

By waldo in the chat with Claude, 2027-01-02:

- To "What should it do in both cases?", about an AI that takes no close-ups at all: "Go on, up to 5 rounds". He was told the cost: up to 3 more rounds.
- To "Fix this in the same spec?", about narrower close-ups: "Yes, same spec".
- To "What should happen?", about a check that has begun and a round without a new close-up: "Stop, with the button". He saw the text `Stopped with close-ups left.` in the question.

Proposed by Claude, approved with the spec:

- Progress is counted in close-ups that were shown, and not in close-ups that are left: that one rule covers both causes, and the number never goes down.
- An AI that keeps changing the width never counts as stuck. The 5 rounds and 20 minutes end that.
- This replaces the rule with `left_before` in section 5 of 0085. That spec stays as it is.

There is no bar in this spec that was measured on a learning case (D21).
Not tried: how often the real AI starts its close-ups late or makes them narrower. The real `claude` command is not signed in where this was written.

## 10. Left for the maintainer

None.

## 11. Built

2027-01-02, branch `spec/0107-a-detailed-job-does-not-stop-too-early`. Built as section 5 says.

**Red.** Nine tests failed before the code was written, in `tests/test_chat.py` and `tests/test_parts.py` (9 failed, 134 passed): the four new tests in `test_chat.py`, `test_no_progress_ends_it`, `test_go_on_while_close_ups_are_left`, and in `test_parts.py` `test_a_new_tour_starts_at_zero`, `test_care_and_repainted` and `test_close_ups_count_what_is_new`.

**Mutation.** With `left` None only without a tour, the two named tests failed, and `test_a_check_that_begins_late_goes_on` too (3 failed, 140 passed).

**Smoke (section 8).** `tools/smoke.py` is ok. A page in headless Chromium, on the made-up `head` of `tests/scenes.py`, with a stand-in for Claude Code that calls the real `inspect` once over MCP and then no more.
At 1280 and 800 pixels wide: `Looked at 87% up close`, `Stopped with close-ups left.` and *Finish in detail*. Pressing the button showed the 6 close-ups that were left: `Looked at 97% up close`, without that line and without the button.

**Checks on macOS.** `ruff check`, `check_text.py` and `check_specs.py` pass. `pytest -m "not slicer" -n auto`: 725 passed, 2 skipped.
A run before that one had 724 passed and 1 failed: numba stopped with `key already in dictionary` while it compiled `grain.py`, which this spec does not change. The file alone (13 passed) and the next full run passed.

**After the merge of `origin/main` 787ff1d (spec 0108).** One conflict, in `CHANGELOG.md`: both lines are kept. On the merged code, on macOS: `ruff check`, `check_text.py`, `check_specs.py` and `tools/smoke.py` pass; `pytest -m "not slicer" -n auto`: 740 passed, 2 skipped.
The totals above are from before that merge. The page of section 8 was not run again.
A temporary test, not kept, ran three of the new chat tests on a project of PrusaSlicer 2.9: they passed, and opening it set the count of close-ups back to 0.

**Choices and deviations.** None from section 5. A tour without any stop still gives `left` 0, as section 5 says; no test has such a tour.

**Not tested.**

- The real Claude Code: how often it starts its close-ups late or makes them narrower.
- The models and the table of section 4 were not run again one by one.
- Windows and Linux: left to CI. PrusaSlicer: the tests marked `slicer` were not run.
