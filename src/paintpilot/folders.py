"""What the file window of the page shows: folders and model files, names and sizes only."""

from __future__ import annotations

import getpass
import os
import stat
import sys

from .errors import PaintError

KINDS = (".stl", ".obj", ".3mf")
MOST = 1000  # folders, and as many files; a list longer than this helps nobody


def look(path: str | None = None) -> dict:
    """The folder, or the model file, that ``path`` names. Nothing means the home folder; a relative path starts there."""
    home = os.path.expanduser("~")
    path = path or ""
    if sys.platform == "win32" or not os.path.exists(os.path.join(home, os.path.expanduser(path))):  # elsewhere a name may end in a space
        path = _pasted(path)
    full = os.path.abspath(os.path.join(home, os.path.expanduser(path)))
    try:
        if not stat.S_ISDIR(os.stat(full).st_mode):
            if os.path.splitext(full)[1].lower() not in KINDS:
                raise PaintError("Choose an STL, an OBJ or a PrusaSlicer 3.0 project (3MF).")
            return {"file": full}
        with os.scandir(full) as inside:
            entries = list(inside)
    except PaintError:
        raise
    except PermissionError as error:
        raise PaintError(f"{full} cannot be opened: no permission.") from error
    except (FileNotFoundError, NotADirectoryError, ValueError) as error:
        raise PaintError(f"{full} does not exist") from error
    folders, files = [], []
    for entry in entries:
        try:
            if entry.name.startswith(".") or _hidden(entry):
                continue
            entry.name.encode()  # a name that is no text cannot be sent to the page
            if entry.is_dir():
                folders.append({"name": entry.name, "path": entry.path})
            elif entry.is_file() and os.path.splitext(entry.name)[1].lower() in KINDS:
                files.append({"name": entry.name, "path": entry.path, "size": entry.stat().st_size})
        except (OSError, UnicodeError):
            continue
    for rows in (folders, files):
        rows.sort(key=lambda row: (row["name"].casefold(), row["name"]))
    up = os.path.dirname(full)
    return {"folder": full, "up": None if up == full else up, "folders": folders[:MOST], "files": files[:MOST],
            "more": len(folders) > MOST or len(files) > MOST, "places": _places(home)}


def _pasted(path: str) -> str:
    """Without the spaces and quotes that come along when a path is pasted."""
    path = path.strip()
    if len(path) > 1 and path[0] == path[-1] and path[0] in "\"'":  # Windows: "Copy as path"
        path = path[1:-1].strip()
    return path


def _hidden(entry: os.DirEntry) -> bool:
    if sys.platform != "win32":
        return False
    return bool(getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_HIDDEN)


def _places(home: str) -> list[dict]:
    """Shortcuts to where models usually are, and to other disks."""
    wanted = [("Home", home), *((name, os.path.join(home, name)) for name in ("Downloads", "Documents", "Desktop"))]
    if sys.platform == "win32" and (cloud := os.environ.get("OneDrive")):
        wanted += [(f"OneDrive {name}", os.path.join(cloud, name)) for name in ("Desktop", "Documents")]
    places = [{"name": name, "path": path} for name, path in wanted if os.path.isdir(path)]
    if sys.platform == "win32":
        places += [{"name": drive, "path": drive} for drive in os.listdrives()]
    elif sys.platform == "linux":
        for path in (os.path.join("/media", _user()), "/mnt"):
            try:
                if os.listdir(path):
                    places.append({"name": path, "path": path})
            except OSError:
                pass
    return places


def _user() -> str:
    try:
        return getpass.getuser()
    except (OSError, KeyError, ImportError):
        return os.path.basename(os.path.expanduser("~"))
