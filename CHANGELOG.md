# What is new

For users. The newest version is on top; the release page shows the same text.

## Unreleased

- The first search for the parts of a large model with large flat faces takes much less time. The parts are the same as before.

## 0.3.0 (2027-01-02)

- In a check of the whole model the AI no longer jumps over spots when it repairs something between two pages of a list.
- A Detailed job no longer stops too early when the AI starts its close-ups late or makes them narrower. When it does stop with close-ups left, the page says so and offers *Finish in detail*.
- PaintPilot also works with **PrusaSlicer 2.9**, the stable version. Open a project that 2.9 saved, or open an STL and choose *PrusaSlicer 2.9* in the printer window. You paint with the loaded filaments; colour mixes and colour changes during the print need 3.0. On a Mac PaintPilot finds 2.9 by itself; on Windows and Linux set `PAINTPILOT_SLICER2`, and making a project from an STL only works on a Mac for now.
- A check of the whole model also goes through loose areas of 5 to 150 mm2, which were too large for the clean-up and too small to stand out.
- Colour mixes that nothing uses can be removed: ask in the chat, or use *Remove unused mixes* in the Print tab. Undo brings them back. A mix that is the toolhead of an object, a part or a print setting stays.
- The AI now also finds a part with another colour on a side that is hard to see, such as the back of a belt, and gets a picture from the direction that shows most of it.
- *Save a learning case*, in the tab *By hand, colours*: when you marked spots that a check missed, this keeps a copy of the model, the chat and the paint steps on your computer, to measure the checks against. Nothing is sent anywhere.
- A check of the whole model also looks at colour borders in places that are hard to reach, such as behind a belt. It takes longer. *Looked at N% up close* is now the share of all surface that can be seen, so it is lower than before and rarely reaches 100.
- When the AI checks the print, it never writes over a file, and it no longer moves a model with colour changes down to the bed, where the colours would change at the wrong places.
- After Send your message is in the chat at once. The first message about a large model can take a few minutes to prepare, and the page now says so.
- PaintPilot makes the G-code of a model with colour changes itself, and checks it. The window of PrusaSlicer 3.0 beta 1 deletes them.
- Choose Quick beside your message for a fast first impression of a whole model. Normal stays as it was.
- Detailed: PaintPilot goes on until the whole model was looked at up close, and says how much that was. *Finish in detail* does it with a quick draft.
- *Looked at N% up close* only counts near pictures, and *Finish in detail* appears again when it stopped at a limit, to go on where it was.
- A second check of the whole model looks at everything again. Before, the AI got no pictures any more after the first one.
- More solid colours than toolheads: a toolhead can print one colour below a height and another above it. PaintPilot proposes it in the chat, shows both colours, and lists in the Print tab when to change the filament. For printers with separate toolheads.
- The print check now leaves a model at the height it has in the project. Time and filament can differ from before for a model that floats above the bed or is sunk into it.
- Large surfaces get a plain filament, and colour mixes are kept for small details: a mix prints as thin stripes. The chat and the Print tab say when a large area is in a mix.
- Dropping a model or a picture on the start screen now says what to do instead.
- Setting up the chat is easier: the window shows how to install Claude Code, opens the sign-in for you, and sees when it is ready.
- Streaks stay on the thing you asked for: the AI can name it, and is told when streaks reached other things of the same colour.
- Linux: PaintPilot finds the Flatpak of PrusaSlicer 3.0 and uses it for STL files, mixes and the print check.
- PaintPilot is on PyPI too: to start it you only type `uvx paintpilot app`, and `uvx paintpilot@latest app` gets a newer version later.
- A project file with unexpected content now says that it is damaged and asks whether there is a copy, instead of giving a server error
  or a message from inside the program. The model you had open stays open.
- You can give an STL or OBJ on the command line: "paintpilot app model.stl". A file that cannot be opened gives one sentence instead of a
  Python traceback.

Not tested yet: a real print; *Open in PrusaSlicer* with a real window of 2.9; PrusaSlicer 2.9 on Windows and Linux; and use on a real
Windows or Linux computer. The automatic tests run on macOS, Windows and Linux.

## 0.2.0 (2026-12-30)

- Try PaintPilot without a model of your own: *Try it with a treasure chest* on the start screen opens a chest with three sentences to
  click. With Claude Code they are really painted, on your own account; without it you see recorded answers, marked as recorded. The
  example cannot be printed. It needs neither PrusaSlicer nor Claude Code.
- See PaintPilot work before you install anything: a [demo in your browser](https://waldo1001.github.io/waldo.PaintPilot/), also on a phone.
  Click a sentence and a treasure chest gets painted. It plays a recorded chat: there is no AI on the page, and it sends nothing.
- A calmer start: before a model is open there is one thing to do, and your recent projects. The side panel appears with the model.
- A missing program is explained when you need it: opening an STL without PrusaSlicer 3.0, or sending a message without Claude Code or
  without being signed in, opens a window that says what to do, with *Try again*. What you were doing is kept. *What does PaintPilot need?*
  on the start screen lists both.

Not tested yet: the demo on a real phone, Safari and Firefox, the new screens in a browser on Windows and Linux, and a Claude Code that is
really signed out. The automatic tests run on macOS, Windows and Linux. A real print, and use on
a real Windows or Linux computer, are still not tested either.

## 0.1.1 (2026-12-29)

- Windows: `PaintPilot.bat` starts PaintPilot with a double-click, and installs uv first when that is missing, after asking. Download it below, under *Assets*.

Not tested yet: the file on the computer of a real user. Windows may warn about it, because it is not signed: choose *More info*, *Run anyway*.
The rest is the same as in 0.1.0, also what was not tested there.

## 0.1.0 (2026-12-29)

First public preview.

- Paint a model by chatting, in the browser: "make the belt dark brown", or click a spot and say "this too".
- Open an STL, an OBJ or a PrusaSlicer 3.0 project. For an STL you choose the printer first.
- On Windows and Linux, *Open...* shows a file window in the page: folders, shortcuts, and a line to paste a path.
- On Windows and Linux, *Open in PrusaSlicer* saves the paint and shows how to open it there, with a button that copies the
  path and one that shows the file in its folder. A Mac shows the same when the menu of PrusaSlicer cannot be used.
- Colour mixes: name any colour, and PaintPilot finds the filament or mix that comes closest.
- Streaks that follow folds, feathers or hair, when you ask for them.
- Before and after, variations side by side, a look you can reuse for the other parts of a kit, and undo for everything.
- Print check: time, filament, tool changes, and a small colour test.
- PrusaSlicer 3.0 is found by itself on macOS and Windows, the newest one first. `paintpilot check`, and the start screen,
  say what is missing and what to do.

Not tested yet: a real print, and use on a real Windows or Linux computer. The automatic tests run there, on Windows also with the real
PrusaSlicer 3.0.0-beta1. On Linux that beta is a Flatpak only, which PaintPilot cannot use yet. There you can paint
a project that was made on another computer, but not start from an STL. An Intel Mac cannot install PaintPilot. [What was tested](https://github.com/waldo1001/waldo.PaintPilot/blob/main/docs/TESTED.md).
