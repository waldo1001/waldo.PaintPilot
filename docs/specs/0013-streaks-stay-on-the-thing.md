---
issue: 13
title: Streaks that leave other things of the same colour alone
status: built
approved: 2026-12-30, by waldo in the chat with Claude, who asked "Approve spec 0013?": "Approve"
depends: []
---

# 0013 Streaks that leave other things of the same colour alone

## 1. Why

"Streak the coat" also streaked the other clothes, because they had the same colour. The tool can stay on certain parts, but the AI does not have to say which, and nothing tells it
that more was hit. Afterwards the AI can simply name the thing, and when it does not, the tool paints and says what it reached, so that the AI can undo it and do it right.

## 2. Scope

**In:** the tool `streak`: named things, another default for the detail, a warning with the parts that were reached; the instructions for the AI about it.
**Out:** how streaks look; finding out by itself what a coat is; other tools; a warning on the page for the user; repairing a wrong streak without the AI.

## 3. Safety

- Change or delete a file? No.
- Network or address? No.
- New reach? No.
- Dependency? No.
- Stored format? No.

## 4. Verified

Measured on 2026-12-30 on four made-up models of `tests/scenes.py`, everything in one colour, streaks of 30%, 1.5 by 12 mm. "Outside" is the part of the streaks that is not on the thing that was asked for.

| Fact | Evidence |
|---|---|
| Without `parts`, outside is 32% (head), 81% (feathers), 85% (housing), 90% (rope) | A script with `Session.streak` |
| With the parts at detail `medium`: 0, 0, 0 and 29%. At `fine`: 0, 0, 0 and 1% | Same script |
| At `coarse`, the default now, three of the four have no part that is mostly the thing, and the head gives 21% outside: coarse parts melt things together | Same script |
| A streak without `parts` reached 5, 7, 13 and 15 parts of detail `medium`; the 12 largest hold all or nearly all of it | Same script |
| A thing that was named with `name_thing` gives back exactly its parts | `_inside` in `src/paintpilot/aftercare.py`, tried |
| One streak is one operation, and one `undo` takes it back | `test_only_the_wanted_surface_and_one_undo` in `tests/test_grain.py`; tried |
| The coat got streaks together with other clothes in a real chat | `docs/TESTED.md` |

## 5. Contract

**`Session.streak`** in `parttools.py` gets one more argument, after `parts`: `things: list[str] | None = None`. The default of `detail` becomes `"medium"`.

- `things` are names from `list_things`, compared as `name_thing` keeps them (lower case, single spaces, at most 40 letters). An unknown one:
  `PaintError('There is nothing called "<name>". Known: <names, sorted, with a comma>. Use parts, or name it with name_thing first.')`; without any name: `Known: none yet.`
- With `things`, `parts` or both, only the surface of all of them together gets streaks, always within `only_over`. An empty list counts as not given.
- When the two together have nothing in a colour of `only_over`, the error is the one of now.

**When neither is given**, it paints as now, and the result, also of a preview, gets two more fields:

- `"reached"`: at most 12 rows `{"part": <number>, "mm2": <streaks on it, one decimal>}`, the most first, for the parts of detail `medium`. A part that lies in a named thing also has `"thing": "<name>"`; the first name
  in the alphabet when there are more.
- `"warning"`: `These streaks cover everything in that colour, on <n> parts. "reached" lists the largest, by the numbers of show_parts with detail medium. Look at all sides with look_around. If anything has streaks that the user did not ask for: undo, then call streak again with things or parts.`
  `<n>` counts all reached parts. With one part reached, neither field is there.

The streaks themselves are the same as now for the same arguments.

**`mcp_server.py`.** The tool `streak` gets `things`, before `parts`: `Only these things, by their names in list_things. The safest way when the thing has a name`. The description of `parts`:
`Only these parts, by the numbers of show_parts with the same detail. Leave both empty only when everything in that colour is to get streaks`.

In the instructions, the line of `streak` in step 3 gets, after "wear.": `Say which thing: its name in things, or its parts. Other things often have the same colour. When the answer has a warning, look, and undo when it went too far.`

**`docs/TESTED.md`**: the row about the coat stays and gets the numbers of section 4 with it. **`CHANGELOG.md`**: `- Streaks stay on the thing you asked for: the AI can name it, and is told when streaks reached other things of the same colour.`

## 6. Acceptance criteria

1. Given a coat and a shirt in one colour and the coat has a name, when `streak` is called with `things: ["coat"]`, then the shirt has no streaks.
2. Given the same call without `things` and `parts`, then it paints, and the answer warns and lists the parts that were reached.
3. Given that warning, when the AI calls `undo` once, then the paint is exactly as before.
4. Given a name that is not there, then nothing is painted and the error lists the names.
5. Given a model of one part, then there is no warning.
6. Given `parts` or `things`, then there is no warning.

## 7. Tests

In `tests/test_grain.py`:

- `test_streaks_stay_on_the_thing`: `scenes.make("housing")` in one colour; name the parts of detail `medium` that are mostly object 1; with `things`, less than 2% of the streaks is on other objects; without, more than 50%.
- `test_things_and_parts_together`: a name for one feather, `parts` for another; only those two have streaks.
- `test_a_warning_without_a_thing`: the literal warning, `reached` sorted, the sum of `mm2` right, the name in the row of its part; one `undo` gives the old states. With `preview` the same fields and no paint.
- `test_no_warning_when_it_is_clear`: with `parts`, with `things`, and on the sheet `cloth` of one part.
- `test_an_unknown_thing`: both texts; nothing is painted.

In the test of the tools: `streak` over MCP takes `things`.

**Named mutation:** `things` is ignored when `parts` is empty: `test_streaks_stay_on_the_thing` fails.

## 8. Smoke

Pictures from two opposite sides of the scenes `housing` and `feathers`, streaked with and without `things`: with it, the neighbours are clean up to the border.
How often the AI names the thing is not measured without the maintainer's yes, because that uses his account. Say so in the report.

## 9. Decisions

- Without a named thing it paints and warns, and does not refuse: waldo in the chat with Claude, 2026-12-30: "If we can undo - then Paint, then warn".
- The warning goes to the AI, not to the page: that was the choice as it was put to him.

Proposed by Claude, approved with the spec:

- The default detail becomes `medium`, because `coarse` melts things together.
- D7 stays: streaks only when asked.

**Untried:** a large sculpted figure; whether the AI follows the warning.

## 10. Left for the maintainer

Once it is built: ask for streaks on the coat again, on the figure where it went wrong.

## 11. Built

As written, with these notes.

- Section 4 was checked again on 30f39ca and holds. Where it says 0, the measurement gave 0.2 to 0.4%. The 12 largest parts hold all of the streaks, on the rope 99.7%.
- Choices that section 5 did not spell out: a call that changes nothing gets no warning, so that the advised `undo` cannot take back something else; a part lies in a named thing
  when more than half of its area is in it; the error for an unknown name shows it as `name_thing` keeps it; `mm2` counts what the streak colours changed, not `ground`, and a partly
  painted triangle counts whole.
- A call in which only `ground` paints gives no warning, also when the ground went over other things.
- After `smooth_edges`, slivers of the colour on neighbours are still listed, with rows down to 0.0 mm2, as section 5 says.
- On a made-up model of 2 million triangles, the first call without `things` and `parts` takes 49 s instead of 6 s, because the parts are looked for first (43 s, as when `show_parts`
  is asked first). Later calls take 6 s. With `things` the first call took 43 s when the parts were not looked for yet. Peak memory was 1.6 GB on the first unnamed call and 2.2 GB on
  the second, against 1.6 to 1.8 GB before; why the second is higher was not looked into.
- The documentation of Claude Code gives an HTTP server, which is how the chat reaches the tools, 60 s by default to start responding to a request. A much larger model or a slower
  computer may come near that. Not tried.
- Seen in pictures from two sides of `housing` and `feathers`: with `things` the neighbours are clean; at the foot of the block the border is a small sawtooth along the triangles.
- How often the AI names the thing, and whether it follows the warning, was not measured: it uses the account of the maintainer.
- Not tested: a real chat, a large sculpted figure, the 60 s limit, and Windows and Linux by hand.
