---
issue: 77
title: The page shows at once that a message was sent
status: built
approved: 2026-12-31, by waldo in the chat with Claude, who asked "Do you approve spec 0077 as written?": "yes"
depends: []
---

# 0077 The page shows at once that a message was sent

## 1. Why

Before the AI starts, PaintPilot works out what the message points at. The first time, with a large model, that takes minutes, and the page shows nothing. It looks as if *Send* does not work, and the user presses it again.
Afterwards his message is in the chat at once, with a line that says what PaintPilot is doing.

## 2. Scope

**In:** the time between sending a message and the answer of PaintPilot that it has the message, for every way to send one.
**Out:** making the preparation faster, or doing it when a model is opened; stopping a message during the preparation; a percentage or a time; what the page shows once the AI works.

## 3. Safety

- Change or delete a file? No.
- Network or address? No.
- New reach? No.
- Dependency? No.
- Stored format? No.

## 4. Verified

On `origin/main` 1cf3765, 2026-12-31.

| Fact | Evidence |
|---|---|
| `send` holds the lock of the chat and that of the session while it makes the message, so `/api/chat` and `/api/state` do not answer until it is done | `Chat.send` in `chat.py`; seen on waldo's test version: both gave no answer within 8 s while the message was prepared |
| A marked spot needs the parts of the model on every level, so the parts are worked out and the fast code is compiled during `send` | `describe` in `views_of_spots.py` |
| One marked spot on a made-up model (`medallion` of `tests/scenes.py`, 66,308 triangles): 8.2 s with nothing compiled, 2.7 s in a new process, 0.2 s after that | Script with an empty `NUMBA_CACHE_DIR` |
| The page shows nothing between the request and the answer, and `#send` stays usable: it is only disabled when the chat says that it is busy | `chat` and `refreshChat` in `app.js` |
| All messages go through `chat({do: 'send', ...})`: *Send* and Enter, the sentences of the example, *Paint this model like it*, *Finish in detail*, and the second try after the window about Claude Code | `app.js` |
| The text stays in the box until PaintPilot has the message | `done` in `send` in `app.js` |

## 5. Contract

Only `src/paintpilot/static/app.js`. No change to the server.

- `let sending = null;`: the message that is on its way, `{ text, pictures, spots, since }`, or null.
- `chat(body, ...)` with `do: 'send'`:
  - when `sending` is not null: do nothing and return false;
  - otherwise set `sending`, draw it, and scroll the chat to its end, before the request;
  - set it back to null and take its boxes away when the request ends, in every way: sent, refused, a window about Claude Code, or no connection. This happens before `refreshChat()`, so that his message is never there twice.
- **What is drawn**, at the end of `#talk`, after what is there:
  - a box as for his own message (`said you`), with the text and small pictures, without *Take this back*. For each marked spot the word `Spot 1`, `Spot 2` and so on, not clickable. Without a text, the words that the server uses: `Finish this in detail.`, `Paint this model in the look {look}.`, `Paint it like this picture.` or `Fix this.`, in that order;
  - a box as for an answer that is being worked on (`said paintpilot`, with `working`): `Sending...`. After 2 seconds: `Preparing your model. The first time this can take a few minutes.`
- `refreshChat` draws the chat as now. When `sending` is not null and the chat is not busy, it puts the two boxes at the end again. When the chat is busy, it has the message already, and they are left out.
- While `sending` is not null, `#send` is disabled and half transparent, as while the AI works, so Enter does nothing. The sentences of the example and *Finish in detail* do nothing. `#stop` stays hidden.
- What he typed stays in the box until PaintPilot has the message, as now. When it is refused, it is still there.
- When another model appears (`state.mesh !== meshKey`), `sending` becomes null and its boxes go.

**Docs.** `CHANGELOG.md`, under Unreleased: `- After Send your message is in the chat at once. The first message about a large model can take a few minutes to prepare, and the page now says so.`

The same on macOS, Windows and Linux.

## 6. Acceptance criteria

1. Given a slow preparation, when he presses *Send*, then his message is in the chat within a tenth of a second, with `Sending...`, and *Send* is disabled.
2. Given it takes more than 2 seconds, then the line says `Preparing your model. The first time this can take a few minutes.`
3. Given PaintPilot has the message, then it is in the chat once, with what the AI does.
4. Given he presses Enter or *Send* again while it is on its way, then one message is sent.
5. Given the message is refused, or there is no connection, then its boxes are gone, the reason is shown as now, and his text and marked spots are still there.
6. Given Claude Code is missing, then the boxes go, and the window appears as now. Its second try shows them again.
7. Given a normal message on a prepared model, then he sees `Sending...` for a moment and never the long line.

## 7. Tests

Nothing in the repository runs `app.js`, and this spec does not add a test framework. The coder shows it with a script in headless Chrome, with a stand-in for Claude Code and a server that waits before it answers, first red on `origin/main` and then green. One case per criterion of section 6, and:

- all five ways to send of section 4;
- another model that appears while a message is on its way;
- a request that ends just before and just after the 2 seconds.

The output before and after goes in the pull request. `node --check` on `app.js`, and all existing tests stay green.

**Named mutation:** `sending` is not set back to null after a refused message: the case of criterion 5 fails.

## 8. Smoke

In headless Chrome, 1280 and 800 pixels wide, with 4 marked spots, a long text and a picture: look at the pictures of both moments. Once with an empty `NUMBA_CACHE_DIR` and a model of `tests/scenes.py`, so that the preparation is really slow. No real conversation is needed.

## 9. Decisions

- The page says at once that it is busy, with the long line about the first time, and *Send* waits: waldo in the chat with Claude, 2026-12-31, after his first message seemed to do nothing: "yes, make the issue and the short spec".

Proposed by Claude, approved with the spec:

- `Sending...` first, and the long line only after 2 seconds. Otherwise every normal message flashes a sentence about minutes.
- No *Stop* during the preparation: it cannot be broken off safely without a change to the server.
- The preparation is not moved to the opening of a model: that makes opening slower for everybody who only wants to look.

## 10. Left for the maintainer

None.

## 11. Built

Built as in section 5, in `app.js` only. The facts of section 4 still held after 0063, 0080 and 0054. The button *Finish in detail* under a failed answer (0054) sends the same way and behaves the same.

**Different from this spec.** Nothing in the behaviour. Two details the contract did not say:

- The pictures in the box are at most 240 pixels wide and high, the size the chat keeps them at.
- When the long line appears and the chat was at its end, the chat is scrolled to its end again: the line is longer, and its box was cut off without that.

**Measured.** In headless Chromium with a stand-in for Claude Code, 21 cases: each criterion of section 6 (5 once with a refusal and once without a connection), the ways to send, another model, 1.6 and 2.4 seconds, and another request of the chat while a message is on its way (*Take this back* and the pace answered, and the pace without a connection). On the `app.js` of `origin/main` 20 failed; the one that passed only asks that the long line is not shown. With the change all 21 passed. The named mutation broke the cases of criteria 5 (refused) and 6, and the example sentence without Claude Code. The message was drawn in under 1 ms after the click. Section 8, on the `medallion` of `tests/scenes.py` with 4 spots, a long text, a picture and an empty `NUMBA_CACHE_DIR`: PaintPilot had the message after 6.0 s, the long line came at 2.0 s, at 1280 and at 800 pixels wide. `node --check` passed.

**Found in review and repaired.** Every request of the chat ended the message that was on its way, also *Take this back* and the pace: `endSending` took that message when none was named. The boxes vanished, *Send* worked again and a second message could be sent, against section 5 and criteria 1, 2 and 4. Now only its own request and another model end it. The three last cases above failed before the repair and passed after it.

**Worth knowing.**

- *Send* with nothing typed, marked or attached shows a box with `Fix this.` until PaintPilot refuses it.
- Between the answer of PaintPilot and the next drawing of the chat his message is not there for a moment, because the boxes go before the chat is read, as section 5 says.
- A page that is loaded again during the preparation does not know of the message and shows nothing until PaintPilot answers.
- In the real program no other model can be opened during the preparation, which holds the project. The case of another model was made with a wait before that.

**Not tested.** With the real Claude Code. A model large enough to take minutes. A real mouse and keyboard with a user's browser, Safari, Firefox, and the page on Windows or Linux.
