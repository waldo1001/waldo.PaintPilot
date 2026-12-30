"""Setting up Claude Code (spec 0031). Claude Code and the terminal are stand-ins: nothing is installed, opened or signed in."""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import cube, write_project3
from starlette.testclient import TestClient

from paintpilot import chat, check, web
from paintpilot.errors import PaintError
from paintpilot.session import Session

try:
    from paintpilot import claude_setup
except ImportError:  # so that each test says for itself what is not there
    claude_setup = None

SECRETS = ("somebody@example.com", "kind-of-account")
BY_HAND = 'Open a terminal, type "claude auth login" and press Enter.'
TERMINALS = [("x-terminal-emulator", "-e"), ("gnome-terminal", "--"), ("konsole", "-e"), ("xterm", "-e")]


def stand_in(folder: Path, script: str) -> str:
    """A program called claude that runs ``script``."""
    folder.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        (folder / "claude.py").write_text(script, encoding="utf-8")
        program = folder / "claude.cmd"
        program.write_text(f'@"{sys.executable}" "{folder / "claude.py"}" %*\n', encoding="utf-8")
    else:
        program = folder / "claude"
        program.write_text(f"#!{sys.executable}\n{script}", encoding="utf-8")
        program.chmod(0o755)
    return str(program)


def status(tmp_path: Path) -> tuple[str, Path]:
    """``claude auth status`` says what is in a file."""
    answer = tmp_path / "answer"
    script = f'import sys\nassert sys.argv[1:] == ["auth", "status"], sys.argv\nprint(open({str(answer)!r}, encoding="utf-8").read())\n'
    return stand_in(tmp_path, script), answer


def app(command: str, tmp_path: Path | None = None) -> TestClient:
    session = Session()
    if tmp_path:
        session.open(write_project3(tmp_path / "a.3mf", [cube(cells=2)]))
    return TestClient(web.build(session, chat.Chat(session, chat.Claude(command))), base_url="http://127.0.0.1:8737")


def told(said_in: bool) -> str:
    return json.dumps({"loggedIn": said_in, "email": SECRETS[0], "subscriptionType": SECRETS[1]})


def test_states(tmp_path):
    command, answer = status(tmp_path)
    there, nowhere = chat.Claude(command), chat.Claude(str(tmp_path / "elsewhere" / "claude"))
    for claude, said, state, ok in ((nowhere, "", "missing", False), (there, told(False), "signed out", False),
                                    (there, told(True), "ready", True), (there, "rubbish", "unknown", True), (there, "{}", "unknown", True)):
        answer.write_text(said, encoding="utf-8")
        assert check.claude_state(claude) == state
        rows = check.look(claude=claude)
        assert (rows[1]["what"], rows[1]["state"], rows[1]["ok"]) == ("Claude Code", state, ok)
        assert "state" not in rows[0] and "state" not in rows[2]


@pytest.mark.parametrize("system, command", [("darwin", "curl -fsSL https://claude.ai/install.sh | bash"),
                                             ("linux", "curl -fsSL https://claude.ai/install.sh | bash"),
                                             ("win32", "irm https://claude.ai/install.ps1 | iex")])
def test_command_per_system(monkeypatch, system, command):
    monkeypatch.setattr(claude_setup.sys, "platform", system)
    assert claude_setup.install_command() == command


class Terminal:
    """In the place of ``subprocess``: keeps what was asked to start and starts nothing."""

    CREATE_NEW_CONSOLE, DEVNULL, SubprocessError = 16, subprocess.DEVNULL, subprocess.SubprocessError

    def __init__(self, fails: bool = False, code: int = 0):
        self.started, self.fails, self.code = [], fails, code

    def run(self, arguments, **how):
        self.started.append((arguments, how))
        if self.fails:
            raise OSError("cannot")
        return SimpleNamespace(returncode=self.code)

    Popen = run


@pytest.fixture
def scripts(tmp_path, monkeypatch):
    """The temporary folder of PaintPilot, for this test alone."""
    folder = tmp_path / "temporary"
    folder.mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(folder))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    return folder


ODD = "a folder with a space, a ' quote and \u00e9"


@pytest.mark.parametrize("system, found, flag", [("darwin", None, None), *(("linux", name, flag) for name, flag in TERMINALS), ("win32", None, None)])
def test_sign_in_per_system(tmp_path, monkeypatch, scripts, system, found, flag):
    program = str(tmp_path / ODD / "claude")
    terminal = Terminal()
    monkeypatch.setattr(claude_setup, "subprocess", terminal)
    monkeypatch.setattr(claude_setup.sys, "platform", system)
    monkeypatch.setattr(claude_setup.shutil, "which", lambda name: f"/usr/bin/{name}" if name == found else None)
    claude_setup.sign_in(SimpleNamespace(find=lambda: program))
    [(arguments, how)] = terminal.started
    assert not how.get("shell")
    if system == "win32":
        assert arguments == [program, "auth", "login"] and how == {"creationflags": 16}
        assert not list(scripts.iterdir())
        return
    script = Path(arguments[-1])
    assert arguments[:-1] == (["/usr/bin/open"] if system == "darwin" else [f"/usr/bin/{found}", flag])
    assert script.name == "sign-in.command" and script.parent.parent == scripts
    assert script.read_text(encoding="utf-8") == f'#!/bin/sh\nrm -- "$0"\nexec {shlex.quote(program)} auth login\n'
    if os.name != "nt":
        assert script.stat().st_mode & 0o777 == 0o700 and script.parent.stat().st_mode & 0o777 == 0o700


def test_the_same_settings_folder(tmp_path, monkeypatch, scripts):
    terminal = Terminal()
    monkeypatch.setattr(claude_setup, "subprocess", terminal)
    monkeypatch.setattr(claude_setup.sys, "platform", "darwin")
    claude = SimpleNamespace(find=lambda: "/usr/bin/claude")
    claude_setup.sign_in(claude)
    value = str(tmp_path / ODD) + " $(touch nothing)"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", value)
    claude_setup.sign_in(claude)
    without, with_it = (Path(arguments[-1]).read_text(encoding="utf-8") for arguments, _ in terminal.started)
    assert "CLAUDE_CONFIG_DIR" not in without
    assert with_it.splitlines()[2:] == [f"export CLAUDE_CONFIG_DIR={shlex.quote(value)}", "exec /usr/bin/claude auth login"]


@pytest.mark.skipif(os.name == "nt", reason="Windows starts Claude Code itself, without a script")
def test_the_script_runs_and_is_gone(tmp_path, monkeypatch, scripts):
    got = tmp_path / "got"
    program = stand_in(tmp_path / ODD, f"import json, os, sys\nopen({str(got)!r}, 'w').write(json.dumps([sys.argv[1:], os.environ.get('CLAUDE_CONFIG_DIR')]))\n")
    value = str(tmp_path / ODD / "settings")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", value)
    terminal = Terminal()
    monkeypatch.setattr(claude_setup, "subprocess", terminal)
    monkeypatch.setattr(claude_setup.sys, "platform", "darwin")
    claude_setup.sign_in(chat.Claude(program))
    script = terminal.started[0][0][-1]
    # A new terminal window does not get the variables of PaintPilot.
    subprocess.run([script], check=True, env={k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"})
    assert json.loads(got.read_text()) == [["auth", "login"], value]
    assert not os.path.exists(script)


def test_no_terminal(tmp_path, monkeypatch, scripts):
    claude = SimpleNamespace(find=lambda: str(tmp_path / "claude"))
    monkeypatch.setattr(claude_setup.shutil, "which", lambda name: None)
    for system, terminal in (("linux", Terminal()), ("darwin", Terminal(fails=True)), ("darwin", Terminal(code=1)), ("win32", Terminal(fails=True))):
        monkeypatch.setattr(claude_setup, "subprocess", terminal)
        monkeypatch.setattr(claude_setup.sys, "platform", system)
        with pytest.raises(PaintError) as error:
            claude_setup.sign_in(claude)
        assert str(error.value) == BY_HAND
        assert not list(scripts.iterdir())
    # The temporary folder cannot be written: no folder for the script, or a script that does not get in it.
    monkeypatch.setattr(claude_setup.sys, "platform", "darwin")

    def full(*_):
        raise OSError(28, "No space left on device", str(scripts))

    for target, name, value in (("tempfile", "tempdir", str(tmp_path / "not there")), ("os", "chmod", full)):
        terminal = Terminal()
        monkeypatch.setattr(claude_setup, "subprocess", terminal)
        with monkeypatch.context() as broken:
            broken.setattr(getattr(claude_setup, target), name, value)
            with pytest.raises(PaintError) as error:
                claude_setup.sign_in(claude)
        assert str(error.value) == BY_HAND
        assert not terminal.started and not list(scripts.iterdir())
    terminal = Terminal()
    monkeypatch.setattr(claude_setup, "subprocess", terminal)
    with pytest.raises(PaintError, match="^Claude Code was not found\\.$"):
        claude_setup.sign_in(SimpleNamespace(find=lambda: None))
    assert not terminal.started


def test_nothing_personal(tmp_path, monkeypatch, capsys, caplog):
    command, answer = status(tmp_path)
    monkeypatch.setattr(claude_setup, "sign_in", lambda claude: None)
    with caplog.at_level(0), app(command, tmp_path) as client:
        for said_in in (False, True):
            answer.write_text(told(said_in), encoding="utf-8")
            setup, rows = client.get("/api/setup"), client.post("/api/check", json={})
            assert setup.json() == {"state": "ready" if said_in else "signed out", "command": claude_setup.install_command(),
                                    "system": {"darwin": "mac", "win32": "windows"}.get(sys.platform, "linux")}
            pressed = client.post("/api/setup", json={"do": "sign in"})
            for text in (setup.text, rows.text, pressed.text):
                assert not any(secret in text for secret in SECRETS), text
    out = capsys.readouterr()
    assert not any(secret in out.out + out.err + caplog.text for secret in SECRETS)


def test_only_the_known_request(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(claude_setup, "sign_in", started.append)
    command = str(tmp_path / "claude")
    with app(command) as client:
        for body in ({"do": "sign out"}, {"do": "sign in", "command": "rm"}, {}, [], "sign in", {"do": ["sign in"]}):
            answer = client.post("/api/setup", json=body)
            assert answer.status_code == 400 and answer.json()["error"], body
        for content in (b"{", b"null"):
            assert client.post("/api/setup", content=content, headers={"content-type": "application/json"}).status_code == 400
        for headers in ({"origin": "http://example.com"}, {"host": "example.com"}):
            assert client.post("/api/setup", json={"do": "sign in"}, headers=headers).status_code == 403
            assert client.get("/api/setup", headers=headers).status_code == 403
        assert client.post("/api/setup", content=b'{"do": "sign in"}', headers={"content-type": "text/plain"}).status_code == 403
        assert not started
        answer = client.post("/api/setup", json={"do": "sign in"})
        assert (answer.status_code, answer.json()) == (200, {}) and [c.command for c in started] == [command]
    with TestClient(web.build(Session()), base_url="http://127.0.0.1:8737") as client:
        assert client.get("/api/setup").status_code == 404
        assert client.post("/api/setup", json={"do": "sign in"}).status_code == 404
    assert len(started) == 1


def test_the_page_has_the_steps():
    page = (web.STATIC / "index.html").read_text(encoding="utf-8")
    for text in ("Install Claude Code", ">Sign in<", ">Ready<", "You can chat now.", ">Copy<",
                 "Open Terminal, paste this and press Enter.", "Open PowerShell, paste this and press Enter.",
                 'href="https://code.claude.com/docs/en/setup"', "What does this do?", ">Open the sign-in<",
                 "A terminal window opens. Follow the steps there, and come back here.",
                 "PaintPilot cannot see whether you are signed in. If you are, press Start.",
                 "It is the AI that paints, a program by Anthropic that runs on your computer with your own account there. "
                 "Anthropic charges you for its use; PaintPilot gets none of that money and never sees your password.",
                 "Your message is kept.", "not signed in", ">Set up the chat<"):
        assert text in page, text
