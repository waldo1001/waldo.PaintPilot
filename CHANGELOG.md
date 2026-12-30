# What is new

For users. The newest version is on top; the release page shows the same text.

## Unreleased

- See PaintPilot work before you install anything: a [demo in your browser](https://waldo1001.github.io/waldo.PaintPilot/), also on a phone.
  Click a sentence and a treasure chest gets painted. It plays a recorded chat: there is no AI on the page, and it sends nothing.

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
