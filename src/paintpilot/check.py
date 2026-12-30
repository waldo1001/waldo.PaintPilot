"""What PaintPilot needs, what is there, and what to do about the rest. It only looks: nothing is installed or changed."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import tempfile

from . import library, slicer
from .chat import Claude

LIMIT = 20  # seconds for Claude Code to say whether it is signed in


def look(chat: bool = True, claude: Claude | None = None) -> list[dict]:
    """One row per thing: what it is, whether it is fine, and a sentence for the user. Without a chat, Claude Code is not needed."""
    rows = [_slicer()]
    if chat:
        rows.append(_claude(claude or Claude()))
    rows.append(_folder())
    return rows


def _row(what: str, ok: bool, text: str) -> dict:
    return {"what": what, "ok": ok, "text": text}


def claude_state(claude: Claude | None = None) -> str:
    """"missing", "signed out", "ready", or "unknown" when the status cannot be read."""
    claude = claude or Claude()
    program = claude.find()
    if not program:
        return "missing"
    # What it answers holds the e-mail address of the account: only loggedIn is read, nothing is passed on.
    try:
        told = json.loads(_auth_status(program))
    except (OSError, subprocess.SubprocessError, ValueError):
        return "unknown"
    signed_in = told.get("loggedIn") if isinstance(told, dict) else None
    return "ready" if signed_in is True else "signed out" if signed_in is False else "unknown"


def _slicer() -> dict:
    if slicer.available():
        return _row("PrusaSlicer 3.0", True, slicer.find())
    return _row("PrusaSlicer 3.0", False, slicer.missing() + " It is needed for STL and OBJ files, exact mix colours and the print check.")


def _claude(claude: Claude) -> dict:
    state = claude_state(claude)
    if state == "missing":
        row = _row("Claude Code", False, "Claude Code was not found. It is needed for the chat. Install it from "
                   'https://code.claude.com/docs/en/setup and start "claude" once to sign in.')
    elif state == "signed out":
        row = _row("Claude Code", False, 'Claude Code is not signed in. Start "claude" in a terminal once and follow the steps.')
    else:
        row = _row("Claude Code", True, "found, signed in" if state == "ready" else "found")
    return {**row, "state": state}


def _auth_status(program: str) -> str:
    """What ``claude auth status`` says. It can be a .cmd file or a script that starts another program, which then holds
    the output too: so the output goes to a file and not to a pipe, and after the limit everything it started is ended."""
    around = {**os.environ, "PATH": os.path.dirname(program) + os.pathsep + os.environ.get("PATH", "")}
    with tempfile.TemporaryFile() as answer:
        process = subprocess.Popen([program, "auth", "status"], stdin=subprocess.DEVNULL, stdout=answer, stderr=subprocess.DEVNULL,
                                   env=around, start_new_session=True)  # a group of its own, so that it can be ended as one
        try:
            process.wait(LIMIT)
        finally:
            _end(process)
        answer.seek(0)
        return answer.read().decode("utf-8", "replace")


def _end(process: subprocess.Popen) -> None:
    Claude.stop(process)
    if os.name == "posix":
        try:
            os.killpg(process.pid, signal.SIGKILL)  # what it started and left behind
        except OSError:
            pass  # nothing left
    process.wait(5)


def _folder() -> dict:
    try:
        library.FOLDER.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=library.FOLDER) as f:
            f.write(b"ok")
    except OSError:
        return _row("Data folder", False, f"PaintPilot cannot write in {library.FOLDER}. Set PAINTPILOT_DATA to a folder where it can.")
    return _row("Data folder", True, str(library.FOLDER))
