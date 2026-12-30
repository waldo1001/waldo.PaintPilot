---
issue: 45
title: A file dropped on the start screen gets an answer that helps
status: built
approved: 2026-12-30, by waldo in the chat with Claude, who asked "Approve spec 0045?": "Approve"
depends: []
---

# 0045 A file dropped on the start screen gets an answer that helps

## 1. Why

A new user may drop his model on the start screen. The page then answers `Only pictures can go into the chat. Use Open... for a model.`, but the chat and that button are
hidden there. A dropped picture disappears without a word, right after the page invited him to drop one. In `paintpilot web` nothing happens at all. Afterwards the page says
what to do, with the name of the button that he sees.

## 2. Scope

**In:** files dropped or pasted on the page while no model is open, in `paintpilot app` and `paintpilot web`.
**Out:** opening a dropped model; keeping a picture until a model is open; dropping when a model is open, in `paintpilot web` too; pasting text; other places or another look for `#message`.

## 3. Safety

- Change or delete a file? No.
- Network or address? No.
- New reach? No. A dropped file is not read and not sent; the page looks only at its type.
- Dependency? No.
- Stored format? No.

## 4. Verified

Tried on 2026-12-30 with the code of v0.2.0, in a browser with an empty `PAINTPILOT_DATA`, with drop and paste events made by a script.

| Fact | Evidence |
|---|---|
| Without a project `body` has the class `empty`, and `aside`, with the chat and *Open...*, is not displayed | `refresh` in `app.js`, `body.empty aside` in `index.html`; tried |
| A dropped STL gives the sentence of section 1; so does a picture together with a 3MF | Tried; `addPictures` in `app.js` |
| A dropped or pasted picture gives no text | Tried |
| That picture is gone once a model opens | `refresh` empties `pictures` when `state.mesh` changes |
| While a file is dragged over the start screen it says `Drop a picture to paint from` | Tried; `body.drop::after` in `index.html` |
| In `paintpilot web` a dropped file gives no text, and a pasted file is not kept from the browser | Tried; `canChat` is false there |
| While `#needBox` is open, files are ignored and still kept from the browser | Section 11 of spec 0038, the listeners in `app.js` |
| `#message` is visible on the start screen | Section 5 of spec 0038 |
| A page gets the name, the type and the content of a dropped file, not its folder. PaintPilot saves the paint beside the model (D8) | The `File` object of browsers has no path |

## 5. Contract

**`static/app.js`.** In the listeners for `drop` and `paste`, when files come in and `body` has the class `empty`, `addPictures` is not called. In this order:

1. `preventDefault`, always, also in `paintpilot web`.
2. `#needBox`, `#browseBox` or `#printerBox` is open, or `busy` is true: nothing more happens.
3. At least one file has a type that does not start with `image/`: `say('To open a model, press "Open your own model...". PaintPilot cannot see in which folder a dropped file is.')`
4. Else: `say('Open a model first. Then you can drop a picture here to paint from.')` in `paintpilot app`. In `paintpilot web`, which has no chat (`canChat` is false), the sentence of 3.

The focus does not move. No file is read. A paste without files, such as a path into the text field of `#browseBox`, works as now.

**`static/index.html`.** The rule `body.drop::after` becomes `body.drop:not(.empty)::after`, so that the start screen does not invite a picture.

With a model open everything stays as it is, the sentence with `Open...` included: that button is there then.

**`CHANGELOG.md`**, under Unreleased: `- Dropping a model or a picture on the start screen now says what to do instead.`

## 6. Acceptance criteria

1. Given the start screen, when he drops an STL, OBJ or 3MF, then the page names the button *Open your own model...*, and nothing opens.
2. Given the start screen, when he drops or pastes a picture, then the page says that a model comes first.
3. Given a picture and a model dropped together, then he gets the sentence about the model, once.
4. Given `paintpilot web`, then a dropped file gets the sentence about the model, and nothing about pictures.
5. Given the start screen, when he drags a file over it, then `Drop a picture to paint from` does not show.
6. Given a model is open in `paintpilot app`, then dropping and pasting work as before: a picture lands in the chat, a model gives the sentence with `Open...`.
7. Given any of these, then the browser does not open the file.

## 7. Tests

In `tests/test_servers.py`:

- `test_a_drop_on_the_start_screen`: `app.js` holds both new sentences and still the old one with `Open...`; `index.html` holds `body.drop:not(.empty)::after` and no `body.drop::after`;
  the name of the button in the first sentence, `Open your own model...`, is also the text of `#openFirst` in `index.html`.

**Named mutation:** the first sentence says `Open...` instead of `Open your own model...`: `test_a_drop_on_the_start_screen` fails.

The repository has no tests in a browser, so what the listeners do is checked in section 8 only.

## 8. Smoke

In a browser at 1280 and 800 pixels wide, with an empty `PAINTPILOT_DATA`, on another port:

- The start screen of `paintpilot app`: drop an STL, a picture, both together; paste a picture; drag a file over the page and away again.
- The same with *Open your own model...* open: nothing shows. Paste a path as text there: it lands in the field.
- `paintpilot web`: drop an STL and a picture, paste a picture.
- Open the example, then drop a picture and an STL: as before.

Drop at least one file for real, from Finder or the file manager, when that is possible; else say that it was only done with events from a script.

## 9. Decisions

Recommended by Claude and taken over by waldo in the chat on 2026-12-30: "write the spec for #45 with your recommendations":

- A dropped model does not open. The page points at the button. Opening it would need an own answer to where the paint is saved.
- A picture without a model is refused with a sentence, and is not kept.

Proposed by Claude while writing:

- The start screen does not say `Drop a picture to paint from` any more, because a picture is refused there.
- `paintpilot web` gets the sentence about the model for every file, because it has no chat.
- While a window is open or something loads, a file is ignored without a word, as spec 0038 does for its window.

**Untried:** a real drag from Finder, Explorer or a Linux file manager.

## 10. Left for the maintainer

None.

## 11. Built

As written, with these notes.

- Section 4 was checked again on 0f30a1a and holds. New since #62: `#needBox` is also the Claude Code window and can be open on the start screen; section 5 covers it.
- Known, and left for a follow-up because section 2 leaves the place of `#message` out: the sentence about the model covers the link *What does PaintPilot need?* completely at 800 pixels
  wide and for more than half at 1280. It does not go away by itself; *Open your own model...* clears it. The main buttons stay free and the keyboard still reaches the link.
- Checked in headless Chrome 159 at 1280 and 800 pixels: files really dropped by the browser's own drag input, every paste an event made by a script.
- Not tested: a real drag from Finder, Explorer or a Linux file manager, a real paste of a file or of a path, a drop while something loads, dragging away again with a real pointer,
  Safari, Firefox and Windows.
