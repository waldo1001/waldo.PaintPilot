"""PrusaSlicer on the command line: make a project from a mesh, and slice as a check.

Runs without a window and with its own settings folder, so it never touches the user's settings
or a PrusaSlicer window that is open.

Two programs are known, by generation: 3 is PrusaSlicer 3.0, 2 is the stable 2.9, which has no colour mixes. A project
is always handled by the program of its own kind. 2.9 is only looked for on a Mac; elsewhere PAINTPILOT_SLICER2 names it.
"""

from __future__ import annotations

import contextlib
import glob
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile
from collections.abc import Iterable
from pathlib import Path

APPLICATIONS = "/Applications"
PAGE = "https://github.com/prusa3d/PrusaSlicer/releases/tag/version_3.0.0-beta1"
PAGE2 = "https://github.com/prusa3d/PrusaSlicer/releases/tag/version_2.9.8"
NAMES = {3: "3.0", 2: "2.9"}
STAGES = {"alpha": 0, "beta": 1, "rc": 2, None: 3}
WORK = 0.8  # processor seconds in the window that mean it is loading; idle it uses about 0.03 a second
XL5 = "Prusa XL 5T 0.4, 0.4, 0.4, 0.4, 0.4"
FLATPAK = "com.prusa3d.PrusaSlicer"
FLATPAK_ROOT = "/var/lib/flatpak"  # the installation for the whole computer
HOW_ON_LINUX = "https://github.com/waldo1001/waldo.PaintPilot#prusaslicer-30-on-linux"


class SlicerError(RuntimeError):
    pass


class ByHand(SlicerError):
    """PrusaSlicer has to be used by hand. The text says what went wrong, and is empty when nothing did."""


def _version(text: str) -> tuple | None:
    """PrusaSlicer-3.0.0-beta1 becomes a key that sorts: an alpha before a beta, a release candidate before the release."""
    found = re.match(r"PrusaSlicer-(\d+)\.(\d+)\.(\d+)(?:-(alpha|beta|rc)(\d*))?", text)
    if not found:
        return None
    major, minor, patch, stage, number = found.groups()
    return int(major), int(minor), int(patch), STAGES[stage], int(number or 0)


def _mac_apps() -> list[tuple[str, str]]:
    """The version text and the program of every PrusaSlicer app."""
    out = []
    for folder in (APPLICATIONS, str(Path.home() / "Applications")):
        for app in glob.glob(os.path.join(glob.escape(folder), "PrusaSlicer*.app")):
            try:
                with open(os.path.join(app, "Contents", "Info.plist"), "rb") as f:
                    version = str(plistlib.load(f)["CFBundleVersion"])
            except Exception:  # a broken app is not the one we want; plistlib raises many kinds of errors
                continue
            out.append((version, os.path.join(app, "Contents", "MacOS", "PrusaSlicer")))
    return out


def _windows_folders() -> list[tuple[str, str]]:
    """The version text and the program of every extracted zip, also one folder deeper, as "Extract all" leaves it."""
    out = []
    for variable, inside in (("ProgramFiles", ""), ("ProgramFiles", "Prusa3D"), ("LOCALAPPDATA", "Programs"), ("USERPROFILE", "Downloads"),
                             ("USERPROFILE", "Desktop"), ("OneDrive", "Desktop"), ("USERPROFILE", "")):
        base = os.environ.get(variable)
        if not base:
            continue
        folder = glob.escape(os.path.join(base, inside) if inside else base)
        for deeper in ((), ("PrusaSlicer-3*",)):
            for program in glob.glob(os.path.join(folder, "PrusaSlicer-3*", *deeper, "PrusaSlicer.exe")):
                out.append((os.path.basename(os.path.dirname(program)), program))
    return out


def _is_flatpak(program: str) -> bool:
    return program.startswith("flatpak run ")


def _flatpaks() -> list[tuple[tuple, str]]:
    """Version key and program of every PrusaSlicer that Flatpak has, for one user or for the whole computer.

    The version of a beta does not say that it is one, the branch does: at the same version ``stable`` wins.
    """
    if not shutil.which("flatpak"):
        return []
    out = []
    own = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    for root in (os.path.join(own, "flatpak"), FLATPAK_ROOT):
        files = os.path.join(glob.escape(os.path.join(root, "app", FLATPAK)), "*", "*", "active", "files", "share")
        for kind in ("metainfo", "appdata"):
            for xml in glob.glob(os.path.join(files, kind, "*.xml")):
                try:
                    with open(xml, encoding="utf-8") as f:
                        release = re.search(r'<release\b[^>]*?\bversion="(\d+)\.(\d+)\.(\d+)"', f.read())
                except (OSError, UnicodeError):
                    continue
                if release:
                    branch = Path(xml).parts[-6]
                    key = (*map(int, release.groups()), 3 if branch == "stable" else 1, 0)
                    out.append((key, f"flatpak run --branch={branch} {FLATPAK}"))
    return out


def _may_run(program: str) -> bool:
    return os.path.isfile(program) and os.access(program, os.X_OK)


def _installed() -> list[tuple[tuple, str]]:
    """Every PrusaSlicer 3 on this computer: version key and program."""
    if sys.platform == "linux":
        return [(key, program) for key, program in _flatpaks() if key[0] == 3]
    found = _mac_apps() if sys.platform == "darwin" else _windows_folders() if sys.platform == "win32" else []
    return [(key, program) for text, program in found if (key := _version(text)) and key[0] == 3 and _may_run(program)]


def find() -> str | None:
    """The program to use, looked up every time, so that one installed meanwhile is found."""
    if own := os.environ.get("PAINTPILOT_SLICER"):
        return own
    return max(_installed(), default=(None, None))[1]


def _cache(name: str) -> str:
    if sys.platform == "darwin":
        return str(Path.home() / "Library" / "Caches" / "paintpilot" / name)
    if sys.platform == "win32":
        return str(Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "PaintPilot" / name)
    return str(Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "paintpilot" / name)


def settings_folder() -> str:
    """Our own settings folder for PrusaSlicer, never the user's."""
    return os.environ.get("PAINTPILOT_SLICER_DATA") or _cache("slicer")


def _can_run(program: str | None) -> bool:
    if program and _is_flatpak(program):
        return bool(shutil.which("flatpak"))
    return bool(program) and _may_run(program)


def available() -> bool:
    return _can_run(find())


# PrusaSlicer 2.9, the stable one, beside 3.0. Each function has the name of the one for 3.0 with a 2 behind it.

def find2() -> str | None:
    """The program of PrusaSlicer 2.9. It is only looked for on a Mac; elsewhere PAINTPILOT_SLICER2 names it."""
    if own := os.environ.get("PAINTPILOT_SLICER2"):
        return own
    found = _mac_apps() if sys.platform == "darwin" else []
    return max(((key, program) for text, program in found if (key := _version(text)) and key[:2] == (2, 9) and _may_run(program)), default=(None, None))[1]


def settings_folder2() -> str:
    """Our own settings folder for PrusaSlicer 2.9, apart from the one for 3.0."""
    return os.environ.get("PAINTPILOT_SLICER2_DATA") or _cache("slicer2")


def available2() -> bool:
    return _can_run(find2())


def missing2() -> str:
    if own := os.environ.get("PAINTPILOT_SLICER2"):
        return f"PAINTPILOT_SLICER2 says {own}, but there is no program there."
    if sys.platform == "darwin":
        return f"PrusaSlicer 2.9 was not found. Get the dmg from {PAGE2} and drag it to Applications."
    return "PrusaSlicer 2.9 is only looked for on a Mac for now. Set PAINTPILOT_SLICER2 to the program of PrusaSlicer 2.9."


def has(generation: int) -> bool:
    return available() if generation == 3 else available2()


def why_not(generation: int) -> str:
    return missing() if generation == 3 else missing2()


def generation_of(project: str) -> int:
    """3 for a PrusaSlicer 3.0 project, 2 for a 2.x project."""
    from . import projects

    return projects.generation(project) or 3


def missing() -> str:
    """What to do when it is not available."""
    if own := os.environ.get("PAINTPILOT_SLICER"):
        return f"PAINTPILOT_SLICER says {own}, but there is no program there."
    if sys.platform == "darwin":
        return f"PrusaSlicer 3.0 was not found. Get the dmg from {PAGE} and drag it to Applications."
    if sys.platform == "win32":
        return f"PrusaSlicer 3.0 was not found. Get the zip from {PAGE} and extract it in Downloads, or set PAINTPILOT_SLICER to PrusaSlicer.exe."
    return f"PrusaSlicer 3.0 was not found. On Linux it is a Flatpak: how to install it is in {HOW_ON_LINUX} Or set PAINTPILOT_SLICER to another PrusaSlicer 3.0 program."


def _in_flatpak(program: str, settings: str, arguments: list[str], output: str, flag: str = "-o") -> list[str]:
    """The command for a Flatpak. It sees the home folder only, so it gets the folders of the files of this run, and no network."""
    settings, output = os.path.abspath(settings), os.path.abspath(output)
    is_file = [not a.startswith("-") and a.lower().endswith((".stl", ".obj", ".3mf")) for a in arguments]
    arguments = [os.path.abspath(a) if file else a for a, file in zip(arguments, is_file)]
    files = [a for a, file in zip(arguments, is_file) if file]
    home = Path(os.path.abspath(Path.home()))
    folders = sorted({f for f in (settings, *map(os.path.dirname, (*files, output))) if not Path(f).is_relative_to(home)})
    for folder in folders:
        if ":" in os.path.splitdrive(folder)[1]:  # Flatpak reads it as the start of a mode; a drive is not one
            raise SlicerError(f'The Flatpak of PrusaSlicer cannot open files in {folder}, because of the ":" in the name. Move the file to your home folder.')
    *start, app = program.split()
    shared = [f"--filesystem={folder}" for folder in folders]
    return [*start, "--die-with-parent", "--unshare=network", *shared, app, "--datadir", settings, *arguments, flag, output]


def _seed2(program: str, settings: str) -> None:
    """Give PrusaSlicer 2.9 a settings folder of our own with every Prusa printer switched on.

    Unlike 3.0 it knows no printer until one is chosen in its first-run window, and that choice lives in the settings
    folder. The profiles are the ones that come inside the program.
    """
    source = Path(program).parents[1] / "Resources" / "profiles" / "PrusaResearch.ini"  # where a Mac app has them
    target = Path(settings) / "vendor" / "PrusaResearch.ini"
    if not source.is_file():
        if target.is_file():
            return
        raise SlicerError(f"The printer profiles of PrusaSlicer 2.9 were not found at {source}. Making a project for 2.9 only works with the Mac app for now.")
    # Which profiles our copy was made from. An update of the app can bring a file that is older than our copy.
    stamp, told = Path(settings) / "paintpilot-profiles.txt", f"{source.stat().st_size} {source.stat().st_mtime_ns}"
    if target.is_file() and stamp.is_file() and stamp.read_text(encoding="utf-8") == told:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    text = source.read_text(encoding="utf-8", errors="replace")
    rows = []
    for model in re.finditer(r"^\[printer_model:([^\]]+)\]\n(.*?)(?=^\[|\Z)", text, re.M | re.S):
        variants = re.search(r"^variants\s*=\s*(.*)$", model.group(2), re.M)
        if variants:
            rows.append(f"model:{model.group(1)} = {variants.group(1).strip()}")
    (Path(settings) / "PrusaSlicer.ini").write_text("[vendor:PrusaResearch]\n" + "\n".join(rows) + "\n", encoding="utf-8")
    shutil.copyfile(source, target)
    stamp.write_text(told, encoding="utf-8")


def run(arguments: list[str], output: str, timeout: float, generation: int = 3, flag: str = "-o") -> str:
    """Run PrusaSlicer without a window. ``output`` is the file it has to leave behind, named to it with ``flag``."""
    if not has(generation):
        raise SlicerError(why_not(generation))
    program, settings = (find(), settings_folder()) if generation == 3 else (find2(), settings_folder2())
    if _is_flatpak(program):
        command = _in_flatpak(program, settings, arguments, output, flag) if flag != "-o" else _in_flatpak(program, settings, arguments, output)
    else:
        command = [program, "--datadir", settings, *arguments, flag, output]
    os.makedirs(settings, exist_ok=True)
    # Only a question about profiles needs them; a project has its settings inside, so slicing works without.
    if generation == 2 and any(a.startswith("--query-") or a in ("--printer-profile", "--save") for a in arguments):
        _seed2(program, settings)
    if os.path.exists(output):
        os.unlink(output)
    done = subprocess.run(
        command,
        capture_output=True, encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL,
    )
    log = done.stdout + done.stderr
    # 2.9 answers a question about its profiles with an error code, also when the answer is there
    asked = generation == 2 and any(a.startswith("--query-") for a in arguments)
    if (done.returncode and not asked) or not os.path.exists(output):
        lines = [l for l in log.splitlines() if "[info]" not in l and "bed" not in l.lower() and "dconf" not in l]
        raise SlicerError("PrusaSlicer failed: " + " | ".join(lines[-6:]))
    return log


def _give_name(temporary: str, name: str) -> None:
    """Give the file its name, and never that of a file that is there: then FileExistsError."""
    try:
        os.link(temporary, name)
        return
    except FileExistsError:
        raise
    except OSError:
        pass  # no hard links here, as on exFAT and some shared folders
    if sys.platform == "win32":
        os.rename(temporary, name)  # on Windows this never replaces
        return
    open(name, "xb").close()  # takes the name, or says it is taken
    try:
        os.replace(temporary, name)  # over our own empty file
    except OSError:
        os.unlink(name)
        raise


def put_new(source: str, folder: str, names: Iterable[str]) -> str:
    """Copy a file to the first of ``names``, all in ``folder``, that nothing has. Gives that name, or FileExistsError
    when all are taken. Nothing is ever replaced."""
    temporary = os.path.join(folder, f".paintpilot-{uuid.uuid4().hex}.part")
    try:
        with open(source, "rb") as whole, open(temporary, "xb") as part:  # so a broken off run leaves no half file
            shutil.copyfileobj(whole, part, 1 << 20)
        for name in names:
            try:
                _give_name(temporary, name)
                return name
            except FileExistsError:
                pass
        raise FileExistsError
    finally:
        with contextlib.suppress(OSError):
            os.unlink(temporary)


def _window(program: str | None = None) -> tuple[int, float] | None:
    """Process number and used processor seconds of an open PrusaSlicer window: of 3.0, or of the program given.
    Our own runs have arguments."""
    program = program or find()
    if not program:
        return None
    rows = subprocess.run(["ps", "-axww", "-o", "pid=,time=,command="], capture_output=True, text=True).stdout.splitlines()
    for row in rows:
        number, used, command = row.split(None, 2)
        if command == program or (command.startswith(program + " ") and "--datadir" not in command and "--single-instance" not in command):
            seconds = 0.0
            for part in used.replace("-", ":").split(":"):
                seconds = seconds * 60 + float(part)
            return int(number), seconds
    return None


def _ready(seconds: float = 60) -> bool:
    """Wait until a window that was just started has finished its start: it works hard at first, then falls quiet."""
    end, last, quiet = time.monotonic() + seconds, 0.0, 0
    while time.monotonic() < end:
        time.sleep(1)
        now = _window()
        quiet = quiet + 1 if now and now[1] > 1 and now[1] - last < 0.15 else 0
        last = now[1] if now else 0.0
        if quiet == 3:
            return True
    return False


# File, Open project: menus by position, because their names follow the language. Every key press first checks that
# PrusaSlicer is still in front, so that nothing is typed into another program.
OPEN_PROJECT = """
on inFront()
	tell application "System Events" to return frontmost of process "PrusaSlicer"
end inFront
on run {thePath}
	tell application "System Events" to tell process "PrusaSlicer"
		set frontmost to true
		delay 0.3
		set openNow to count of windows
		click menu item 2 of menu 1 of menu bar item 3 of menu bar 1
		repeat 50 times
			delay 0.1
			if (count of windows) > openNow then exit repeat
		end repeat
		if (count of windows) is openNow then error "no open window" number 9001
		set panel to window 1
		if not my inFront() then error "not in front" number 9002
		keystroke "g" using {command down, shift down}
		repeat 30 times
			delay 0.1
			if exists text field 1 of sheet 1 of panel then exit repeat
		end repeat
		set value of text field 1 of sheet 1 of panel to thePath
		delay 0.4
		if not my inFront() then error "not in front" number 9002
		key code 36
		repeat 30 times
			delay 0.1
			if (count of sheets of panel) is 0 then exit repeat
		end repeat
		delay 0.3
		if not my inFront() then error "not in front" number 9002
		key code 36
		repeat 30 times
			delay 0.1
			if (count of windows) is openNow then return "opened"
		end repeat
		error "not accepted" number 9003
	end tell
end run
"""


def _open_by_menu(project: str) -> bool:
    """Open a project in the window that is there. True when it is seen loading; a tiny model does too little for that."""
    before = _window()
    done = subprocess.run(["osascript", "-e", OPEN_PROJECT, project], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    if done.returncode:
        told = done.stderr.strip()
        if any(code in told for code in ("(-1719)", "(-25211)", "(-1743)", "(1002)", "assistive")):
            raise SlicerError("macOS does not let PaintPilot use the menu of PrusaSlicer. Allow the program that started PaintPilot, such as "
                              "Terminal, under System Settings, Privacy & Security, Accessibility.")
        if "(9002)" in told:
            raise SlicerError("Another program came to the front while the file was being opened. Close the open window in PrusaSlicer and try again.")
        raise SlicerError(f"PrusaSlicer did not take the file ({told[-120:]}).")
    for _ in range(8):
        time.sleep(1)
        now = _window()
        if before and now and now[0] == before[0] and now[1] - before[1] > WORK:
            return True
    return False


def show(project: str) -> dict:
    """Open a project in the PrusaSlicer window, and start PrusaSlicer first when needed.

    The beta ignores a file that macOS hands to it and a file given at the start. Through --single-instance it takes
    only the shape and the paint numbers: filament colours and mixes are gone, so everything is printed wrong. Only its
    own menu opens a project as a project.
    """
    if sys.platform != "darwin":
        raise ByHand("")
    if generation_of(project) == 2:  # the stable program takes a file that macOS hands to it, as a project
        if not available2():
            raise ByHand("PrusaSlicer 2.9 cannot be started from here.")
        started = _window(find2()) is None
        try:
            subprocess.run(["open", "-a", find2().split("/Contents/")[0], project], check=True, timeout=30, capture_output=True)
        except subprocess.SubprocessError as error:
            raise ByHand("PrusaSlicer 2.9 did not take the file.") from error
        return {"shown": project, "started": started, "loading": True}
    if not available():
        raise ByHand("PrusaSlicer 3.0 cannot be started from here.")
    started = _window() is None
    if started:
        subprocess.run(["open", "-a", find().split("/Contents/")[0]], check=True, timeout=30)
        if not _ready():
            raise ByHand("PrusaSlicer did not get ready.")
    try:
        loading = _open_by_menu(project)
    except SlicerError as error:
        raise ByHand(str(error)) from error
    except subprocess.TimeoutExpired as error:
        raise ByHand("PrusaSlicer did not answer.") from error
    return {"shown": project, "started": started, "loading": loading}


def reveal(path: str) -> None:
    """Show a file in the file manager of the system. On Linux its folder, because file managers differ."""
    program = None
    if sys.platform == "darwin":
        command = ["open", "-R", path]
    elif sys.platform == "win32":
        # One string: as a list Python quotes the whole argument, which Explorer does not read. A path holds no quote.
        command = f'explorer /select,"{path}"'
        program = os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", "explorer.exe")  # not one from this folder
    else:
        command = ["xdg-open", os.path.dirname(path)]
    failed = f"The folder could not be opened. The file is {path}"
    try:
        shown = subprocess.Popen(command, executable=program, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        code = shown.wait(10)
    except subprocess.TimeoutExpired:
        return  # a file manager that stays open
    except OSError as error:
        raise SlicerError(failed) from error
    if code and sys.platform != "win32":  # Explorer ends with 1 also when it worked
        raise SlicerError(failed)


def create_project(
    mesh: str, output: str, printer: str = XL5, print_profile: str = "0.20mm",
    tool_profile: str = "0.20mm SPEED @XL 0.4", material: str = "Generic PLA@XL 0.4", scale: float = 1.0,
) -> None:
    arguments = [mesh, "--printer-profile", printer, "--print-profile", print_profile,
                 "--tool-print-profile", tool_profile, "--material-profile", material, "--export-3mf"]
    if scale != 1.0:
        arguments += ["--scale", str(scale)]
    run(arguments, output, 600)


def _with_purge_volumes(lines: list[str]) -> list[str]:
    """Fill in how much is purged at every change of toolhead, when the settings come without it.

    For some printers 2.9 saves one 0 where a value for every pair of toolheads belongs, and then crashes on the first
    colour change while it slices. PrusaSlicer's own window fills it in the same way: the purge volume of the printer,
    times the share of the filament that comes in, and nothing for a toolhead after itself.
    """
    told = {key: value for key, _, value in (line.partition(" = ") for line in lines)}
    tools = len(told.get("nozzle_diameter", "").split(","))
    if tools < 2 or len(told.get("wiping_volumes_matrix", "").split(",")) == tools * tools:
        return lines
    try:
        volume = float(told.get("multimaterial_purging", "140"))
        shares = [float(v.strip().rstrip("%")) / 100 for v in told.get("filament_purge_multiplier", "").split(",") if v.strip()] or [1.0]
    except ValueError:
        volume, shares = 140.0, [1.0]
    shares = (shares + [shares[-1]] * tools)[:tools]
    row = "wiping_volumes_matrix = " + ",".join(f"{0 if a == b else volume * shares[b]:g}" for a in range(tools) for b in range(tools))
    return [line for line in lines if not line.startswith("wiping_volumes_matrix = ")] + [row]


def create_project2(mesh: str, output: str, printer: str, print_profile: str, material: str, scale: float = 1.0) -> None:
    """A project for PrusaSlicer 2.9. On the command line 2.9 writes the model without the printer settings, so those are
    asked separately and put into the file: that is what makes it a project."""
    with tempfile.TemporaryDirectory() as folder:
        settings, bare = os.path.join(folder, "settings.ini"), os.path.join(folder, "bare.3mf")
        run(["--printer-profile", printer, "--print-profile", print_profile, "--material-profile", material], settings, 120, 2, "--save")
        with open(settings, encoding="utf-8") as f:
            lines = _with_purge_volumes([line.rstrip("\n") for line in f if line.strip()])
        corners = [tuple(float(v) for v in corner.split("x")) for line in lines if line.startswith("bed_shape = ")
                   for corner in line.split(" = ", 1)[1].split(",") if "x" in corner]
        arguments = [mesh, "--export-3mf"]
        if corners:
            xs, ys = [c[0] for c in corners], [c[1] for c in corners]
            arguments += ["--center", f"{(min(xs) + max(xs)) / 2:g},{(min(ys) + max(ys)) / 2:g}"]
        if scale != 1.0:
            arguments += ["--scale", str(scale)]
        run(arguments, bare, 600, 2)
        text = "\n".join("; " + (line[2:] if line.startswith("# ") else line) for line in lines) + "\n"
        with zipfile.ZipFile(bare, "a", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("Metadata/Slic3r_PE.config", text)
        if os.path.lexists(output):
            raise SlicerError(f"{output} exists already.")
        shutil.move(bare, output)


def _slice(project: str, target: str, as_placed: bool = False) -> None:
    """G-code of a project with its objects where the file has them, as PrusaSlicer's window slices it: the command line
    would otherwise put a floating or sunk object on the bed, and the heights would be others.

    With ``as_placed`` it is never put on the bed: a colour change stays at its height, and so it would come at another
    place of the model."""
    arguments = [project, "--binary-gcode=0", "--export-gcode"]
    own = () if generation_of(project) == 3 else (2,)  # a 2.x project is sliced by PrusaSlicer 2.9
    try:
        run([*arguments, "--no-ensure-on-bed"], target, 3600, *own)
    except SlicerError as error:
        if as_placed or "outside of the print volume" not in str(error):
            raise
        run(arguments, target, 3600, *own)  # everything is under the bed; this sliced before, and there is nothing to change at


class _ColourChanges:
    """The colour changes of a G-code, one per M600: toolhead and colour from the line before, and which toolhead was active."""

    def __init__(self):
        self.found: list[dict] = []
        self.z, self.tool, self.told = None, 0, None

    def read(self, line: str) -> None:
        if line.startswith(";Z:"):
            self.z = float(line[3:])
        elif found := re.match(r"T(\d+)\b", line):
            self.tool = int(found[1])
        elif found := re.match(r";COLOR_CHANGE,T(\d+),(#[0-9a-fA-F]{6})", line):
            self.told = int(found[1]) + 1, found[2].upper()
        elif re.match(r"M600\b", line) and self.told:
            self.found.append({"toolhead": self.told[0], "z": self.z, "color": self.told[1], "active": self.tool + 1})
            self.told = None


def print_report(project: str, keep: str | None = None, as_placed: bool = False) -> dict:
    """Slice in the background; time, filament per toolhead, and what of it goes into the wipe tower.
    With ``keep`` the G-code is moved there. A kept G-code, and one with ``as_placed``, has the object where the file has it."""
    with tempfile.TemporaryDirectory() as folder:
        target = os.path.join(folder, "check.gcode")
        _slice(project, target, as_placed or bool(keep))
        tool, tower = 0, False
        changes, used, wasted = {}, {}, {}
        told: dict[str, str] = {}
        swaps = _ColourChanges()
        with open(target, encoding="utf-8", errors="replace") as lines:
            for line in lines:
                line = line.lstrip(" ")  # the CORE One INDX indents its tool changes
                swaps.read(line)
                first = line[:1]
                if first == "G":
                    if line[1] == "1" and (found := re.search(r" E(-?[\d.]+)", line.split(";", 1)[0])):
                        length = float(found.group(1))
                        used[tool] = used.get(tool, 0.0) + length
                        if tower:
                            wasted[tool] = wasted.get(tool, 0.0) + length
                elif first == "T" and (found := re.match(r"T(\d+)\b", line)):
                    if int(found.group(1)) != tool:
                        tool = int(found.group(1))
                        changes[tool] = changes.get(tool, 0) + 1
                elif first == ";":
                    if line.startswith(";TYPE:"):
                        tower = "wipe tower" in line.lower() or "prime tower" in line.lower()
                    elif line.startswith(("; filament used [g]", "; filament cost", "; estimated printing time (normal")):
                        key, _, value = line[2:].partition("=")
                        told[key.strip()] = value.strip()
        grams = [float(v) for v in told.get("filament used [g]", "").split(",") if v.strip()]
        cost = [float(v) for v in told.get("filament cost", "").split(",") if v.strip()]
        rows = []
        for i, weight in enumerate(grams):
            share = max(wasted.get(i, 0.0), 0.0) / used[i] if used.get(i, 0) > 0 else 0.0
            rows.append({"toolhead": i + 1, "grams": weight, "tower_grams": round(weight * min(share, 1.0), 1), "changes": changes.get(i, 0)})
        if keep:
            shutil.move(target, keep)
        return {"time": next((v for k, v in told.items() if k.startswith("estimated")), "?"), "toolheads": rows,
                "grams": round(sum(grams), 1), "tower_grams": round(sum(r["tower_grams"] for r in rows), 1),
                "changes": sum(changes.values()), "cost": round(sum(cost), 2) if cost else None, "changes_of_colour": swaps.found}


def slice_check(project: str, gcode: str | None = None, as_placed: bool = False) -> dict:
    """Slice and report which toolheads the G-code really uses, by changes and filament.
    With ``gcode`` the G-code is also written there, as a new file. Such a G-code, and one with ``as_placed``, has the
    object where the file has it."""
    taken = f"{gcode} exists already. Give another name: slice_check never writes over a file."
    if gcode and os.path.lexists(gcode):
        raise SlicerError(taken)
    with tempfile.TemporaryDirectory() as folder:
        target = os.path.join(folder, "check.gcode")
        _slice(project, target, as_placed or bool(gcode))
        changes: dict[int, int] = {}
        summary = {}
        swaps = _ColourChanges()
        with open(target, encoding="utf-8", errors="replace") as lines:
            for line in lines:
                line = line.lstrip(" ")
                swaps.read(line)
                if line[:1] == "T" and (found := re.match(r"T(\d+)\b", line)):
                    tool = int(found.group(1)) + 1
                    changes[tool] = changes.get(tool, 0) + 1
                elif line.startswith("; filament used [g]") or line.startswith("; estimated printing time (normal"):
                    key, _, value = line[2:].partition("=")
                    summary[key.strip()] = value.strip()
        if gcode:
            try:
                put_new(target, os.path.dirname(gcode), [gcode])
            except FileExistsError:  # it came during the slicing
                raise SlicerError(taken) from None
        return {"tool_changes": dict(sorted(changes.items())), **summary, "changes_of_colour": swaps.found, "gcode": gcode}
