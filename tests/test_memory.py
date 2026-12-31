"""Closing the app loses nothing."""

import json
import time
import zipfile

import numpy as np
import pytest
from conftest import cube, write_project3
from test_chat import stand_in

from paintpilot import chat as chats
from paintpilot import memory
from paintpilot.session import Session


@pytest.fixture
def path(tmp_path):
    return write_project3(tmp_path / "a.3mf", [cube(cells=3)])


def opened(path):
    session = Session()
    session.open(path)
    chat = chats.Chat(session)
    return session, chat, memory.recall(session, chat)


def same_paint(a, b):
    return memory.digest(a.paint.states, a.paint.trees) == memory.digest(b.paint.states, b.paint.trees)


def test_unsaved_paint_steps_colours_and_chat_come_back(path):
    session, chat, told = opened(path)
    assert told == {"remembered": False}
    session.fill_all(2)
    session.brush(session.look("front"), [(500, 500)], 3, 3)  # splits triangles
    session.define_mix([(1, 0.5), (2, 0.5)])
    session.fill_all(4), session.undo()
    before = {**session.moment(), "operation": 0}
    chat.messages = [{"id": 1, "who": "you", "text": "hi", "before": before, "back": False, "spots": [], "pictures": []},
                     {"id": 2, "who": "paintpilot", "text": "Done", "state": "done"}]
    chat.conversation = "abc"
    memory.write(session, chat)

    again, talk, told = opened(path)
    assert told == {"remembered": True, "steps": True, "unsaved": True}
    assert same_paint(again, session) and again.unsaved() and again.palette.entries() == session.palette.entries()
    assert again.log() == session.log() and talk.conversation == "abc" and talk.messages == chat.messages
    again.redo()
    assert set(again.paint.states) == {4}
    again.undo(3)
    assert set(again.paint.states) == {0} and not again.paint.trees


def test_after_saving_the_steps_still_work(path):
    session, chat, _ = opened(path)
    session.fill_all(2), session.fill_all(3)
    session.save()
    memory.write(session, chat)
    again, _, told = opened(path)
    assert told["steps"] and not told["unsaved"] and not again.unsaved()
    again.undo()
    assert set(again.paint.states) == {2} and again.unsaved()


def test_a_file_that_was_painted_elsewhere_keeps_its_own_paint(path):
    session, chat, _ = opened(path)
    session.fill_all(2)
    session.names["block"] = {"detail": "medium", "triangles": [0]}
    chat.messages = [{"id": 1, "who": "you", "text": "hi", "before": session.moment(), "back": False}]
    session.save()
    memory.write(session, chat)
    elsewhere = Session()
    elsewhere.open(path)
    elsewhere.fill_all(5)
    elsewhere.save()

    again, talk, told = opened(path)
    assert told == {"remembered": True, "steps": False, "unsaved": False}
    assert set(again.paint.states) == {5} and not again.done and list(again.names) == ["block"]
    assert talk.messages[0]["before"] is None and "outside PaintPilot" in talk.notes[-1]
    with pytest.raises(ValueError, match="outside PaintPilot"):
        talk.back(1)


def test_closed_in_the_middle_of_a_message(path):
    session, chat, _ = opened(path)
    chat.messages = [{"id": 1, "who": "you", "text": "hi", "before": session.moment(), "back": False},
                     {"id": 2, "who": "paintpilot", "text": "", "state": "working", "step": "Painting", "started": 1.0, "steps": 3}]
    memory.write(session, chat)
    _, talk, _ = opened(path)
    assert talk.messages[-1]["state"] == "stopped" and not talk.busy and "closed" in talk.notes[-1]


def test_a_broken_memory_does_not_stop_the_opening(path):
    session, chat, _ = opened(path)
    session.fill_all(2)
    kept = memory.write(session, chat)
    whole = open(kept, "rb").read()
    open(kept, "wb").write(whole[: len(whole) // 2])
    again, _, told = opened(path)
    assert not told["remembered"] and set(again.paint.states) == {0} and not again.done


def test_a_memory_with_a_damaged_part_changes_nothing(path):
    session, chat, _ = opened(path)
    session.fill_all(2)
    session.names["block"] = {"detail": "medium", "triangles": [0]}
    kept = memory.write(session, chat)
    with zipfile.ZipFile(kept) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    head = json.loads(parts["project.json"])
    del head["first"]
    parts["project.json"] = json.dumps(head).encode()
    with zipfile.ZipFile(kept, "w") as z:
        for name, data in parts.items():
            z.writestr(name, data)
    again, _, told = opened(path)
    assert not told["remembered"] and not again.done and not again.names and set(again.paint.states) == {0}


def test_the_keeper_goes_from_one_project_to_the_next(path, tmp_path):
    session = Session()
    keeper = memory.Keeper(session, chats.Chat(session))
    keeper.open(path)
    session.fill_all(3)
    keeper.open(write_project3(tmp_path / "b.3mf", [cube()]))
    assert not session.done
    assert keeper.open(path)["unsaved"] and np.all(session.paint.states == 3)
    session.fill_all(4)
    keeper.end()
    assert np.all(opened(path)[0].paint.states == 4)


def test_only_the_last_projects_are_kept(path, tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "KEEP", 2)
    for name in "xyz":
        session, chat, _ = opened(write_project3(tmp_path / f"{name}.3mf", [cube()]))
        memory.write(session, chat)
    assert len(list(memory.FOLDER.glob("*.zip"))) == 2


def test_the_pace_belongs_to_the_project(path, tmp_path):
    session = Session()
    chat = chats.Chat(session)
    keeper = memory.Keeper(session, chat)
    keeper.open(path)
    chat.set_pace("quick")
    keeper.open(write_project3(tmp_path / "b.3mf", [cube()]))
    assert chat.state()["pace"] == "normal"
    keeper.open(path)
    assert chat.state()["pace"] == "quick"
    keeper.end()
    assert opened(path)[1].state()["pace"] == "quick"  # after a restart


@pytest.mark.parametrize("pace", [None, "slow", ["quick"], {"a": 1}])
def test_a_memory_without_a_pace(path, pace):
    session, chat, _ = opened(path)
    chat.messages = [{"id": 1, "who": "you", "text": "hi", "before": session.moment(), "back": False},
                     {"id": 2, "who": "paintpilot", "text": "Done", "state": "done"}]
    chat.pace = "quick"
    kept = memory.write(session, chat)
    with zipfile.ZipFile(kept) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    head = json.loads(parts["project.json"])
    assert head["chat"].pop("pace") == "quick"
    if pace:
        head["chat"]["pace"] = pace
        head["chat"]["model"] = ["opus"]  # neither is a word: both must not stop the opening
    parts["project.json"] = json.dumps(head).encode()
    with zipfile.ZipFile(kept, "w") as z:
        for name, data in parts.items():
            z.writestr(name, data)
    _, talk, told = opened(path)
    assert told["remembered"] and talk.state()["pace"] == "normal" and talk.model == "sonnet" and [m["text"] for m in talk.messages] == ["hi", "Done"]


def test_a_limit_from_the_memory_starts_again(path, tmp_path):
    program = stand_in(tmp_path)

    def runs():
        log = tmp_path / "told.jsonl"
        return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    def finish(session, chat):
        """The text the agent gets first."""
        number = len(runs())
        chat.send("", [], None, whole=True)
        for _ in range(200):
            if not chat.busy:
                break
            time.sleep(0.05)
        return json.loads(runs()[number])["content"][-1]["text"]

    session, chat, _ = opened(path)
    chat.agent = chats.Claude(str(program))
    session.fill_all(2)
    session.tour, session.toured = (10.0, [{"covered": 1.0}], np.zeros(len(session.mesh.triangles), int)), {0}
    chat.messages = [{"id": 1, "who": "you", "text": "hi", "before": session.moment(), "back": False, "spots": [], "pictures": []},
                     {"id": 2, "who": "paintpilot", "text": "Done", "state": "done", "limit": "rounds", "looked": 40.0, "bare": 0.0}]
    chat.unfinished = chat._stand()
    assert "This goes on with the last job" in finish(session, chat)  # the same session would go on

    chat.messages, chat.unfinished = chat.messages[:2], chat._stand()
    memory.write(session, chat)
    again, talk, _ = opened(path)
    talk.agent = chats.Claude(str(program))
    assert talk.messages[-1]["limit"] == "rounds"
    told = finish(again, talk)
    assert "This goes on with the last job" not in told and told.startswith(f"[{chats.DETAILED_NOTE} {chats.WHOLE_NOTE}]")
