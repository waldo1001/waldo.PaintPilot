import base64
import io
import json
import sys
from pathlib import Path

import anyio
import numpy as np
import pytest
from conftest import cube, write_project3
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image
from starlette.testclient import TestClient
from test_cases import Held, a_chat, beside

from paintpilot import cases, example, mcp_server, printers, project3, slicer, web
from paintpilot import chat as chats
from paintpilot.memory import Keeper
from paintpilot.session import Session

BRIEF_TOOLS = {
    "open_project", "list_palette", "define_mix", "render_view", "preview_smart_fill", "smart_fill", "bucket_fill",
    "brush", "erase", "undo", "redo", "paint_stats", "save_project", "import_v2_paint",
}


def test_mcp_over_stdio_paints_a_project(tmp_path):
    """The real server process, driven by a real MCP client."""
    from mcp import ClientSession, StdioServerParameters, stdio_client

    path = write_project3(tmp_path / "a.3mf", [cube(cells=4)])

    async def drive():
        server = StdioServerParameters(command=sys.executable, args=["-m", "paintpilot.cli", "mcp", "--no-web"])
        async with stdio_client(server) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            tools = {t.name for t in (await client.list_tools()).tools}
            assert BRIEF_TOOLS <= tools
            assert {"find_half_painted", "show_parts", "fill_parts", "fill_parts_inside", "band_parts", "finish_unpainted", "look_around", "smooth_edges", "snap_to_parts", "find_patches"} <= tools
            assert {"color_change_options", "add_color_change", "remove_color_change"} <= tools

            async def call(name, **arguments):
                result = await client.call_tool(name, arguments)
                return result, json.loads(result.content[0].text) if not result.is_error else result.content[0].text

            refused, text = await call("render_view")
            assert refused.is_error and "open_project" in text
            _, info = await call("open_project", path=path)
            assert len(info["palette"]) == 5
            picture, view = await call("render_view", view="front")
            image = Image.open(io.BytesIO(base64.b64decode(picture.content[1].data)))
            assert image.size == (1000, 1000)
            _, mix = await call("define_mix", parts=[{"toolhead": 1, "ratio": 1}, {"toolhead": 2, "ratio": 1}])
            point = [{"x": 500, "y": 500}]
            shown, preview = await call("preview_smart_fill", view=view["view"], points=point)
            assert len(shown.content) == 2 and preview["changed_mm2"] == 400
            _, done = await call("smart_fill", view=view["view"], thing="", points=point, color=mix["id"])
            assert done["changed_mm2"] == 400
            await call("brush", view=view["view"], points=point, color=5, radius_mm=3)
            await call("undo")
            wrong, text = await call("smart_fill", view=view["view"], thing="", points=point, color=77)
            assert wrong.is_error and "palette" in text
            await call("save_project")
            await client.call_tool("name_thing", {"name": "side", "detail": "medium", "parts": [1]})
            streaks = {"colors": [2], "shares": [0.3], "only_over": [0], "width_mm": 1.5, "length_mm": 12}
            missing, text = await call("streak", things=["coat"], **streaks)
            assert missing.is_error and 'nothing called "coat". Known: side.' in text
            _, named = await call("streak", things=["side"], **streaks)
            assert named["changed_mm2"] > 0 and "warning" not in named

    anyio.run(drive)
    saved = project3.read(path)
    assert set(saved.parts[0].paint.values()) == {"3C"} and len(saved.parts[0].paint) == 32
    assert saved.mixes[0]["id"] == 6


@pytest.fixture
def client(tmp_path):
    session = Session()
    session.open(write_project3(tmp_path / "a.3mf", [cube(cells=2)]))
    c = TestClient(web.build(session), base_url="http://127.0.0.1:8737")
    c.session = session
    return c


CAMERA = {"azimuth": 0, "elevation": 0, "target": [180, 180, 10], "scale": 20, "width": 640, "height": 480}


def test_viewer_paints_through_the_same_operations(client):
    before = client.get("/api/state").json()
    answer = client.post("/api/op", json={"op": "smart_fill", "camera": CAMERA, "points": [[320, 240]], "color": 2})
    assert answer.json()["changed_mm2"] == 400
    after = client.get(f"/api/state?since={before['version']}").json()
    assert after["log"][0]["active"] and after["stats"][1]["area_mm2"] == 400
    assert client.get(f"/api/state?since={after['version']}").json()["same"]
    client.post("/api/op", json={"op": "brush", "camera": CAMERA, "points": [[320, 240]], "color": 3, "radius": 3})
    data = client.get("/api/paint").content
    _, triangles, leaves, _ = np.frombuffer(data, "<u4", 4)
    assert triangles == 48 and leaves > 10
    assert len(data) == 16 + triangles * 2 + leaves * 38
    assert len(client.get("/api/mesh").content) == 8 + 26 * 12 + 48 * 12
    assert client.post("/api/op", json={"op": "undo"}).json()["left_to_undo"] == 1


def test_viewer_explains_errors(client):
    answer = client.post("/api/op", json={"op": "smart_fill", "camera": CAMERA, "points": [[1, 1]], "color": 2})
    assert answer.status_code == 400 and "no model" in answer.json()["error"]


def test_viewer_refuses_other_websites(client):
    assert client.get("/api/state", headers={"host": "evil.example:8737"}).status_code == 403
    body = json.dumps({"op": "undo"})
    assert client.post("/api/op", content=body, headers={"origin": "https://evil.example", "content-type": "application/json"}).status_code == 403
    assert client.post("/api/op", content=body, headers={"content-type": "text/plain"}).status_code == 403


def test_pages_are_served(client):
    assert "PaintPilot" in client.get("/").text
    for file in ("app.js", "three/three.module.js", "three/three.core.js", "three/OrbitControls.js"):
        assert client.get(f"/static/{file}").status_code == 200


def test_viewer_is_not_cached_by_the_browser(client):
    for path in ("/", "/static/app.js", "/api/state"):
        assert client.get(path).headers["cache-control"] == "no-cache"


def test_viewer_smart_fill_respects_the_reach(client):
    camera = {"azimuth": 0, "elevation": 0, "target": [0, 0, 0], "scale": 1, "width": 100, "height": 100}
    state = client.get("/api/state").json()
    size = max(state["project"]["size_mm"])
    mesh = np.frombuffer(client.get("/api/mesh").content[8:], "<f4", count=3 * int(np.frombuffer(client.get("/api/mesh").content[:4], "<u4")[0])).reshape(-1, 3)
    camera["target"] = ((mesh.min(0) + mesh.max(0)) / 2).tolist()
    camera["scale"] = 60 / size
    body = {"op": "smart_fill", "camera": camera, "points": [[50, 50]], "color": 2, "angle": 90}
    near = client.post("/api/op", json={**body, "max_distance": size / 8}).json()
    client.post("/api/op", json={"op": "undo"})
    far = client.post("/api/op", json={**body, "max_distance": 0}).json()
    assert 0 < near["changed_mm2"] < far["changed_mm2"]


def test_two_servers_get_two_ports():
    first = web._socket(18737)
    first.listen()
    second = web._socket(first.getsockname()[1])
    assert second.getsockname()[1] != first.getsockname()[1]
    first.close()
    second.close()


def bare(session=None, chat=None):
    """The page of a server, with or without a model and a chat."""
    return TestClient(web.build(session or Session(), chat), base_url="http://127.0.0.1:8737")


def test_an_stl_says_what_it_needs(tmp_path, monkeypatch):
    monkeypatch.setattr(slicer, "available", lambda: False)
    monkeypatch.setattr(printers, "options", lambda *a: pytest.fail("the printer is asked before PrusaSlicer is looked for"))
    folder = tmp_path / "models"
    folder.mkdir()
    (folder / "a.stl").write_text("solid a", encoding="utf-8")
    answer = bare().post("/api/op", json={"op": "open", "path": str(folder / "a.stl")})
    assert answer.status_code == 400
    assert answer.json() == {"error": slicer.missing(), "needs": "prusaslicer"}
    assert [p.name for p in folder.iterdir()] == ["a.stl"]


def test_an_stl_with_a_project_beside_it_needs_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(slicer, "available", lambda: False)
    (tmp_path / "a.stl").write_text("solid a", encoding="utf-8")
    write_project3(tmp_path / "a-painted.3mf", [cube(cells=2)])
    answer = bare().post("/api/op", json={"op": "open", "path": str(tmp_path / "a.stl")})
    assert answer.status_code == 200 and "needs" not in answer.json()


def test_a_message_says_what_it_needs(tmp_path):
    session = Session()
    session.open(write_project3(tmp_path / "a.3mf", [cube(cells=2)]))
    talk = chats.Chat(session, chats.Claude(str(tmp_path / "nowhere" / "claude")))
    talk.tools_at = "http://127.0.0.1:8737/mcp"
    with bare(session, talk) as client:
        before = session.paint.states.copy(), session.operations
        answer = client.post("/api/chat", json={"do": "send", "text": "make it red", "camera": CAMERA})
        assert answer.status_code == 400 and answer.json()["needs"] == "claude"
        assert answer.json()["error"].startswith("Claude Code is not installed.")
        assert client.get("/api/chat").json()["messages"] == []
        assert np.array_equal(session.paint.states, before[0]) and session.operations == before[1]


def test_other_errors_need_nothing(tmp_path):
    session = Session()
    talk = chats.Chat(session, chats.Claude(str(tmp_path / "claude")))
    (tmp_path / "broken.3mf").write_text("not a zip", encoding="utf-8")
    with bare(session, talk) as client:
        damaged = client.post("/api/op", json={"op": "open", "path": str(tmp_path / "broken.3mf")})
        assert damaged.status_code == 400 and "needs" not in damaged.json()
        session.open(write_project3(tmp_path / "a.3mf", [cube(cells=2)]))
        empty = client.post("/api/chat", json={"do": "send", "text": "  "})
        assert empty.status_code == 400 and "needs" not in empty.json()


# ------------------------------------------------------------ the example (spec 0037)

NO_PRINT = "The example has no printer settings. Open a model of your own to print."


def test_the_example_opens_and_says_its_sentences():
    client = bare()
    assert client.post("/api/op", json={"op": "example"}).status_code == 200
    state = client.get("/api/state").json()
    assert state["project"]["path"] == example.place()
    assert state["example"] == {"sentences": [s["say"] for s in example.recording()["steps"]]}


def test_other_projects_are_not_the_example(client):
    assert client.get("/api/state").json()["example"] is None


def test_the_example_waits_for_unsaved_paint(client):
    client.session.fill_all(2)
    answer = client.post("/api/op", json={"op": "example"})
    assert answer.json()["error"] == "There is paint that is not saved."
    assert client.get("/api/state").json()["example"] is None
    assert client.post("/api/op", json={"op": "example", "leave": True}).status_code == 200
    assert client.get("/api/state").json()["example"]


def test_the_example_stays_out_of_prusaslicer(monkeypatch):
    for name in ("show", "print_report", "slice_check"):
        monkeypatch.setattr(slicer, name, lambda *a, name=name: pytest.fail(f"PrusaSlicer was started: {name}"))
    session = Session()
    client = bare(session)
    client.post("/api/op", json={"op": "example"})
    session.define_mix([(1, 0.5), (2, 0.5)])
    session.fill_all(6)
    before = Path(example.place()).read_bytes()
    for answer in (client.post("/api/slicer", json={}), client.post("/api/print", json={}), client.post("/api/op", json={"op": "colour_test"})):
        assert answer.status_code == 400 and answer.json() == {"error": NO_PRINT}
    with pytest.raises(Exception, match=NO_PRINT):
        anyio.run(mcp_server.build(session).call_tool, "slice_check", {})
    assert session.unsaved() and Path(example.place()).read_bytes() == before
    assert not client.get("/api/print").json()["busy"]
    assert sorted(p.name for p in Path(example.place()).parent.iterdir()) == ["Treasure chest.3mf"]


def test_not_in_recent(tmp_path):
    client = bare()
    client.post("/api/op", json={"op": "example"})
    assert web.recent() == []
    assert client.post("/api/op", json={"op": "open", "path": example.place()}).status_code == 200
    assert web.recent() == []
    other = write_project3(tmp_path / "a.3mf", [cube()])
    client.post("/api/op", json={"op": "open", "path": other})
    assert web.recent() == [other]


def test_the_example_texts():
    page = (web.STATIC / "index.html").read_text(encoding="utf-8")
    script = (web.STATIC / "app.js").read_text(encoding="utf-8")
    for text in ("Try it with a treasure chest", "Open your own model...", "STL, OBJ or a PrusaSlicer project", NO_PRINT):
        assert text in page, text
    for text in ("Recorded: with Claude this took ", "That is how it works. Open your own model, or go on with this one.",
                 "Example: treasure chest", "The example has no printer settings"):
        assert text in script, text


def test_a_drop_on_the_start_screen():
    page = (web.STATIC / "index.html").read_text(encoding="utf-8")
    script = (web.STATIC / "app.js").read_text(encoding="utf-8")
    button = "Open your own model..."
    for text in (f'To open a model, press "{button}". PaintPilot cannot see in which folder a dropped file is.',
                 "Open a model first. Then you can drop a picture here to paint from.",
                 "Only pictures can go into the chat. Use Open... for a model."):
        assert text in script, text
    assert f'<button id="openFirst">{button}<small>' in page
    assert "body.drop:not(.empty)::after" in page
    assert "body.drop::after" not in page


def test_large_mixes_reach_the_ai_and_the_page(client):
    session = client.session
    session.fill_all(session.define_mix([(1, 0.5), (2, 0.5)])["id"])
    told = anyio.run(mcp_server.build(session).call_tool, "paint_stats", {})
    told = json.loads(told.content[0].text)
    assert told["large_mixes"]["found"] == 1 and told["large_mixes"]["percent"] == 100.0
    assert client.post("/api/op", json={"op": "large_mixes"}).json() == told["large_mixes"]


def test_the_rules_keep_mixes_for_details():
    rules = mcp_server.INSTRUCTIONS
    assert "large_mixes in paint_stats" in rules and "150 mm2" in rules
    assert "mixes for shades between them" not in rules


def test_the_check_goes_through_loose_areas():
    step = mcp_server.INSTRUCTIONS.split("6. Check, repair, check again.")[1].split("7. save_project")[0]
    assert "find_patches with min_area_mm2 5 and max_area_mm2 150" in step.split("f. inspect")[0]
    assert "f. inspect" in step
    told = " ".join(step.split("f. inspect")[0].split())
    assert ("Repair twelve at a time with one fill_parts call, then call it again with go_on, until left is 0; then once more "
            "with detail fine, the first time without go_on.") in told
    assert ('find_odd_parts: go through all with go_on, until left is 0. First come those with reason "runs on into", '
            "then the lookalikes.") in told
    assert "Go through all of them with go_on, twelve at a time, until left is 0." in told
    assert "skip" not in told


def test_the_lists_go_on_without_a_number():
    tools = {t.name: t.input_schema["properties"] for t in anyio.run(mcp_server.build(Session()).list_tools)}
    for name in ("find_half_painted", "find_odd_parts", "find_patches"):
        assert "go_on" in tools[name]
    assert not [name for name, arguments in tools.items() if "skip" in arguments]


def test_find_patches_refuses_a_smallest_above_the_largest(tmp_path):
    session = Session()
    session.open(write_project3(tmp_path / "a.3mf", [cube(20, cells=2)]))
    server = mcp_server.build(session)
    with pytest.raises(ToolError) as told:
        anyio.run(server.call_tool, "find_patches", {"min_area_mm2": 30})
    assert "min_area_mm2 must be below max_area_mm2" in str(told.value)


def test_the_ai_is_told_where_to_make_the_print_file(tmp_path):
    session = Session()
    session.open(write_project3(tmp_path / "a.3mf", [cube(20, cells=20)]))
    server = mcp_server.build(session)
    sentence = "Tell the user to use Make the G-code in the Print tab. The PrusaSlicer window deletes the colour changes."

    def call(tool, **arguments):
        return json.loads(anyio.run(server.call_tool, tool, arguments).content[0].text)

    assert "print_with" not in call("save_project")
    added = call("add_color_change", toolhead=4, color="#1B1B1D", extra="later")
    assert added["print_with"] == sentence
    assert "print_with" not in call("save_project")  # nothing has the colour yet, so the file has no change
    session.height_band(-1, 6, 4)
    session.height_band(13, 30, added["id"])
    assert call("save_project")["print_with"] == sentence
    assert sentence in mcp_server.INSTRUCTIONS


def test_the_page_removes_unused_mixes(client):
    session = client.session
    first, second = (session.define_mix([(1, 1), (t, 1)])["id"] for t in (2, 3))
    session.fill_all(second)
    assert client.get("/api/state").json()["unused_mixes"] == [first]
    out = client.post("/api/op", json={"op": "remove_unused_mixes"}).json()
    assert out["removed"] == [first] and out["left"] == 1
    state = client.get("/api/state").json()
    assert [e["id"] for e in state["palette"] if "components" in e] == [second]
    assert state["unused_mixes"] == []


def test_the_page_hears_which_mixes_are_toolheads(client):
    session = client.session
    named, other = (session.define_mix([(1, 1), (t, 1)])["id"] for t in (2, 3))
    session.project.named = [named]
    state = client.get("/api/state").json()
    assert state["toolhead_mixes"] == [named] and state["unused_mixes"] == [other]


def test_the_ai_can_remove_unused_mixes(tmp_path):
    session = Session()
    server = mcp_server.build(session)

    def call():
        return anyio.run(server.call_tool, "remove_unused_mixes", {})

    assert "remove_unused_mixes" in {t.name for t in anyio.run(server.list_tools)}
    assert "remove_unused_mixes takes them out of the list, only when the user asks" in mcp_server.INSTRUCTIONS
    assert chats.STEPS["remove_unused_mixes"] == "Tidying the colours"
    with pytest.raises(Exception, match="open_project"):
        call()
    session.open(write_project3(tmp_path / "a.3mf", [cube(cells=2)]))
    session.define_mix([(1, 1), (2, 1)])
    assert json.loads(call().content[0].text)["removed"] == [6]


def test_the_page_saves_a_case(tmp_path):
    one = a_chat(tmp_path)
    client = bare(one.session, one.talk)
    out = client.post("/api/case", json={}).json()
    assert set(out) == {"case", "mb", "messages", "spots"} and (out["messages"], out["spots"]) == (2, 1)
    assert (cases.folder() / out["case"]).is_file()


def test_a_refused_case_tells_why(tmp_path):
    one = a_chat(tmp_path)
    one.session.fill_all(3)
    answer = bare(one.session, one.talk).post("/api/case", json={})
    assert answer.status_code == 400 and answer.json() == {"error": "Save first."}


def test_a_busy_chat_is_refused_before_the_keeper_is_waited_for(tmp_path):
    one = a_chat(tmp_path)
    keeper = Keeper(one.session, one.talk)
    client = TestClient(web.build(one.session, one.talk, keeper), base_url="http://127.0.0.1:8737")
    one.talk.busy = True
    with Held(keeper.busy):
        ended, out = beside(lambda: client.post("/api/case", json={}).json())
        assert ended.wait(20), "the button waited for the keeper"
    assert out[0] == {"error": "Wait until PaintPilot is ready with your message."}


def test_show_the_case_in_the_folder(tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr(slicer, "reveal", shown.append)
    one = a_chat(tmp_path)
    client = bare(one.session, one.talk)
    answer = client.post("/api/reveal", json={"what": "case"})
    assert answer.status_code == 400 and answer.json()["error"] == "No learning case has been saved yet."
    made = client.post("/api/case", json={}).json()["case"]
    assert client.post("/api/reveal", json={"what": "case"}).json() == {}
    assert client.post("/api/reveal", json={"what": "gcode"}).json()["error"] == "No G-code has been made yet."
    assert client.post("/api/reveal", json={}).json() == {}
    assert shown == [str(cases.folder() / made), one.session.project.path]


def test_no_case_without_a_chat(client):
    assert client.post("/api/case", json={}).status_code in (404, 405)
    assert not cases.folder().exists()


def test_the_page_has_the_button():
    index = (web.STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="saveCase"' in index and "Save a learning case" in index and "Nothing is sent anywhere." in index
    assert "/api/case" in (web.STATIC / "app.js").read_text(encoding="utf-8")
