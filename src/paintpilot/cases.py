"""Learning cases: one file with a copy of the project, its paint steps, and the messages and marked spots of the chat.

The spots that a user marked, and the repairs after them, show what the checks do not find. ``tools/case.py`` scores the
checks against such a case. A case stays in PaintPilot's own folder: nothing is sent anywhere.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import threading
import zipfile
from datetime import datetime
from pathlib import Path

from . import __version__, library, memory
from .errors import PaintError
from .session import Session

FORMAT = 1
KEPT = ("id", "who", "text", "spots", "before", "pace", "steps", "seconds", "rounds", "state")
_ONE = threading.Lock()  # two presses at the same time must not take the same name


def folder() -> Path:
    return library.FOLDER / "cases"


def _nameless(value, project: str):
    """The same, without the folder of the project in any text: an answer can name it."""
    if isinstance(value, dict):
        return {k: _nameless(v, project) for k, v in value.items()}
    if isinstance(value, list):
        return [_nameless(v, project) for v in value]
    if not isinstance(value, str):
        return value
    folder, name = os.path.split(project)
    for spelled in (project, project.replace(os.sep, "/")):
        value = value.replace(spelled, name)
    if os.path.dirname(folder) == folder:  # the root of a disk: its name is in every path
        return value
    folders = (folder, folder.replace(os.sep, "/"))
    for gone in [f + sep for f in folders for sep in (os.sep, "/")] + list(folders):
        value = value.replace(gone, "")
    return value


def _history(source: str, project: str) -> bytes:
    """The memory of the project, without what says who made it: the folder, the conversation, pictures, doubts."""
    out = io.BytesIO()
    with zipfile.ZipFile(source) as old, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as new:
        for member in old.namelist():
            data = old.read(member)
            if member == "project.json":
                head = json.loads(data)
                head["path"] = os.path.basename(project)
                kept = [{k: m[k] for k in KEPT if k in m} for m in head["chat"]["messages"]]
                head["chat"] = {"messages": _nameless(kept, project)}
                data = json.dumps(head).encode()
            new.writestr(member, data)
    return out.getvalue()


def _free(stem: str) -> Path:
    base = f"{stem[:60]}-{datetime.now():%Y%m%d-%H%M%S}"
    number, target = 1, folder() / f"{base}.zip"
    while target.exists():
        number += 1
        target = folder() / f"{base}-{number}.zip"
    return target


def _not_busy(chat) -> None:
    if chat.busy:
        raise PaintError("Wait until PaintPilot is ready with your message.")


def ready(session: Session, chat) -> None:
    """Refuse a press that cannot go on, before anything that waits for the work that is going on."""
    session._need_project()
    with chat.lock:
        _not_busy(chat)


@contextlib.contextmanager
def _both(session: Session, chat):
    """The locks of the chat and the session, in the order of ``send``, so that no message starts meanwhile. The one of
    the chat is not held while the session's is waited for: the page reads the chat all the time."""
    while True:
        with chat.lock:
            _not_busy(chat)
            if session.lock.acquire(blocking=False):
                try:
                    yield
                finally:
                    session.lock.release()
                return
        with session.lock:  # wait here, holding nothing of the chat
            pass


def save(session: Session, chat) -> dict:
    """A new case of the open project. The project is only read."""
    ready(session, chat)
    with _ONE, _both(session, chat):
        session._need_project()
        if session.unsaved():
            raise PaintError("Save first.")
        messages = [m for m in chat.export()["messages"] if m["who"] == "you"]
        spots = sum(len(m.get("spots") or []) for m in messages)
        if not spots:
            raise PaintError("Mark at least one spot in the chat first. A learning case is measured by the spots you marked.")
        made = memory.write(session, chat)
        project = Path(session.project.path)
        history = _history(made, session.project.path)
        with zipfile.ZipFile(io.BytesIO(history)) as z:
            head = json.loads(z.read("project.json"))
        told = {
            "format": FORMAT, "paintpilot": __version__, "made": datetime.now().isoformat(timespec="seconds"),
            "name": project.name, "triangles": head["triangles"], "steps": sum(row["active"] for row in head["rows"]),
            "messages": len(messages), "spots": spots,
        }
        folder().mkdir(parents=True, exist_ok=True)
        target = _free(project.stem)
        fresh = target.with_name(f"{target.name}.{os.getpid()}.new")
        try:
            with zipfile.ZipFile(fresh, "w", zipfile.ZIP_STORED) as z:
                z.writestr("case.json", json.dumps(told))
                z.writestr("project.3mf", project.read_bytes())
                z.writestr("history.zip", history)
            os.replace(fresh, target)
        finally:
            fresh.unlink(missing_ok=True)
        return {"case": target.name, "mb": round(target.stat().st_size / 1e6, 1), "messages": len(messages), "spots": spots,
                "path": str(target)}
