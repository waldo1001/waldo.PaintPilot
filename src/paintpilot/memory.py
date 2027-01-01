"""Remembers the chat, the undo steps and unsaved paint of every project, so that closing the app loses nothing.

One zip per project in the user's own folder: a JSON part and plain number arrays. The steps are only used again
when the paint in the project is exactly what it was at the last save; otherwise only the chat and the names come back.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import zipfile
import zlib
from pathlib import Path

import numpy as np

from . import library
from .paint import Change
from .session import Operation, Session

FOLDER = library.FOLDER / "projects"
KEEP = 30  # projects
FORMAT = 1


def place(path: str) -> Path:
    path = os.path.abspath(path)
    return FOLDER / f"{Path(path).stem[:60]}-{hashlib.sha1(path.encode()).hexdigest()[:10]}.zip"


def digest(states: np.ndarray, trees: dict[int, np.ndarray]) -> str:
    """The same for the same paint, whatever way it came about."""
    h = hashlib.sha1(states.astype("<i2").tobytes())
    for i in sorted(trees):
        h.update(np.int64(i).tobytes() + trees[i].astype("<i2").tobytes())
    return h.hexdigest()


class _Pack:
    """Changes in five flat arrays."""

    def __init__(self):
        self.parts = {k: [] for k in ("triangles", "states", "roots", "lengths", "tokens")}
        self.sizes: list[list[int]] = []

    def add(self, change: Change) -> None:
        roots = np.array(list(change.trees), np.int32)
        self.parts["triangles"].append(change.triangles.astype(np.int32))
        self.parts["states"].append(change.states.astype(np.int16))
        self.parts["roots"].append(roots)
        self.parts["lengths"].append(np.array([len(t) for t in change.trees.values()], np.int32))
        self.parts["tokens"] += [t.astype(np.int16) for t in change.trees.values()]
        self.sizes.append([len(change.triangles), len(roots), sum(len(t) for t in change.trees.values())])

    def arrays(self) -> dict[str, bytes]:
        kinds = {"triangles": "<i4", "states": "<i2", "roots": "<i4", "lengths": "<i4", "tokens": "<i2"}
        return {k: (np.concatenate(v).astype(kinds[k]) if v else np.empty(0, kinds[k])).tobytes() for k, v in self.parts.items()}

    @staticmethod
    def read(files, sizes) -> list[Change]:
        t, s, r, l, k = (np.frombuffer(files(n), d) for n, d in (("triangles", "<i4"), ("states", "<i2"), ("roots", "<i4"), ("lengths", "<i4"), ("tokens", "<i2")))
        out, a, b, c = [], 0, 0, 0
        for triangles, roots, tokens in sizes:
            ends = np.cumsum(l[b : b + roots])[:-1] if roots else []
            pieces = np.split(k[c : c + tokens].astype(np.int16), ends) if roots else []
            out.append(Change(t[a : a + triangles].astype(np.int64), s[a : a + triangles].astype(np.int16),
                              {int(i): p.copy() for i, p in zip(r[b : b + roots], pieces)}))
            a, b, c = a + triangles, b + roots, c + tokens
        return out


def write(session: Session, chat=None) -> str | None:
    """Keep the state of the open project."""
    with session.lock:
        if session.project is None:
            return None
        path = session.project.path
        done, undone = list(session.done), list(session.undone)
        pack, rows = _Pack(), []
        for o, active in [(o, True) for o in done] + [(o, False) for o in undone]:
            steps = o.inverse if active else o.redo
            rows.append({"number": o.number, "text": o.text, "color": o.color, "area": o.area, "active": active, "steps": len(steps), "palette": o.palette})
            for change in steps:
                pack.add(change)
        head = {
            "format": FORMAT, "path": path, "triangles": len(session.paint.states), "operations": session.operations, "rows": rows,
            "saved_at": session.saved_at, "saved_paint": session.saved_paint, "names": session.names, "first": session.first,
            "colors": session.palette.colors, "mixes": session.palette.mixes, "later": session.palette.later,
            "settings_changed": session.settings_changed,
            "unsaved": session.unsaved(),
        }
        if head["unsaved"]:  # only then does the project file not hold the paint of now
            painted = np.flatnonzero(session.paint.states != 0)
            pack.add(Change(painted, session.paint.states[painted], dict(session.paint.trees)))
        head["sizes"] = pack.sizes
    if chat is not None:
        head["chat"] = chat.export()
    target = place(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fresh = target.with_suffix(f".{os.getpid()}.new")
    with zipfile.ZipFile(fresh, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        z.writestr("project.json", json.dumps(head))
        for name, data in pack.arrays().items():
            z.writestr(name, data)
    os.replace(fresh, target)
    for old in sorted(target.parent.glob("*.zip"), key=lambda f: -f.stat().st_mtime)[KEEP:]:
        old.unlink(missing_ok=True)
    return str(target)


def recall(session: Session, chat=None, found: Path | None = None) -> dict:
    """Bring back what is known of the project that was just opened. With ``found`` that zip is read."""
    if found is None:
        found = place(session.project.path)
    if not found.exists():
        return {"remembered": False}
    try:
        with zipfile.ZipFile(found) as z, session.lock:
            head = json.loads(z.read("project.json"))
            if head["format"] != FORMAT or head["triangles"] != len(session.paint.states):
                return {"remembered": False}
            same = head["saved_paint"] == session.saved_paint
            changes = _Pack.read(z.read, head["sizes"]) if same else []
            done, undone = [], []
            for row in head["rows"] if same else []:
                steps, changes = changes[: row["steps"]], changes[row["steps"] :]
                one = Operation(row["number"], row["text"], row["color"], steps if row["active"] else [], row["area"], palette=row.get("palette"))
                if not row["active"]:
                    one.redo = steps
                (done if row["active"] else undone).append(one)
            names, operations, saved_at, first, unsaved, colors, mixes, settings = (
                head[k] for k in ("names", "operations", "saved_at", "first", "unsaved", "colors", "mixes", "settings_changed"))
            unsaved_paint = changes[0] if same and unsaved else None
            # Everything could be read; only now the session changes.
            session.names = names
            if same:
                session.done, session.undone, session.operations = done, undone, operations
                session.saved_at, session.first = saved_at, first
                if unsaved_paint is not None:
                    session.paint.states[:] = 0
                    session.paint.trees.clear()
                    session.paint.apply(unsaved_paint)
                    session.paint._changed()
                    session.palette.colors, session.palette.mixes, session.settings_changed = colors, mixes, settings
                    session.palette.later = head.get("later", [])  # a memory from before 0063 has none
                session.as_opened = session.moment()
                session._frames_stale()
                session.version += 1
    except (OSError, ValueError, KeyError, IndexError, TypeError, zlib.error, zipfile.BadZipFile):
        return {"remembered": False}
    if chat is not None and head.get("chat"):
        chat.restore(head["chat"], same)
    return {"remembered": True, "steps": same, "unsaved": same and head["unsaved"]}


class Keeper:
    """Writes the memory shortly after something changed, in the background."""

    def __init__(self, session: Session, chat):
        self.session, self.chat = session, chat
        self.kept = self.seen = None
        self.since = 0.0
        self.busy = threading.Lock()
        self.ended = threading.Event()

    def _now(self):
        return self.session.opened, self.session.version, self.chat.version

    def start(self) -> None:
        self.kept = self._now()
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self) -> None:
        while not self.ended.wait(1):
            now = self._now()
            if now != self.seen:
                self.since = self.since if self.seen != self.kept and self.seen else time.monotonic()
                self.seen = now
                quiet = False
            else:
                quiet = True
            # When it is quiet for a second, and during long work every 20 seconds.
            if now != self.kept and (quiet or time.monotonic() - self.since > 20):
                self.keep()
                self.since = time.monotonic()

    def keep(self) -> None:
        with self.busy:
            now = self._now()
            try:
                write(self.session, self.chat)
            except OSError:
                pass  # a full disk must not stop the painting
            self.kept = now

    def open(self, path: str) -> dict:
        """Keep what is open, then open another project with everything known of it."""
        if self.session.project is not None and self._now() != self.kept:
            self.keep()
        with self.busy:
            out = self.session.open(path)
            out.update(recall(self.session, self.chat))
            self.kept = self._now()
            return out

    def end(self) -> None:
        self.ended.set()
        if self._now() != self.kept:
            self.keep()
