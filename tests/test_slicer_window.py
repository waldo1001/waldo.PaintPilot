"""Opening a project in the PrusaSlicer window, with a stand-in for PrusaSlicer."""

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
    assert answer.status_code == 400
    error = answer.json()["error"]
    assert error.startswith("The paint is saved.") and told in error and "File, Open project" in error


def test_finds_the_window_among_our_own_runs(monkeypatch):
    monkeypatch.setenv("PAINTPILOT_SLICER", PROGRAM)
    rows = f"  11 0:01.00 {PROGRAM} --datadir /x a.3mf\n  12 0:01.00 {PROGRAM} --single-instance a.3mf\n  13 1:02.50 {PROGRAM}\n"
    monkeypatch.setattr(slicer.subprocess, "run", lambda *_, **__: type("Done", (), {"stdout": rows}))
    assert slicer._window() == (13, 62.5)
