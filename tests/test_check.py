"""Finding PrusaSlicer and Claude Code, and saying what is missing. Everything here is made up: folders, programs, variables."""

import os
import plistlib
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import cube, write_project3
from starlette.testclient import TestClient

from paintpilot import chat, cli, library, slicer, web
from paintpilot.session import Session

try:
    from paintpilot import check
except ImportError:  # so that each test says for itself what is not there
    check = None

REAL_AVAILABLE = slicer.available  # the other tests say there is no PrusaSlicer; here it is looked for


@pytest.fixture
def pc(monkeypatch, tmp_path):
    """A computer with nothing on it."""
    for name in ("PAINTPILOT_SLICER", "PAINTPILOT_SLICER_DATA", "OneDrive", "XDG_CACHE_HOME", "XDG_DATA_HOME"):
        monkeypatch.delenv(name, raising=False)
    for name in ("ProgramFiles", "LOCALAPPDATA", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path / name))
    monkeypatch.setattr(slicer, "APPLICATIONS", str(tmp_path / "Applications"), raising=False)
    monkeypatch.setattr(slicer, "FLATPAK_ROOT", str(tmp_path / "var" / "flatpak"), raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(slicer, "available", REAL_AVAILABLE)
    return tmp_path


def program(path: Path, text: str = "") -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)
    return str(path)


def mac_app(folder: Path, name: str, version: str) -> str:
    contents = folder / f"{name}.app" / "Contents"
    made = program(contents / "MacOS" / "PrusaSlicer")
    (contents / "Info.plist").write_bytes(plistlib.dumps({"CFBundleVersion": version}))
    return made


def test_newest_three_wins_on_a_mac(pc, monkeypatch):
    monkeypatch.setattr(slicer.sys, "platform", "darwin")
    apps = pc / "Applications"
    mac_app(apps, "PrusaSlicer", "PrusaSlicer-2.9.8")
    mac_app(apps, "PrusaSlicer-3.0.0-beta1", "PrusaSlicer-3.0.0-beta1")
    broken = apps / "PrusaSlicer-broken.app" / "Contents"
    program(broken / "MacOS" / "PrusaSlicer")
    (broken / "Info.plist").write_text("not a plist", encoding="utf-8")
    newest = mac_app(pc / "home" / "Applications", "PrusaSlicer-3.0.0-beta2", "PrusaSlicer-3.0.0-beta2")
    assert slicer.find() == newest and slicer.available()


def test_newest_three_wins_on_windows(pc, monkeypatch):
    monkeypatch.setattr(slicer.sys, "platform", "win32")
    program(pc / "ProgramFiles" / "Prusa3D" / "PrusaSlicer-3.0.0-beta1" / "PrusaSlicer.exe")
    program(pc / "ProgramFiles" / "Prusa3D" / "PrusaSlicer-2.9.8" / "PrusaSlicer.exe")
    newest = program(pc / "USERPROFILE" / "Downloads" / "PrusaSlicer-3.0.0-beta2" / "PrusaSlicer-3.0.0-beta2" / "PrusaSlicer.exe")
    assert slicer.find() == newest and slicer.available()


BETA = "flatpak run --branch=beta com.prusa3d.PrusaSlicer"
STABLE = "flatpak run --branch=stable com.prusa3d.PrusaSlicer"


def flatpak_app(root: Path, branch: str, version: str, share: str = "metainfo", content: bytes | None = None) -> None:
    """As Flatpak keeps PrusaSlicer: an xml with the releases, newest first."""
    folder = root / "app" / "com.prusa3d.PrusaSlicer" / "x86_64" / branch / "active" / "files" / "share" / share
    folder.mkdir(parents=True, exist_ok=True)
    text = f'<component><releases>\n<release version="{version}" date="2026-01-01"/>\n<release version="1.0.0"/></releases></component>'
    (folder / "com.prusa3d.PrusaSlicer.xml").write_bytes(text.encode() if content is None else content)


@pytest.fixture
def linux(pc, monkeypatch):
    monkeypatch.setattr(slicer.sys, "platform", "linux")
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: "/usr/bin/flatpak" if name == "flatpak" else None)
    return pc / "var" / "flatpak"


def test_the_flatpak_is_found(linux):
    flatpak_app(linux, "stable", "2.9.8", "appdata")
    assert slicer.find() is None and not slicer.available()  # only PrusaSlicer 2
    flatpak_app(linux, "beta", "3.0.0")
    assert slicer.find() == BETA and slicer.available()
    flatpak_app(linux, "stable", "3.0.0", "appdata")
    assert slicer.find() == STABLE
    flatpak_app(linux, "beta", "3.1.0")
    assert slicer.find() == BETA


def test_the_flatpak_of_one_user(pc, linux, monkeypatch):
    flatpak_app(pc / "home" / ".local" / "share" / "flatpak", "beta", "3.0.0")
    assert slicer.find() == BETA
    monkeypatch.setenv("XDG_DATA_HOME", str(pc / "data"))
    assert slicer.find() is None  # the variable takes the place of ~/.local/share
    flatpak_app(pc / "data" / "flatpak", "stable", "3.0.0")
    assert slicer.find() == STABLE


def test_no_flatpak_program(linux, monkeypatch):
    flatpak_app(linux, "beta", "3.0.0")
    monkeypatch.setattr(shutil, "which", lambda *a, **k: None)
    assert slicer.find() is None and not slicer.available()
    monkeypatch.setenv("PAINTPILOT_SLICER", BETA)
    assert slicer.find() == BETA and not slicer.available()


def test_a_broken_flatpak_is_skipped(linux):
    flatpak_app(linux, "stable", "", content=b"<component><releases></releases></component>")
    flatpak_app(linux, "other", "", content=b'<release version="9.0.0"/>\xff\xfe')
    assert slicer.find() is None
    flatpak_app(linux, "beta", "3.0.0")
    assert slicer.find() == BETA


def test_versions_in_order():
    names = ["3.0.0-alpha15", "3.0.0-beta1", "3.0.0-beta10", "3.0.0-rc1", "3.0.0", "3.0.1"]
    keys = [slicer._version(f"PrusaSlicer-{name}") for name in names]
    assert keys == sorted(keys) and len(set(keys)) == len(keys)
    assert slicer._version("PrusaSlicer") is None


def test_own_path_is_never_replaced(pc, monkeypatch):
    monkeypatch.setattr(slicer.sys, "platform", "darwin")
    mac_app(pc / "Applications", "PrusaSlicer-3.0.0-beta1", "PrusaSlicer-3.0.0-beta1")
    nowhere = str(pc / "nowhere")
    monkeypatch.setenv("PAINTPILOT_SLICER", nowhere)
    assert slicer.find() == nowhere and not slicer.available()
    assert slicer.missing() == f"PAINTPILOT_SLICER says {nowhere}, but there is no program there."
    with pytest.raises(slicer.SlicerError, match="PAINTPILOT_SLICER says"):
        slicer.run([], str(pc / "out"), 5)


def test_settings_folder_per_system(pc, monkeypatch):
    for system, folder in (("darwin", pc / "home/Library/Caches/paintpilot/slicer"), ("win32", pc / "LOCALAPPDATA/PaintPilot/slicer"),
                           ("linux", pc / "home/.cache/paintpilot/slicer")):
        monkeypatch.setattr(slicer.sys, "platform", system)
        assert Path(slicer.settings_folder()) == folder
    monkeypatch.setenv("XDG_CACHE_HOME", str(pc / "cache"))
    assert Path(slicer.settings_folder()) == pc / "cache/paintpilot/slicer"
    monkeypatch.setenv("PAINTPILOT_SLICER_DATA", str(pc / "own"))
    assert slicer.settings_folder() == str(pc / "own")


def test_claude_from_its_own_installer(pc, monkeypatch):
    monkeypatch.setenv("PATH", "")
    own = program(pc / "home" / ".local" / "bin" / ("claude.exe" if os.name == "nt" else "claude"))
    assert chat.Claude().find() == own
    assert chat.Claude(str(pc / "elsewhere" / "claude")).find() is None


def test_what_is_missing(pc, monkeypatch):
    nobody = SimpleNamespace(find=lambda: None)
    for system, names in (("darwin", "dmg"), ("win32", "zip"), ("linux", "PAINTPILOT_SLICER")):
        monkeypatch.setattr(slicer.sys, "platform", system)
        rows = check.look(claude=nobody)
        assert [r["what"] for r in rows] == ["PrusaSlicer 3.0", "Claude Code", "Data folder"]
        assert [r["ok"] for r in rows] == [False, False, True]
        assert names in rows[0]["text"] and rows[0]["text"].endswith("exact mix colours and the print check.")
        assert "https://code.claude.com/docs/en/setup" in rows[1]["text"]
        assert rows[2]["text"] == str(library.FOLDER) and not list(library.FOLDER.iterdir())
    monkeypatch.setattr(slicer.sys, "platform", "linux")
    assert slicer.missing() == ("PrusaSlicer 3.0 was not found. On Linux it is a Flatpak: how to install it is in "
                                "https://github.com/waldo1001/waldo.PaintPilot#prusaslicer-30-on-linux Or set PAINTPILOT_SLICER to another PrusaSlicer 3.0 program.")
    assert [r["what"] for r in check.look(chat=False)] == ["PrusaSlicer 3.0", "Data folder"]
    (pc / "a file").write_text("", encoding="utf-8")
    monkeypatch.setattr(library, "FOLDER", pc / "a file" / "data")
    folder = check.look(chat=False)[-1]
    assert not folder["ok"] and folder["text"] == f"PaintPilot cannot write in {library.FOLDER}. Set PAINTPILOT_DATA to a folder where it can."


AUTH = """\
import sys
assert sys.argv[1:] == ["auth", "status"], sys.argv
print(open({answer!r}, encoding="utf-8").read())
"""


def signing(folder: Path) -> tuple[str, Path]:
    """Stands in for ``claude auth status``: says what is in a file."""
    answer = folder / "answer"
    script = AUTH.format(answer=str(answer))
    if os.name == "nt":
        (folder / "auth.py").write_text(script, encoding="utf-8")
        return program(folder / "claude.cmd", f'@"{sys.executable}" "{folder / "auth.py"}" %*\n'), answer
    return program(folder / "claude", f"#!{sys.executable}\n{script}"), answer


def test_signed_in_or_not(pc):
    command, answer = signing(pc)
    claude = chat.Claude(command)
    for said, ok, text in (
        ('{"loggedIn": false, "email": "a@b.c"}', False, 'Claude Code is not signed in. Start "claude" in a terminal once and follow the steps.'),
        ('{"loggedIn": true, "email": "a@b.c"}', True, "found, signed in"),
        ("rubbish a@b.c", True, "found"),
    ):
        answer.write_text(said, encoding="utf-8")
        rows = check.look(claude=claude)
        assert (rows[1]["ok"], rows[1]["text"]) == (ok, text)
        assert "a@b.c" not in str(rows)


@pytest.mark.parametrize("ok, code", [(True, 0), (False, 1)])
def test_the_command_says_it(monkeypatch, capsys, ok, code):
    rows = [{"what": "PrusaSlicer 3.0", "ok": True, "text": "there"}, {"what": "Claude Code", "ok": ok, "text": "so"}]
    monkeypatch.setattr(check, "look", lambda: rows)
    monkeypatch.setattr(sys, "argv", ["paintpilot", "check"])
    with pytest.raises(SystemExit) as end:
        cli.main()
    assert end.value.code == code
    assert capsys.readouterr().out.splitlines() == ["ok       PrusaSlicer 3.0: there", f"{'ok     ' if ok else 'missing'}  Claude Code: so"]


def test_the_page_gets_only_what_is_missing(pc, monkeypatch):
    monkeypatch.setenv("PAINTPILOT_SLICER", str(pc / "nowhere"))
    session = Session()
    session.open(write_project3(pc / "a.3mf", [cube(cells=2)]))
    with TestClient(web.build(session), base_url="http://127.0.0.1:8737") as client:
        missing = client.post("/api/check", json={}).json()["missing"]
        assert missing == [f"{slicer.missing()} It is needed for STL and OBJ files, exact mix colours and the print check."]
        assert client.get("/api/check").status_code == 405
        assert client.post("/api/check", json={}, headers={"origin": "http://example.com"}).status_code == 403


def test_check_has_rows(pc, monkeypatch):
    monkeypatch.setenv("PAINTPILOT_SLICER", str(pc / "nowhere"))
    session = Session()
    talk = chat.Chat(session, chat.Claude(str(pc / "elsewhere" / "claude")))
    with TestClient(web.build(session, talk), base_url="http://127.0.0.1:8737") as client:
        told = client.post("/api/check", json={}).json()
    assert [(r["what"], r["ok"]) for r in told["rows"]] == [("prusaslicer", False), ("claude", False), ("folder", True)]
    assert all(set(r) == {"what", "ok", "text"} | ({"state"} if r["what"] == "claude" else set()) and r["text"] for r in told["rows"])
    assert told["missing"] == [r["text"] for r in told["rows"] if not r["ok"]]


def test_no_claude_without_a_chat(pc):
    with TestClient(web.build(Session()), base_url="http://127.0.0.1:8737") as client:
        told = client.post("/api/check", json={}).json()
    assert [r["what"] for r in told["rows"]] == ["prusaslicer", "folder"]


def test_the_start_text():
    page = (web.STATIC / "index.html").read_text(encoding="utf-8")
    for text in ("<h1>PaintPilot</h1>", "Paint a 3D model for multicolour printing by saying what you want.", "Go on with", "What does PaintPilot need?",
                 "not found", "This model needs PrusaSlicer 3.0", "The chat needs Claude Code", "Still not found.",
                 ">Try again<", ">Cancel<", ">Paint by hand<",
                 "It is the AI that paints, a program by Anthropic that runs on your computer with your own account there.", "Your message is kept."):
        assert text in page, text
    assert re.search(r"PaintPilot uses it to turn <b id=\"needFile\"></b> into a project that can hold paint\. It is free\. Your own PrusaSlicer 2 can stay\.", page)


def test_a_half_copied_newer_one_does_not_hide_the_working_one(pc, monkeypatch):
    monkeypatch.setattr(slicer.sys, "platform", "darwin")
    works = mac_app(pc / "Applications", "PrusaSlicer-3.0.0-beta1", "PrusaSlicer-3.0.0-beta1")
    half = Path(mac_app(pc / "Applications", "PrusaSlicer-3.0.0-beta2", "PrusaSlicer-3.0.0-beta2"))
    half.unlink()  # the plist is there already, the program not yet
    assert slicer.find() == works and slicer.available()


CHILD = """\
import subprocess, sys
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])  # holds our output
open({number!r}, "w").write(str(child.pid))
"""


@pytest.mark.parametrize("parent_stays", [True, False])
def test_a_child_that_holds_the_output_does_not_block(pc, monkeypatch, parent_stays):
    """As claude.cmd on Windows, which starts the real program."""
    number = pc / "child"
    script = CHILD.format(number=str(number)) + ("child.wait()\n" if parent_stays else "")
    if os.name == "nt":
        (pc / "slow.py").write_text(script, encoding="utf-8")
        command = program(pc / "claude.cmd", f'@"{sys.executable}" "{pc / "slow.py"}" %*\n')
    else:
        command = program(pc / "claude", f"#!{sys.executable}\n{script}")
    monkeypatch.setattr(check, "LIMIT", 3, raising=False)
    begun = time.monotonic()
    row = check.look(claude=chat.Claude(command))[1]
    assert time.monotonic() - begun < 15
    assert (row["ok"], row["text"]) == (True, "found")
    assert number.exists()  # the child really ran
    if os.name != "nt":
        assert gone(int(number.read_text()))


def gone(process: int) -> bool:
    for _ in range(50):
        try:
            os.kill(process, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.1)
    return False


def test_a_letter_outside_the_code_page_does_not_crash(tmp_path):
    """A redirected output on Windows has the code page of the system."""
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PAINTPILOT_DATA": str(tmp_path / "Łódź"), "PAINTPILOT_SLICER": str(tmp_path / "Ł"),
           "PATH": "", "SHELL": "/bin/sh", "HOME": str(tmp_path / "home"), "USERPROFILE": str(tmp_path / "home")}
    done = subprocess.run([sys.executable, "-m", "paintpilot", "check"], env=env, capture_output=True, timeout=120)
    assert done.returncode == 1 and b"Traceback" not in done.stderr, done.stderr
    assert "Data folder" in done.stdout.decode("cp1252")
