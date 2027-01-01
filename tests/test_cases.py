"""Learning cases: a copy of a project with its paint steps and the marked spots of the chat (spec 0093)."""

import base64
import io
import json
import os
import threading
import time
import zipfile
from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import cube, write_project3
from PIL import Image
from test_chat import stand_in

from paintpilot import cases, memory, views_of_spots
from paintpilot import chat as chats
from paintpilot.errors import PaintError
from paintpilot.session import Session
from paintpilot.view import Camera

FRONT = Camera(0, 0, (180, 180, 10), 20, 640, 480)
BACK = Camera(180, 0, (180, 180, 10), 20, 640, 480)
REACH = 4.75  # covers the two triangles in the middle of the front face, and less than half of those around


def ready(talk):
    deadline = time.monotonic() + 60
    while talk.busy:
        assert time.monotonic() < deadline, "the chat did not get ready"
        time.sleep(0.02)


def say(talk, text, spots=(), **more):
    talk.send(text, list(spots), FRONT, **more)
    ready(talk)


def stroke(session, color, camera=FRONT):
    """A spot of paint on the middle of a side face."""
    view = session.see(camera)
    session.brush(view, [(320, 240)], color, REACH)
    return view


def flaw_and_repair(session, talk, text="this should be yellow"):
    """A wrong stroke, a message with one spot on it, and the repair."""
    view = stroke(session, 3)
    session.save()
    spot = views_of_spots.mark(session, FRONT, 320, 240)
    say(talk, text, [spot])
    session.bucket_fill(view, 320, 240, 2)
    session.save()
    return spot


def an_open_chat(tmp_path, cells=3):
    """A saved project, yellow all over, with a stand-in for the chat that said nothing yet."""
    session = Session()
    path = write_project3(tmp_path / "boat.3mf", [cube(cells=cells)])
    session.open(path)
    session.height_band(0, 100, 2)
    session.save()
    talk = chats.Chat(session, chats.Claude(str(stand_in(tmp_path))))
    talk.tools_at = "http://127.0.0.1:8737/mcp"
    return SimpleNamespace(session=session, talk=talk, path=path)


def a_chat(tmp_path, cells=3):
    """An open project with its chat, in which a wrong colour was marked and repaired. No case is saved yet."""
    one = an_open_chat(tmp_path, cells)
    say(one.talk, "paint it yellow")
    one.spot = flaw_and_repair(one.session, one.talk)
    return one


def a_case(tmp_path, cells=3):
    one = a_chat(tmp_path, cells)
    one.saved = cases.save(one.session, one.talk)
    one.case = cases.folder() / one.saved["case"]
    return one


def history(case_file):
    with zipfile.ZipFile(case_file) as z, zipfile.ZipFile(io.BytesIO(z.read("history.zip"))) as inner:
        return inner.read("project.json").decode()


def test_a_case_is_saved(tmp_path):
    one = a_case(tmp_path)
    assert one.case.parent == tmp_path / "data/cases" and one.case.is_file()
    assert one.saved["case"].startswith("boat-") and one.saved["case"].endswith(".zip")
    assert one.saved["path"] == str(one.case) and one.saved["mb"] == round(one.case.stat().st_size / 1e6, 1)
    assert (one.saved["messages"], one.saved["spots"]) == (2, 1)
    with zipfile.ZipFile(one.case) as z:
        assert sorted(z.namelist()) == ["case.json", "history.zip", "project.3mf"]
        assert {i.compress_type for i in z.infolist()} == {zipfile.ZIP_STORED}
        told = json.loads(z.read("case.json"))
    assert (told["format"], told["spots"], told["messages"]) == (1, 1, 2)
    assert told["triangles"] == len(one.session.paint.states) and told["name"] == "boat.3mf"
    assert told["steps"] == len(one.session.done) and told["paintpilot"]
    datetime.fromisoformat(told["made"])
    assert list(one.case.parent.glob("*.new")) == []


def test_the_project_is_copied_exactly(tmp_path):
    one = a_chat(tmp_path)
    before = (tmp_path / "boat.3mf").stat().st_mtime_ns
    saved = cases.save(one.session, one.talk)
    with zipfile.ZipFile(cases.folder() / saved["case"]) as z:
        assert z.read("project.3mf") == (tmp_path / "boat.3mf").read_bytes()
    assert (tmp_path / "boat.3mf").stat().st_mtime_ns == before


def test_nothing_personal_is_in_a_case(tmp_path):
    one = a_chat(tmp_path)
    picture = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(picture, "PNG")
    say(one.talk, "like this", pictures=[base64.b64encode(picture.getvalue()).decode()])
    one.talk.messages[-1]["doubts"] = [{"what": "x"}]
    one.talk.conversation = "conversation-7f3a91"
    assert any(m.get("pictures") for m in one.talk.messages)
    folder, project = os.path.dirname(one.session.project.path), one.session.project.path
    one.talk.messages[-1]["text"] = f"Saved in {project}."
    one.talk.messages[-2]["text"] = f"put it in {folder}{os.sep}copy.3mf, or in {folder} itself, or in {folder.replace(os.sep, '/')}/x"
    saved = cases.save(one.session, one.talk)
    text = history(cases.folder() / saved["case"])
    head = json.loads(text)
    assert head["path"] == "boat.3mf"
    assert str(tmp_path) not in text and json.dumps(str(tmp_path))[1:-1] not in text
    assert str(tmp_path).replace(os.sep, "/") not in text
    assert head["chat"]["messages"][-1]["text"] == "Saved in boat.3mf."
    assert head["chat"]["messages"][-2]["text"] == "put it in copy.3mf, or in  itself, or in x"
    assert "conversation-7f3a91" not in text and set(head["chat"]) == {"messages"}
    messages = head["chat"]["messages"]
    assert len(messages) == 6 and all(set(m) <= set(cases.KEPT) for m in messages)
    assert not any("pictures" in m or "doubts" in m for m in messages)
    assert messages[2]["spots"] == [one.spot] and messages[2]["before"]["operation"]


def test_the_history_of_a_case_can_be_recalled(tmp_path):
    one = a_case(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    with zipfile.ZipFile(one.case) as z:
        (elsewhere / "p.3mf").write_bytes(z.read("project.3mf"))
        (elsewhere / "h.zip").write_bytes(z.read("history.zip"))
    again = Session()
    again.open(str(elsewhere / "p.3mf"))
    out = memory.recall(again, None, elsewhere / "h.zip")
    assert out["remembered"] and out["steps"] and len(again.done) == len(one.session.done)


def refused(one, sentence):
    with pytest.raises(PaintError) as error:
        cases.save(one.session, one.talk)
    assert str(error.value) == sentence
    assert not cases.folder().exists() or list(cases.folder().iterdir()) == []


def test_unsaved_paint_is_refused(tmp_path):
    one = a_chat(tmp_path)
    one.session.fill_all(3)
    refused(one, "Save first.")


def test_a_busy_chat_is_refused(tmp_path):
    one = a_chat(tmp_path)
    one.talk.busy = True
    refused(one, "Wait until PaintPilot is ready with your message.")


def test_no_marked_spot_is_refused(tmp_path):
    session = Session()
    session.open(write_project3(tmp_path / "boat.3mf", [cube(cells=3)]))
    talk = chats.Chat(session, chats.Claude(str(stand_in(tmp_path))))
    talk.tools_at = "http://127.0.0.1:8737/mcp"
    say(talk, "paint it yellow")
    refused(SimpleNamespace(session=session, talk=talk),
            "Mark at least one spot in the chat first. A learning case is measured by the spots you marked.")


def test_no_project_is_refused():
    session = Session()
    refused(SimpleNamespace(session=session, talk=chats.Chat(session)), "No project is open. Use open_project first.")


def test_two_cases_in_one_second(tmp_path, monkeypatch):
    class Still(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2027, 1, 2, 3, 4, 5)

    monkeypatch.setattr(cases, "datetime", Still)
    one = a_chat(tmp_path)
    names = [cases.save(one.session, one.talk)["case"] for _ in range(3)]
    assert names == ["boat-20270102-030405.zip", "boat-20270102-030405-2.zip", "boat-20270102-030405-3.zip"]
    assert all((cases.folder() / name).is_file() for name in names)


def test_recall_without_a_place_is_as_before(tmp_path):
    one = a_chat(tmp_path)
    memory.write(one.session, one.talk)
    again = Session()
    again.open(one.path)
    out = memory.recall(again, chats.Chat(again))
    assert out == {"remembered": True, "steps": True, "unsaved": False}
    assert len(again.done) == len(one.session.done) and np.array_equal(again.paint.states, one.session.paint.states)


def test_a_folder_that_is_the_root_of_a_disk_is_not_taken_out():
    root = os.path.abspath(os.sep)
    project = os.path.join(root, "boat.3mf")
    assert cases._nameless(f"see {project} and a{os.sep}b", project) == f"see boat.3mf and a{os.sep}b"


class Watched:
    """The lock of a session, which also tells that somebody else is waiting for it."""

    def __init__(self):
        self.lock, self.waiting, self.owner = threading.RLock(), threading.Event(), None

    def acquire(self, blocking=True, timeout=-1):
        if self.lock.acquire(blocking=False):
            return True
        self.waiting.set()
        return self.lock.acquire(blocking, timeout) if blocking else False

    def release(self):
        self.lock.release()

    def __enter__(self):
        self.acquire()

    def __exit__(self, *_):
        self.release()


class Held:
    """Another thread has a lock, as a long piece of work does."""

    def __init__(self, lock):
        held, self.done = threading.Event(), threading.Event()

        def hold():
            with lock:
                held.set()
                self.done.wait(60)

        self.thread = threading.Thread(target=hold, daemon=True)
        self.thread.start()
        assert held.wait(20)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.done.set()
        self.thread.join(20)


def beside(work):
    """Run in another thread; gives an event that is set when it ended, and what came out."""
    ended, out = threading.Event(), []

    def run():
        try:
            out.append(work())
        except Exception as error:
            out.append(error)
        ended.set()

    threading.Thread(target=run, daemon=True).start()
    return ended, out


def test_a_busy_chat_is_refused_at_once_during_work(tmp_path):
    one = a_chat(tmp_path)
    one.talk.busy = True
    with Held(one.session.lock):
        ended, out = beside(lambda: cases.save(one.session, one.talk))
        assert ended.wait(20), "the button waited for the work"
        assert str(out[0]) == "Wait until PaintPilot is ready with your message."
        told, _ = beside(one.talk.state)
        assert told.wait(20), "the chat could not be read"


def test_the_chat_can_be_read_while_a_case_waits_for_work(tmp_path):
    one = a_chat(tmp_path)
    one.session.lock = lock = Watched()
    with Held(lock):
        ended, out = beside(lambda: cases.save(one.session, one.talk))
        assert lock.waiting.wait(20)
        told, _ = beside(one.talk.state)
        assert told.wait(20), "the case holds the lock of the chat while it waits"
        assert not ended.is_set()
    assert ended.wait(60) and out[0]["spots"] == 1
