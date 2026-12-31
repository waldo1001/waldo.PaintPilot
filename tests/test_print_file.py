"""PaintPilot makes the print file when a toolhead changes colour (spec 0080)."""

import errno
import os
import sys
import threading
import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from test_color_changes import GCODE, change_at, custom, make, settings, two_colours

from paintpilot import slicer, web
from paintpilot.session import Session

WRONG = GCODE.replace(";Z:9.4", ";Z:9.6")


def slicing(monkeypatch, gcode=GCODE, during=lambda: None) -> list:
    """A stand-in for PrusaSlicer. ``during`` happens while it slices. Gives the runs."""
    runs = []

    def run(arguments, output, timeout):
        runs.append(arguments)
        Path(output).write_text(gcode, encoding="utf-8", newline="\n")
        during()

    monkeypatch.setattr(slicer, "run", run)
    return runs


def saved(tmp_path) -> Session:
    """A saved project with a colour change, alone in its folder."""
    folder = tmp_path / "models"
    folder.mkdir()
    session = make(folder)
    two_colours(session)
    session.save()
    return session


def page(session) -> TestClient:
    return TestClient(web.build(session), base_url="http://127.0.0.1:8737")


def done(client) -> dict:
    for _ in range(500):
        state = client.get("/api/print").json()
        if not state["busy"]:
            return state
        time.sleep(0.02)
    raise AssertionError("the slicing did not end")


def press(client) -> dict:
    """*Make the G-code*, and what the page then gets."""
    answer = client.post("/api/print", json={"keep": True})
    assert answer.status_code == 200, answer.json()
    return done(client)


def files(session) -> dict:
    """Every file beside the project, the hidden ones too."""
    return {p.name: p.read_bytes() for p in Path(session.project.path).parent.iterdir()}


def test_the_file_is_beside_the_project(tmp_path, monkeypatch):
    session = saved(tmp_path)
    before = files(session)
    slicing(monkeypatch)
    state = press(page(session))
    target = Path(session.project.path).with_suffix(".gcode")
    assert state["error"] is None and state["result"]["file"] == str(target) and state["old"] is False
    assert files(session) == {**before, "model.gcode": GCODE.encode()}


def no_links(*_, **__):
    raise OSError(errno.ENOTSUP, "no hard links here")


@pytest.mark.parametrize("links", ["links", "no links"])
def test_an_existing_file_stays(tmp_path, monkeypatch, links):
    session = saved(tmp_path)
    folder = Path(session.project.path).parent
    (folder / "model.gcode").write_bytes(b"mine")
    (folder / "model 2.gcode").mkdir()  # a folder takes a name too
    if links == "no links":  # an exFAT stick, some shared folders
        monkeypatch.setattr(os, "link", no_links)
    slicing(monkeypatch)
    state = press(page(session))
    assert state["result"]["file"] == str(folder / "model 3.gcode")
    assert (folder / "model.gcode").read_bytes() == b"mine" and (folder / "model 2.gcode").is_dir()
    assert (folder / "model 3.gcode").read_bytes() == GCODE.encode()
    assert sorted(p.name for p in folder.iterdir()) == ["model 2.gcode", "model 3.gcode", "model.3mf", "model.before-paintpilot.3mf", "model.gcode"]


@pytest.mark.parametrize("links", ["links", "no links"])
def test_a_name_that_appears_at_the_last_moment_stays(tmp_path, monkeypatch, links):
    session = saved(tmp_path)
    folder = Path(session.project.path).parent
    real = os.link

    def someone_is_first(source, target, *args, **kwargs):
        if not (folder / "model.gcode").exists():
            (folder / "model.gcode").write_bytes(b"theirs")
        return (no_links if links == "no links" else real)(source, target, *args, **kwargs)

    monkeypatch.setattr(os, "link", someone_is_first)
    slicing(monkeypatch)
    assert press(page(session))["result"]["file"] == str(folder / "model 2.gcode")
    assert (folder / "model.gcode").read_bytes() == b"theirs"


def test_a_wrong_change_leaves_no_file(tmp_path, monkeypatch):
    session = saved(tmp_path)
    before = files(session)
    slicing(monkeypatch, WRONG)
    state = press(page(session))
    assert state["error"] is None and state["result"]["changes_right"] is False and "file" not in state["result"]
    assert files(session) == before


def test_a_failed_slice_leaves_no_file(tmp_path, monkeypatch):
    session = saved(tmp_path)
    before = files(session)

    def fail():
        raise slicer.SlicerError("PrusaSlicer failed: no")

    slicing(monkeypatch, during=fail)
    state = press(page(session))
    assert state["result"] is None and state["error"] == "PrusaSlicer failed: no"
    assert files(session) == before


def test_a_broken_off_write_leaves_nothing(tmp_path, monkeypatch):
    session = saved(tmp_path)
    before = files(session)
    slicing(monkeypatch)

    def full(source, target, *_):
        target.write(source.read(5))
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(slicer.shutil, "copyfileobj", full)
    state = press(page(session))
    assert state["result"] is None and "No space left" in state["error"]
    assert files(session) == before


@pytest.mark.skipif(sys.platform == "win32" or getattr(os, "geteuid", lambda: 1)() == 0, reason="the folder cannot be locked here")
def test_a_folder_that_cannot_be_written(tmp_path, monkeypatch):
    session = saved(tmp_path)
    before = files(session)
    slicing(monkeypatch)
    folder = Path(session.project.path).parent
    folder.chmod(0o555)
    try:
        state = press(page(session))
    finally:
        folder.chmod(0o755)
    assert state["result"] is None and "Permission denied" in state["error"]
    assert files(session) == before


def test_unsaved_work_is_refused(tmp_path, monkeypatch):
    session = saved(tmp_path)
    session.fill_all(1, only_over=[0])
    before = files(session)
    runs = slicing(monkeypatch)
    answer = page(session).post("/api/print", json={"keep": True})
    assert (answer.status_code, answer.json()) == (400, {"error": "Save first."})
    assert runs == [] and files(session) == before


def test_without_changes_it_is_refused(tmp_path, monkeypatch):
    session = make(tmp_path)
    runs = slicing(monkeypatch)
    client = page(session)
    refusal = {"error": "This project has no colour changes. Slice it in PrusaSlicer."}
    answer = client.post("/api/print", json={"keep": True})
    assert (answer.status_code, answer.json(), runs) == (400, refusal, [])
    session.add_color_change(4, "#1B1B1D", "later")  # nothing has the colour yet, so there is nothing to change at
    session.save()
    assert client.post("/api/print", json={"keep": True}).json() == refusal and runs == []


def test_paint_that_changes_during_the_slicing_but_is_not_saved(tmp_path, monkeypatch):
    session = saved(tmp_path)
    slicing(monkeypatch, during=lambda: session.fill_all(1, only_over=[0]))
    state = press(page(session))
    assert state["result"]["file"].endswith("model.gcode") and state["old"] is True  # the saved file is what was sliced


def test_paint_that_is_saved_during_the_slicing_leaves_no_file(tmp_path, monkeypatch):
    session = saved(tmp_path)

    def paint_and_save():
        session.fill_all(1, only_over=[0])
        session.save()

    slicing(monkeypatch, during=paint_and_save)
    state = press(page(session))
    assert "file" not in state["result"] and state["result"]["changes_saved"] is False and state["old"] is True
    assert state["result"]["keep"] is True and "model.gcode" not in files(session)


def test_another_model_that_opens_during_the_slicing(tmp_path, monkeypatch):
    session = saved(tmp_path)
    first = Path(session.project.path)
    other = tmp_path / "other"
    other.mkdir()
    second = make(other).project.path
    slicing(monkeypatch, during=lambda: session.open(second))
    state = press(page(session))
    assert (first.parent / "model.gcode").read_bytes() == GCODE.encode()  # beside the project that was sliced
    assert not list(other.glob("*.gcode"))
    assert "file" not in state["result"] and "keep" not in state["result"]  # the page shows the other model now


def test_two_presses_make_one_file(tmp_path, monkeypatch):
    session = saved(tmp_path)
    go = threading.Event()
    runs = slicing(monkeypatch, during=lambda: go.wait(10))
    client = page(session)
    assert client.post("/api/print", json={"keep": True}).json()["busy"] is True
    assert client.post("/api/print", json={"keep": True}).json()["busy"] is True
    go.set()
    done(client)
    assert len(runs) == 1 and sorted(n for n in files(session) if n.endswith(".gcode")) == ["model.gcode"]


def test_check_the_print_keeps_nothing(tmp_path, monkeypatch):
    session = saved(tmp_path)
    before = files(session)
    slicing(monkeypatch)
    client = page(session)
    client.post("/api/print", json={})
    state = done(client)
    assert state["result"]["changes_right"] is True and "file" not in state["result"] and files(session) == before


def test_reveal_takes_no_path_from_the_page(tmp_path, monkeypatch):
    session = saved(tmp_path)
    shown = []
    monkeypatch.setattr(slicer, "reveal", shown.append)
    client = page(session)
    ask = {"what": "gcode", "path": str(tmp_path / "secret")}
    assert client.post("/api/reveal", json=ask).status_code == 400 and shown == []
    slicing(monkeypatch)
    made = press(client)["result"]["file"]
    assert client.post("/api/reveal", json=ask).json() == {}
    client.post("/api/reveal", json={"what": str(tmp_path / "secret")})
    assert shown == [made, session.project.path]


OUTSIDE = "PrusaSlicer failed: All objects are outside of the print volume."


def too_high(monkeypatch) -> list:
    """PrusaSlicer refuses the object where the file has it. It would slice a copy that it put on the bed."""
    runs = []

    def run(arguments, output, timeout):
        runs.append(arguments)
        if "--no-ensure-on-bed" in arguments:
            raise slicer.SlicerError(OUTSIDE)
        Path(output).write_text(GCODE, encoding="utf-8", newline="\n")

    monkeypatch.setattr(slicer, "run", run)
    return runs


@pytest.mark.parametrize("ask", [{"keep": True}, {}], ids=["make the G-code", "check the print"])
def test_a_model_is_not_dropped_on_the_bed_under_its_colour_change(tmp_path, monkeypatch, ask):
    """On the bed the change stays at its height, so every height under it would be another one, and the check passes."""
    session = saved(tmp_path)
    before = files(session)
    runs = too_high(monkeypatch)
    client = page(session)
    client.post("/api/print", json=ask)
    state = done(client)
    assert (state["result"], state["error"], len(runs)) == (None, OUTSIDE, 1)
    assert files(session) == before


def test_without_changes_the_check_still_slices_on_the_bed(tmp_path, monkeypatch):
    runs = too_high(monkeypatch)
    client = page(make(tmp_path))
    client.post("/api/print", json={})
    state = done(client)
    assert state["error"] is None and state["result"] is not None
    assert ["--no-ensure-on-bed" in arguments for arguments in runs] == [True, False]


@pytest.mark.parametrize("change", [
    [custom(change_at(5), change_at(10))],  # two on one toolhead
    [custom(change_at(10)), settings("print_settings", raft_layers=2)],
], ids=["two on a toolhead", "raft"])
def test_changes_that_are_left_alone_are_not_called_none(tmp_path, monkeypatch, change):
    session = make(tmp_path, lambda container: [one(container) for one in change])
    runs = slicing(monkeypatch)
    answer = page(session).post("/api/print", json={"keep": True})
    note = session.project.change_note
    assert note and (answer.status_code, answer.json()) == (400, {"error": note})
    assert runs == []


def test_a_run_that_ends_while_the_page_asks(tmp_path):
    """The page stops asking when it is told "not busy", so then the result has to be there."""

    class EndsWhenRead(web.PrintCheck):
        @property
        def result(self):
            now = self.__dict__.get("answer")
            if self.__dict__.get("running"):
                self.running, self.answer, self.busy = False, {"time": "1h"}, False
            return now

        @result.setter
        def result(self, value):
            self.answer = value

    check = EndsWhenRead(make(tmp_path))
    check.busy, check.running = True, True
    state = check.state()
    assert state["busy"] or state["result"] is not None
