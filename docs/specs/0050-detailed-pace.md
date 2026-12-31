---
issue: 50
title: Detailed work that goes on until the whole model was looked at up close
status: built
approved: 2026-12-30, by waldo in the chat with Claude, who asked "Do you approve specs 0049 and 0050 as written": "approve both specs, and yes, use my account"
depends: [49]
---

# 0050 Detailed work that goes on until the whole model was looked at up close

## 1. Why

For a model that is going to be printed, one round of work is too little: the AI decides itself when it is done, and often stops early. In the pace Detailed the app measures what was looked at and what has no paint, and
sends the AI back until that is good or a limit is reached. A button under a quick draft finishes that draft, with its colours, instead of starting again.

## 2. Scope

**In:** the pace Detailed; the rounds and their limits; three measurements; the button *Finish in detail*; what the page shows about it.
**Out:** a judgement of the app about beauty; cutting off a round that is running (that is what *Stop* is for); rounds for other AI programs over MCP; several agents at once; a queue of models;
limits that the user can set; making `inspect` start again by itself after painting in the other paces.

## 3. Safety

- Change or delete a file? No.
- Network or address? No.
- New reach? No. The rounds start the same program with the same allowed tools.
- Dependency? No.
- Stored format? Answers in the memory get more fields; old answers do not have them, and the page then shows nothing extra. An older PaintPilot opens a project with this pace as Normal (0049).
- **Usage:** one message can start Claude Code five times. The limits, *Stop*, and the maintainer's yes to these limits (section 9) cover that.

## 4. Verified

On `origin/main` 33cc964. Measured on 2026-12-30 on the five made-up models of `tests/scenes.py` (58,000 to 95,000 triangles) with a script.

| Fact | Evidence |
|---|---|
| `inspect` shows all of the surface in 15 or 16 close-ups, so 2 calls: 78 to 88% after the first, 97% after the second. Both together take 4 to 6 s | Script |
| **`inspect` never forgets.** After everything was painted again it still says 97%, 0 left, and gives no pictures. A second detailed job would pass at once | Script; `toured` is only emptied with a new model or another `width_mm`, in `inspect` in `parttools.py` |
| **The number of half painted parts is no measure of quality.** With every object exactly in its right colour, `half_painted` at `medium` finds 8, 13, 0, 0 and 5 parts, because one part can hold two objects. A rough draft with one colour per coarse part gives 0 on all five | Script |
| Unpainted surface is measured right: 0% after full paint, 49 to 53% when only the front is painted | Script; `Session.stats` |
| Claude Code is started once per message, and `_work` already starts a second run when a conversation was lost, checking under the lock that he did not stop | `Chat._work` in `chat.py` |
| `stop()` marks the answer as `stopped` and ends `self.running`. Ending a process that is over already does no harm | `Chat.stop`, `Claude.stop` |
| "Take this back" goes to the moment before the message, whatever number of operations follow | `Chat.back`, `Session.restore` |
| The tools the AI calls pass through `_read`, with their names | `Chat._read` |

## 5. Contract

**`chat.py`, numbers**

```python
PACES = {"quick": "Quick", "normal": "Normal", "detailed": "Detailed"}
ROUNDS = 4        # extra rounds after the first
MINUTES = 20      # after this no new round starts
LOOKED = 95.0     # percent of the visible surface, up close
BARE = 0.5        # percent of the surface without paint
```

**`Session`** gets, in `parttools.py`:

- `begin_tour(self) -> None`: `self.toured = set()`. The planned views stay.
- `care(self) -> dict`: `{"looked": self.looked_at(), "left": <views not shown yet, None without a tour>, "bare": <percent of color 0 in stats(), 0.0 when there is none>}`.
- `repainted(self, operation, colors, mixes) -> float`: the share (0 to 1) of `mesh.areas` on triangles whose state now differs from the state in `as_it_was(...)`. A triangle that is split at both moments counts as the same.

**`send`** gets `whole: bool = False`, last. With `whole`:

- the message has the pace `detailed`, and `self.pace`, the choice for the project, does not change; a `pace` that is given too is ignored;
- without text, the text is `Finish this in detail.`

`web.py` passes `bool(body.get("whole"))` on. Every message with pace `detailed` calls `session.begin_tour()` just before the agent starts.

**The first round** gets one line in front of the other notes. `whole`: `[{DETAILED_NOTE} {WHOLE_NOTE}]`. Otherwise `[{DETAILED_NOTE} {THING_NOTE}]`. The rule for `NORMAL_NOTE` in 0049 also counts after Detailed.

```python
DETAILED_NOTE = (
    "Pace: detailed. He wants a finished result, ready to print, and gives you the time. Zoom in until the thing fills the picture, look at it from all sides, also from above and below and behind other parts, "
    "and repair borders, gaps, ends and backs. Look again after every repair."
)
WHOLE_NOTE = (
    "This is about the whole model. Keep the colours and the named things that are there, also paint that he made by hand: refine, do not start over, and do not change the filaments. Do step 6 of the instructions completely, "
    "with the tools for the whole model. The app measures how much of the surface you looked at with inspect and sends you back when it is too little."
)
THING_NOTE = "Only what he asks for: do not touch other things. Use inspect only when he asks for the whole model."
```

**When a round is over.** `_work` does this after a good result, while the answer is still `working`. Nothing painted since `before` and not `whole`: no more rounds, as with a question or a plan.

The job is about the **whole model** when `whole` was given, or the AI called `inspect` in the first round, or `repainted(**before)` is above 0.5. This is decided once, after the first round.

*Not the whole model:* exactly one extra round (none when `MINUTES` have passed; that sets no `limit`), with `[{AGAIN_NOTE}]`:

`AGAIN_NOTE = "Round 2, from the app, not from him. Look once more at everything you painted for his last message, up close and from all sides, and repair what is not right. Do not touch other things. Then answer him again, about the whole job, in the same way."`

*The whole model:* set the step to `Measuring`, call `care()`, and collect what is open, in this order:

| Open | When | Told as |
|---|---|---|
| looked | `looked < LOOKED` and `left` is not 0, **and** this is the first time, or `looked` rose by at least 1.0 since the round before | `You looked at {looked:.0f}% of the surface up close. Go on with inspect until left is 0, and repair what you see.` |
| bare | `bare > BARE`, and it was not told before in this job | `{bare:.1f}% of the surface has no paint. Paint it, or leave it when it is meant to be bare.` |
| halves | the AI did not call `find_half_painted` in this job, and it was not told before | `You did not look for half painted parts yet. Use find_half_painted. Not all it lists is wrong: a part can hold two things.` |

Nothing open: done. Otherwise, within the limits, the next round gets
`[Round {n}, from the app, not from him. {the open lines, with a space between} Keep the colours. Then answer him again, about the whole job, in the same way.]`
`n` is 2 for the first extra round. "Told before" is what makes bare surface that is meant to be bare cost one round at most.

**Starting a round:** under `self.lock`: when the answer is not `working` any more, stop here; otherwise `agent.start([text block], tools_at, model, conversation)`, `tidy` the old process, and put the new one in `self.running`.
`busy` stays on. Measuring is done without `self.lock`, so that *Stop* and the page keep working. While a round runs, every step has `Round {n}: ` in front: `Round 2: Checking up close`.

**The end.** The text is the one of the last good round. `steps` and `seconds` are of all rounds together. Naming and the check after a message run once, at the end, with the `before` of the message.
An answer of a detailed message also gets:

| Field | Value |
|---|---|
| `rounds` | rounds that gave a good result, 1 to 5 |
| `looked`, `bare` | the last measurement, only for the whole model. After the last round is always measured |
| `limit` | `"rounds"` when something is open after `ROUNDS` extra rounds; `"time"` when something is open and `MINUTES` have passed since `started`; `"trouble"` when an extra round failed or could not start; otherwise absent |

An extra round that fails does not make the answer `failed`: its paint and that of the rounds before stay, and the text of the last good round too. The first round fails as now.
Every answer, of every pace, gets `"painted": <bool>`: `session.operations` is higher than in `before`.

**Page**

- `#pace` has the third choice; its title becomes `Quick: a fast first impression. Normal: for daily changes. Detailed: looks at everything up close, takes long and uses more.`
- A button `Finish in detail`, title `Looks at the whole model up close and repairs, up to 5 rounds. Keeps the colours. Can take 20 minutes or longer.` It is under the last answer, when that has pace `quick`, `painted`, state `done`, is not taken back, and nothing is being worked on.
  It sends `{do: 'send', text: '', whole: true, spots: [], pictures: [], model, camera}` and leaves what is typed in the box.
- The small line under a detailed answer: `640 s, 143 steps, 3 rounds`; with one round, `1 round`. For the whole model a second line: `Looked at 97% up close, 0.2% has no paint`.
- For `limit` a third line: `rounds`: `Stopped after 5 rounds. Press Send with "go on" to continue.` `time`: `Stopped after 20 minutes. Press Send with "go on" to continue.` `trouble`: `Claude Code stopped in the last round. What was painted is there.`

**Docs.** `README.md`, the line of 0049 becomes: `- **Quick, Normal or Detailed**: Quick gives a fast first impression of a whole model, with rough edges. Normal is for daily changes. Detailed looks at everything up close and repairs, in up to five rounds; it takes long and uses more of your account. *Finish in detail* under a quick draft does that with the draft. The choice is remembered per project.`
`CHANGELOG.md`: `- Detailed: PaintPilot goes on until the whole model was looked at up close, and says how much that was. *Finish in detail* does it with a quick draft.`

The same on macOS, Windows and Linux.

## 6. Acceptance criteria

1. Given a quick draft, when he presses *Finish in detail*, then the AI gets the detailed notes in the same conversation, and the choice for the project stays Quick.
2. Given a detailed job for the whole model, when 60% was looked at after a round, then a next round starts by itself and names the 60%.
3. Given everything is good after a round, then no next round starts.
4. Given surface that is meant to be bare, then that costs one extra round at most.
5. Given a round in which less than 1 point more was looked at, and nothing else is open, then it ends.
6. Given 4 extra rounds, or 20 minutes, then no next round starts, and the page says so. A round that is running is not cut off.
7. Given he presses *Stop* during a round or while measuring, then no round starts after that and the answer says "Stopped".
8. Given three rounds, then the chat has one answer, and one *Take this back* gives the paint and colours from before the message.
9. Given "make the belt brown" in Detailed, then there is exactly one extra round, and nothing is measured.
10. Given a question or a colour plan in Detailed, then there is no extra round.
11. Given a second detailed job on the same model, then it starts with 0% looked at.
12. Given an extra round that fails, then the paint and the last good answer stay.

## 7. Tests

In `tests/test_chat.py`. The stand-in for Claude Code answers each start; `Claude.start` is wrapped to paint and to set the tour, as `test_the_check_runs_after_a_message_that_painted` does. `Session.care` is replaced by a list of measurements.

- `test_finish_in_detail`: criterion 1; `WHOLE_NOTE` and `--resume` are there, `state()["pace"]` is `quick`, the message says `Finish this in detail.`
- `test_rounds_until_it_is_good`: 0, 60, 97% looked at; three starts, the literal text of rounds 2 and 3, `rounds` is 3, two messages in the chat, `busy` all the time.
- `test_bare_surface_is_told_once`: always 12% bare, 97% looked at; two starts.
- `test_no_progress_ends_it`: 40, 40.5%; two starts, no `limit`.
- `test_the_limits`: 10, 20, 30, 40, 50%: five starts and `limit` `rounds`; and with `started` 21 minutes ago: one start and `time`.
- `test_stop_between_rounds`: `care` waits for an event, `stop`, let it go on; one start, state `stopped`.
- `test_all_rounds_are_taken_back_at_once`: every start paints another colour; `back` gives the old states and colours.
- `test_a_small_thing_gets_one_extra_round`: paint a tenth; two starts, `AGAIN_NOTE`, `care` not called.
- `test_what_makes_it_the_whole_model`: paint 60%, and in another run call `inspect`; both measure.
- `test_a_question_gets_no_round`: nothing painted; one start.
- `test_a_round_that_fails`: the second start says "break"; state `done`, the first text, `limit` `trouble`, the paint is there.

In `tests/test_parts.py`:

- `test_a_new_tour_starts_at_zero`: `inspect` until nothing is left, `begin_tour`; `care()["looked"]` is 0 and `inspect` gives pictures again.
- `test_care_and_repainted`: a cube with one of six sides painted: `bare` 83.3, `repainted` 1/6, both within 0.1 (percent) and 0.001.

**Named mutation:** `begin_tour` is not called in `send`: add to `test_finish_in_detail` that `toured` is empty when the agent starts after a finished tour; it fails.

## 8. Smoke

In headless Chrome, 1280 and 800 pixels wide, with a stand-in: the button is only under the last quick answer that painted; the lines under a detailed answer; *Stop* in round 2.

With the real Claude Code, on the maintainer's account (he said yes, see section 9; only the runs named here): the made-up chest, a quick draft and then *Finish in detail*, on Sonnet, twice. Write rounds, time, steps, `looked`, `bare` and pictures from
two opposite sides before and after in `docs/TESTED.md`. Right is: borders and backs are visibly better than in the draft, and no thing changed its colour.

## 9. Decisions

- 4 extra rounds and 20 minutes: waldo in the chat with Claude, 2026-12-30: "limits are fine".
- Detailed zooms, looks from all angles and loops more: waldo, same chat.
- The runs of section 8 may use his account: waldo, same chat: "yes, use my account".

Proposed by Claude, approved with the spec:

- **The number of half painted parts does not decide**, other than in the first draft that he saw: the measurement in section 4 shows that good paint fails it and a rough draft passes. The AI has to have looked, that is all.
- After 20 minutes no new round starts, and a running one is finished. Cutting it off could leave a thing half painted. So a job can take longer than 20 minutes: earlier rounds on a large skull took 5 to 14 minutes.
- *Finish in detail* does not change the choice of the project.
- A small wish in Detailed does not lead to an inspection of the whole model.
- The app counts what was looked at, and never says that the paint is good.

Spec 0032 (draft) puts a limit in dollars on a message. When that is approved, it has to say that the limit counts for all rounds together.

**Untried:** whether more rounds give visibly better paint. That is the reason for section 8.

## 10. Left for the maintainer

- One real figure, quick and then finished in detail: is the difference worth the time and usage?

## 11. Built

Built as in section 5. Review: LAND on 2a8a29d, in the first round.

**Different from this spec.**

- `repainted` also takes `later=()`, for the second colours that a moment carries since #63, so that `repainted(**before)` works.
- A conversation lost in an extra round is started again when that run took no step (before: when the job had none). The new conversation is told the earlier talk, this message, the last good answer and the detailed note.
- A stopped answer keeps `rounds`, and gets no `looked`, `bare` or `limit`.
- Before a round starts, the chat also notices another project that was opened without *Stop*.
- When the measuring itself fails, the rounds end without `looked` and without `limit`: the text about Claude Code would be wrong there.
- Only extra rounds have `Round {n}: ` in front of their steps.
- "The first time" in the row `looked` means the first measurement.
- After a failed round of a job for the whole model, it is measured again.

**Measured** (the made-up chest, a quick draft and then *Finish in detail*, `docs/TESTED.md`): both jobs took 1 round, looked at 97% and left 0% bare. Neither changed a single triangle.
So the goal of section 8, borders and backs visibly better, was **not met**: the chest was too easy to show it, the drafts were clean.

**What `looked` is worth.** It says what was in a picture, not how near it was; the AI chooses the width. The chest needs 90 close-ups in 10 calls at the default of 12.2 mm, 20 at 30 mm, 16 at 35 mm, and 5 at 1000 mm, which still says 99%.
The 2 calls of section 4 do not hold for a small model. A wider `inspect` starts the count again, so a job can end early as "no progress". An `inspect` by another AI program counts too.

**Repaired afterwards** (`fix/empty-extra-round`): an extra round that ended well with an empty answer showed the text of a failed run instead of that of the last good round.

**After a limit**, a "go on" is sent in the pace of the project, so in Quick. Choose Detailed first and ask for the whole model.

**Open questions for waldo.**

1. What counts as near? Recommended: a maximum width, for example 35 mm or a fifth of the model, whichever is larger. Or only another sentence on the page, or leave it.
2. How to go on after a limit? Recommended: show *Finish in detail* again under an answer that reached a limit. Or recognise "go on", or leave it.

**Not tested.** With the real Claude Code: a second round, a limit, *Stop*, a lost conversation, a small wish in Detailed, and a large or sculpted figure. The page has no automatic test; it was checked in headless Chrome with a throwaway script and a stand-in. A real mouse, Safari, Firefox, and the page on Windows or Linux.
