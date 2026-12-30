"""The file given to ``paintpilot app`` and ``paintpilot web``."""

import sys

import pytest
from conftest import cube, write_project3
from starlette.testclient import TestClient

from paintpilot import cli, memory, slicer, web
from paintpilot.session import Session

BOTH = pytest.mark.parametrize("command", ["app", "web"])


@pytest.fixture(autouse=True)
def own_data(monkeypatch, tmp_path):
    monkeypatch.setattr(web, "RECENT", tmp_path / "data" / "recent.json")
    monkeypatch.setattr(memory, "FOLDER", tmp_path / "data" / "projects")


@pytest.fixture
def served(monkeypatch):
    """What ``web.serve`` was called with, instead of a server."""
    calls = []

    def serve(session, port, chat=None, show=False, keeper=None, asked=None):
        calls.append({"session": session, "asked": asked})

    monkeypatch.setattr(web, "serve", serve)
    return calls


def run(monkeypatch, command, path):
    monkeypatch.setattr(sys, "argv", ["paintpilot", command, str(path)])
    cli.main()


def waiting(monkeypatch, tmp_path, served, command, prusaslicer):
    monkeypatch.setattr(slicer, "available", lambda: prusaslicer)
    folder = tmp_path / "models"
    folder.mkdir()
    (folder / "a.stl").write_text("solid a", encoding="utf-8")
    monkeypatch.chdir(folder)
    run(monkeypatch, command, "a.stl")
    [call] = served
    assert call["asked"] == str((folder / "a.stl").resolve())
    assert call["session"].project is None
    assert [p.name for p in folder.iterdir()] == ["a.stl"]


@BOTH
def test_a_model_waits_for_the_page(monkeypatch, tmp_path, served, command):
    waiting(monkeypatch, tmp_path, served, command, True)


@BOTH
def test_a_model_without_prusaslicer_waits_too(monkeypatch, tmp_path, served, command):
    waiting(monkeypatch, tmp_path, served, command, False)


@BOTH
def test_a_model_with_its_project_opens_it(monkeypatch, tmp_path, served, command):
    (tmp_path / "a.stl").write_text("solid a", encoding="utf-8")
    project = write_project3(tmp_path / "a-painted.3mf", [cube(cells=2)])
    run(monkeypatch, command, tmp_path / "a.stl")
    [call] = served
    assert call["session"].project.path == project
    assert call["asked"] is None


@BOTH
def test_a_project_opens_as_before(monkeypatch, tmp_path, served, command):
    project = write_project3(tmp_path / "a.3mf", [cube(cells=2)])
    run(monkeypatch, command, project)
    [call] = served
    assert call["session"].project.path == project
    assert call["asked"] is None
    assert web.recent()[0] == project


@BOTH
@pytest.mark.parametrize("name, content", [("missing.stl", None), ("missing.3mf", None), ("folder", "folder"), ("empty.stl", ""), ("text.3mf", "hello")])
def test_a_file_that_cannot_open_gives_one_line(monkeypatch, tmp_path, served, capsys, command, name, content):
    path = tmp_path / name
    if content == "folder":
        path.mkdir()
    elif content is not None:
        path.write_text(content, encoding="utf-8")
    with pytest.raises(SystemExit) as end:
        run(monkeypatch, command, path)
    assert end.value.code == 1
    [line] = capsys.readouterr().err.splitlines()
    assert line.startswith(str(path))
    assert served == []


def test_the_state_says_what_was_asked(tmp_path):
    session = Session()
    with TestClient(web.build(session, asked="/x/a.stl"), base_url="http://127.0.0.1:8737") as client:
        assert client.get("/api/state").json()["asked"] == "/x/a.stl"
        session.open(write_project3(tmp_path / "a.3mf", [cube(cells=2)]))
        assert "asked" not in client.get("/api/state").json()


def test_the_page_asks_once():
    page = (web.STATIC / "app.js").read_text(encoding="utf-8")
    assert "state.asked && !askedOnce" in page
    assert "openProject(state.asked)" in page
