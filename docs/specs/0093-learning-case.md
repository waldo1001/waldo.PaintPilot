---
issue: 93
title: Save a learning case from a chat and score a check against it
status: built
approved: 2027-01-01, by waldo in the chat with Claude, who asked "Do you approve spec 0093 as written?": "yes, approve 0093 and push the parallel-tests branch"
depends: []
---

# 0093 Save a learning case from a chat and score a check against it

## 1. Why

When a user marks spots that the checks missed and the AI repairs them, that is the best measure there is of what the checks do not find. Today it can only be used by hand: copy the project and its history, and write scripts that replay the paint steps. The specs 0085 to 0088 were measured that way, on one model.
Afterwards the user saves such a chat as one file with one button, and a tool in `tools/` says for every check, and for a new idea, how many of the marked spots it lists and how much it lists for nothing.

## 2. Scope

**In:**

- A button in the page that saves a learning case: one zip in PaintPilot's own folder with a copy of the project, its paint steps, and the messages and marked spots of the chat.
- `tools/case.py`: it opens a case, puts the paint back to where it was before the first marked spot, runs the checks on it and scores them against the marks and against what was repaired since.
- The five checks of today as a baseline, and any Python function that is named on the command line.
- Decision D21 about what a bar in a spec says of its cases.

**Out:**

- A tool for the AI or a command that saves a case (section 9).
- Sending, uploading or sharing a case; a case without the shape (section 9).
- A case in the repository, in a test or in CI. The tests make their own small cases from made-up meshes.
- Deleting or listing cases in the page. The user deletes them in his file manager.
- Keeping more history than today. A case holds what the memory of the project holds (section 4).
- A better check. This only measures; 0085 to 0088 are the checks.

## 3. Safety

- Change or delete a file? No. A case is a new file in PaintPilot's own folder. The project is only read. The tool works on a copy in a temporary folder and never saves.
- Network or address? No. Nothing is sent. The new route listens where the page does.
- New reach? Yes, one: the page can make PaintPilot copy the open project into its own folder. The route takes no path and no name, so a page cannot choose what is copied or where. The AI gets no tool for it. Allowed by the maintainer: "Button only" and "Data folder" (section 9).
- Dependency? No. `scipy` is a dependency already.
- Stored format? A new one, the case, format 1. The memory of a project does not change: `recall` only gets an optional argument.

## 4. Verified

On `origin/main` 18ff823, 2027-01-01.

| Fact | Evidence |
|---|---|
| The memory of a project is one zip with `project.json` and five arrays. It holds every paint step that Undo can take back, with what it changed, and the chat | `write` and `_Pack` in `memory.py` |
| The steps are used again only when the paint in the project file is what it was at the last save | `recall` in `memory.py`: `same = head["saved_paint"] == session.saved_paint` |
| `recall` finds the zip by the path of the project: `place(session.project.path)` | `recall` and `place` in `memory.py` |
| With unsaved paint the zip holds one change more, and the project file does not hold the paint of now | `write` in `memory.py`: `if head["unsaved"]` |
| Every message of the user keeps how the model was when it was sent: `before`, with `operation`, `colors`, `mixes`, `later` | `send` in `chat.py`; `moment` in `session.py` |
| `Session.restore(operation, colors, mixes, later)` takes back everything after an operation. `as_it_was` with the same arguments gives the paint of then and leaves the open paint alone | `session.py` |
| A marked spot holds `point`, `normal`, `triangle`, `color` (the colour that was there), `azimuth`, `elevation`, `scale` | `views_of_spots.py` line 27; the spots in a real history |
| The chat export also holds `conversation` (the id of the Claude conversation), and a message can hold `pictures`. The head holds the full `path` of the project | `export` in `chat.py`; `write` in `memory.py` |
| `chat.busy` is true while a message is worked on | `chat.py` |
| The page shows files in the file manager through `/api/reveal`, which takes `what` and never a path. `answer` turns a `PaintError` and an `OSError` into `{"error": ...}` | `reveal`, `post_reveal` and `answer` in `web.py` |
| The tab *By hand, colours* is `<div class="page" id="hand">`. The page knows whether there is a chat: `state.chat` | `static/index.html`; `static/app.js` line 348 |
| `half_painted` and `odd_parts` give rows with a `part` number and take `limit` and `skip`; the labels come from `_parts(detail)` | `parttools.py` |
| `Session.patches` finds one-colour areas with `smooth.patches` and shows at most 9; it has no `skip` yet (0087 adds it) | `session.py` |
| `inspect` keeps its tour in `session.tour` as `(width, stops, first)`, `first` being per triangle the first close-up that shows it, -1 for none, and the close-ups it has shown in `session.toured`. Its answer has `stops` and `left`. `begin_tour()` starts the count again. 0085 adds close-ups to the same `stops` and fills the same `first` | `inspect`, `begin_tour` and `looked_at` in `parttools.py`; section 5 of 0085 |
| The check after a message is `leftovers.find(session, states, leaves)` on the paint of before the message; a `Place` has `roots` (triangles) and `beside` (the colour it probably should have) | `check` in `aftercare.py`; `leftovers.py` |
| `tools/score.py` exists and measures something else: the parts against paint by hand | `tools/score.py` |
| The tests get their own data folder: `library.FOLDER` and `memory.FOLDER` are set to a temporary one | `quiet` in `tests/conftest.py` |

**Tried** on a copy of a real project outside the repository (a bust of 150 mm with 1,931,064 triangles; the project file is 43.0 MB and its history 0.16 MB; 134 paint steps, 9 messages of the user, 33 marked spots in 6 of them):

| Test | Result |
|---|---|
| A session opens the copy of the project (6.5 s), `recall` reads the copy of the history | `remembered`, `steps` true, 134 steps |
| `restore` with the `before` of the first message that has spots | Under 0.1 s; 19 steps left |
| `restore` with the `before` of the first message, against the copy of the project from before the chat | The same paint: the same `digest` |
| `half_painted` and `patches` on the session that was put back, against a session that opened the copy from before | The same: 100 parts with 115.6 mm2, and 116 areas |
| `as_it_was` for the message before, then `leftovers.find` | Works; 112 s on this model, most of it finding the parts |
| The copy of the project after all this | Unchanged |
| `begin_tour()`, then `inspect()` until `left` is 0, on the copy from before | 14 calls, 122 close-ups, 91 s. The triangles whose number in `session.tour[2]` is in `session.toured` are 1,706,554 of 1,931,064 |

For this try `memory.place` was replaced by hand; the contract gives `recall` an argument for it. The button and `tools/case.py` themselves do not exist yet, so they were not tried.

## 5. Contract

### `memory.py`

`recall(session, chat=None, found: Path | None = None) -> dict`: with `found`, that zip is read and `place` is not used. Nothing else changes.

### `cases.py` (new)

```python
FORMAT = 1
KEPT = ("id", "who", "text", "spots", "before", "pace", "steps", "seconds", "rounds", "state")

def folder() -> Path          # library.FOLDER / "cases", read at the call, not at import
def save(session, chat) -> dict
```

`save` does, in this order:

1. No project open: the error of `session._need_project()`.
2. `chat.busy`: `PaintError("Wait until PaintPilot is ready with your message.")`.
3. `session.unsaved()`: `PaintError("Save first.")`.
4. No message of the user has a spot: `PaintError("Mark at least one spot in the chat first. A learning case is measured by the spots you marked.")`.
5. `memory.write(session, chat)`, and read the zip it made.
6. Write the case to `<name>.<pid>.new` in `folder()`, then `os.replace` to its name. `folder()` is made when it is not there.

The name is `<stem of the project file, at most 60 characters>-<YYYYMMDD-HHMMSS>.zip`, local time. When that name exists: `-2`, `-3` and so on before `.zip`.

A case is a zip with three members, all stored without compression:

| Member | What |
|---|---|
| `case.json` | `{"format": 1, "paintpilot": __version__, "made": "<local time, ISO, to the second>", "name": "<file name of the project>", "triangles": n, "steps": <active rows>, "messages": <messages of the user>, "spots": <all spots>}` |
| `project.3mf` | The bytes of the project file |
| `history.zip` | The zip of step 5, with two changes in its `project.json`: `path` is the file name only, and `chat` is `{"messages": [...]}` with of every message only the keys in `KEPT` that it has. The five arrays are copied as they are |

So the full path, the id of the conversation, pictures and doubts are not in a case.

`save` returns `{"case": "<file name>", "mb": <size, one decimal>, "messages": n, "spots": n, "path": "<full path>"}`.

### `web.py`

- `POST /api/case`, only when there is a chat (in `talking`): `answer(save_case)`. `save_case` calls `cases.save`, keeps `path` as the last case of this run, and gives the result without `path`.
- `reveal` takes the word of `what` and no longer a boolean: `"gcode"` and nothing as today; `"case"` shows the last case of this run, or `PaintError("No learning case has been saved yet.")`.

### The page

In `static/index.html`, as the last section of `<div class="page" id="hand">`:

```html
<section id="learn" hidden><h2>Help PaintPilot learn</h2>
  <p>Spots that you marked because a check missed them, and the repairs, show what PaintPilot does not find yet. This keeps a copy of the model, the chat and the paint steps on this computer. Nothing is sent anywhere.</p>
  <button id="saveCase">Save a learning case</button><div id="caseSaved" role="status"></div></section>
```

In `static/app.js`:

- `#learn` is shown when `state.chat` is true, hidden otherwise.
- The button posts to `/api/case`. While it waits, the button is disabled and `#caseSaved` says `Saving...`.
- After an answer with `case`: `#caseSaved` says `Saved <case> (<mb> MB).` followed by a button `Show in folder`, which posts `{"what": "case"}` to `/api/reveal` and puts an error, when there is one, after it.
- After an answer with `error`: `#caseSaved` shows it. Without an answer: `No connection with PaintPilot`.

### `tools/case.py` (new)

```
uv run python tools/case.py CASE.zip [--check NAME]... [--try MODULE:FUNCTION]... [--start ID] [--end ID] [--near MM] [--json OUT]
```

It does:

1. Read `case.json`. Another `format` than 1: stop with `This case was made by another version of PaintPilot.`
2. Write `project.3mf` and `history.zip` into a `tempfile.TemporaryDirectory()`, each read by its name. Never `extractall`.
3. `Session().open(<temporary project>)`, then `memory.recall(session, None, <temporary history>)`. Without `steps` in the answer: stop with `The history does not fit the project in this case.`
4. The messages come from `chat.messages` in the `project.json` of the history.
5. **Start:** the message of the user with id `--start`, or the first that has spots. **End:** the paint as it was when the message with id `--end` was sent, or the end of the history. An id that is no message of the user, or an end that is not after the start: stop with `There is no such message: <id>`.
6. `colours(session)`: one colour per triangle. A whole triangle has its state; a split one the state with the most area among its leaves.
7. Take the colours of the end (first `restore` with the `before` of the end message when `--end` is given), then `session.restore(**before)` of the start message, and take the colours of the start.
8. **Marks:** the spots of the messages of the user from the start up to the end. A mark counts when the colour of its triangle at the start is its `color`. The others are reported as `not there at the start`.
9. **Repaired:** the triangles whose colour at the start differs from the end.
10. Run every check on the session as it is at the start. A check is a function `check(session) -> list[dict]`; a place is `{"triangles": <array of triangle numbers>, "color": <the colour it proposes, or None>}`. After every check the `digest` of the paint must be what it was; otherwise stop with `The check <name> changed the paint.`

Per check it reports, with L the union of its places:

| Column | What |
|---|---|
| `places` | How many places it lists |
| `listed_mm2` | Area of L |
| `marks` | Counting marks whose triangle is in L, or whose `point` is within `--near` mm (default 0.3) of the centre of a triangle in L, and the number of counting marks |
| `agree_mm2` | Area in places with a colour that was repaired to exactly that colour |
| `other_mm2` | Area in places with a colour that was repaired to another colour |
| `kept_mm2` | Area in L that was not repaired |
| `repaired_percent` | Share of the repaired area that is in L |
| `seconds` | How long the check took |

Before the table it prints one line each: the name and the number of triangles of the case, the ids of the start and the end, the marks that count and all marks, and the repaired area in mm2. `--json OUT` writes the same as a JSON object with `case`, `start`, `end`, `marks`, `repaired_mm2` and `checks` (a list of rows with the columns above and `name`).

**The checks of today,** chosen with `--check`; without `--check` and without `--try` all five run:

| Name | Places |
|---|---|
| `half_painted` | For detail `medium` and then `fine`: every row of `session.half_painted(detail=..., limit=9, skip=...)`, with `skip` going up by 9 until it reaches `found`. A place is the triangles of that `part` (labels from `session._parts(detail)`) whose colour is not `main_color`; its colour is `main_color` |
| `odd_parts` | The same way through `session.odd_parts(detail="medium", ...)`. A place is all triangles of `part`; its colour is `other_color` |
| `islands` | Every one-colour area of 0.05 to 20 mm2, found with `smooth.patches` as `Session.patches` does, without its limit of 9 and without the streaked ones. A place is the triangles of the area, a split triangle counted by its root; no colour. It says what `find_patches` could list, not what it shows in one call |
| `tour` | `session.begin_tour()`, then `session.inspect()` again and again until its `left` is 0. One place: every triangle whose number in `session.tour[2]` (the first close-up that shows it) is in `session.toured`; no colour. `places` is `stops` of the last answer. So it is the tour that the AI gets, with whatever close-ups `inspect` makes |
| `after_message` | `leftovers.find(session, *session.as_it_was(**before)[:2])` with the `before` of the message of the user before the start. A place is `roots`, its colour `beside`. When the start is the first message: no places |

`--try MODULE:FUNCTION` imports the module (the current folder is on the path) and scores that function under the name `MODULE:FUNCTION`.

These five go through the tools themselves, so they hold whether 0085, 0086 and 0087 are built before this or after it: the extra close-ups of 0085 are in `stops` and in `session.tour[2]`, the rows for a hidden side of 0086 have `part` and `main_color` like the others, and the `skip` of 0087 is not used by `islands`. Whoever builds one of those three after this runs the tests of section 7; they fail when a baseline no longer follows its tool.

### `docs/DECISIONS.md`

A new row, added with the approval of this spec:

| D21 | A bar for a check that finds flaws says on how many learning cases it was measured, and of what kind. A spec measured on fewer than three says so in its section 9. A case holds the shape of a model and stays on the computer of whoever made it: never in the repository, a test, an issue or CI (2027-01-01, waldo in the chat with Claude: "yes, approve 0093") | Every number of 0085 to 0088 comes from one model, and most good models are paid |

### `AGENTS.md`

One line more in the block of checks:

```
uv run python tools/case.py CASE.zip # scores the checks against a learning case that you saved in the app (D21)
```

## 6. Acceptance criteria

1. Given a saved project with a chat in which a spot was marked, when the user presses *Save a learning case*, then one new zip is in `cases` in PaintPilot's folder, the page says `Saved <name> (<size> MB).`, and the project file and its memory are as they were.
2. Given that case, when `project.3mf` is taken out of it, then it is byte for byte the project file.
3. Given that case, then the text of `history.zip` holds neither the folder of the project nor the id of the conversation, and no message has `pictures` or `doubts`.
4. Given unsaved paint, a busy chat, or a chat without a marked spot, when the button is pressed, then the page shows the sentence of section 5 for it and no file is made.
5. Given two presses within one second, then there are two files with different names.
6. Given a saved case, when *Show in folder* is pressed, then the file manager is asked for that file. Given no case in this run, a post of `{"what": "case"}` gives `No learning case has been saved yet.`
7. Given `paintpilot web`, without a chat, then the section is hidden and `POST /api/case` is no route.
8. Given a case in which a wrong colour was marked and then repaired, when `tools/case.py` runs on it, then it prints one mark that counts, the repaired area, and a row per check; and the case file is unchanged.
9. Given that case and a function that lists exactly the repaired triangles with the right colour, when it is given with `--try`, then its row has `marks` 1 of 1, `agree_mm2` equal to the repaired area, `other_mm2` 0, `kept_mm2` 0 and `repaired_percent` 100.
10. Given a function that paints, then the tool stops with `The check <name> changed the paint.`
11. Given a case of another format, or a history that does not fit the project, then the tool stops with the sentence of section 5.
12. `memory.recall` without its new argument does what it did.

## 7. Tests

All with `cube(cells=3)` or a mesh of `tests/scenes.py`, in the temporary folders of `quiet`. A helper `a_case(tmp_path)` in `tests/test_cases.py` makes the case that most tests use: open the cube, `height_band` in colour 2, a stand-in chat as in `tests/test_chat.py` with a first message without spots, then a brush stroke in colour 3 (the flaw), `save()`, a message with one spot on a triangle of that stroke, a `bucket_fill` or `fill_regions` that puts colour 2 back (the repair), `save()`, and `cases.save`.

In `tests/test_cases.py`:

- `test_a_case_is_saved`: `a_case`: the result names a file in `data/cases`; the zip has exactly `case.json`, `project.3mf`, `history.zip`; `case.json` has `format` 1, `spots` 1, `messages` 2 and the number of triangles.
- `test_the_project_is_copied_exactly`: the bytes of `project.3mf` are the bytes of the project file, and the project file has the same `st_mtime_ns` as before `cases.save`.
- `test_nothing_personal_is_in_a_case`: the `project.json` of `history.zip` has `path` equal to the file name; the text of it does not hold `str(tmp_path)` nor the `conversation` of the chat; a message that had `pictures` and `doubts` has neither.
- `test_the_history_of_a_case_can_be_recalled`: a new `Session` opens the `project.3mf` written to another folder, `memory.recall(session, None, <history written there>)` gives `steps` true and `len(session.done)` is what it was.
- `test_unsaved_paint_is_refused`: paint after the last save: `PaintError` with `Save first.`, and `data/cases` has no file.
- `test_a_busy_chat_is_refused`: `chat.busy = True`: the sentence of section 5, no file.
- `test_no_marked_spot_is_refused`: a chat with messages and no spots: the sentence of section 5, no file.
- `test_two_cases_in_one_second`: the clock held still with `monkeypatch`: the second name ends in `-2.zip`, the third in `-3.zip`.
- `test_recall_without_a_place_is_as_before`: `memory.recall(session, chat)` after `memory.write` gives the same answer as on `main`: `remembered` and `steps` true.

In `tests/test_servers.py`:

- `test_the_page_saves_a_case`: a client with a chat and the state of `a_case` before `cases.save`: `POST /api/case` gives `case`, `mb`, `messages`, `spots` and no `path`.
- `test_a_refused_case_tells_why`: unsaved paint: the answer is `{"error": "Save first."}`.
- `test_show_the_case_in_the_folder`: `slicer.reveal` replaced by a function that keeps its argument: after a case, `POST /api/reveal` with `{"what": "case"}` calls it with the path of the case; before any case the answer has the error of section 5; `{"what": "gcode"}` and `{}` do what they did.
- `test_no_case_without_a_chat`: a client without a chat: `POST /api/case` is 404 or 405.
- `test_the_page_has_the_button`: `index.html` holds `id="saveCase"`, `Save a learning case` and `Nothing is sent anywhere.`; `app.js` holds `/api/case`.

In `tests/test_tools.py`, with `tools/case.py` imported as the other tools are:

- `test_a_case_is_scored`: `a_case`, the tool with `--json`: `marks` is 1 of 1 counting; `repaired_mm2` is the area of the stroke; there are five rows, named as in section 5; the case file has the same bytes as before.
- `test_an_exact_check_scores_full`: a module in `tmp_path` with a function that gives the repaired triangles and colour 2, given with `--try`: the row of criterion 9.
- `test_a_check_beside_it_scores_nothing`: a function that lists triangles on the other side of the cube: `marks` 0, `agree_mm2` 0, `repaired_percent` 0, and `kept_mm2` is their area.
- `test_a_mark_close_by_counts`: a function that lists only a neighbour of the marked triangle: `marks` 1 with the default `--near`, 0 with `--near 0`.
- `test_a_mark_that_is_not_there_does_not_count`: a case whose spot has a `color` that the triangle did not have at the start: 0 counting marks, 1 mark.
- `test_a_check_that_paints_stops_the_tool`: a function that calls `session.fill_all`: `SystemExit` with the sentence of section 5.
- `test_another_format_is_refused` and `test_a_history_that_does_not_fit_is_refused`: `case.json` with `format` 2; a `project.3mf` of another cube: the sentences of section 5.
- `test_start_and_end_choose_the_range`: a case with two marked messages: `--end` with the id of the second gives only the marks and the repair of the first.
- `test_half_painted_of_the_tool_is_the_tool_of_the_ai`: on `scenes.make("medallion")` with one part half in another colour, without a case: the places of `half_painted` have the `part` numbers that `session.half_painted` gives, and the triangles of the other colour.
- `test_islands_of_the_tool_are_the_patches`: a small island painted with the brush: the number of places is `found` of `session.patches(max_area=20.0, limit=1)`.
- `test_the_tour_of_the_tool_is_the_tour_of_inspect`: `places` is `stops` of `session.inspect()`.

**Named mutation:** in `cases.save`, write the `project.json` of the history without replacing `path`. `test_nothing_personal_is_in_a_case` fails.

## 8. Smoke

With `paintpilot app` on the chest of the example saved as an own project, or on any small model: paint it by chat, paint one strap wrong by hand, save, mark it with a sentence, let the AI repair it, save, and press *Save a learning case* in the tab *By hand, colours*. See the sentence with the file name and the size, press *Show in folder* and see the file selected. Then `uv run python tools/case.py <that file>`: one mark that counts, a repaired area that fits the strap, five rows, and a time per check.
Press the button once with unsaved paint and once in a chat without spots, and read both sentences.

## 9. Decisions

All by waldo in the chat with Claude, 2027-01-01.

- Where a case is saved: PaintPilot's own folder, over beside the project and over a folder that is asked for each time. To "where is a learning case saved?": "Data folder". A project can lie in a folder that is shared or synced, and a case holds the chat and the model.
- Who can save one: a button in the page only, over a command and over a tool for the AI. To "who can save a learning case?": "Button only".
- What the tool measures: the checks of today and a function that is named, over only one of the two. To "what does the scoring tool measure against a case?": "Today's checks and a new idea".
- What a bar says about cases: it names them, over at least three before approval and over no rule. To "what does a bar in a spec have to say about cases?": "Name the cases". This is D21.
- Where the button is: a section in the tab *By hand, colours*, over a link under an answer and over the top row. To "where in the page is the button?": "Section in 'By hand'".
- A chat without marked spots is refused. To "what if the chat has no marked spots?": "Refuse".
- The messages and the spots go into a case; the path, the id of the conversation and pictures do not. To "what of the chat goes into a case?": "Messages and spots".
- No case without the shape. To "a second kind of case without the shape?": "Leave out".

Chosen by Claude, because they follow from the code and not from a wish:

- The start is the paint before the first message with a spot, and everything that changed from there to the end counts as repaired. A message in that range that recolours something on purpose counts as a repair too; `--start` and `--end` are there to leave it out.
- A mark within 0.3 mm of a listed triangle counts: a mark is a click, and on the bust the nearest other colour was 0.03 to 0.33 mm from 14 of 16 marks (0088, section 4).
- The tool is `tools/case.py`, because `tools/score.py` is taken.
- `islands` measures what `find_patches` could list and not its first nine, so that the limit of one call does not hide what the tool knows.
- The baseline `tour` goes through `inspect` and not through `tour.plan`. Changed after the approval, on 2027-01-01, when the maintainer said that 0085 is built first and asked to have that in this spec: with `tour.plan` the test against `inspect` would fail once 0085 adds its close-ups. Nothing else of the contract changed.

Not tried: the button, the route and `tools/case.py` themselves. What was tried is in section 4: the history of a copy of a real project can be recalled from another place, the paint can be put back to a message, and the checks then give what they give on the copy from before.

## 10. Left for the maintainer

- Save a case of the bust once this is built, and compare the rows of `tools/case.py` with the numbers in 0085 to 0088.
- Paint and mark two more models of another kind, so that a bar can name three cases (D21).
- Cases are about the size of the project each (43 MB for the bust) and are never removed by PaintPilot: delete old ones by hand.

## 11. Built

Built on branch `spec/0093-learning-case`, 2027-01-01, after 0085.

**What was built**, as in section 5: `cases.py`, `recall` with `found`, `POST /api/case` and `reveal` by its word, the section in the page, `tools/case.py`, the line in `AGENTS.md`. D21 was already in `docs/DECISIONS.md`. `README.md`, `CHANGELOG.md` and `docs/TESTED.md` are changed.

**Beside the contract:**

- `web.py` holds the lock of the `Keeper` while a case is saved. The `Keeper` writes the same memory file in the background, and `memory.write` has one temporary name per process. `cases.save` also takes a lock of its own.
- Step 2 of `save`, the busy chat, is also checked before anything waits for the session or the `Keeper`, and once more while the case is made. `save` takes the lock of the chat and that of the session in the order of `send`, but does not hold the first while it waits for the second. While a message is still being prepared, `send` holds the lock of the chat itself, so a press then waits for it, off the event loop. While a case is being written, both locks are held.
- In the texts of the messages the full path of the project becomes the file name, and its folder is taken out, also written with `/`. Not the folder when it is the root of a disk.
- A start, an end or (with `after_message`) a message before the start without `before` stops the tool with the sentence about the history.
- A place may have a key `count`. The tour gives one place, and its `places` column is the `stops` of `inspect`.
- The JSON of `--json`: `case` is `{"name", "triangles"}`, `marks` is `{"counting", "all"}`, `marks` of a row is `{"found", "of"}`, and `end` is null for the end of the history.
- One line of style in `index.html` for the new section.
- `test_a_mark_close_by_counts` uses `cube(cells=60)`: on a cube of 3 cells no middle of a neighbour is within 0.3 mm of a point on the marked triangle. Eight tests are added: no project open, a folder that is the root of a disk, two on the locks in `test_cases.py`, one on the lock of the `Keeper`, and three on a message without `before`.

**Measured:** the smoke of section 8 in headless Chromium, on the made-up chest saved as an own project (9,316 triangles), with a stand-in for Claude Code. A strap was painted wrong by hand, marked, repaired with a bucket fill and saved. The case is 0.1 MB, `history.zip` in it has the file name as `path` and neither the temporary folder nor the id of the conversation. `tools/case.py` gave 1 of 1 mark, 1646.15 mm2 repaired and five rows; only `tour` lists the spot. It took 26.3 s for the tour and 1.2 s for `after_message`, on a computer that was also doing other work. The named mutation made `test_nothing_personal_is_in_a_case` fail.

**Also tried**, in the same browser, with the session held as long work holds it and a message being worked on: the press was refused after 0.06 s, the chat could be read and *Stop* worked, and afterwards a case was saved. An answer that named the full path of the project has the file name in the case. The computer was busy.

**Not tested:** a case of a real model or of the bust; the real Claude Code; the real file manager (*Show in folder* was replaced); Windows, Linux, Safari and Firefox.

**Seen while building, not covered by this spec:**

- A repair made with Undo (by the button, *Take this back* or the AI's `undo`) cannot be measured. The steps that were undone are not what `restore` goes back over, so the paint at the start lacks the flaw: on a cube the mark was `not there at the start` and the repaired area 0.
- A project that another program wrote after it was opened can be saved as a case; the tool then says that the history does not fit.
