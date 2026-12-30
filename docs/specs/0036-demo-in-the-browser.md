---
issue: 36
title: See PaintPilot work in the browser, before installing anything
status: built
approved: 2026-12-29, by waldo in the chat with Claude: "yes, approve all three, update #31 and merge"
depends: []
---

# 0036 See PaintPilot work in the browser, before installing anything

## 1. Why

Somebody who gets a link to PaintPilot sees a long README and three programs to install. The first maker who was asked to try it stopped there. Afterwards
one link shows it at work within 30 seconds, also on a phone: click a sentence, a treasure chest gets painted, turn it around. Then he can decide to install.

## 2. Scope

**In:** a treasure chest made by code; a tool that records a real chat on it; a static page that plays the recording, on GitHub Pages; a link on top of the README.
**Out:** a live AI on the page; typing an own sentence; uploading a model; painting by hand there; counting visitors; the example inside the app (spec 0037);
a film (#15); a shorter README.

## 3. Safety

- Change or delete a file? No.
- Network or address? The app: no. The page is a public website of GitHub, with fixed files only. It loads nothing from another address and sends nothing.
  GitHub sees the address of a visitor, as with the README.
- New reach? No.
- Dependency? No. three.js is there already (MIT).
- Stored format? A new file `chest.json`, only read by PaintPilot itself.
- D3 says "no hosted website". D17 allows this page: a recording only.
- "No models in the repository": the chest is code, and the recording holds paint, not the mesh.

## 4. Verified

Tried on 2026-12-29 on a Mac with Apple silicon, with throwaway scripts outside the repository and PrusaSlicer hidden.

| Fact | Evidence |
|---|---|
| A chest with planks, a round lid, straps, rivets and a lock can be made with numpy only | Tried: 4,017 corners, 7,938 triangles, 61 x 47.5 x 40.9 mm |
| PaintPilot finds its parts | Tried: 24 parts at every detail, none with triangles of two things |
| Such a project opens, paints, saves and opens again without PrusaSlicer | Tried, in the layout of `write_project3` in `tests/conftest.py`: the same paint afterwards |
| The page can be small | Mesh 143 KB (40 KB zipped), paint of a step 16 KB (less than 1 KB zipped), three.js 442 KB zipped |
| three.js with a relative import map works in a folder below the root, as on GitHub Pages | Tried in a browser at `/waldo.PaintPilot/`: the painted chest shows |
| `app.js` cannot be used on the page: it starts asking the server when it is loaded | `poll` in `app.js` |
| `/api/paint` holds whole and split triangles, and `unpack` in `app.js` draws them | `packed` in `web.py` |
| GitHub Pages is not switched on for this repository | `gh api repos/waldo1001/waldo.PaintPilot/pages`: 404 |

## 5. Contract

**New `src/paintpilot/example.py`**, numpy only.

- `mesh() -> tuple[np.ndarray, np.ndarray]`: corners (float64) and triangles (int32) of the chest, always the same. Closed bodies that overlap: 4 planks around a core,
  a lid with a round top, 2 straps over lid and box, 12 rivets, a lock with a knob. 5,000 to 10,000 triangles, lowest point at z = 0, normals outwards.
- `COLORS = ("#FFFFFF", "#7A4A2A", "#8A1C1C", "#D9A520", "#1A1A1A")`: the filaments in it.
- `project(path: str) -> None`: writes the unpainted project, in the layout that `project3.read` reads: `Application` is `project3.TESTED_WITH`, one part `Treasure chest`,
  `config_name` `Example, 5 filaments`, five times `PLA`. To a temporary file in the same folder, then put in place.
- `recording() -> dict`: reads `chest.json` beside it. `PaintError("The example is damaged.")` when `triangles` does not fit `mesh()`.

**New `src/paintpilot/chest.json`**, made by the tool below, at most 1 MB:

```
{"format": 1, "triangles": <sha1 of the triangles as "<i4">, "model": "sonnet", "recorded": "<date>",
 "steps": [{"say", "answer", "seconds", "tools", "doing": [<texts of STEPS, without repeats after each other>],
            "states": <base64 of "<i2">, "trees": {"<triangle>": [<tokens>]}, "colors": [...], "mixes": [...], "palette": {"<id>": "#RRGGBB"}}]}
```

Every step holds the whole paint after it, not the difference.

**New `tools/record_example.py`.** Makes the project in a temporary folder with an own `PAINTPILOT_DATA`, starts the app as `paintpilot app` does, sends the sentences
one by one through `Chat.send` with the user's own Claude Code, and writes `chest.json`. A failed answer ends it and writes nothing. Never in CI. The sentences:

1. `Make the box brown and the lid dark red. The straps and the lock are gold.`
2. `The rivets should be black.`
3. `Now make it a ghost chest: pale green wood and a dark blue lid. You may change the filaments.`

**New `src/paintpilot/packing.py`:** `mesh_bytes(mesh) -> bytes` and `paint_bytes(version, states, leaves) -> bytes`, moved out of `web.build`. The bytes stay the same.

**New `src/paintpilot/static/scene.js`:** `colorTable(colors)` and `unpack(data, table, rgba, material)`, moved out of `app.js`, which imports them from there.

**New folder `site/`** with `index.html` and `demo.js`, and **`tools/build_site.py OUT`**, which writes to `OUT`: the two files, `scene.js`, `three/` with its licence, `chest.mesh`
(`mesh_bytes`), `step-0.paint` (nothing painted) to `step-3.paint`, and `steps.json` (`say`, `answer`, `seconds`, `tools`, `doing`, `palette`). All addresses are relative.

**The page.** From 800 pixels wide: the model left, the chat right, 380 pixels. Narrower: the model on top, half of the height, the chat below it. The look of the app.

- Title `PaintPilot`. Under it `Paint a 3D model for multicolour printing by saying what you want.`
- First message: `This is a treasure chest without paint. Click the sentence to see what happens.`
- The next sentence is a button in the chat. After a click it becomes his message, and the texts of `doing` show for 3 seconds in total. Then the paint and the answer appear, with
  `Recorded: this took {seconds} s.` With *reduce motion* in the system: no wait.
- An earlier sentence can be clicked again: the model shows that step.
- After the last one: `That was a recording. With PaintPilot you do this with your own model, in your own words.`, a button `Get PaintPilot` to the README at *Install and start*,
  and `Start again`.
- On the model, until he turned it: `Drag to turn it around`. On a phone one finger turns it, and the page scrolls outside the model.
- No WebGL: `Your browser cannot show 3D. See the picture on GitHub.` with a link to the README.
- `Made with three.js` with its licence, at the bottom.

**New `.github/workflows/pages.yml`:** on a push to `main` and by hand; builds the site and puts it on GitHub Pages. `contents: read` for building; `pages: write` and `id-token: write` only
in the job that publishes. Actions are pinned to a commit, as in the other workflows. CI builds the site too, without publishing.

**README**, right under the picture: `**[See it work in your browser](https://waldo1001.github.io/waldo.PaintPilot/)**, nothing to install.`

The page keeps to D17: no AI, no upload, no counting.

## 6. Acceptance criteria

1. Given a new visitor, when he opens the link and clicks the first sentence, then he sees the chest painted within 5 seconds of the click.
2. Given a phone of 390 pixels wide, then model, sentence and answer can be used without scrolling sideways.
3. Given all three steps, then the last text and `Get PaintPilot` show, and `Start again` gives an unpainted chest.
4. Given the page is open, then it asks nothing from another address than its own.
5. Given the page, then everywhere an answer shows, it says that it was recorded and how long it really took.
6. Given `mesh()` changes, then the tests fail until the recording is made again.
7. Given the app, then it looks and works as before the move of `scene.js` and `packing.py`.

## 7. Tests

In `tests/test_example.py`, without PrusaSlicer or Claude Code:

- `test_the_chest`: the bounds of `mesh()`, twice the same, every edge of a body in two triangles, volume above 0 per body.
- `test_the_parts_are_found`: at detail `medium` no part holds triangles of two things.
- `test_the_project_opens`: `Session.open` without warnings, 5 filaments with `COLORS`.
- `test_the_recording_fits`: `triangles`, three steps, every state is in the palette of its step, at most 1 MB, and no dashes that `check_text.py` refuses.
- `test_every_step_paints_something`: the paint of each step differs from the one before.
- `test_the_site`: `build_site.py` in a temporary folder; every file that `index.html`, `demo.js` and `scene.js` name is there; no address with `http` except the links in section 5.
- `test_same_bytes`: `/api/mesh` and `/api/paint` equal `packing.py` on a painted cube with split triangles.

**Named mutation:** `recording()` does not compare `triangles`: `test_the_recording_fits`, which also gives it a wrong sha1, fails.

## 8. Smoke

Record for real. Look at each step from the front and the back: the right things have the right colour, nothing was missed. Build the site, serve it from a folder called
`waldo.PaintPilot`, click through at 1280 and 390 pixels wide. Then open the app and paint: model, before / after and variations still show.

## 9. Decisions

Proposed by Claude, approved by waldo in the chat on 2026-12-29:

- A public page with a recording only, as an exception to D3: see D17.
- The chest made by code, not a real model: it needs nobody's permission, and no model gets into the repository. #15 stays open for a film.
- The three sentences of section 5, the ghost chest included.

**Untried:** the recording itself, so also whether Claude paints this chest well and how long it takes. The page on a real phone. Publishing on GitHub Pages.

## 10. Left for the maintainer

- Switch on GitHub Pages: *Settings*, *Pages*, *Source*: *GitHub Actions*. Done: switched on by waldo on 2026-12-30.
- Run the recording, or agree that it runs on his Claude account. Agreed by waldo on 2026-12-30 in the chat with Claude; recorded that day.
- Send the link to one maker without explanation, and ask what he thinks it does. Still open.

## 11. Built

As written, with these notes.

- `test_every_step_paints_something` compares the colour seen on each triangle, not the palette numbers: step 3 changed only the filaments in toolheads 2 and 3.
- `triangles` in `chest.json` covers only the numbers of the corners of each triangle. Where the corners are is guarded by fixed limits for each of the 22 bodies
  in `test_the_recording_fits`. Whoever changes the chest records again and updates those numbers.
- Added beyond this spec: `--claude` and `--out` of `record_example.py`, three tests of that tool, and after a step the keyboard is on the next button.
- The recording: Claude Code with Sonnet on 2026-12-30, 19, 9 and 9 seconds. Step 1 also made the rivets gold, and the knob of the lock stays gold in step 2;
  the answers say so.
- Not tested: `pages.yml` on GitHub, a real phone, Safari, Firefox, and the page on Windows and Linux.
