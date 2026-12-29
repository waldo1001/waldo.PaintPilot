"""Opening a project in the PrusaSlicer window, with a stand-in for PrusaSlicer."""

import os
from types import SimpleNamespace

import pytest
from conftest import cube, write_project3
from starlette.testclient import TestClient

from paintpilot import slicer, web
from paintpilot.session import Session

PROGRAM = "/made/up/PrusaSlicer.app/Contents/MacOS/PrusaSlicer"


class Beta:
    """Behaves like 3.0.0-beta1: opens a project as a project only through its menu, and only when it is ready."""

    def __init__(self):
        self.open, self.used, self.work, self.took, self.refuse = False, 0.0, [], [], False

    def run(self, command, **_):
        if command[0] == "open" and not self.open:
            self.open, self.work = True, [1.5, 1.5, 1.0]
        elif command[0] == "osascript":
            if self.refuse or not self.open or self.work:
                return SimpleNamespace(returncode=1, stderr=f"execution error: {self.refuse or 'no window (9001)'}")
            self.took.append(open(command[-1], "rb").read())
            self.work = [2.0]
            return SimpleNamespace(returncode=0, stderr="")
        else:
            assert command[0] == "open", command  # --single-instance loses the colours

    def window(self):
        return (7, self.used) if self.open else None

    def sleep(self, _):
        self.used += self.work.pop(0) if self.work else 0.02


@pytest.fixture
def beta(monkeypatch):
    fake = Beta()
    monkeypatch.setenv("PAINTPILOT_SLICER", PROGRAM)
    monkeypatch.setattr(slicer, "available", lambda: True)
    monkeypatch.setattr(slicer.sys, "platform", "darwin")
    monkeypatch.setattr(slicer, "_window", fake.window)
    monkeypatch.setattr(slicer.subprocess, "run", fake.run)
    monkeypatch.setattr(slicer.time, "sleep", fake.sleep)
    return fake


@pytest.fixture
def client(tmp_path):
    session = Session()
    session.open(write_project3(tmp_path / "a b.3mf", [cube(cells=2)]))
    with TestClient(web.build(session), base_url="http://127.0.0.1:8737") as client:
        client.session = session
        yield client


def test_starts_prusaslicer_and_hands_over_the_saved_paint(client, beta):
    client.session.smart_fill(client.session.look("front"), [(500, 500)], 2)
    done = client.post("/api/slicer", json={}).json()
    assert done == {"shown": client.session.project.path, "started": True, "loading": True, "saved": True}
    assert not client.session.unsaved() and beta.took == [open(client.session.project.path, "rb").read()]


def test_uses_the_window_that_is_open_and_saves_only_when_needed(client, beta):
    beta.open = True
    done = client.post("/api/slicer", json={}).json()
    assert (done["started"], done["saved"]) == (False, False) and len(beta.took) == 1


@pytest.mark.parametrize("trouble, told", [
    ("not accepted (9003)", "did not take the file"),
    ("not in front (9002)", "Another program came to the front"),
    ("osascript is not allowed assistive access. (-1719)", "Accessibility"),
])
def test_says_so_when_the_file_did_not_arrive(client, beta, trouble, told):
    beta.open, beta.refuse = True, trouble
    client.session.smart_fill(client.session.look("front"), [(500, 500)], 2)
    answer = client.post("/api/slicer", json={})
    assert answer.status_code == 200
    done = answer.json()
    assert (done["by_hand"], done["saved"], done["system"]) == (True, True, "mac")
    assert told in done["trouble"] and done["path"] == client.session.project.path
    assert client.session.project.path not in done["trouble"] and "File, Open project" not in done["trouble"]


def test_by_hand_when_the_mac_has_no_prusaslicer(client, beta, monkeypatch):
    monkeypatch.setattr(slicer, "available", lambda: False)
    done = client.post("/api/slicer", json={}).json()
    assert (done["by_hand"], done["system"]) == (True, "mac") and "cannot be started" in done["trouble"]


@pytest.fixture
def started(monkeypatch):
    """Every program that would be started, instead of starting it. ``started.code`` is what it ends with."""

    class Started(list):
        code, missing, slow = 0, False, False

        def popen(self, command, **options):
            if self.missing:
                raise FileNotFoundError(command)
            assert not options.get("shell")
            self.append(command)
            return SimpleNamespace(wait=self.wait, kill=lambda: pytest.fail("the file manager was ended"))

        def wait(self, timeout):
            assert timeout == 10
            if self.slow:
                raise slicer.subprocess.TimeoutExpired("x", timeout)
            return self.code

    programs = Started()
    monkeypatch.setattr(slicer.subprocess, "Popen", programs.popen)
    monkeypatch.setattr(slicer.subprocess, "run", lambda command, **_: programs.append(command))
    return programs


@pytest.mark.parametrize("platform, system", [("win32", "windows"), ("linux", "linux")])
def test_by_hand_on_windows_and_linux(client, started, monkeypatch, platform, system):
    monkeypatch.setattr(slicer.sys, "platform", platform)
    path = client.session.project.path
    client.session.smart_fill(client.session.look("front"), [(500, 500)], 2)
    before = open(path, "rb").read()
    done = client.post("/api/slicer", json={}).json()
    assert done == {"by_hand": True, "path": path, "saved": True, "trouble": "", "system": system}
    assert not client.session.unsaved() and open(path, "rb").read() != before
    assert client.post("/api/slicer", json={}).json()["saved"] is False
    assert started == []


@pytest.mark.parametrize("platform", ["darwin", "win32", "linux"])
def test_shows_the_file_in_its_folder(client, started, monkeypatch, tmp_path, platform):
    client.session.open(write_project3(tmp_path / "a, b é.3mf", [cube()]))
    path = client.session.project.path
    monkeypatch.setattr(slicer.sys, "platform", platform)
    started.code = 1 if platform == "win32" else 0  # Explorer says 1 also when it worked
    answer = client.post("/api/reveal", json={"path": "/somewhere/else.3mf"})
    assert (answer.status_code, answer.json()) == (200, {})
    assert started == [{"darwin": ["open", "-R", path], "win32": f'explorer /select,"{path}"', "linux": ["xdg-open", os.path.dirname(path)]}[platform]]


def test_a_file_manager_that_stays_open_is_left_alone(started):
    started.slow = True
    slicer.reveal(os.path.join("some", "where.3mf"))
    assert len(started) == 1


@pytest.mark.parametrize("missing, code", [(True, 0), (False, 3)])
def test_no_file_manager(client, started, monkeypatch, missing, code):
    monkeypatch.setattr(slicer.sys, "platform", "linux")
    started.missing, started.code = missing, code
    answer = client.post("/api/reveal", json={})
    assert answer.status_code == 400
    assert answer.json()["error"] == f"The folder could not be opened. The file is {client.session.project.path}"


def test_nothing_to_show_without_a_project(started):
    with TestClient(web.build(Session()), base_url="http://127.0.0.1:8737") as client:
        answer = client.post("/api/reveal", json={})
    assert answer.status_code == 400 and "No project is open" in answer.json()["error"] and started == []


def test_the_colour_test_says_where_it_is(client, started, monkeypatch, tmp_path):
    made = str(tmp_path / "a b-colour-test.3mf")
    monkeypatch.setattr(web.strip, "make", lambda session: {"file": made, "blocks": []})
    monkeypatch.setattr(slicer.sys, "platform", "linux")
    done = client.post("/api/op", json={"op": "colour_test"}).json()
    assert done["opened"] is False and done["trouble"] == f"Open {made} in PrusaSlicer with File, Open project."


def test_finds_the_window_among_our_own_runs(monkeypatch):
    monkeypatch.setenv("PAINTPILOT_SLICER", PROGRAM)
    rows = f"  11 0:01.00 {PROGRAM} --datadir /x a.3mf\n  12 0:01.00 {PROGRAM} --single-instance a.3mf\n  13 1:02.50 {PROGRAM}\n"
    monkeypatch.setattr(slicer.subprocess, "run", lambda *_, **__: type("Done", (), {"stdout": rows}))
    assert slicer._window() == (13, 62.5)
