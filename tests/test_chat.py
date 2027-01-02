import base64
import io
import json
import os
import sys
import threading
import time
import traceback
from pathlib import Path

import numba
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
import json, os, re, sys, time
told = json.loads(sys.stdin.buffer.readline())
given = {{x: open(sys.argv[sys.argv.index(x) + 1], encoding="utf-8").read() for x in ("--system-prompt-file", "--mcp-config")}}
open({log!r}, "a").write(json.dumps({{"arguments": sys.argv[1:], "given": given, "content": told["message"]["content"]}}) + "\\n")
text = told["message"]["content"][-1]["text"]
do = text
for kind, wanted in ((".all", True), (".rounds", text.startswith("[Round ") or "\\n[Round " in text)):
    if wanted and os.path.exists({log!r} + kind):
        do += open({log!r} + kind, encoding="utf-8").read()
number = re.search(r"^\\[Round (\\d)", text, re.M)
if number and os.path.exists({log!r} + ".round" + number[1]):
    do += open({log!r} + ".round" + number[1], encoding="utf-8").read()
def say(x): sys.stdout.buffer.write((json.dumps(x, ensure_ascii=False) + "\\n").encode()), sys.stdout.flush()
if "lost" in do and "--resume" in sys.argv: sys.exit("No conversation found with session ID")
say({{"type": "system", "session_id": "abc"}})
say({{"type": "assistant", "message": {{"content": [{{"type": "tool_use", "name": "mcp__paintpilot__match_color", "input": {{}}}}]}}}})
for tool in re.findall(r"call_(\w+)", do): say({{"type": "assistant", "message": {{"content": [{{"type": "tool_use", "name": "mcp__paintpilot__" + tool, "input": {{}}}}]}}}})
if "wait" in do: time.sleep(60)
if "echo" in text: say({{"type": "result", "result": text[-6:], "session_id": "abc", "is_error": False}}), sys.exit()
if "break" in do: sys.exit("not signed in")
answer = "" if "say_nothing" in do else "  \\n " if "say_spaces" in do else "Second." if "say_second" in do else "Done, #FF0000."
say({{"type": "result", "result": answer, "session_id": "abc", "is_error": False}})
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


def wait(app, busy=False, within=60):
    deadline = time.monotonic() + within  # a busy machine is slow; a chat that is ready returns at once
    cpu, state = time.process_time(), None
    while time.monotonic() < deadline:
        state = app.get("/api/chat").json()
        if state["busy"] == busy and (not busy or state["messages"][-1]["steps"]):
            return state
        time.sleep(0.05)
    raise AssertionError(f"the chat did not get ready within {within} s\n" + what_it_was_doing(app.talk, state, time.process_time() - cpu))


def what_it_was_doing(talk, state, cpu):
    """For a wait that ran out, so that a hang (hardly any CPU, stacks that stand still) can be told from a slow machine.
    Files are named without their folder: nothing personal goes into a log."""
    state = state or talk.state()
    last = {k: v[:80] if isinstance(v, str) else v for k, v in (state["messages"] or [{}])[-1].items() if k not in ("spots", "pictures", "doubts")}
    process = talk.running
    stand_in = "none" if process is None else "still running" if process.poll() is None else f"ended with {process.returncode}"
    load = ", ".join(f"{x:.1f}" for x in os.getloadavg()) if hasattr(os, "getloadavg") else "unknown"
    try:
        layer = numba.threading_layer()
    except ValueError:
        layer = "none started"
    told = [f"busy={state['busy']}, {len(state['messages'])} messages, the last: {last}", f"stand-in: {stand_in}",
            f"CPU seconds of this process meanwhile: {cpu:.1f}; load average: {load}; cores: {os.cpu_count()}; numba threads: {layer}"]
    frames = sys._current_frames()
    for thread in threading.enumerate():
        if thread.ident in frames:
            stack = traceback.extract_stack(frames[thread.ident])[-15:]
            told += [f"thread {thread.name}:"] + [f"  {os.path.basename(f.filename)}:{f.lineno} in {f.name}" for f in stack]
    return "\n".join(told)


def send(app, text, **more):
    return app.post("/api/chat", json={"do": "send", "text": text, "camera": CAMERA, **more})


def test_a_chat_that_does_not_get_ready_says_what_it_was_doing(app):
    send(app, "wait please"), wait(app, busy=True)
    with pytest.raises(AssertionError) as told:
        wait(app, within=1)  # it is still at work: the stand-in sleeps
    text = str(told.value)
    assert text.startswith("the chat did not get ready within 1 s")
    assert "busy=True" in text and "'state': 'working'" in text and "'steps': 1" in text
    assert "stand-in: still running" in text and "CPU seconds of this process meanwhile" in text
    assert "paintpilot-job-1" in text and "in _read" in text  # the stacks: the job follows the stand-in
    assert str(Path(__file__).parent) not in text and str(Path(chats.__file__).parent) not in text
    app.post("/api/chat", json={"do": "stop"})
    wait(app)


def test_idle_numba_threads_sleep_in_the_tests():
    """CI runs one worker per core, and each worker has numba threads for every core. On Linux those threads are
    OpenMP's, and they spin while they wait unless told to sleep: a test of a second then took over a minute, and
    the chat "did not get ready". The value has to be there before OpenMP is loaded, so conftest.py sets it."""
    assert os.environ.get("OMP_WAIT_POLICY") == "PASSIVE"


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
    assert state["pace"] == "normal" and state["paces"] == {"quick": "Quick", "normal": "Normal", "detailed": "Detailed"}
    assert [m["pace"] for m in state["messages"]] == ["normal", "normal"]


def test_quick_is_told_every_time(app):
    send(app, "one", pace="quick"), wait(app), send(app, "two", pace="quick"), wait(app)
    assert said(app, 0).startswith("[" + chats.QUICK_NOTE + "]\n") and said(app, 1).startswith("[" + chats.QUICK_NOTE + "]\n")
    assert said(app, 1).endswith("two") and "--resume" in app.told()[1]["arguments"]
    state = app.get("/api/chat").json()
    assert state["pace"] == "quick" and [m["pace"] for m in state["messages"]] == ["quick"] * 4


def test_quick_may_change_filaments_with_his_yes():
    assert "may you change toolhead colours without his yes;" in chats.QUICK_NOTE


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
            assert answer.status_code == 400 and answer.json()["error"] == "pace is quick, normal, detailed", unknown
    state = app.get("/api/chat").json()
    assert state["messages"] == [] and state["pace"] == "quick" and state["model"] == "sonnet"


# ---------------------------------------------------------------- Detailed: rounds until the model was looked at (spec 0050)

HALVES = "You did not look for half painted parts yet. Use find_half_painted. Not all it lists is wrong: a part can hold two things."


def round_text(number, *open_lines):
    return (f"[Round {number}, from the app, not from him. {' '.join(open_lines)} Keep the colours. "
            "Then answer him again, about the whole job, in the same way.]")


def looked_line(percent):
    return f"You looked at {percent}% of the surface up close. Go on with inspect until left is 0, and repair what you see."


def painting(monkeypatch, app, *paints):
    """Every start of the agent paints: the first start with the first of ``paints``, and so on; the last one stays."""
    start, starts = chats.Claude.start, []

    def painted(self, *arguments):
        process = start(self, *arguments)
        if paints:
            paints[min(len(starts), len(paints) - 1)](app.session)
        starts.append((process, set(app.session.toured)))
        return process

    monkeypatch.setattr(chats.Claude, "start", painted)
    return starts


def measuring(monkeypatch, app, *rows, also=None):
    """``Session.care`` gives these (looked, bare), one per measurement; the last one stays."""
    asked = []

    def care():
        looked, bare = rows[min(len(asked), len(rows) - 1)]
        message = app.talk.messages[-1]
        asked.append((app.talk.busy, message["state"], message.get("step")))
        if also:
            also()
        return {"looked": looked, "left": 0 if looked >= 95 else 100 - int(looked), "close_ups": int(looked), "bare": bare}

    monkeypatch.setattr(app.session, "care", care, raising=False)
    return asked


def part(share, color=2):
    """Paint about this share of the cube."""

    def paint_it(session):
        mask = np.zeros(len(session.paint.states), bool)
        mask[: round(share * len(mask))] = True
        session._commit("part", color, [session.paint.fill_change(mask, color)])

    return paint_it


def whole(app, text="", **more):
    return send(app, text, whole=True, **more)


def in_the_rounds(app, tmp_path, what):
    (tmp_path / "told.jsonl.rounds").write_text(what, encoding="utf-8")


def done(app):
    state = wait(app)
    return state, state["messages"][-1]


def test_finish_in_detail(app, monkeypatch):
    starts = painting(monkeypatch, app, part(0.6))
    send(app, "a draft", pace="quick"), wait(app)
    assert done(app)[1]["painted"] is True
    app.session.tour, app.session.toured = (10.0, [{"covered": 1.0}], np.zeros(48, int)), {0}
    measuring(monkeypatch, app, (97.0, 0.0))
    whole(app, pace="nonsense")  # a pace that is given too is ignored
    state, answer = done(app)
    told = said(app, 1)
    assert told.startswith(f"[{chats.DETAILED_NOTE} {chats.WHOLE_NOTE}]\n") and told.endswith("Finish this in detail.")
    assert "--resume" in app.told()[1]["arguments"]
    assert state["pace"] == "quick" and state["messages"][-2]["text"] == "Finish this in detail."
    assert [m["pace"] for m in state["messages"][-2:]] == ["detailed", "detailed"]
    assert starts[1][1] == set()  # a new tour when the agent starts


def test_the_detailed_pace_tells_what_he_asked_only(app, monkeypatch):
    painting(monkeypatch, app)
    send(app, "make it red", pace="detailed"), wait(app)
    assert said(app).startswith(f"[{chats.DETAILED_NOTE} {chats.THING_NOTE}]\n") and said(app).endswith("make it red")
    send(app, "two", pace="detailed"), wait(app)
    send(app, "three", pace="normal"), wait(app)
    assert said(app).startswith(f"[{chats.NORMAL_NOTE}]\n")
    send(app, "four", pace="normal"), wait(app)
    assert said(app).endswith("four") and "Pace:" not in said(app)


def test_normal_after_finish_in_detail_is_told(app, monkeypatch):
    painting(monkeypatch, app)
    whole(app), wait(app)
    send(app, "a belt"), wait(app)
    assert said(app).startswith(f"[{chats.NORMAL_NOTE}]\n")


def test_rounds_until_it_is_good(app, monkeypatch):
    starts = painting(monkeypatch, app, part(0.6))
    asked = measuring(monkeypatch, app, (0.0, 0.0), (60.0, 0.0), (97.0, 0.0))
    whole(app)
    state, answer = done(app)
    assert len(starts) == 3 and len(app.told()) == 3
    assert said(app, 1) == round_text(2, looked_line(0), HALVES)
    assert said(app, 2) == round_text(3, looked_line(60))
    assert all("--resume" in t["arguments"] for t in app.told()[1:])
    assert answer["rounds"] == 3 and answer["looked"] == 97.0 and answer["bare"] == 0.0 and "limit" not in answer
    assert answer["state"] == "done" and answer["steps"] == 3 and answer["text"] == "Done, #FF0000."
    assert len(state["messages"]) == 2
    assert asked == [(True, "working", "Measuring")] * 3


def test_the_step_names_the_round(app, monkeypatch, tmp_path):
    painting(monkeypatch, app)
    measuring(monkeypatch, app, (0.0, 0.0))
    in_the_rounds(app, tmp_path, "call_inspect wait")
    whole(app)
    for _ in range(200):
        state = app.get("/api/chat").json()
        if state["messages"][-1].get("step") == "Round 2: Checking up close":
            break
        time.sleep(0.05)
    assert state["messages"][-1]["step"] == "Round 2: Checking up close" and state["busy"]


def test_good_at_once_ends_it(app, monkeypatch, tmp_path):
    starts = painting(monkeypatch, app)
    measuring(monkeypatch, app, (97.0, 0.2))
    (tmp_path / "told.jsonl.all").write_text("call_find_half_painted", encoding="utf-8")
    whole(app)
    answer = done(app)[1]
    assert len(starts) == 1 and answer["rounds"] == 1 and answer["looked"] == 97.0 and "limit" not in answer


def test_bare_surface_is_told_once(app, monkeypatch):
    starts = painting(monkeypatch, app)
    measuring(monkeypatch, app, (97.0, 12.0))
    whole(app)
    answer = done(app)[1]
    assert len(starts) == 2 and said(app, 1) == round_text(2, "12.0% of the surface has no paint. Paint it, or leave it when it is meant to be bare.", HALVES)
    assert answer["rounds"] == 2 and answer["bare"] == 12.0 and "limit" not in answer


def test_no_progress_ends_it(app, monkeypatch):
    starts = painting(monkeypatch, app)
    measuring(monkeypatch, app, (40.0, 0.0), (40.5, 0.0))
    whole(app)
    answer = done(app)[1]
    assert len(starts) == 2 and answer["looked"] == 40.5 and answer["limit"] == "stuck"


def test_all_looked_at_is_not_told_again(app, monkeypatch):
    """With left 0 there is nothing to go on with."""
    starts = painting(monkeypatch, app)
    monkeypatch.setattr(app.session, "care", lambda: {"looked": 90.0, "left": 0, "close_ups": 0, "bare": 0.0}, raising=False)
    whole(app)
    assert done(app)[1]["looked"] == 90.0 and len(starts) == 2 and said(app, 1) == round_text(2, HALVES)


def test_the_limits(app, monkeypatch):
    starts = painting(monkeypatch, app)
    measuring(monkeypatch, app, *[(x, 0.0) for x in (10.0, 20.0, 30.0, 40.0, 50.0)])
    whole(app)
    answer = done(app)[1]
    assert len(starts) == 5 and answer["rounds"] == 5 and answer["limit"] == "rounds" and answer["looked"] == 50.0
    assert said(app, 4).startswith("[Round 5, ")


def test_no_round_after_twenty_minutes(app, monkeypatch):
    starts = painting(monkeypatch, app)

    def late():
        app.talk.messages[-1]["started"] -= 21 * 60

    measuring(monkeypatch, app, (10.0, 0.0), also=late)
    whole(app)
    answer = done(app)[1]
    assert len(starts) == 1 and answer["rounds"] == 1 and answer["limit"] == "time" and answer["seconds"] >= 1260


def test_twenty_minutes_and_nothing_open_is_no_limit(app, monkeypatch, tmp_path):
    painting(monkeypatch, app)
    (tmp_path / "told.jsonl.all").write_text("call_find_half_painted", encoding="utf-8")

    def late():
        app.talk.messages[-1]["started"] -= 21 * 60

    measuring(monkeypatch, app, (99.0, 0.0), also=late)
    whole(app)
    assert "limit" not in done(app)[1]


def test_stop_between_rounds(app, monkeypatch):
    starts, go, measured = painting(monkeypatch, app), threading.Event(), threading.Event()
    measuring(monkeypatch, app, (10.0, 0.0), also=lambda: (measured.set(), go.wait(20)))
    whole(app)
    assert measured.wait(20)
    assert app.post("/api/chat", json={"do": "stop"}).json() == {"stopped": True}
    assert "Still working" in send(app, "at once").json()["error"]  # until the old job has ended
    go.set()
    answer = done(app)[1]
    assert len(starts) == 1 and answer["state"] == "stopped" and answer["text"].startswith("Stopped.")
    assert "looked" not in answer and "limit" not in answer and answer["rounds"] == 1
    send(app, "two"), wait(app)
    state, answer = done(app)
    assert len(starts) == 2 and answer["state"] == "done" and len(state["messages"]) == 4 and "rounds" not in answer


def test_stop_during_a_round(app, monkeypatch, tmp_path):
    starts = painting(monkeypatch, app)
    measuring(monkeypatch, app, (10.0, 0.0))
    in_the_rounds(app, tmp_path, "wait")
    whole(app)
    for _ in range(200):
        if app.get("/api/chat").json()["messages"][-1].get("step") == "Round 2: Painting":
            break
        time.sleep(0.05)
    app.post("/api/chat", json={"do": "stop"})
    answer = done(app)[1]
    assert answer["state"] == "stopped" and len(starts) == 2 and "limit" not in answer
    assert starts[1][0].wait(10) != 0


def test_stop_at_the_moment_a_round_starts(app, monkeypatch, tmp_path):
    starts = painting(monkeypatch, app)
    measuring(monkeypatch, app, (10.0, 0.0))
    in_the_rounds(app, tmp_path, "wait")
    painted = chats.Claude.start

    def stopped_meanwhile(self, *arguments):
        process = painted(self, *arguments)
        if len(starts) == 2:
            threading.Thread(target=app.talk.stop, daemon=True).start()
            time.sleep(0.3)  # the other thread gets as far as it can
        return process

    monkeypatch.setattr(chats.Claude, "start", stopped_meanwhile)
    whole(app)
    answer = done(app)[1]  # would take a minute when the new round was not ended
    assert answer["state"] == "stopped" and len(starts) == 2


def test_another_project_during_a_job(app, monkeypatch, tmp_path):
    other = write_project3(tmp_path / "b.3mf", [cube()])
    starts = painting(monkeypatch, app)
    measured = threading.Event()
    measuring(monkeypatch, app, (10.0, 0.0), also=lambda: (app.session.open(other), measured.set()))  # not by the page: nobody stops
    whole(app)
    assert measured.wait(20)
    for _ in range(100):  # the page does not ask meanwhile: the job itself has to notice
        if not any(t.name.startswith("paintpilot-job") for t in threading.enumerate()):
            break
        time.sleep(0.05)
    state = app.get("/api/chat").json()
    assert len(starts) == 1 and state["messages"] == [] and not state["busy"]


def test_all_rounds_are_taken_back_at_once(app, monkeypatch):
    s = app.session
    s.fill_all(1)
    before = look_of(s)

    def recoloured(session):
        session.fill_all(4)
        session.set_toolhead_color(1, "#123456")

    painting(monkeypatch, app, lambda x: x.fill_all(2), lambda x: x.fill_all(3), recoloured)
    measuring(monkeypatch, app, (10.0, 0.0), (20.0, 0.0), (99.0, 0.0))
    whole(app)
    state = done(app)[0]
    assert set(s.paint.states) == {4} and len(state["messages"]) == 2
    app.post("/api/chat", json={"do": "back", "message": 1})
    assert look_of(s) == before


def test_a_small_thing_gets_one_extra_round(app, monkeypatch):
    starts = painting(monkeypatch, app, part(0.1))
    asked = measuring(monkeypatch, app, (10.0, 50.0))
    send(app, "make the belt brown", pace="detailed")
    answer = done(app)[1]
    assert len(starts) == 2 and said(app, 1) == f"[{chats.AGAIN_NOTE}]" and asked == []
    assert answer["rounds"] == 2 and "looked" not in answer and "bare" not in answer and "limit" not in answer


def test_no_extra_round_after_twenty_minutes(app, monkeypatch):
    def slow(session):
        part(0.1)(session)

    starts = painting(monkeypatch, app, slow)
    read = chats.Chat._read

    def late(self, process, answer, *more):
        result = read(self, process, answer, *more)
        answer["started"] -= 21 * 60
        return result

    monkeypatch.setattr(chats.Chat, "_read", late)
    send(app, "make the belt brown", pace="detailed")
    answer = done(app)[1]
    assert len(starts) == 1 and answer["rounds"] == 1 and "limit" not in answer


@pytest.mark.parametrize("first, what", [(part(0.6), ""), (part(0.1), "call_inspect")])
def test_what_makes_it_the_whole_model(app, monkeypatch, tmp_path, first, what):
    painting(monkeypatch, app, first)
    asked = measuring(monkeypatch, app, (97.0, 0.0))
    (tmp_path / "told.jsonl.all").write_text(what + " call_find_half_painted", encoding="utf-8")
    send(app, "paint it", pace="detailed")
    answer = done(app)[1]
    assert asked and answer["looked"] == 97.0 and answer["rounds"] == 1


def test_the_whole_model_is_decided_once(app, monkeypatch):
    starts = painting(monkeypatch, app, part(0.1), part(0.9, color=3))
    asked = measuring(monkeypatch, app, (10.0, 0.0))
    send(app, "a small thing", pace="detailed")
    assert done(app)[1]["rounds"] == 2 and len(starts) == 2 and asked == []


@pytest.mark.parametrize("what", ["", "call_inspect"])
def test_a_question_gets_no_round(app, monkeypatch, tmp_path, what):
    starts = painting(monkeypatch, app)
    (tmp_path / "told.jsonl.all").write_text(what, encoding="utf-8")
    asked = measuring(monkeypatch, app, (10.0, 0.0))
    send(app, "what would you do?", pace="detailed")
    answer = done(app)[1]
    assert len(starts) == 1 and asked == [] and answer["rounds"] == 1 and answer["painted"] is False


def test_other_paces_get_no_round(app, monkeypatch):
    starts = painting(monkeypatch, app, part(0.9), lambda x: None)
    for pace in ("quick", "normal"):
        send(app, "paint", pace=pace)
        answer = done(app)[1]
        assert "rounds" not in answer and answer["painted"] is (pace == "quick")
    assert len(starts) == 2


def test_a_round_that_fails(app, monkeypatch, tmp_path):
    starts = painting(monkeypatch, app, part(0.6), part(0.9, color=3))
    asked = measuring(monkeypatch, app, (10.0, 0.0), (33.0, 0.0))
    in_the_rounds(app, tmp_path, "break")
    whole(app)
    answer = done(app)[1]
    assert len(starts) == 2 and answer["state"] == "done" and answer["text"] == "Done, #FF0000."
    assert answer["limit"] == "trouble" and answer["rounds"] == 1 and answer["looked"] == 33.0 and len(asked) == 2
    assert (app.session.paint.states == 3).sum() == round(0.9 * 48)


def test_a_round_that_cannot_start(app, monkeypatch):
    starts = painting(monkeypatch, app)
    measuring(monkeypatch, app, (10.0, 0.0))
    painted = chats.Claude.start

    def gone(self, *arguments):
        if starts:
            raise OSError("gone")
        return painted(self, *arguments)

    monkeypatch.setattr(chats.Claude, "start", gone)
    whole(app)
    answer = done(app)[1]
    assert answer["state"] == "done" and answer["limit"] == "trouble" and answer["rounds"] == 1


def test_a_measurement_that_fails_does_not_hang_the_chat(app, monkeypatch):
    painting(monkeypatch, app)

    def broken():
        raise ValueError("no")

    monkeypatch.setattr(app.session, "care", broken, raising=False)
    whole(app)
    answer = done(app)[1]
    assert answer["state"] == "done" and answer["rounds"] == 1 and "looked" not in answer and "limit" not in answer


def test_a_first_round_that_fails(app, monkeypatch, tmp_path):
    starts = painting(monkeypatch, app)
    (tmp_path / "told.jsonl.all").write_text("break", encoding="utf-8")
    whole(app)
    answer = done(app)[1]
    assert answer["state"] == "failed" and len(starts) == 1 and "rounds" not in answer


def test_a_conversation_lost_between_rounds(app, monkeypatch, tmp_path):
    starts = painting(monkeypatch, app, part(0.6))
    measuring(monkeypatch, app, (10.0, 0.0), (99.0, 0.0))
    in_the_rounds(app, tmp_path, "lost")
    whole(app, "finish the chest")
    answer = done(app)[1]
    assert len(starts) == 3 and answer["state"] == "done" and answer["rounds"] == 2 and "limit" not in answer
    again = app.told()[-1]
    assert "--resume" not in again["arguments"]
    told = again["content"][-1]["text"]
    assert "He: finish the chest" in told and "You: Done, #FF0000." in told
    assert f"[{chats.DETAILED_NOTE} {chats.WHOLE_NOTE}]" in told and told.endswith(round_text(2, looked_line(10), HALVES))


def test_the_check_and_the_names_run_once_after_all_rounds(app, monkeypatch):
    painting(monkeypatch, app, lambda x: x.fill_all(2), lambda x: x.fill_all(3))
    measuring(monkeypatch, app, (10.0, 0.0), (99.0, 0.0))
    seen = []
    monkeypatch.setattr(app.session, "check", lambda **before: seen.append((before["operation"], set(app.session.paint.states.tolist()))) or {"repaired": 1, "doubts": []})
    monkeypatch.setattr(app.session, "name_painted", lambda operation: seen.append(operation))
    whole(app)
    answer = done(app)[1]
    assert seen == [0, (0, {3})] and answer["repaired"] == 1


def test_go_on_while_close_ups_are_left():
    care = {"looked": 97.0, "left": 20, "close_ups": 30, "bare": 0.0}
    called = {"find_half_painted"}
    assert chats._still_open(care, 21, called, set()) == [looked_line(97)]
    assert not chats._still_open(care, 30, called, set())
    assert chats._still_open(care, None, called, set()) == [looked_line(97)]
    assert chats._still_open({**care, "left": None}, 30, called, set()) == [looked_line(97)]
    assert not chats._still_open({**care, "left": 0}, 21, called, set())


def test_a_round_that_cannot_be_followed_does_not_hang_the_chat(app, monkeypatch, tmp_path):
    starts = painting(monkeypatch, app)
    measuring(monkeypatch, app, (10.0, 0.0))
    in_the_rounds(app, tmp_path, "wait")
    read, reads = chats.Chat._read, []

    def broken(self, *arguments):
        reads.append(1)
        if len(reads) == 2:
            raise KeyError("message")  # an event of a shape that was not expected
        return read(self, *arguments)

    monkeypatch.setattr(chats.Chat, "_read", broken)
    whole(app)
    answer = done(app)[1]
    assert answer["state"] == "done" and answer["limit"] == "trouble" and answer["rounds"] == 1
    assert starts[1][0].wait(10) != 0  # not left behind


def in_round(tmp_path, number, what):
    (tmp_path / f"told.jsonl.round{number}").write_text(what, encoding="utf-8")


@pytest.mark.parametrize("nothing", ["say_nothing", "say_spaces"])
def test_a_round_without_an_answer_keeps_the_text_before(app, monkeypatch, tmp_path, nothing):
    starts = painting(monkeypatch, app)
    measuring(monkeypatch, app, (10.0, 0.0), (60.0, 0.0), (99.0, 0.0))
    in_round(tmp_path, 2, "say_second")
    in_round(tmp_path, 3, nothing)
    whole(app)
    answer = done(app)[1]
    assert len(starts) == 3 and answer["state"] == "done" and answer["text"] == "Second."
    assert answer["rounds"] == 3 and "limit" not in answer  # it gave a good result


def test_after_a_round_without_an_answer_the_next_one_hears_the_text_before(app, monkeypatch, tmp_path):
    starts = painting(monkeypatch, app)
    measuring(monkeypatch, app, (10.0, 0.0), (60.0, 0.0), (99.0, 0.0))
    in_round(tmp_path, 2, "say_nothing")
    in_round(tmp_path, 3, "lost")
    whole(app)
    answer = done(app)[1]
    assert len(starts) == 4 and answer["rounds"] == 3 and answer["text"] == "Done, #FF0000."
    assert "You: Done, #FF0000." in said(app)


def test_a_first_answer_that_is_empty_stays_as_it_was(app, monkeypatch):
    painting(monkeypatch, app)
    send(app, "say_nothing", pace="detailed")
    assert done(app)[1]["text"].startswith("Claude Code stopped without an answer.")


def test_a_look_for_half_painted_parts_counts_for_the_whole_job(app, monkeypatch):
    painting(monkeypatch, app)
    measuring(monkeypatch, app, (10.0, 0.0), (60.0, 0.0), (99.0, 0.0))
    whole(app, "call_find_half_painted")  # in the first round only
    assert done(app)[1]["rounds"] == 3
    assert said(app, 1) == round_text(2, looked_line(10)) and said(app, 2) == round_text(3, looked_line(60))


def test_every_run_is_tidied_away(app, monkeypatch):
    starts = painting(monkeypatch, app)
    measuring(monkeypatch, app, (10.0, 0.0), (60.0, 0.0), (99.0, 0.0))
    whole(app)
    done(app)
    for thread in threading.enumerate():
        if thread.name.startswith("paintpilot-job"):
            thread.join(20)
    assert len(starts) == 3
    for process, _ in starts:
        assert process.errors_file.closed and not os.path.exists(process.told.name)


# ------------------------------------------------------------ what counts as progress (spec 0107)


def in_one_colour(app, tmp_path):
    """Nothing is bare and the half painted parts were looked for, so only the close-ups can keep a job going."""
    app.session.fill_all(1)
    (tmp_path / "told.jsonl.all").write_text("call_find_half_painted", encoding="utf-8")


def nothing(session):
    pass


def one_sheet(width_mm):
    return lambda session: session.inspect(width_mm=width_mm)


def all_close_ups(session):
    while session.inspect()["left"]:
        pass


def test_a_check_that_has_not_begun_is_not_stuck(app, monkeypatch, tmp_path):
    in_one_colour(app, tmp_path)
    all_close_ups(app.session)
    starts = painting(monkeypatch, app)
    whole(app)
    answer = done(app)[1]
    assert len(starts) == 5 and answer["limit"] == "rounds" and answer["looked"] == 0


def test_a_check_that_begins_late_goes_on(app, monkeypatch, tmp_path):
    in_one_colour(app, tmp_path)
    app.session.inspect(width_mm=5)
    starts = painting(monkeypatch, app, nothing, nothing, one_sheet(5))
    whole(app)
    answer = done(app)[1]
    assert len(starts) == 5 and answer["rounds"] == 5 and "limit" not in answer and answer["looked"] > 90


def test_narrower_close_ups_are_progress(app, monkeypatch, tmp_path):
    in_one_colour(app, tmp_path)
    left = []  # after each round, read when the next one starts

    def after(paint):
        def paint_it(session):
            left.append(session.care()["left"])
            paint(session)

        return paint_it

    starts = painting(monkeypatch, app, one_sheet(5), after(one_sheet(3)), after(all_close_ups))
    whole(app)
    answer = done(app)[1]
    assert len(starts) == 3 and "limit" not in answer and answer["looked"] > 90
    assert left[1] > left[0]


def test_a_job_that_is_stuck_can_be_gone_on_with(app, monkeypatch, tmp_path):
    in_one_colour(app, tmp_path)
    starts = painting(monkeypatch, app, one_sheet(5), nothing)
    whole(app)
    assert done(app)[1]["limit"] == "stuck" and len(starts) == 2
    looked, told = pressed(app, starts)
    assert len(looked) == 9 and chats.GO_ON_NOTE.split("{")[0] in told


# ------------------------------------------------------------ going on after a limit (spec 0071)

GOES_ON = "This goes on with the last job"


def half_looked(app):
    """A tour of two close-ups on the cube, of which the first was taken: 50% looked at."""
    seen = np.flatnonzero(app.session.mesh.normals[:, 2] > -0.99)  # the side on the bed cannot be seen
    first = np.ones(len(app.session.mesh.triangles), int)
    first[seen[: len(seen) // 2]] = 0
    app.session.tour, app.session.toured = (10.0, [{"covered": 0.5}, {"covered": 1.0}], first), {0}


def go_on_text(percent):
    return f"[{chats.DETAILED_NOTE} {chats.WHOLE_NOTE} {chats.GO_ON_NOTE.format(looked=percent)}]\n"


def pressed(app, starts):
    """Finish in detail: what was looked at when the agent started, and the text it got."""
    number, told = len(starts), len(app.told())
    whole(app)
    done(app)
    return starts[number][1], said(app, told)


def test_finish_in_detail_goes_on_after_a_limit(app, monkeypatch):
    starts = painting(monkeypatch, app)
    measuring(monkeypatch, app, *[(x, 0.0) for x in (10.0, 20.0, 30.0, 40.0, 50.0)], also=lambda: half_looked(app))
    whole(app)
    assert done(app)[1]["limit"] == "rounds"
    looked, told = pressed(app, starts)
    assert looked == {0} and told.startswith(go_on_text(50)) and told.endswith("Finish this in detail.")


@pytest.mark.parametrize("limit", ["time", "trouble"])
def test_going_on_after_time_and_trouble(app, monkeypatch, tmp_path, limit):
    starts = painting(monkeypatch, app)

    def looked():
        half_looked(app)
        if limit == "time":
            app.talk.messages[-1]["started"] -= 21 * 60

    measuring(monkeypatch, app, (10.0, 0.0), also=looked)
    if limit == "trouble":
        in_the_rounds(app, tmp_path, "break")
    whole(app)
    assert done(app)[1]["limit"] == limit
    looked_at, told = pressed(app, starts)
    assert looked_at == {0} and told.startswith(go_on_text(50))


def limited(monkeypatch, app, tmp_path):
    """Every whole job from now on ends at the limit trouble, half of the cube looked at."""
    starts = painting(monkeypatch, app, part(0.6))
    measuring(monkeypatch, app, (10.0, 0.0), also=lambda: half_looked(app))
    in_the_rounds(app, tmp_path, "break")

    def job():
        whole(app)
        assert done(app)[1]["limit"] == "trouble"

    return starts, job


def goes_on(app, starts):
    looked, told = pressed(app, starts)
    assert bool(looked) == (GOES_ON in told)
    return GOES_ON in told


def test_painting_in_between_starts_again(app, monkeypatch, tmp_path):
    starts, job = limited(monkeypatch, app, tmp_path)
    job()
    assert goes_on(app, starts)  # nothing was painted
    for between in (lambda: app.session.fill_all(3), app.session.undo, lambda: (app.session.fill_all(3), app.session.undo())):
        job()
        between()
        assert not goes_on(app, starts)
    job()
    app.session.undo(), app.session.redo()  # the same place again
    assert goes_on(app, starts)


def test_taking_back_starts_again(app, monkeypatch, tmp_path):
    starts, job = limited(monkeypatch, app, tmp_path)
    job()
    assert goes_on(app, starts)
    job()
    number = app.get("/api/chat").json()["messages"][-2]["id"]
    app.post("/api/chat", json={"do": "back", "message": number})
    assert not goes_on(app, starts)


def test_only_a_limit_is_gone_on_with(app, monkeypatch, tmp_path):
    paints = [part(0.6)]
    starts = painting(monkeypatch, app, lambda x: paints and paints[0](x))
    rows = [(10.0, 0.0)]
    monkeypatch.setattr(app.session, "care", lambda: half_looked(app) or {
        "looked": rows[0][0], "left": 0 if rows[0][0] >= 95 else 5, "close_ups": 0, "bare": rows[0][1]})

    def job(how="break"):
        in_the_rounds(app, tmp_path, how)
        paints[:] = [part(0.6)]
        whole(app)

    job()
    assert done(app)[1]["limit"] == "trouble" and goes_on(app, starts)

    rows[0] = (99.0, 0.0)  # no limit
    job("")
    assert "limit" not in done(app)[1] and not goes_on(app, starts)

    rows[0] = (10.0, 0.0)
    job("wait")  # Stop in the second round
    for _ in range(200):
        if app.get("/api/chat").json()["messages"][-1].get("step") == "Round 2: Painting":
            break
        time.sleep(0.05)
    app.post("/api/chat", json={"do": "stop"})
    assert done(app)[1]["state"] == "stopped"
    in_the_rounds(app, tmp_path, "")
    assert not goes_on(app, starts)

    job()
    assert done(app)[1]["limit"] == "trouble"
    paints.clear()  # another message that paints nothing
    send(app, "what is this?", pace="quick"), wait(app)
    half_looked(app)  # as that message looked at it
    assert not goes_on(app, starts)

    job()
    assert done(app)[1]["limit"] == "trouble"
    paints.clear()
    number = len(starts)
    send(app, "go on", pace="detailed"), wait(app)
    assert starts[number][1] == set() and GOES_ON not in said(app, number)

    paints[:] = [part(0.1)]  # a small job: a limit, but nothing was measured
    in_the_rounds(app, tmp_path, "break")
    send(app, "a small thing", pace="detailed")
    answer = done(app)[1]
    assert answer["limit"] == "trouble" and "looked" not in answer
    half_looked(app)
    assert not goes_on(app, starts)


def test_nothing_looked_at_is_not_gone_on_with(app, monkeypatch, tmp_path):
    starts, job = limited(monkeypatch, app, tmp_path)
    job()
    assert goes_on(app, starts)
    job()
    app.session.begin_tour()  # as another program does that starts a tour of its own
    assert not goes_on(app, starts)


def test_a_job_that_cannot_start_keeps_what_was_looked_at(app, monkeypatch, tmp_path):
    starts, job = limited(monkeypatch, app, tmp_path)
    job()
    with monkeypatch.context() as broken:
        def gone(self, *arguments):
            raise OSError("gone")

        broken.setattr(chats.Claude, "start", gone)
        assert "error" in whole(app).json()
    assert goes_on(app, starts)


def test_a_new_message_sees_the_lists_from_the_start(app):
    app.session.rows_shown = {"patches": {1}}
    send(app, "make it red"), wait(app)
    assert app.session.rows_shown == {}


def test_going_on_keeps_what_the_lists_showed(app, monkeypatch, tmp_path):
    starts, job = limited(monkeypatch, app, tmp_path)
    job()
    app.session.rows_shown = {"patches": {1}}
    assert goes_on(app, starts)
    assert app.session.rows_shown == {"patches": {1}}


def test_a_message_that_cannot_start_keeps_what_the_lists_showed(app, monkeypatch):
    def gone(self, *arguments):
        raise chats.PaintError("gone")

    monkeypatch.setattr(chats.Claude, "start", gone)
    app.session.rows_shown = {"patches": {1}}
    assert "error" in send(app, "make it red").json()
    assert app.session.rows_shown == {"patches": {1}}


def test_another_project_is_not_gone_on_with(app, monkeypatch, tmp_path):
    other = write_project3(tmp_path / "b.3mf", [cube(cells=2)])
    starts, job = limited(monkeypatch, app, tmp_path)
    job()
    assert goes_on(app, starts)
    job()
    app.session.open(other)
    half_looked(app)  # as another program that looked at the new one would
    assert not goes_on(app, starts)


def test_another_project_is_not_gone_on_with_when_nothing_was_painted(app, monkeypatch, tmp_path):
    """Both projects are then as they were opened: only the project itself differs."""
    other = write_project3(tmp_path / "b.3mf", [cube(cells=2)])
    starts = painting(monkeypatch, app)
    measuring(monkeypatch, app, (10.0, 0.0), also=lambda: half_looked(app))
    in_the_rounds(app, tmp_path, "break")
    whole(app)
    assert done(app)[1]["limit"] == "trouble"
    app.session.open(other)
    half_looked(app)
    assert not goes_on(app, starts)


def test_a_conversation_lost_when_going_on(app, monkeypatch, tmp_path):
    starts, job = limited(monkeypatch, app, tmp_path)
    job()
    (tmp_path / "told.jsonl.all").write_text("lost", encoding="utf-8")
    in_the_rounds(app, tmp_path, "")
    number = len(app.told())
    whole(app), done(app)
    again = app.told()[number + 1]
    assert "--resume" not in again["arguments"] and chats.GO_ON_NOTE.format(looked=50) in again["content"][-1]["text"]


# ------------------------------------------------------------ a new check starts at zero (spec 0054)


@pytest.mark.parametrize("pace", ["quick", "normal", "detailed"])
def test_every_message_starts_a_new_check(app, monkeypatch, pace):
    starts = painting(monkeypatch, app)
    half_looked(app)
    send(app, "a belt", pace=pace), wait(app)
    assert starts[0][1] == set()


def test_in_message_while_working(app, monkeypatch, tmp_path):
    assert app.session.in_message is False
    send(app, "wait please"), wait(app, busy=True)
    assert app.session.in_message is True
    app.post("/api/chat", json={"do": "stop"})
    wait(app)
    assert app.session.in_message is False
    send(app, "one"), wait(app)
    assert app.session.in_message is False
    send(app, "break")
    assert done(app)[1]["state"] == "failed" and app.session.in_message is False
    with monkeypatch.context() as broken:
        def gone(self, *arguments):
            raise OSError("gone")

        broken.setattr(chats.Claude, "start", gone)
        assert "error" in send(app, "two").json()
    assert app.session.in_message is False
    send(app, "wait please"), wait(app, busy=True)
    app.session.open(write_project3(tmp_path / "b.3mf", [cube(cells=2)]))
    app.get("/api/chat")
    assert app.session.in_message is False


def test_a_job_of_a_closed_project_that_ends_late_leaves_the_next_one_in_its_message(app, monkeypatch, tmp_path):
    left_running, stop = [], chats.Claude.stop
    send(app, "wait please"), wait(app, busy=True)
    first = next(t for t in threading.enumerate() if t.name.startswith("paintpilot-job"))
    with monkeypatch.context() as slow:  # the old run takes long to end
        slow.setattr(chats.Claude, "stop", staticmethod(left_running.append))
        app.session.open(write_project3(tmp_path / "b.3mf", [cube(cells=2)]))
        app.get("/api/chat")
    send(app, "wait please"), wait(app, busy=True)
    stop(left_running[0])
    first.join(30)
    assert not first.is_alive() and app.session.in_message is True


def limit_and_then_no_paint(monkeypatch, app, tmp_path):
    """A job that ends at the limit trouble, half of the cube looked at. Later starts paint what is put in ``paints``."""
    paints = [part(0.6)]
    starts = painting(monkeypatch, app, lambda x: paints and paints[0](x))
    measuring(monkeypatch, app, (10.0, 0.0), also=lambda: half_looked(app))
    in_the_rounds(app, tmp_path, "break")
    whole(app)
    answer = done(app)[1]
    assert answer["limit"] == "trouble" and "goes_on" not in answer
    paints.clear()
    return starts, paints


def test_a_job_that_fails_at_once_can_go_on_later(app, monkeypatch, tmp_path):
    starts, _ = limit_and_then_no_paint(monkeypatch, app, tmp_path)
    (tmp_path / "told.jsonl.all").write_text("break", encoding="utf-8")
    for _ in range(2):
        number = len(starts)
        whole(app)
        answer = done(app)[1]
        assert answer["state"] == "failed" and answer["goes_on"] is True
        assert starts[number][1] == {0}
    (tmp_path / "told.jsonl.all").unlink()
    looked, told = pressed(app, starts)
    assert looked == {0} and told.startswith(go_on_text(50))


def test_a_failed_job_that_painted_starts_again(app, monkeypatch, tmp_path):
    starts, paints = limit_and_then_no_paint(monkeypatch, app, tmp_path)
    failing = tmp_path / "told.jsonl.all"
    failing.write_text("break", encoding="utf-8")
    paints[:] = [part(0.1)]
    whole(app)
    answer = done(app)[1]
    assert answer["state"] == "failed" and "goes_on" not in answer
    paints.clear()
    failing.unlink()
    assert not goes_on(app, starts)  # and it ends at the limit trouble again

    failing.write_text("wait", encoding="utf-8")
    whole(app), wait(app, busy=True)
    app.post("/api/chat", json={"do": "stop"})
    answer = done(app)[1]
    assert answer["state"] == "stopped" and "goes_on" not in answer
    failing.unlink()
    assert not goes_on(app, starts)


def test_a_first_job_that_fails_has_nothing_to_go_on_with(app, tmp_path):
    half_looked(app)
    (tmp_path / "told.jsonl.all").write_text("break", encoding="utf-8")
    whole(app)
    answer = done(app)[1]
    assert answer["state"] == "failed" and "goes_on" not in answer


@pytest.mark.parametrize("pace", ["quick", "normal", "detailed"])
def test_a_message_that_cannot_start_keeps_the_check(app, monkeypatch, pace):
    half_looked(app)
    app.session.shown_at = (None, 0)

    def gone(self, *arguments):
        raise OSError("gone")

    monkeypatch.setattr(chats.Claude, "start", gone)
    assert "error" in send(app, "a belt", pace=pace).json()
    assert app.session.toured == {0} and app.session.shown_at == (None, 0) and app.session.in_message is False
