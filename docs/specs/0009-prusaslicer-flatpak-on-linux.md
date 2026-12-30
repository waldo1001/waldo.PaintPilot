---
issue: 9
title: PaintPilot works with the Flatpak of PrusaSlicer 3.0 on Linux
status: built
approved: 2026-12-30, by waldo in the chat with Claude, who asked "Approve spec 0009?": "Approve"
depends: []
---

# 0009 PaintPilot works with the Flatpak of PrusaSlicer 3.0 on Linux

## 1. Why

On Linux PrusaSlicer 3.0 comes only as a Flatpak, and PaintPilot does not find it. So a Linux user cannot start from an STL, sees no exact colours of mixes and has no print
check. Afterwards PaintPilot finds the Flatpak by itself and uses it like the program on a Mac or on Windows.

## 2. Scope

**In:** finding the Flatpak, for one user or for the whole computer; running it without a window; the text when it is missing; the README; a Linux job in the PrusaSlicer workflow.
**Out:** installing the Flatpak; opening its window from PaintPilot (*Open in PrusaSlicer* keeps showing the steps by hand); filling in the printer that was last chosen in its
window; AppImage or packages of a distribution, which `PAINTPILOT_SLICER` covers.

## 3. Safety

- Change or delete a file? No. It writes where it writes now: the output, and PaintPilot's own settings folder.
- Network or address? No. PrusaSlicer gets no network in these runs (`--unshare=network`).
- New reach? PaintPilot starts `flatpak`. Each run may use the folders of its own files besides the home folder, which the Flatpak may read anyway. Nothing is changed for good:
  no `flatpak override`.
- Dependency? No.
- Stored format? No.

## 4. Verified

Tried on 2026-12-30 on GitHub's Ubuntu, x86_64: [run 1](https://github.com/waldo1001/waldo.PaintPilot/actions/runs/52773812238), [run 2](https://github.com/waldo1001/waldo.PaintPilot/actions/runs/52775063721).

| Fact | Evidence |
|---|---|
| `flatpak install flathub-beta com.prusa3d.PrusaSlicer//beta` gives 3.0.0-beta1. It needs the remotes `flathub` and `flathub-beta`, and takes 334 MB plus 1.1 GB for the GNOME runtime | Run 1 |
| It works without a window: `flatpak run --branch=beta com.prusa3d.PrusaSlicer --datadir D in.stl ... --export-3mf -o out.3mf`, about 2 s | Run 1 |
| It sees the home folder, `/media` and `/run/media`, not `/tmp` or `/srv`: there it says `No such file` and ends with 1. `--filesystem=<folder>` solves it | Both runs |
| With `--die-with-parent --unshare=network` and only the folders of the files shared, all 15 tests of `test_slicer.py`, `test_printers.py` and `test_mixing.py` pass, in 60 s | Run 2 |
| Spaces, accents and a comma in names work. A folder outside home with a `:` in its name does not, also when it is shared: Flatpak reads `:` as the start of a mode | Run 2 |
| Killing `flatpak run` leaves PrusaSlicer running, unless `--die-with-parent` is given | Run 2 |
| The files are in `/var/lib/flatpak/app/com.prusa3d.PrusaSlicer/<arch>/<branch>/active/files`. An xml in `share/metainfo` or `share/appdata` there starts its releases with `<release version="3.0.0" ...>` for `beta` and `2.9.8` for `stable` | Run 2 |
| That version does not tell a beta from the final 3.0.0; the branch does | Run 2 |
| A branch that is not there: `error: app/com.prusa3d.PrusaSlicer/x86_64/stable not installed`, ends with 1 | Run 2 |
| Lines with `dconf` on stderr are harmless | Run 1 |
| On Linux nothing is looked up now, and the text says that the Flatpak does not work | `_installed`, `missing` in `src/paintpilot/slicer.py` |
| All runs go through `run`; `find` and `available` are the only questions others ask, apart from the window on a Mac | `check.py`, `mixing.py`, `printers.py`, `web.py` |

## 5. Contract

**`slicer.py`.** `FLATPAK = "com.prusa3d.PrusaSlicer"`. The *program* of a Flatpak is the text `flatpak run --branch=<branch> com.prusa3d.PrusaSlicer`; `_is_flatpak(program: str) -> bool` is true when
it starts with `flatpak run `.

`_flatpaks() -> list[tuple[tuple, str]]`: version key and program.

- Nothing when `shutil.which("flatpak")` finds nothing.
- Looks in `<root>/app/com.prusa3d.PrusaSlicer/*/*/active/files/share/{metainfo,appdata}/*.xml`. The roots: `$XDG_DATA_HOME/flatpak`, or `~/.local/share/flatpak` when that is not set, and `/var/lib/flatpak`
  (a module constant `FLATPAK_ROOT`, so that a test can move it).
- The first `<release` with a `version="X.Y.Z"` counts, read with a regular expression. A file that cannot be read or has none is skipped.
- Key: `(X, Y, Z, 3, 0)` for the branch `stable`, `(X, Y, Z, 1, 0)` for any other branch. So at the same version `stable` wins, and a higher version always wins.

`_installed()`: on Linux what `_flatpaks()` gives with version 3; the check with `_may_run` is not for these. Its docstring loses the sentence about Linux.

`available()`: for a Flatpak program: `flatpak` is on the PATH. Else as now. `PAINTPILOT_SLICER` still wins, and may also hold such a Flatpak text.

`run()`: for a Flatpak program the command is a list, without a shell:
`["flatpak", "run", "--branch=<branch>", "--die-with-parent", "--unshare=network", "--filesystem=<folder>"..., "com.prusa3d.PrusaSlicer", "--datadir", settings, *arguments, "-o", output]`.

- `output`, `settings`, and every argument that does not start with `-` and ends in `.stl`, `.obj` or `.3mf` (any case) become absolute with `os.path.abspath`.
- The folders: the settings folder, and the folder of each of those files; each once, sorted. A folder that is the home folder or inside it is left out, because the Flatpak sees it already.
- A folder that is left and has a `:` in it: `SlicerError('The Flatpak of PrusaSlicer cannot open files in <folder>, because of the ":" in the name. Move the file to your home folder.')`, and nothing is started.
- In the error text, lines with `dconf` are left out, on every system.

`missing()` on Linux: `PrusaSlicer 3.0 was not found. On Linux it is a Flatpak: how to install it is in https://github.com/waldo1001/waldo.PaintPilot#prusaslicer-30-on-linux Or set PAINTPILOT_SLICER to another PrusaSlicer 3.0 program.`

`show()` stays: `ByHand("")` on Linux.

**`README.md`.** The two sentences "On Linux this does not work yet ..." become `On Linux it is a Flatpak, see [below](#prusaslicer-30-on-linux).` Under *Install and start*, after the
numbered steps, a heading `### PrusaSlicer 3.0 on Linux` with:

```
flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak remote-add --user --if-not-exists flathub-beta https://dl.flathub.org/beta-repo/flathub-beta.flatpakrepo
flatpak install --user flathub-beta com.prusa3d.PrusaSlicer//beta
```

and `It takes about 1.5 GB. PaintPilot finds it by itself; a PrusaSlicer 2 that you have can stay.`

**`.github/workflows/slicer.yml`.** A second job `flatpak` on `ubuntu-latest`, 45 minutes at most, with the same checkout and uv steps as `real`: install `flatpak` with apt; the three commands of the README
with `-y --noninteractive` on the last; `uv sync --locked`; the step that asserts `slicer.available()`, which here also prints the program; the same three test files. No `PAINTPILOT_SLICER` is set.

**`docs/TESTED.md`**: the Linux row says what this job showed, and that nobody has used it on a Linux desktop. **`CHANGELOG.md`**: `- Linux: PaintPilot finds the Flatpak of PrusaSlicer 3.0 and uses it for STL files, mixes and the print check.`

## 6. Acceptance criteria

1. Given Linux with the beta Flatpak, when he opens an STL, then a project is made, without any setting.
2. Given only PrusaSlicer 2.9 as a Flatpak, then the page says that 3.0 was not found and links to the README.
3. Given 3.0.0 on the branches `beta` and `stable`, then `stable` is used.
4. Given a model in `/srv/models`, then it works, and only that folder and the temporary folder are shared.
5. Given a model in `/srv/a:b`, then he reads why it cannot be opened and what to do.
6. Given a run that takes too long, when PaintPilot stops it, then PrusaSlicer is gone too.
7. Given a Mac or Windows, then nothing is different.

## 7. Tests

In `tests/test_check.py`, with the fixture `pc`, a made-up Flatpak folder and `shutil.which` replaced:

- `test_the_flatpak_is_found`: `beta` with 3.0.0 and `stable` with 2.9.8 gives the program with `--branch=beta`; `stable` at 3.0.0 wins from `beta` at 3.0.0; `beta` at 3.1.0 wins from both.
- `test_the_flatpak_of_one_user`: only under `$XDG_DATA_HOME`; it is found.
- `test_no_flatpak_program`: the folders are there, `flatpak` is not; `find()` is None.
- `test_a_broken_flatpak_is_skipped`: an xml without a release, and one with bytes that are no text.
- `test_what_is_missing`: also the literal address on Linux.

In `tests/test_slicer_flatpak.py`, new, with `subprocess.run` replaced by one that writes the output file:

- `test_only_the_used_folders`: a model outside home, settings inside home; the exact command.
- `test_a_relative_model`: it becomes absolute, its folder is shared.
- `test_a_colon_in_the_folder`: the literal error; nothing was started. The same folder inside home works.
- `test_the_error_has_no_dconf`: such a line in stderr; it is not in the text.

**Named mutation:** `--filesystem` is not passed: `test_only_the_used_folders` fails, and the `flatpak` job too.

## 8. Smoke

The workflow *PrusaSlicer* on the pull request: all three systems green, with no test skipped in the Linux job. Report how long it took.

## 9. Decisions

Proposed by Claude, approved with the spec:

- Folders are shared per run, not with `flatpak override`, so that nothing on the user's computer changes for good.
- The runs get no network: they do not need it.
- The README installs it for one user (`--user`), so that no administrator is needed. The tries used an installation for the whole computer.
- D2 stays: PrusaSlicer is only started as a separate program.

**Untried:** a real Linux desktop; an installation with `--user`, which the new job tries; ARM computers; a home folder that is a link, as on Fedora Silverblue.

## 10. Left for the maintainer

None. Somebody with a Linux desktop who tries it is welcome; the label `help wanted` on the issue asks for that.

## 11. Built

As written, with these notes.

- Section 4 was checked again on 623c968, after #48, #55, #56 and #57, and still holds. The README had one line "On Linux this does not work yet ...", which is replaced.
- The *PrusaSlicer* workflow on the branch was green on all three systems ([run](https://github.com/waldo1001/waldo.PaintPilot/actions/runs/52802025674)). The Linux job took 1 min 58 s: it found
  `flatpak run --branch=beta com.prusa3d.PrusaSlicer`, and all 15 tests passed in 44 s, none skipped. Without `--filesystem` it failed
  ([run](https://github.com/waldo1001/waldo.PaintPilot/actions/runs/52802128594)).
- With the real Flatpak ([run](https://github.com/waldo1001/waldo.PaintPilot/actions/runs/52802138215), a throwaway branch): an STL in `/srv/models` became a project without a setting; `/srv/a:b` gave the text of
  section 5 and nothing was started for it; a run stopped after 3 s left no PrusaSlicer behind, and the same without `--die-with-parent` did; with only 2.9.8 installed nothing was found,
  and with 2.9.8 and the beta the beta was chosen.
- Inside the contract: the command is built from the words of the program text, so that a `PAINTPILOT_SLICER` without `--branch` works too; the `:` is looked for after the drive, which only Windows has;
  the program is `flatpak` by name, as section 5 gives it.
- A link to a folder inside home that points outside it (`~/models` to `/mnt/disk/models`) counts as inside home and is not shared. Untried with a real Flatpak.
- Not tested: a real Linux desktop, ARM, a home folder that is a link, a 3.0.0 `stable` Flatpak (none exists yet; criterion 3 is covered by the tests), the page in a browser on Linux, and the README link on GitHub.
