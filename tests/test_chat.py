import base64
import io
import json
import os
import sys
import time

import numpy as np
import pytest
from conftest import MMU, cube, write_project3
from PIL import Image
from starlette.testclient import TestClient

from paintpilot import chat as chats
from paintpilot import example, memory, web
from paintpilot.session import Session

CAMERA = {"azimuth": 0, "elevation": 0, "target": [180, 180, 10], "scale": 20, "width": 640, "height": 480}

# Stands in for Claude Code: keeps what it was told, says one step, waits when asked to, answers.
AGENT = """#!{python}
# coding: utf-8
import json, sys, time
told = json.loads(sys.stdin.buffer.readline())
given = {{x: open(sys.argv[sys.argv.index(x) + 1], encoding="utf-8").read() for x in ("--system-prompt-file", "--mcp-config")}}
open({log!r}, "a").write(json.dumps({{"arguments": sys.argv[1:], "given": given, "content": told["message"]["content"]}}) + "\\n")
text = told["message"]["content"][-1]["text"]
def say(x): sys.stdout.buffer.write((json.dumps(x, ensure_ascii=False) + "\\n").encode()), sys.stdout.flush()
say({{"type": "system", "session_id": "abc"}})
say({{"type": "assistant", "message": {{"content": [{{"type": "tool_use", "name": "mcp__paintpilot__match_color", "input": {{}}}}]}}}})
if "wait" in text: time.sleep(60)
if "echo" in text: say({{"type": "result", "result": text[-6:], "session_id": "abc", "is_error": False}}), sys.exit()
if "break" in text: sys.exit("not signed in")
say({{"type": "result", "result": "Done, #FF0000.", "session_id": "abc", "is_error": False}})
"""


def stand_in(folder):
    program = folder / "claude"
    script = AGENT.format(python=sys.executable, log=str(folder / "told.jsonl"))
    if os.name == "nt":  # as npm installs it there: a .cmd file that starts the real thing
        (folder / "agent.py").write_text(script, encoding="utf-8")
        (folder / "claude.cmd").write_text(f'@"{sys.executable}" "{folder / "agent.py"}" %*\n', encoding="utf-8")
    else:
        program.write_text(script, encoding="utf-8")
        program.chmod(0o755)
    return program


@pytest.fixture
def app(tmp_path):
    log, program = tmp_path / "told.jsonl", stand_in(tmp_path)
    session = Session()
    session.open(write_project3(tmp_path / "a.3mf", [cube(cells=2)]))
    talk = chats.Chat(session, chats.Claude(str(program)))
    talk.tools_at = "http://127.0.0.1:8737/mcp"
    with TestClient(web.build(session, talk), base_url="http://127.0.0.1:8737") as client:
        client.talk = talk
        client.session, client.told = session, lambda: [json.loads(x) for x in log.read_text().splitlines()]
        yield client
        talk.stop()


def wait(app, busy=False):
    for _ in range(200):
        state = app.get("/api/chat").json()
        if state["busy"] == busy and (not busy or state["messages"][-1]["steps"]):
            return state
        time.sleep(0.05)
    raise AssertionError("the chat did not get ready")


def send(app, text, **more):
    return app.post("/api/chat", json={"do": "send", "text": text, "camera": CAMERA, **more})


def test_a_marked_spot_reaches_the_agent_with_pictures_and_parts(app):
    spot = app.post("/api/op", json={"op": "mark", "camera": CAMERA, "points": [[320, 240]]}).json()
    assert spot["point"][1] == pytest.approx(170, abs=0.1) and spot["normal"] == [0, -1, 0]
    assert "error" not in send(app, "make this red", spots=[spot]).json()
    answer = wait(app)["messages"][-1]
    assert answer["state"] == "done" and answer["text"] == "Done, #FF0000." and answer["steps"] == 1
    *pictures, text = app.told()[0]["content"]
    assert [p["type"] for p in pictures] == ["image", "image"]
    assert Image.open(io.BytesIO(base64.b64decode(pictures[0]["source"]["data"]))).size == (800, 800)
    assert "Spot 1" in text["text"] and "medium 1 (" in text["text"] and text["text"].endswith("make this red")


def test_a_click_beside_the_model_marks_nothing(app):
    answer = app.post("/api/op", json={"op": "mark", "camera": CAMERA, "points": [[2, 2]]})
    assert answer.status_code == 400 and "beside" in answer.json()["error"]


def test_the_conversation_goes_on(app):
    send(app, "one"), wait(app), send(app, "two"), wait(app)
    first, second = (t["arguments"] for t in app.told())
    assert "--resume" not in first and second[second.index("--resume") + 1] == "abc"
    assert second[second.index("--tools") + 1] == ""  # only the paint tools, nothing on this computer
    assert "mcp__paintpilot__open_project" in second[second.index("--disallowedTools") + 1]


def test_rules_and_address_go_in_files_that_are_gone_afterwards(app):
    send(app, "one"), wait(app)
    told = app.told()[0]
    assert told["given"]["--system-prompt-file"] == chats.RULES + chats.INSTRUCTIONS
    assert json.loads(told["given"]["--mcp-config"])["mcpServers"]["paintpilot"]["url"] == "http://127.0.0.1:8737/mcp"
    assert sum(len(a) for a in told["arguments"]) < 4000  # a .cmd file on Windows takes 8191 characters
    for name in ("--system-prompt-file", "--mcp-config"):
        path = told["arguments"][told["arguments"].index(name) + 1]
        for _ in range(40):
            if not os.path.exists(path):
                break
            time.sleep(0.05)
        assert not os.path.exists(path)


def test_letters_of_every_language_survive(app):
    send(app, "echo é龍ø€ß✓")
    assert wait(app)["messages"][-1]["text"] == "é龍ø€ß✓"


def test_taking_a_message_back_restores_paint_and_colours(app):
    s = app.session
    s.fill_all(2)
    mix = s.define_mix([(1, 0.5), (2, 0.5)])["id"]
    before = s.palette.entries()
    send(app, "paint"), wait(app)
    s.fill_all(3)
    s.define_mix([(1, 0.2), (2, 0.8)], mix_id=mix)
    s.set_toolhead_color(1, "#123456")
    new = s.define_mix([(3, 0.5), (4, 0.5)])["id"]
    app.post("/api/chat", json={"do": "back", "message": 1})
    assert set(s.paint.states) == {2} and s.palette.entries()[:-1] == before and s.palette.entries()[-1]["id"] == new
    assert all(m["back"] for m in app.get("/api/chat").json()["messages"])
    assert "error" in app.post("/api/chat", json={"do": "back", "message": 1}).json()
    send(app, "again"), wait(app)
    assert "took back all paint" in app.told()[-1]["content"][-1]["text"]


def test_the_agent_hears_about_paint_by_hand(app):
    send(app, "one"), wait(app)
    app.session.fill_all(4)
    send(app, "two"), wait(app)
    assert "painted by hand" in app.told()[1]["content"][-1]["text"]


def test_stop_and_go_on(app):
    send(app, "wait please"), wait(app, busy=True)
    assert "Still working" in send(app, "more").json()["error"]
    app.post("/api/chat", json={"do": "stop"})
    assert wait(app)["messages"][-1]["state"] == "stopped"
    send(app, "two"), wait(app)
    assert "stopped you" in app.told()[1]["content"][-1]["text"]


def test_trouble_is_explained(app):
    send(app, "break")
    answer = wait(app)["messages"][-1]
    assert answer["state"] == "failed" and "not signed in" in answer["text"]
    assert "error" in send(app, " ").json()


def test_claude_code_missing_leaves_no_half_message(app, tmp_path):
    talk = chats.Chat(app.session, chats.Claude(str(tmp_path / "nothing")))
    with pytest.raises(ValueError, match="not installed"):
        talk.send("hello", [], None)
    assert talk.state()["messages"] == [] and not talk.state()["busy"]


def test_unsaved_paint_is_not_thrown_away(app, tmp_path):
    other = write_project3(tmp_path / "b.3mf", [cube()])
    assert not app.get("/api/state").json()["unsaved"]
    app.session.fill_all(2)
    assert app.get("/api/state").json()["unsaved"]
    assert "not saved" in app.post("/api/op", json={"op": "open", "path": str(other)}).json()["error"]
    app.post("/api/op", json={"op": "save"})
    assert not app.get("/api/state").json()["unsaved"]
    app.post("/api/op", json={"op": "open", "path": str(other)})
    assert web.recent()[0] == str(other)


def test_the_paint_tools_are_on_the_same_address(app):
    asked = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "fill_all", "arguments": {"color": 5}}}
    answer = app.post("/mcp", json=asked, headers={"accept": "application/json, text/event-stream"})
    assert answer.status_code == 200 and set(app.session.paint.states) == {5}
    strange = app.post("/mcp", json=asked, headers={"accept": "application/json", "origin": "https://evil.example"})
    assert strange.status_code == 403


def paint(app, color, x=320):
    answer = app.post("/api/op", json={"op": "smart_fill", "camera": CAMERA, "points": [[x, 240]], "color": color})
    assert "error" not in answer.json()


def test_before_shows_the_paint_and_colours_of_then(app):
    session = app.session
    opened = app.get("/api/paint").content
    paint(app, 1)
    first = app.get("/api/paint").content
    send(app, "make it blue"), wait(app)
    session.brush(session.look("front"), [(500, 500)], 3, 3)  # splits triangles
    session.set_toolhead_color(1, "#123456")
    now = app.get("/api/paint").content
    log, version = session.log(), session.version

    then = app.get("/api/paint?before=1")
    assert then.content[4:] == first[4:]  # the first number is the version
    assert json.loads(then.headers["x-colors"])["1"] == "#FF0000" and then.headers["x-operation"] == "1"
    assert app.get("/api/paint?before=open").content[4:] == opened[4:]
    assert app.get("/api/paint").content == now and (session.log(), session.version) == (log, version)
    assert app.post("/api/op", json={"op": "undo"}).json()["left_to_undo"] == 1
    assert app.get("/api/paint").content[4:] == first[4:]


def test_before_a_message_that_is_not_there(app):
    assert app.get("/api/paint?before=9").status_code == 400
    assert app.get("/api/paint?before=x").status_code == 400


# ---------------------------------------------------------------- pictures, versions, looks, the check


def png(color="#AA5500"):
    data = io.BytesIO()
    Image.new("RGB", (1600, 900), color).save(data, "PNG")
    return "data:image/png;base64," + base64.b64encode(data.getvalue()).decode()


def test_a_picture_goes_along(app):
    assert "error" not in send(app, "", pictures=[png()]).json()
    mine = wait(app)["messages"][0]
    assert mine["text"] == "Paint it like this picture." and mine["pictures"][0].startswith("data:image/jpeg")
    first, text = app.told()[0]["content"]
    assert max(Image.open(io.BytesIO(base64.b64decode(first["source"]["data"]))).size) == 1200
    assert "come from him" in text["text"]
    assert "not a picture" in send(app, "x", pictures=["data:image/png;base64,AAAA"]).json()["error"]


def test_a_lost_conversation_is_told_again(app, tmp_path):
    send(app, "make the lid red"), wait(app)
    program = tmp_path / ("agent.py" if os.name == "nt" else "claude")
    program.write_text(program.read_text().replace('say({"type": "system"', 'if "--resume" in sys.argv: print("No conversation found with session ID", file=sys.stderr); sys.exit(1)\nsay({"type": "system"', 1))
    send(app, "and the box blue")
    answer = wait(app)["messages"][-1]
    assert answer["state"] == "done" and len(app.told()) == 3
    again = app.told()[-1]
    assert "--resume" not in again["arguments"] and "He: make the lid red" in again["content"][-1]["text"]
    assert again["content"][-1]["text"].endswith("and the box blue")


def test_a_lost_conversation_and_no_claude_any_more(app, tmp_path):
    send(app, "one"), wait(app)
    program = tmp_path / ("agent.py" if os.name == "nt" else "claude")
    program.write_text("#!" + sys.executable + '\nimport os, sys\nos.remove(__file__)\nsys.exit("No conversation found with session ID")')
    send(app, "two")
    answer = wait(app)["messages"][-1]
    assert answer["state"] == "failed" and answer["text"].startswith("Claude Code stopped without an answer.")


def test_a_stop_just_before_the_retry_holds(app, tmp_path):
    send(app, "one"), wait(app)
    program = tmp_path / ("agent.py" if os.name == "nt" else "claude")
    program.write_text(program.read_text().replace('say({"type": "system"', 'if "--resume" in sys.argv: sys.exit("No conversation found with session ID")\nsay({"type": "system"', 1))

    class Stops(list):  # what was said is read right before the retry
        def __getitem__(self, i):
            if isinstance(i, slice):
                app.talk.stop()
            return super().__getitem__(i)

    app.talk.messages = Stops(app.talk.messages)
    send(app, "two")
    assert wait(app)["messages"][-1]["state"] == "stopped" and len(app.told()) == 2  # the first and the lost one


def test_picking_a_variation_in_the_page(app):
    app.session.fill_all(1)
    app.session.propose([{"name": "Blue", "recolor": [{"over": 1, "to": 3}]}, {"name": "White", "recolor": [{"over": 1, "to": 4}]}])
    assert [v["name"] for v in app.get("/api/state").json()["variations"]] == ["Blue", "White"]
    shown = app.get("/api/paint?variation=1")
    assert shown.status_code == 200 and shown.content != app.get("/api/paint").content
    assert app.get("/api/paint?variation=7").status_code == 400
    assert app.post("/api/op", json={"op": "pick_variation", "number": 0}).json() == {"picked": "Blue"}
    assert set(app.session.paint.states) == {3} and app.get("/api/state").json()["variations"] == []
    send(app, "next"), wait(app)
    assert 'picked the variation "Blue"' in app.told()[-1]["content"][-1]["text"]


def test_the_check_runs_after_a_message_that_painted(app, monkeypatch):
    doubt = {"triangle": 0, "color": 2, "beside": 3, "mm2": 1.0, "point": [0, 0, 0]}
    monkeypatch.setattr(app.session, "check", lambda **_: {"repaired": 4, "doubts": [doubt, doubt]})
    send(app, "wait please"), wait(app, busy=True)
    app.post("/api/chat", json={"do": "stop"}), wait(app)
    send(app, "only look")
    assert not wait(app)["messages"][-1]["doubts"]

    start = chats.Claude.start

    def painting(self, *arguments):
        process = start(self, *arguments)
        app.session.fill_all(2)
        return process

    monkeypatch.setattr(chats.Claude, "start", painting)
    send(app, "paint")
    answer = wait(app)["messages"][-1]
    assert answer["repaired"] == 4 and len(answer["doubts"]) == 2
    app.post("/api/chat", json={"do": "doubts", "message": answer["id"], "which": [0], "fix": False})
    assert len(app.get("/api/chat").json()["messages"][-1]["doubts"]) == 1
    fixed = []
    monkeypatch.setattr(app.session, "fix_doubts", lambda doubts: fixed.append(doubts) or {})
    app.post("/api/chat", json={"do": "doubts", "message": answer["id"], "which": [0], "fix": True})
    assert fixed == [[doubt]] and app.get("/api/chat").json()["messages"][-1]["doubts"] == []


def test_a_look_goes_to_the_agent_with_its_pictures(app):
    app.session.fill_all(2)
    assert app.post("/api/op", json={"op": "save_look", "name": "Kit"}).json() == {"looks": ["Kit"]}
    send(app, "", look="Kit"), wait(app)
    content = app.told()[0]["content"]
    assert [c["type"] for c in content] == ["image", "image", "text"] and 'the look "Kit"' in content[-1]["text"]
    assert "no look" in send(app, "", look="Other").json()["error"] and not app.get("/api/chat").json()["busy"]


def test_names_reach_the_agent(app):
    app.session.fill_all(2)
    app.session.name_thing("block", "medium", [1])
    assert app.get("/api/state").json()["names"] == ["block"]
    send(app, "make the block red"), wait(app)
    assert "block = medium 1 (now mostly colour 2)" in app.told()[0]["content"][-1]["text"]
    app.post("/api/op", json={"op": "forget_name", "name": "block"})
    assert app.get("/api/state").json()["names"] == []


def test_the_print_check_uses_unsaved_paint(app, monkeypatch):
    from paintpilot import slicer

    seen = []

    def report(copy):
        other = Session()
        other.open(copy)
        seen.append(set(other.paint.states))
        return {"time": "1h"}

    monkeypatch.setattr(slicer, "print_report", report)
    app.session.fill_all(4)
    app.post("/api/print", json={})
    for _ in range(100):
        told = app.get("/api/print").json()
        if not told["busy"]:
            break
        time.sleep(0.05)
    assert told["error"] is None and told["result"] == {"time": "1h"} and seen == [{4}] and not told["old"] and app.session.unsaved()
    app.session.fill_all(3)
    assert app.get("/api/print").json()["old"]


def test_an_stl_gets_a_project_beside_it_once(app, tmp_path, monkeypatch, some_printers):
    from paintpilot import mixing, slicer

    monkeypatch.setattr(slicer, "available", lambda: True)  # as some_printers: PrusaSlicer is there,
    monkeypatch.setattr(mixing, "look_up", lambda *a: False)  # and is not asked about mixes
    model, made = tmp_path / "Skull.STL", []
    model.write_bytes(b"solid")

    def create(mesh, output, *settings):
        made.append((mesh, *settings))
        write_project3(output, [cube()])

    monkeypatch.setattr(slicer, "create_project", create)
    asked = app.post("/api/op", json={"op": "open", "path": str(model)}).json()
    assert asked["choose_printer"] == str(model) and asked["printer"] is None and not made
    assert "a.3mf" in app.get("/api/state").json()["project"]["path"]  # nothing changed yet
    told = app.post("/api/op", json={"op": "printer_options", "printer": MMU}).json()
    done = app.post("/api/op", json={"op": "open", "path": str(model), "setup": {k: told[k] for k in ("printer", "layer", "filament")}}).json()
    assert done["path"] == str(tmp_path / "Skull-painted.3mf") and done["made"] and made == [(str(model), MMU, "0.20mm SPEED @MK4S 0.4", "no tool", "Generic PLA@MK4S 0.4", 1.0)]
    app.session.fill_all(3)
    app.post("/api/op", json={"op": "save"})
    again = app.post("/api/op", json={"op": "open", "path": str(model)}).json()
    assert not again["made"] and len(made) == 1 and set(app.session.paint.states) == {3}
    assert model.read_bytes() == b"solid" and web.recent()[0] == done["path"]
    (tmp_path / "empty.stl").write_bytes(b"")
    for name, told in (("empty.stl", "is empty"), ("nothing.stl", "does not exist")):
        assert told in app.post("/api/op", json={"op": "open", "path": str(tmp_path / name)}).json()["error"]


# ------------------------------------------------------------ recorded answers in the example (spec 0037)


@pytest.fixture
def chest(tmp_path):
    """The example, open in a chat with a stand-in for Claude Code."""
    log, program = tmp_path / "told.jsonl", stand_in(tmp_path)
    session = Session()
    session.open(example.ready())
    talk = chats.Chat(session, chats.Claude(str(program)))
    talk.tools_at = "http://127.0.0.1:8737/mcp"
    with TestClient(web.build(session, talk), base_url="http://127.0.0.1:8737") as client:
        client.talk, client.session = talk, session
        client.told = lambda: [json.loads(x) for x in log.read_text().splitlines()]
        yield client
        talk.stop()


def look_of(session):
    """States, split triangles, colours and mixes."""
    return (session.paint.states.tolist(), {i: t.tolist() for i, t in session.paint.trees.items()},
            list(session.palette.colors), [dict(m) for m in session.palette.mixes])


def recorded(step):
    kept = example.recording()["steps"][step]
    return (np.frombuffer(base64.b64decode(kept["states"]), "<i2").tolist(),
            {int(i): t for i, t in kept["trees"].items()}, kept["colors"], kept["mixes"])


def play(app, step):
    return app.post("/api/chat", json={"do": "play", "step": step})


def test_play_and_take_back(chest):
    session = chest.session
    session.define_mix([(1, 0.5), (2, 0.5)])
    session.brush(session.look("front"), [(500, 500)], 3, 3)  # split triangles
    assert session.paint.trees
    seen = [look_of(session)]
    kept = example.recording()["steps"]
    for step in range(3):
        assert play(chest, step).status_code == 200
        assert look_of(session) == recorded(step)
        seen.append(look_of(session))
    messages = chest.get("/api/chat").json()["messages"]
    assert [m["who"] for m in messages] == ["you", "paintpilot"] * 3
    for number, step in enumerate(kept):
        asked, answer = messages[2 * number : 2 * number + 2]
        assert asked["text"] == step["say"] and asked["can_go_back"] and asked["spots"] == []
        assert answer["state"] == "done" and answer["recorded"] is True
        assert (answer["text"], answer["seconds"], answer["steps"]) == (step["answer"], step["seconds"], step["tools"])
    for number in (2, 1, 0):
        assert "error" not in chest.post("/api/chat", json={"do": "back", "message": 2 * number + 1}).json()
        assert look_of(session) == seen[number]


def test_play_is_one_undo_step(chest):
    session = chest.session
    seen = [look_of(session)]
    for step in range(3):
        steps = len(session.done)
        play(chest, step)
        assert len(session.done) == steps + 1
        assert session.done[-1].text == f"Recorded: {example.recording()['steps'][step]['say']}"
        seen.append(look_of(session))
    assert seen[3][2] != seen[2][2]  # the ghost chest loads other filaments
    for level in (2, 1, 0):
        session.undo()
        assert look_of(session) == seen[level]
    for level in (1, 2, 3):
        session.redo()
        assert look_of(session) == seen[level]
    assert session.unsaved()


def test_play_only_in_the_example(app):
    before = look_of(app.session)
    answer = play(app, 0)
    assert answer.status_code == 400 and answer.json()["error"] == "Only the example has recorded answers."
    assert look_of(app.session) == before and app.get("/api/chat").json()["messages"] == []


def test_play_while_busy(chest):
    send(chest, "please wait")
    wait(chest, busy=True)
    before = look_of(chest.session)
    answer = play(chest, 0)
    assert answer.json()["error"] == "Still working on your last message. Wait, or stop it."
    assert look_of(chest.session) == before and len(chest.get("/api/chat").json()["messages"]) == 2


def test_play_a_step_that_is_not_there(chest):
    for step in (-1, 3):
        assert play(chest, step).status_code == 400
    assert chest.get("/api/chat").json()["messages"] == [] and chest.session.operations == 0


def test_played_after_painting_by_hand(chest):
    session = chest.session
    session.fill_all(4)
    by_hand = look_of(session)
    play(chest, 0)
    assert look_of(session) == recorded(0)
    session.undo()
    assert look_of(session) == by_hand


def test_the_note_for_claude(chest):
    play(chest, 0)
    play(chest, 1)
    send(chest, "echo"), wait(chest)
    told = chest.told()[-1]["content"][-1]["text"]
    note = "[The user played a recorded answer. You did not paint that yourself. Look at the model before you go on.]"
    assert told.count(note) == 1 and "painted by hand" not in told


def test_recorded_is_remembered(chest):
    session = chest.session
    seen = [look_of(session)]
    for step in range(3):
        play(chest, step)
        seen.append(look_of(session))
    memory.write(session, chest.talk)
    again = Session()
    again.open(example.ready())
    talk = chats.Chat(again)
    memory.recall(again, talk)
    assert [m.get("recorded") for m in talk.state()["messages"]] == [None, True] * 3
    assert look_of(again) == seen[3]
    again.undo()
    assert look_of(again) == seen[2]  # colours too, after a restart
    again.redo()
    assert look_of(again) == seen[3]


def remembered(chest):
    """The example as it comes back after a restart."""
    memory.write(chest.session, chest.talk)
    again = Session()
    again.open(example.ready())
    memory.recall(again, chats.Chat(again))
    return again


def test_redo_keeps_a_mix_made_after_a_played_answer(chest):
    session = chest.session
    session.define_mix([(1, 0.5), (2, 0.5)])
    play(chest, 0)  # the recording has no mixes
    assert session.define_mix([(3, 0.5), (4, 0.5)])["id"] == 6
    session.fill_all(6)
    seen = look_of(session)
    session.undo(2)
    session.redo(2)
    assert look_of(session) == seen


def test_redo_keeps_a_filament_changed_after_a_played_answer(chest):
    session = chest.session
    play(chest, 2)  # the ghost chest loads other filaments
    session.set_toolhead_color(5, "#00FF00")
    seen = look_of(session)
    session.undo()
    assert session.palette.colors == list(example.COLORS)
    session.redo()
    assert look_of(session) == seen


def test_undo_keeps_a_filament_changed_before_redo(chest):
    session = chest.session
    play(chest, 2)  # the ghost chest loads other filaments
    session.undo()
    session.set_toolhead_color(5, "#00FF00")
    seen = look_of(session)
    session.redo()
    assert look_of(session) == recorded(2)
    session.undo()
    assert look_of(session) == seen


def test_redo_keeps_the_colours_of_several_played_answers(chest):
    session = chest.session
    for step in range(3):
        session.set_toolhead_color(5, f"#0000{step}0")  # so that every step has colours of its own to put back
        play(chest, step)
    session.set_toolhead_color(5, "#00FF00")
    seen = look_of(session)
    session.undo(3)
    session.redo(3)
    assert look_of(session) == seen


def test_redo_and_undo_keep_colours_after_a_restart(chest):
    session = chest.session
    play(chest, 2)
    session.set_toolhead_color(5, "#00FF00")
    played = look_of(session)
    session.undo()
    again = remembered(chest)
    again.redo()
    assert look_of(again) == played

    session.redo()
    session.undo()
    session.set_toolhead_color(5, "#FF00FF")
    by_hand = look_of(session)
    session.redo()
    again = remembered(chest)
    again.undo()
    assert look_of(again) == by_hand


def test_the_warning_about_mixes_is_in_the_answer(app, monkeypatch):
    mixed = {"limit_mm2": 150.0, "found": 1, "mm2": 400.0, "percent": 16.7, "colors": [{"color": 6, "mm2": 400.0}]}
    start = chats.Claude.start

    def painting(self, *arguments):
        process = start(self, *arguments)
        app.session.fill_all(2 if app.session.paint.states[0] != 2 else 3)
        return process

    monkeypatch.setattr(chats.Claude, "start", painting)
    monkeypatch.setattr(app.session, "check", lambda **_: {"repaired": 0, "doubts": [], "mixed": mixed})
    send(app, "paint")
    assert wait(app)["messages"][-1]["mixed"] == mixed
    monkeypatch.setattr(app.session, "check", lambda **_: {"repaired": 0, "doubts": [], "mixed": None})
    send(app, "paint again")
    assert "mixed" not in wait(app)["messages"][-1]


def said(app, run=-1):
    """The text that came with a message, the notes in front of it included."""
    return app.told()[run]["content"][-1]["text"]


def test_normal_adds_nothing(app):
    app.post("/api/chat", json={"do": "send", "text": "make it red"})
    state = wait(app)
    assert said(app) == "make it red"
    assert state["pace"] == "normal" and state["paces"] == {"quick": "Quick", "normal": "Normal"}
    assert [m["pace"] for m in state["messages"]] == ["normal", "normal"]


def test_quick_is_told_every_time(app):
    send(app, "one", pace="quick"), wait(app), send(app, "two", pace="quick"), wait(app)
    assert said(app, 0).startswith("[" + chats.QUICK_NOTE + "]\n") and said(app, 1).startswith("[" + chats.QUICK_NOTE + "]\n")
    assert said(app, 1).endswith("two") and "--resume" in app.told()[1]["arguments"]
    state = app.get("/api/chat").json()
    assert state["pace"] == "quick" and [m["pace"] for m in state["messages"]] == ["quick"] * 4


def test_back_to_normal_is_told_once(app):
    for text, pace in (("one", "quick"), ("two", "normal"), ("three", "normal")):
        send(app, text, pace=pace), wait(app)
    assert said(app, 1).startswith("[" + chats.NORMAL_NOTE + "]\n") and said(app, 1).endswith("two")
    assert "Pace:" not in said(app, 2)


def test_a_chosen_pace_is_news(app):
    """The memory is written, and pages draw again, only when the version rises."""
    app.talk.set_pace("quick")
    version = app.talk.version
    app.talk.set_pace("normal")
    assert app.talk.version > version


def test_the_pace_note_comes_first(app):
    send(app, "one", pace="quick"), wait(app)
    for text, pace, note in (("two", "quick", chats.QUICK_NOTE), ("three", "normal", chats.NORMAL_NOTE)):
        app.session.fill_all(4 if pace == "quick" else 3)
        send(app, text, pace=pace), wait(app)
        told = said(app)
        assert told.startswith(f"[{note}]\n") and "painted by hand" in told and "looking at view" in told


def test_the_pace_during_work(app):
    send(app, "wait please"), wait(app, busy=True)
    assert app.post("/api/chat", json={"do": "pace", "pace": "quick"}).json() == {"pace": "quick"}
    state = app.get("/api/chat").json()
    assert state["busy"] and state["pace"] == "quick" and state["messages"][-1]["pace"] == "normal"
    app.post("/api/chat", json={"do": "stop"})
    state = wait(app)
    assert state["pace"] == "quick" and state["messages"][-1]["pace"] == "normal"  # also when it is over


def test_an_unknown_pace(app):
    app.post("/api/chat", json={"do": "pace", "pace": "quick"})
    for unknown in ("slow", "", ["quick"], [], {"a": 1}):
        for answer in (send(app, "one", pace=unknown, model="opus"), app.post("/api/chat", json={"do": "pace", "pace": unknown})):
            assert answer.status_code == 400 and answer.json()["error"] == "pace is quick, normal", unknown
    state = app.get("/api/chat").json()
    assert state["messages"] == [] and state["pace"] == "quick" and state["model"] == "sonnet"
