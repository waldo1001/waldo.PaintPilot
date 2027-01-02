# PaintPilot

PaintPilot lets an AI paint your multimaterial model. You say "paint the eye sockets black" or
"paint it like this picture"; Claude looks at rendered views of the model, picks spots, and paints them
with a smart fill, brush or lasso. The result is a normal PrusaSlicer project, for 3.0 or for the stable 2.9: you open it,
change what you like with PrusaSlicer's own paint tools, slice and print.

It works for every Prusa printer that can change filament, from an MMU3 to an XL, and also handles **colour mixes** (PrusaSlicer 3.0's
virtual extruders, two or three filaments in alternating layers).

![A made-up treasure chest in PaintPilot. The chat says: Make the box brown and the lid dark red. The straps and the lock are gold.](docs/images/chest.png)

*One sentence, 32 seconds. The answer also says which filaments would come closer to what was asked.*

**[See it work in your browser](https://waldo1001.github.io/waldo.PaintPilot/)**, nothing to install.

**This is a preview.** It works with **PrusaSlicer 3.0.0-beta1**, and with **PrusaSlicer 2.9** without colour mixes. It was made and used on macOS; on Windows and Linux only the automatic tests ran,
and nobody has used it there yet. It slices, but **nothing was printed with it yet**.
[What was tested](docs/TESTED.md) is honest about the rest.

## Install and start

**On Windows, the short way:** download [PaintPilot.bat](https://github.com/waldo1001/waldo.PaintPilot/releases/download/v0.2.0/PaintPilot.bat) and double-click it. It installs uv when that is missing, after asking, and starts PaintPilot. Windows may warn about a downloaded file: choose
*More info*, *Run anyway*. You still need steps 2 and 3 for the chat and for STL files.

You need Windows, Linux, or a Mac with Apple silicon (M1 or newer). On an Intel Mac it cannot be installed: a library it needs has no version for it.

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), a small program that brings Python and everything else along.
2. For the chat you need [Claude Code](https://code.claude.com/docs), with your own account at Anthropic. PaintPilot helps you to install it and sign in when you send your first message.
3. For STL files, mixes and the print check: install [PrusaSlicer 3.0.0-beta1](https://github.com/prusa3d/PrusaSlicer/releases/tag/version_3.0.0-beta1).
   On a Mac drag it to Applications; on Windows extract the zip in Downloads. Another place: set `PAINTPILOT_SLICER` to the program file.
   On Linux it is a Flatpak, see [below](#prusaslicer-30-on-linux).
   Or use the stable [PrusaSlicer 2.9](https://github.com/prusa3d/PrusaSlicer/releases): you then paint with the loaded filaments only, without mixes.
   On a Mac it is found in Applications; on Windows and Linux set `PAINTPILOT_SLICER2` to the program file, and open a project that 2.9 saved.
   This says what is missing:

   ```
   uvx --from https://github.com/waldo1001/waldo.PaintPilot/releases/download/v0.2.0/paintpilot-0.2.0-py3-none-any.whl paintpilot check
   ```

4. Start it:

```
uvx --from https://github.com/waldo1001/waldo.PaintPilot/releases/download/v0.2.0/paintpilot-0.2.0-py3-none-any.whl paintpilot app
```

Your browser opens with PaintPilot. Press *Try it with a treasure chest* first. The first start downloads about 100 MB of Python and libraries, which take about 600 MB on disk. Stop it with Ctrl+C.

For the newest code instead of the release, put `git+https://github.com/waldo1001/waldo.PaintPilot` in the place of the address (this needs git).

**To change PaintPilot itself:** clone this repository, `uv sync`, and `uv run paintpilot app`.

### PrusaSlicer 3.0 on Linux

```
flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak remote-add --user --if-not-exists flathub-beta https://dl.flathub.org/beta-repo/flathub-beta.flatpakrepo
flatpak install --user flathub-beta com.prusa3d.PrusaSlicer//beta
```

It takes about 1.5 GB. PaintPilot finds it by itself; a PrusaSlicer 2 that you have can stay.

## Use the paint tools from another AI program

The same tools are an MCP server. For Claude Code, from every folder:

```
claude mcp add --scope user paintpilot -- uvx --from https://github.com/waldo1001/waldo.PaintPilot/releases/download/v0.2.0/paintpilot-0.2.0-py3-none-any.whl paintpilot mcp
```

In a clone of this repository, [.mcp.json](.mcp.json) already describes it.

Everything runs on your computer. Pictures of the model go to Claude, as with any image in a chat.

## Paint by chatting, beside the model

Start it as above, with or without the path of a project. In a clone on a Mac you can also double-click [PaintPilot.command](PaintPilot.command). The model opens in your
browser with a chat next to it. You can open an STL, an OBJ or a PrusaSlicer project (3.0 or 2.9). Or give the file on the command line: `paintpilot app model.stl`. The chat needs
[Claude Code](https://code.claude.com/docs). When something is missing, a window says so at the moment you need it and keeps your message;
*What does PaintPilot need?* on the start screen lists it beforehand.

- *Open...* shows the open window of macOS. On Windows and Linux it shows a window in the page: click through your folders, use the shortcuts
  (Home, Downloads, your drives), or paste the path of a folder or a file and press Enter. It lists folders and STL, OBJ and 3MF files only.
- A model file has no place for colours. For `skull.stl` PaintPilot makes `skull-painted.3mf` beside it, and the paint goes there. You
  choose the printer, layer height and filament; it starts with what you used last. The STL never changes, and opening it again opens that
  project. All Prusa printers that can change filament are listed: XL, CORE One INDX, and the ones with an MMU. For another nozzle or your own
  profile, make the project in PrusaSlicer and open that. With both 3.0 and 2.9 installed you choose in the same window which one
  the project is for; a project stays what it is.
- Say what you want in your own words: "make the belt dark brown", "a bit lighter", "what would you do with the straps?".
- **Click on the model to mark a spot**, then say "this should be green too" or only "correct this". You can mark up to eight spots.
- Name any colour. PaintPilot looks up which filament or mix comes closest, with the colours PrusaSlicer itself shows, and says so when
  your filaments cannot make it. *By hand, colours* does the same without the chat.
- **Large surfaces in a plain filament**: a mix prints as alternating layers, which show as stripes on a large area. So the chat keeps mixes
  for small details, and says under its answer when a large area is in a mix.
- **More solid colours than toolheads**: a toolhead can print one colour below a height and another above it. The printer stops once and you
  change the filament. The chat proposes it when a large thing needs a colour that no toolhead has, and adds it only after you say yes. The *Print*
  tab lists what to load at the start and where it stops, and *Check the print* says whether the change is in the right toolhead. Saving is refused
  while the two colours overlap in height. For printers with separate toolheads, one change per toolhead. No change was tried on a real printer yet.
- **Do not slice a model with a colour change in the PrusaSlicer window**: PrusaSlicer 3.0 beta 1 deletes the changes there, and it would print
  in the wrong colours. Press *Make the G-code* in the *Print* tab. PaintPilot slices the saved project itself, checks the changes, and puts a
  text G-code beside the project. It never writes over a file: a taken name gets a number. Open the model in PrusaSlicer only to look at it.
- *Take this back* puts the model back as it was before that message, later changes included. Nothing is written to the file until you press *Save*.
- *Before / after* puts a line over the model that you can drag: the old paint left, the new paint right. Compare with your last
  message, an earlier one, or the file as you opened it.
- *Open in PrusaSlicer* saves the paint and opens the project in PrusaSlicer 3.0 (macOS; a 2.9 project opens in 2.9, which nobody tried with a real window yet). It uses File, Open project there, so keep your
  hands off the keyboard for two seconds. macOS asks once whether the program that started PaintPilot, such as Terminal, may do that
  (Accessibility). An older copy of the model that is open stays in its own tab: close it, and do not save from it.
  On Windows and Linux, and on a Mac when this does not work, the button saves the paint and the page shows what to do: copy the path,
  choose File, Open project in PrusaSlicer, and paste it (first press Ctrl+L on Linux, Cmd+Shift+G on a Mac). *Show in folder* shows the file. Do not
  double-click it or drag it into PrusaSlicer: this beta then loses the colour mixes. Nobody has tried these steps with a real
  PrusaSlicer on Windows or Linux yet.
- **After every message PaintPilot checks the work itself.** Small bits that were clearly missed are repaired at once. Places it is not
  sure of come as *Look at n doubtful places*: it takes you to each one, and you choose *Fix it* or *It is fine*.
- **Compare versions**: ask "show me three versions of the coat", or press *Show 3 variations*. They appear side by side and turn
  together; click the one you want. The model does not change until you pick.
- **Pictures**: drop, paste or choose a photo, a drawing or a screenshot, and say "paint the belt like this".
- **Names**: things that were painted get a name, such as belt or buckle, and appear under the chat. Click one to use it in a message.
- **Quick, Normal or Detailed**: Quick gives a fast first impression of a whole model, with rough edges. Normal is for daily changes. Detailed looks at everything up close and repairs, in up to five rounds; it takes long and uses more of your account. *Finish in detail* under a quick draft does that with the draft. When it stops at a limit, press it again to go on. The choice is remembered per project.
- **A whole first draft**: *Colour plan* proposes colours and filaments without painting. Say yes, and it paints the model.
- **The same look for a kit**: under *By hand, colours*, save the look of a finished part. Open the next part and press *Paint this model like it*.
- **My filaments**: list the spools you own, and the chat proposes only those.
- **Nothing gets lost**: the chat, the undo steps, the names and unsaved paint are there again when you open the project later. This also holds after
  a crash, up to the last few seconds. When another program changed the paint in the file, only the chat and the names come back.

The *Print* tab looks ahead: time, filament and tool changes, and how much of it goes into the wipe tower; painted details that are too
narrow for the nozzle, to remove or to widen; and a small colour test with one block per mix, because the screen only predicts a mix.
It also says when a large area is in a mix, and *Remove unused mixes* takes the mixes that nothing uses out of the list (you can also ask in the chat).

The chat can only use the paint tools, not other files or programs. Pictures of the model go to Claude.

## Paint a first model with Claude Code

1. Work on a copy, or start from an STL. In Claude Code:

   > Create a PaintPilot project from ~/Models/skull.stl as ~/Models/skull.3mf. Paint the eye
   > sockets black and leave the rest bone. Save it and check that it slices.

2. Open <http://127.0.0.1:8737/> to watch it happen. The viewer moves to the next free port when
   that one is taken; `open_project` tells Claude the address.
3. Open the saved `.3mf` in PrusaSlicer 3.0. Load the filaments that Claude listed.

Other things to ask:

- "Paint the whole model like this picture: ~/Pictures/parrot.png. Tell me which 5 filaments to load."
- "Mix toolheads 2 and 3 half and half and use it for the feather tips."
- "Bring the paint of my old project ~/old/skull.3mf (PrusaSlicer 2.x) into this one."
- "I painted the shoulders already. Carry on like that on the rest of the coat, and leave my paint alone."
- "Undo the last two steps", "the left one leaks onto the cheek, fix it".

The first time PaintPilot overwrites a project it keeps the old file next to it as
`name.before-paintpilot.3mf`. If PrusaSlicer changed the file in the meantime, saving stops and says so.
Close the project in PrusaSlicer, or reload it there, after PaintPilot has saved it.

When the painting is done, ask Claude to finish it: `find_half_painted` shows parts with a wrong side, `find_patches`
shows missed spots, and with skip it goes through all of them, and `smooth_edges` turns jagged borders into even lines.
Lines narrower than about 0.5 mm can vanish with `smooth_edges`; ask for a smaller radius to keep them.

PaintPilot finds the parts of a model itself: beads, straps, teeth, feathers. It paints them all the way round, so
colours are also right at the back. It finds holes too, such as eye sockets and nostrils, up to their rim. For a big model, ask for a second round afterwards: "check the whole model with
find_half_painted and repair what is wrong".

## Paint by hand in the viewer

`paintpilot web path/to/project.3mf`, or the viewer beside the MCP server. Choose a tool and
a colour and click. Drag turns, right drag moves, the wheel zooms, Shift and drag draws a brush
line or a lasso. *Reach* limits how far a smart fill may spread. *Follow AI* shows the view that Claude uses.
Hand strokes and AI strokes share one undo history.

## Help PaintPilot learn

When you mark spots that a check missed and have them repaired, that shows what PaintPilot does not find yet. In `paintpilot app`,
*Save a learning case* at the bottom of *By hand, colours* keeps a copy of the model, the paint steps, and your messages and marked
spots in one zip, in the folder `cases` of PaintPilot's data folder. Nothing is sent anywhere. The file holds your model: keep it to
yourself when the model is not yours to share. `uv run python tools/case.py CASE.zip` scores the checks against it.

## Good to know

- There are three kinds of paint. **Parts** (a bead, a feather) get one colour each. **Streaking**, ragged streaks
  along folds or barbs, is made when you ask for it ("streak the coat with dark colours") and left alone by the clean-up tools. **Patterns** such as camouflage follow no shape, so you have to say where they go.
- Ask Claude to `inspect` before you call a model finished: it looks at close-ups of nearly all of the visible surface.
- Smart fill follows the same rule as PrusaSlicer's: it stops at sharp edges. On organic models it
  leaks at 30 degrees; use a smaller angle, a reach limit, or the lasso.
- On-screen colours of mixes are the ones PrusaSlicer shows (an estimate when it is not installed). Plastic can look different. Print a small test piece before you rely on one.
- PrusaSlicer 3.0 cannot open 2.x projects. `import_v2_paint` copies the paint when the mesh is the same.
- In a PrusaSlicer 2.9 project there are no colour mixes and no colour changes during the print: 2.9 cannot mix, and PaintPilot only writes changes into 3.0 projects.
- The 3.0 file format belongs to a beta and can change. Run `uv run pytest -m slicer` after an update.

## How it is built

| File | Does |
|---|---|
| [codec.py](src/paintpilot/codec.py) | paint strings to split trees and back |
| [project3.py](src/paintpilot/project3.py), [project2.py](src/paintpilot/project2.py) | 3.0 reader and writer, 2.x reader and writer |
| [projects.py](src/paintpilot/projects.py) | which of the two a file is |
| [kernels.py](src/paintpilot/kernels.py), [paint.py](src/paintpilot/paint.py), [mesh.py](src/paintpilot/mesh.py) | fills, brush, lasso, triangle splitting |
| [parts.py](src/paintpilot/parts.py), [parttools.py](src/paintpilot/parttools.py) | finding parts, painting by part |
| [hollows.py](src/paintpilot/hollows.py) | finding holes |
| [raised.py](src/paintpilot/raised.py) | finding raised details, such as barnacles and buttons |
| [links.py](src/paintpilot/links.py), [tour.py](src/paintpilot/tour.py) | parts that run on into each other; close-ups that cover the whole model |
| [grain.py](src/paintpilot/grain.py) | making streaks along the relief |
| [streaks.py](src/paintpilot/streaks.py) | recognising deliberate streaks, so tools leave them alone |
| [score.py](tools/score.py) | measuring part recognition against painted models |
| [view.py](src/paintpilot/view.py) | pictures and picking, on the CPU |
| [session.py](src/paintpilot/session.py) | all operations, undo, save |
| [mcp_server.py](src/paintpilot/mcp_server.py), [web.py](src/paintpilot/web.py) | the two front ends |
| [chat.py](src/paintpilot/chat.py), [views_of_spots.py](src/paintpilot/views_of_spots.py) | the chat beside the model, and what the agent sees of a marked spot |
| [leftovers.py](src/paintpilot/leftovers.py), [aftercare.py](src/paintpilot/aftercare.py) | the check after a message, variations, names |
| [memory.py](src/paintpilot/memory.py), [library.py](src/paintpilot/library.py) | what is kept per project; your filaments and looks |
| [cases.py](src/paintpilot/cases.py), [case.py](tools/case.py) | learning cases, and the scores of the checks against them |
| [example.py](src/paintpilot/example.py), [site](site/index.html) | the treasure chest made by code, and the demo page that plays a recorded chat on it |
| [packing.py](src/paintpilot/packing.py), [scene.js](src/paintpilot/static/scene.js) | the paint as bytes, and how the page draws them |
| [folders.py](src/paintpilot/folders.py) | what the file window of the page shows |
| [printers.py](src/paintpilot/printers.py) | the printers PrusaSlicer knows, and the choice for a new project |
| [strip.py](src/paintpilot/strip.py) | the colour test |
| [mixing.py](src/paintpilot/mixing.py) | which mix comes closest to a colour, asked from PrusaSlicer |
| [slicer.py](src/paintpilot/slicer.py) | PrusaSlicer 3.0 and 2.9 on the command line, each with its own settings folder |
| [check.py](src/paintpilot/check.py) | what is installed, what is missing and what to do about it |

PaintPilot keeps its own data in `~/Library/Application Support/PaintPilot` on macOS; `PAINTPILOT_DATA` names another folder.

## Licence and helping out

[MIT](LICENSE). PaintPilot contains no PrusaSlicer code, and is not made or approved by Prusa Research or Anthropic.
The viewer includes [three.js](https://threejs.org/) (MIT).

Bug reports and ideas are welcome as [issues](https://github.com/waldo1001/waldo.PaintPilot/issues). [CONTRIBUTING.md](CONTRIBUTING.md) says how a
change gets in, and [AGENTS.md](AGENTS.md) is where an agent starts.
