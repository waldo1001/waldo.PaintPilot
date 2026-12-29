"""The file window of the page: what it is told about this computer, and who may ask."""

import os
import subprocess
import sys

import anyio
import pytest
from starlette.testclient import TestClient

from paintpilot import folders, mcp_server, web
from paintpilot.errors import PaintError
from paintpilot.session import Session


def names(rows):
    return [row["name"] for row in rows]


def home_at(monkeypatch, folder):
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("USERPROFILE", str(folder))  # Windows asks for this one


def page():
    return TestClient(web.build(Session()), base_url="http://127.0.0.1:8737")


def test_shows_folders_and_models_only(tmp_path):
    for name, size in {"Zed.stl": 4, "c.3mf": 3, "b.obj": 2, "a.STL": 1, "d.txt": 5, "secret.txt": 6, ".secret.stl": 7}.items():
        (tmp_path / name).write_bytes(b"x" * size)
    for name in ("Sub", "apple", ".hidden"):
        (tmp_path / name).mkdir()
    shown = folders.look(str(tmp_path))
    assert shown["folder"] == str(tmp_path) and shown["up"] == str(tmp_path.parent) and shown["more"] is False
    assert names(shown["folders"]) == ["apple", "Sub"]
    assert shown["folders"][1]["path"] == str(tmp_path / "Sub")
    assert shown["files"] == [{"name": name, "path": str(tmp_path / name), "size": size}
                              for name, size in (("a.STL", 1), ("b.obj", 2), ("c.3mf", 3), ("Zed.stl", 4))]
    assert folders.look(os.path.abspath(os.sep))["up"] is None


def test_a_file_and_a_pasted_path(tmp_path, monkeypatch):
    home_at(monkeypatch, tmp_path)
    (tmp_path / "Sub").mkdir()
    model, other = tmp_path / "Sub" / "a.Stl", tmp_path / "d.txt"
    model.write_bytes(b"solid")
    other.write_bytes(b"no")
    for pasted in (str(model), f'  "{model}"  ', f"'{model}'", "~/Sub/a.Stl", "Sub/a.Stl"):
        assert folders.look(pasted) == {"file": str(model)}, pasted
    assert folders.look(None)["folder"] == folders.look("  ")["folder"] == str(tmp_path)
    assert folders.look("Sub")["folder"] == str(tmp_path / "Sub")
    with pytest.raises(PaintError, match="^Choose an STL, an OBJ or a PrusaSlicer 3.0 project \\(3MF\\)\\.$"):
        folders.look(str(other))
    for gone in (tmp_path / "nothing.stl", other / "below.stl"):
        with pytest.raises(PaintError) as told:
            folders.look(str(gone))
        assert str(told.value) == f"{gone} does not exist"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows cuts the spaces off the end of a name")
def test_a_name_that_ends_in_a_space(tmp_path):
    (tmp_path / "kit ").mkdir()
    (tmp_path / "kit " / "a.stl").write_bytes(b"solid")
    row = folders.look(str(tmp_path))["folders"][0]  # what a click on the row sends back
    assert folders.look(row["path"])["folder"] == str(tmp_path / "kit ")


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux keeps names that are no text")
def test_a_name_that_is_not_utf8(tmp_path):
    inside = os.fsencode(tmp_path)
    try:
        with open(os.path.join(inside, b"caf\xe9.stl"), "wb"):
            pass
        os.mkdir(os.path.join(inside, b"\xff"))
    except OSError:
        pytest.skip("this file system refuses such names")
    (tmp_path / "good.stl").write_bytes(b"x")
    got = page().post("/api/folder", json={"path": str(tmp_path)})
    assert got.status_code == 200 and got.json()["folders"] == [] and names(got.json()["files"]) == ["good.stl"]


def test_no_permission(tmp_path, monkeypatch):
    def refuse(path):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(folders.os, "scandir", refuse)
    with pytest.raises(PaintError) as told:
        folders.look(str(tmp_path))
    assert str(told.value) == f"{tmp_path} cannot be opened: no permission."


def test_many_files_are_cut_off(tmp_path, monkeypatch):
    monkeypatch.setattr(folders, "MOST", 3)
    for i in range(3):
        (tmp_path / f"{i}.stl").write_bytes(b"x")
    assert folders.look(str(tmp_path))["more"] is False
    (tmp_path / "3.stl").write_bytes(b"x")
    shown = folders.look(str(tmp_path))
    assert names(shown["files"]) == ["0.stl", "1.stl", "2.stl"] and shown["more"] is True
    for i in range(4):
        (tmp_path / f"folder{i}").mkdir()
    (tmp_path / "3.stl").unlink()
    shown = folders.look(str(tmp_path))
    assert names(shown["folders"]) == ["folder0", "folder1", "folder2"] and shown["more"] is True


def test_places_on_windows(tmp_path, monkeypatch):
    home, drive = tmp_path / "home", tmp_path / "OneDrive"
    for folder in (home / "Desktop", home / "Downloads", drive / "Desktop", drive / "Documents"):
        folder.mkdir(parents=True)
    home_at(monkeypatch, home)
    monkeypatch.setenv("OneDrive", str(drive))
    monkeypatch.setattr(folders.sys, "platform", "win32")
    monkeypatch.setattr(folders.os, "listdrives", lambda: ["C:\\", "D:\\"], raising=False)
    assert [(p["name"], p["path"]) for p in folders.look(str(home))["places"]] == [
        ("Home", str(home)), ("Downloads", str(home / "Downloads")), ("Desktop", str(home / "Desktop")),
        ("OneDrive Desktop", str(drive / "Desktop")), ("OneDrive Documents", str(drive / "Documents")),
        ("C:\\", "C:\\"), ("D:\\", "D:\\"),
    ]


@pytest.mark.skipif(sys.platform != "win32", reason="the hidden attribute is of Windows")
def test_hidden_on_windows(tmp_path):
    import ctypes

    for name in ("seen.stl", "unseen.stl"):
        (tmp_path / name).write_bytes(b"x")
    assert ctypes.windll.kernel32.SetFileAttributesW(str(tmp_path / "unseen.stl"), 2)
    assert names(folders.look(str(tmp_path))["files"]) == ["seen.stl"]


def test_the_page_may_ask_and_others_may_not(tmp_path, monkeypatch):
    home = tmp_path / "home"
    work = tmp_path / "work"
    for folder in (home, work):
        folder.mkdir()
    home_at(monkeypatch, home)
    client = page()
    ask = {"path": str(work)}
    got = client.post("/api/folder", json=ask)
    assert got.status_code == 200 and got.json()["folder"] == str(work)
    assert client.post("/api/folder", json=ask, headers={"origin": "http://evil.example"}).status_code == 403
    assert client.post("/api/folder", content="path=/", headers={"content-type": "text/plain"}).status_code == 403
    wrong = client.post("/api/folder", json={"path": str(work / "no")})
    assert wrong.status_code == 400 and wrong.json() == {"error": f"{work / 'no'} does not exist"}

    assert client.post("/api/folder", json={"path": None}).json()["folder"] == str(home)  # nothing opened yet
    (work / "last.3mf").write_bytes(b"x")
    web.recent(str(work / "last.3mf"))
    assert client.post("/api/folder", json={"path": None}).json()["folder"] == str(work)

    real = os.scandir

    def refuse(path):
        if str(path) == str(work):
            raise PermissionError(13, "Permission denied")
        return real(path)

    monkeypatch.setattr(folders.os, "scandir", refuse)
    assert client.post("/api/folder", json={"path": None}).json()["folder"] == str(home)  # the window still has somewhere to start


def test_the_mac_window_or_ours(monkeypatch):
    def answers(returncode=0, stdout="", stderr=""):
        monkeypatch.setattr(web.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, returncode, stdout, stderr))

    def fails(error):
        def run(*a, **k):
            raise error

        monkeypatch.setattr(web.subprocess, "run", run)

    ours = {"path": None, "browse": True}
    for system in ("win32", "linux"):
        monkeypatch.setattr(web.sys, "platform", system)
        fails(AssertionError("there is no Mac window here"))
        assert web.choose_file() == ours
        assert page().post("/api/choose", json={}).json() == ours
    monkeypatch.setattr(web.sys, "platform", "darwin")
    answers(stdout="/Users/me/skull.stl\n")
    assert web.choose_file() == {"path": "/Users/me/skull.stl"}
    answers(1, stderr="execution error: User canceled. (-128)")
    assert web.choose_file() == {"path": None}
    answers(1, stderr="execution error: Not authorized. (-1743)")
    assert web.choose_file() == ours
    for error in (FileNotFoundError("osascript"), subprocess.TimeoutExpired("osascript", 600)):
        fails(error)
        assert web.choose_file() == ours


def test_the_ai_cannot_look_around():
    server = mcp_server.build(Session())
    tools = [tool.name for tool in anyio.run(server.list_tools)]
    assert tools and not [name for name in tools if "folder" in name or "browse" in name]
    routes = [route.path for route in server.streamable_http_app(stateless_http=True, json_response=True).routes]
    assert routes and "/api/folder" not in routes
