"""Helping to set up Claude Code: the command that installs it, shown and never run, and a terminal window for its own sign-in.

PaintPilot takes no part in that sign-in: it starts ``claude auth login`` and reads nothing of what happens there.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import tempfile

from .chat import Claude
from .errors import PaintError

BY_HAND = 'Open a terminal, type "claude auth login" and press Enter.'
TERMINALS = (("x-terminal-emulator", "-e"), ("gnome-terminal", "--"), ("konsole", "-e"), ("xterm", "-e"))  # of Linux, the first one that is there


def install_command() -> str:
    """The command of https://code.claude.com/docs/en/setup, for the user to paste in a terminal."""
    if sys.platform == "win32":
        return "irm https://claude.ai/install.ps1 | iex"
    return "curl -fsSL https://claude.ai/install.sh | bash"


def sign_in(claude: Claude) -> None:
    """Open a terminal window that runs ``claude auth login``."""
    program = claude.find()
    if not program:
        raise PaintError("Claude Code was not found.")
    if sys.platform == "win32":
        try:
            subprocess.Popen([program, "auth", "login"], creationflags=subprocess.CREATE_NEW_CONSOLE)
        except OSError as error:
            raise PaintError(BY_HAND) from error
        return
    script = None
    try:
        script = _script(program)
        _open(script)
    except (OSError, subprocess.SubprocessError) as error:
        if script:
            shutil.rmtree(os.path.dirname(script), ignore_errors=True)
        raise PaintError(BY_HAND) from error


def _script(program: str) -> str:
    """A new terminal window does not get the variables of PaintPilot. Without CLAUDE_CONFIG_DIR the user would sign in for
    another settings folder than the chat uses."""
    lines = ["#!/bin/sh", 'rm -- "$0"']
    if "CLAUDE_CONFIG_DIR" in os.environ:
        lines.append(f"export CLAUDE_CONFIG_DIR={shlex.quote(os.environ['CLAUDE_CONFIG_DIR'])}")
    lines.append(f"exec {shlex.quote(program)} auth login")
    script = os.path.join(tempfile.mkdtemp(prefix="paintpilot-sign-in-"), "sign-in.command")  # the folder is for this user only
    try:
        with open(script, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as file:
            file.write("\n".join(lines) + "\n")
        os.chmod(script, 0o700)
    except OSError:
        shutil.rmtree(os.path.dirname(script), ignore_errors=True)  # no half a script stays behind
        raise
    return script


def _open(script: str) -> None:
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys.platform == "darwin":
        if subprocess.run(["/usr/bin/open", script], timeout=30, **quiet).returncode:
            raise OSError("no terminal")
        return
    for name, flag in TERMINALS:
        if terminal := shutil.which(name):
            subprocess.Popen([terminal, flag, script], start_new_session=True, **quiet)  # it stays when PaintPilot stops
            return
    raise OSError("no terminal")
