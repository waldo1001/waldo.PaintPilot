# What was tested, and what was not

Tested with **PrusaSlicer 3.0.0-beta1**. Times are from a Mac with Apple silicon.

| What | Result |
|---|---|
| Reading and writing a project | The paint of real projects with up to 2 million triangles comes back exactly |
| Slicing painted, mixed projects | Works for XL 2T, XL+ 5T, CORE One INDX 8T, MK4S MMU3 and CORE One L MMU3 (a small cube) |
| **Printing** | **Nothing was printed yet.** Colours on the screen are PrusaSlicer's prediction |
| Opening an STL of 57 MB | 15 s |
| A whole figure of 2 million triangles painted by the AI in the look of an earlier one | 6 min, 84 steps; some stray specks were left |
| "Can you streak the coat with the dark colors" | 73 s, streaks along the folds. They also covered other clothes in the same colour. Measured later on four made-up models, everything in one colour: without saying which thing, 32% (head), 81% (feathers), 85% (housing) and 90% (rope) of the streaks are not on the thing that was asked for; with its parts at detail medium 0, 0, 0 and 29%, at fine 0, 0, 0 and 1%. How often the AI names the thing was not measured |
| Streaks without a named thing or part, on a made-up model of 2 million triangles | The first call after opening takes 49 s instead of 6 s, because the parts are looked for first, for the warning. Later calls take 6 s. The same 43 s of looking comes with named things or parts when the parts were not looked for yet |
| Recognising parts, against 28 models painted by hand, one colour per part | 74 to 81% of the paint right with 300 parts, 87 to 91% with 1000. Models with colours that do not follow the shape do worse |
| A new user on a Mac: install from GitHub, open an STL, one sentence in the chat, save, slice | Works. The sentence took 32 s on a small made-up chest |
| The recording of the demo page: three sentences on the made-up chest, model Sonnet | 19, 9 and 9 s, on the first run. Every plank, the lid, straps, rivets, lock and knob has one colour all round |
| The demo page, in headless Chrome on a Mac, 1280 and 390 pixels wide, also with touch | 3.3 s from the first click to paint and answer; no sideways scrolling; no request to another address. About 0.5 MB zipped. Served from a folder on the Mac: the published copy on GitHub Pages was not part of this test, and neither was a real phone |
| The start screen and the windows for a missing program, in headless Chrome on a Mac, 1280 and 800 pixels wide | Work, also with the keyboard. PrusaSlicer was hidden and then put back, Claude Code was a stand-in. With the real Claude Code on a Mac and an empty settings folder, it says that it is not signed in and *Open the sign-in* starts `claude auth login` in a terminal; signing in to the end was not tried, and neither was any of this on Windows or Linux. Not tried in Safari or Firefox |
| The example in the app, in headless Chrome on a Mac, 1280 and 800 pixels wide, with PrusaSlicer hidden | The chest shows 1.6 to 1.7 s after the click, also on a first start. Without Claude Code the three sentences play the recording; with the real Claude Code (Sonnet) the first one painted the chest in 17 s. Two tabs, double click, reload and the keyboard only work. Not tried in Safari or Firefox, or on Windows or Linux |
| Large surfaces in a plain filament, on a made-up medallion of 100 mm with red, yellow, blue, white and black loaded, with the real Claude Code (Sonnet) on a Mac | "Make the base disc orange", three times: no mix on the disc in 3 of 3, and no plain colour either; the AI painted nothing and asked for an orange filament instead. One small bead (80 mm2): a mix. Insisting on the mix for the disc: painted, with the warning under the answer and 8 areas (46.9%) in the *Print* tab. Sliced, the disc in the mix changes toolhead between layers. How the stripes look in plastic was not tested |
| A colour change during the print, on a made-up head of 60 mm on the XL 5T, with the real Claude Code (Sonnet) on a Mac, one conversation | "Make the lower part of the head, below the band, brown": it proposed toolhead 1, brown up to about 38 mm, and painted nothing. After "yes": brown below, cream above, the change at 39.0 mm. In the G-code of PrusaSlicer 3.0.0-beta1 there is one `M600` at 39.0 with that toolhead active, and `--export-3mf` keeps the change. One conversation says little about how well the AI proposes. The preview of PrusaSlicer was not looked at, and **no change was tried on a real printer** |
| Where PrusaSlicer puts a colour change, sliced on a cube of 20 mm | At a layer (9.6 mm): once, in the right toolhead. At 9.7 mm: at 9.8 with another toolhead active. Two changes, or a change and a pause, on one layer: one is dropped without a word. The first layer is the lowest one of the toolheads that print |
| Colour changes against the real slicer on a Mac: random layer heights, first layers, toolheads, two sizes of cube, sunk, on the bed and floating, the flat bottom in either colour, one object or two copies | 171 of 171 combinations that had a change: once, at its height, in its toolhead, and no wall of that toolhead in the wrong colour beyond two layers. The command line of PrusaSlicer puts a sunk or floating object on the bed unless told not to; PaintPilot tells it not to, because a project that is opened keeps the object where it is (read in the source of PrusaSlicer, not watched in its window) |
| Windows | The automatic tests, also with the real PrusaSlicer 3.0.0-beta1: make a project, paint, mix, save and slice. Claude Code only as a stand-in. Nobody has used it there yet |
| An Intel Mac | Cannot install it: numba 0.68 has no version for it |
| Linux | The automatic tests, and on GitHub's Ubuntu with the Flatpak of PrusaSlicer 3.0.0-beta1, installed for one user as the README says: found without a setting, make a project, paint, mix, save and slice (15 tests in 44 s). Also a model outside the home folder, and a run that was stopped for taking too long left no PrusaSlicer behind. Nobody has used it on a Linux desktop yet |
| *Open in PrusaSlicer* by hand (Windows, Linux, and a Mac without the menu way) | The page was used in headless Chrome on a Mac with the system made up. The steps were not tried with a real PrusaSlicer, and no file manager was started |

## Known limits

- *Checked* stays on the page when another program changes the file after the check, until the page refreshes or the print is checked again.
- With a colour change, the check after a message can paint a small unpainted spot in a colour that reaches across the change. The *Print* tab then says so, and saving is refused until it is repainted or undone.
- Colours that do not follow the shape, such as stripes or a camouflage pattern, have to be drawn by hand or described place by place.
- The check after a message does not notice a whole thing that was forgotten.
- More colour borders mean more printing time. Streaks on the coat of a large figure added 4 hours to 20.
- The 3.0 file format belongs to a beta. A new version of PrusaSlicer can break PaintPilot.
