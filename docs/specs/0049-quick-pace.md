---
issue: 49
title: Choose how much care a message gets, with Quick for a first impression
status: built
approved: 2026-12-30, by waldo in the chat with Claude, who asked "Do you approve specs 0049 and 0050 as written": "approve both specs, and yes, use my account"
depends: []
---

# 0049 Choose how much care a message gets, with Quick for a first impression

## 1. Why

Every message gets the same care now: look from two sides, zoom in, repair. Somebody who only wants to know how a whole model would look in certain colours waits for work that he may throw
away. A choice beside the message, the **pace**, lets him ask for a fast draft. The present way stays the default, for daily changes such as "make the belt brown". Spec 0050 adds a third pace, Detailed.

## 2. Scope

**In:** the pace Quick or Normal in the chat, remembered per project; what the AI is told for each; a mark under a quick answer.
**Out:** Detailed and its button (0050); choosing the pace from the words of a message; another model or effort setting per pace; blocking tools; the instructions for other AI programs over MCP;
the recorded answers of the example.

## 3. Safety

- Change or delete a file? No.
- Network or address? No.
- New reach? No.
- Dependency? No.
- Stored format? The memory of a project gets `pace` in its chat. `FORMAT` stays 1. An old memory has none: Normal. An older PaintPilot ignores it.

## 4. Verified

On `origin/main` 33cc964, 2026-12-30.

| Fact | Evidence |
|---|---|
| The care is fixed in two texts: `RULES` ("Before you answer: look at what you painted from at least two sides") and step 6 of `INSTRUCTIONS` ("Check, repair, check again. This is half of the work") | `chat.py`, `mcp_server.py` |
| **The pace cannot go in the system prompt.** Claude Code records that at the first message and sends the record again with every `--resume`, "even when a later launch passes different text" | `claude --help`, `--system-prompt-snapshot`, on by default |
| PaintPilot uses `--resume` after the first message | `Claude.start` in `chat.py` |
| Notes in square brackets before the user's words reach the AI with every message | `Chat._content` |
| `Chat._clear` runs when another project is opened, and `Chat.restore` after it when that project has a memory | `Chat._follow_project`; `recall` in `memory.py` |
| The keeper writes the memory when `chat.version` changes | `Keeper._now` in `memory.py` |
| The page sets the model choice back to the last one **sent** whenever the chat is drawn again, so a choice that was not sent yet can get lost | `refreshChat` in `app.js` |
| "Take this back" also restores the filament colours | `Session.restore` |
| `QUICK` in `app.js` already means the ready-made messages | `app.js` |

## 5. Contract

**`chat.py`**

```python
PACES = {"quick": "Quick", "normal": "Normal"}
```

- `Chat.pace: str`, `"normal"` at the start. `_clear` sets it to `"normal"`: the pace belongs to the project, other than the model choice.
- `Chat.set_pace(pace: str) -> dict`: under the lock, `_follow_project()`, check, set, `_changed()`. Returns `{"pace": pace}`. Allowed while a message is being worked on; it then counts from the next one.
  An unknown one: `PaintError("pace is quick, normal")`, made from `PACES` as is done for the model.
- `send(..., look=None, pace: str | None = None)`: the new argument is last. Given, it is checked before anything changes, and becomes `self.pace` together with the model.
- Both the user's message and the answer get `"pace": <the pace of this message>`. `play` adds none.
- `state()` gets `"pace"` and `"paces": PACES`. `export()` gets `"pace"`. `restore()` takes `kept.get("pace")` when it is in `PACES`, otherwise `"normal"`.
- `_content(text, spots, camera, given=(), extra="", pace="normal")` puts one line in front of all other notes:
  - `quick`: `[{QUICK_NOTE}]`, with every message.
  - `normal`: `[{NORMAL_NOTE}]`, only when the last earlier message of the user that has a `pace` had another one. Otherwise nothing: the text is then the same as now, to the letter.

```python
QUICK_NOTE = (
    "Pace: quick. He wants a first impression, fast. For this message, this replaces the rule to look from two sides and step 6 of the instructions. "
    "Look around once. Paint from large to small with whole parts: show_parts and fill_parts, coarse, and medium only where a coarse part holds things that need different colours. "
    "Give things their name. Leave small details in the colour of what they sit on. Finish with finish_unpainted when he asked for the whole model. "
    "Then look around once more and repair only what is plainly wrong from a distance. Do not zoom in, and do not use inspect, the find tools, snap_to_parts, clean_up or smooth_edges, unless he asks for that in this message. "
    "Do not ask about taste: choose, and say in one sentence what you chose. When he asks only for a plan or for variations, paint nothing, as always. "
    "Use the loaded filaments and mixes of them. Only when the model has no paint at all may you change toolhead colours; then say which filament goes in which toolhead."
)
NORMAL_NOTE = "Pace: normal. The usual rules count again, also those for looking and checking."
```

- The check after a message stays the same for both.

**`web.py`**, `talk`: `send` passes `body.get("pace")` on; a new request `{"do": "pace", "pace": "quick"}` calls `chat.set_pace`.

**Page**

- After `#model`: `<select id="pace" aria-label="Pace" title="Quick: a fast first impression. Normal: for daily changes."></select>`, filled from `state.paces`.
- A change sends `{do: 'pace', pace}` at once, so that drawing the chat again does not undo the choice. When that fails, the choice goes back to `state.pace`.
- Each of the three places that send a message (`send`, `clickSentence`, "Paint this model like it") adds `pace: $('pace').value`.
- The small line under an answer with pace `quick`: `12 s, 9 steps, quick draft`.
- `QUICK` in `app.js` becomes `READY`, without another change, so that the word means one thing.

**Docs.** `README.md`, in the list about the chat: `- **Quick or Normal**: choose Quick beside the message for a fast first impression of a whole model, with rough edges. Normal is for daily changes. The choice is remembered per project.`
`CHANGELOG.md`: `- Choose Quick beside your message for a fast first impression of a whole model. Normal stays as it was.`

The same on macOS, Windows and Linux.

## 6. Acceptance criteria

1. Given a new project, then the pace is Normal and the AI is told exactly what it was told before this change.
2. Given he chooses Quick and sends a message, then the AI gets the quick note, also in a conversation that was going on already.
3. Given a quick message and then a normal one, then the second has the normal note, and a third normal one has none.
4. Given he chose Quick in project A, when he opens project B without a memory, then B is Normal; back in A it is Quick, also after a restart.
5. Given he chose Quick and sent nothing, when the page is loaded again, then it still says Quick.
6. Given a message is being worked on, when he changes the pace, then the running message goes on as it was.
7. Given a memory from before this change, or one with an unknown pace, then the project opens as Normal with its chat.
8. Given a quick answer, then the line under it ends with "quick draft".

## 7. Tests

In `tests/test_chat.py`, with the stand-in for Claude Code:

- `test_normal_adds_nothing`: one message without spots and camera; the text the agent got is exactly the user's text.
- `test_quick_is_told_every_time`: two quick messages; both texts start with `[` + `QUICK_NOTE`; the second run has `--resume`.
- `test_back_to_normal_is_told_once`: quick, normal, normal; the note is in the second and not in the third.
- `test_the_pace_during_work`: send "wait", set the pace; the answer keeps `normal`, `state()["pace"]` is `quick`.
- `test_an_unknown_pace`: with `send` and with `do: pace`; status 400, the literal text, no message added, the pace as it was.

In `tests/test_memory.py`:

- `test_the_pace_belongs_to_the_project`: criterion 4, with two projects and the keeper.
- `test_a_memory_without_a_pace`: take `pace` out of the chat in the zip, and once make it `"slow"`; both open as `normal`, with their messages.

**Named mutation:** `_content` adds `QUICK_NOTE` only when `self.conversation` is None: `test_quick_is_told_every_time` fails.

## 8. Smoke

In headless Chrome, 1280 and 800 pixels wide: the row with model, pace, Picture, Stop and Send stays readable, nothing is cut off; choose Quick, type slowly, reload, and it still says Quick.

With the real Claude Code, on the maintainer's account (he said yes, see section 9; only the runs named here): paint the made-up chest of the example completely, twice Quick and twice Normal, on Sonnet, each time from no paint.
Write time, steps, unpainted share and a picture from two opposite sides in `docs/TESTED.md`, also when it disappoints. Goal: Quick takes at most half the time of Normal and leaves at most 5% unpainted.
Missing the goal does not stop the landing; it goes in section 11 and to the maintainer.

## 9. Decisions

- There are paces for a fast overview and for detailed work: waldo in the chat with Claude, 2026-12-30.
- The pace is remembered per project: waldo, same chat: "keep the pace per project".
- The runs of section 8 may use his account: waldo, same chat: "yes, use my account".

Proposed by Claude, approved with the spec:

- Three paces, not two: without Normal, a small wish is either sloppy or sets off an inspection.
- The name "pace". "Mode" says nothing, and "effort" is a setting of Claude Code.
- Quick may change filament colours only on a model without paint. With paint on it, that would recolour his work.
- Quick is asked for in words, and no tool is blocked. A blocked tool would also refuse him when he asks for a check.
- Two specs, so that Quick can be used before the rounds of 0050 exist.

**Untried:** whether the AI follows the note. An earlier instruction to give things names was ignored until the tools asked for the name. When Quick turns out not to be faster, blocking the checking tools is the next step, in a new spec.

## 10. Left for the maintainer

- Try Quick on a real figure: is it good enough to judge the colours?

## 11. Built

Built as in section 5. Review: FIX, FIX, LAND on 258b1e5.

**Different from this spec.**

- `QUICK_NOTE`, two places, because of decisions made after this spec. "Use the loaded filaments and mixes of them." is now "Use the loaded filaments: plain ones for large surfaces, mixes of them only for details, as the instructions say." (D19).
  "A colour change during the print still needs his yes." was added after the sentence about taste (D20).
- CSS in `index.html`: less padding, so that model, pace, Picture, Stop and Send stay on one line.
- The page sets the model menu only when the chat reports another model than the last time, so a pick that was not sent yet survives redraws. It is lost on a reload, or when another tab or project reports another model.
  It can also go along to another project, and then goes before the model remembered there.
- An unknown pace of any type is refused, also the empty one. The page leaves the pace out while its menu is not filled.
- A memory with a damaged model opens too, with Sonnet.
- Two tests more than section 7: a chosen pace raises the version, and the pace note comes before other notes.
- In the retry of a lost conversation the earlier talk comes before the pace note.
- What the page does was checked in headless Chrome with throwaway scripts. There is no automatic test of it.

**Measured** (the made-up chest, `docs/TESTED.md`): Quick 20 and 18 s, Normal 31 and 26 s. Quick takes two thirds of the time, not at most half: **that goal was missed**. All four left 0% unpainted: that goal was met.
Quick used the checking tools in neither run, so blocking them (section 9) would hardly help. A small chest does not show how much time Quick saves on a large figure, or how rough it is there.

**Repaired afterwards** (`fix/pace-other-project`): a message sent while another project loaded gave that project the pace of the previous one. Left: the short moment before the page has noticed the other model.

**Decided afterwards.** Read literally, the note forbade changing filaments on a painted model also when he allows it himself. waldo, in the chat with Claude on 2026-12-31: "yes, Quick may change filament colours when I say so". Done afterwards: the note now says "without his yes".

**Not tested.** With the real Claude Code: Quick later in a conversation, the Normal note after it, Quick on a painted model, for a plan or for variations, and on a large or sculpted figure. The underside of the chest was not looked at.
A real mouse or keyboard on the menus, Safari, Firefox, and the page on Windows or Linux.
