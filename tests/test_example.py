"""The treasure chest, its recording and the demo page. Without PrusaSlicer or Claude Code."""

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from conftest import cube, write_project3
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from starlette.testclient import TestClient

from paintpilot import codec, example, packing, project3, web
from paintpilot.errors import PaintError
from paintpilot.session import Session

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "tools"))


def bodies(vertices, triangles) -> np.ndarray:
    """Which closed body every triangle belongs to: those that share corners."""
    a = triangles.ravel()
    b = np.roll(triangles, -1, axis=1).ravel()
    graph = coo_matrix((np.ones(len(a)), (a, b)), (len(vertices),) * 2)
    return connected_components(graph, directed=False)[1][triangles[:, 0]]


def opened(tmp_path) -> Session:
    path = str(tmp_path / "chest.3mf")
    example.project(path)
    session = Session()
    session.open(path)
    return session


def test_the_chest():
    vertices, triangles = example.mesh()
    again = example.mesh()
    assert vertices.dtype == np.float64 and triangles.dtype == np.int32
    assert (vertices == again[0]).all() and (triangles == again[1]).all()
    assert 5000 <= len(triangles) <= 10000
    used = vertices[triangles.ravel()]
    assert used.min(0)[2] == 0
    assert used.max(0) - used.min(0) == pytest.approx([61, 47.5, 40.9], abs=1)
    edges = np.stack([triangles.ravel(), np.roll(triangles, -1, axis=1).ravel()], 1)
    # Every edge in two triangles, once in each direction: closed, and wound the same way.
    directed, count = np.unique(edges, axis=0, return_counts=True)
    assert (count == 1).all()
    assert len(np.unique(np.sort(directed, 1), axis=0)) * 2 == len(directed)
    body = bodies(vertices, triangles)
    a, b, c = (vertices[triangles[:, i]] for i in range(3))
    volume = np.bincount(body, weights=(a * np.cross(b, c)).sum(1) / 6)
    assert len(volume) == 1 + 4 + 1 + 2 + 12 + 1 + 1  # core, planks, lid, straps, rivets, lock, knob
    assert (volume > 0).all()


def test_the_parts_are_found(tmp_path):
    session = opened(tmp_path)
    labels = session._parts("medium")
    body = bodies(*example.mesh())
    for part in np.unique(labels):
        assert len(np.unique(body[labels == part])) == 1, part
    assert len(np.unique(labels)) >= body.max() + 1


def test_the_project_opens(tmp_path):
    session = opened(tmp_path)
    assert session.info()["warnings"] == []
    assert session.palette.colors == list(example.COLORS)
    assert [p["name"] for p in session.info()["parts"]] == ["Treasure chest"]
    assert session.project.printer == "Example, 5 filaments" and session.project.filaments == ["PLA"] * 5
    assert os.listdir(tmp_path) == ["chest.3mf"]  # nothing left of the temporary file
    assert project3.read(session.project.path).parts[0].paint == {}


# Lowest and highest corner of every body of the chest, as it was recorded, in the order in which mesh() makes them.
# The recording only knows the numbers of the triangles: a change here means recording again.
BODIES = [
    ((-29.8, -20.3, 0.2), (29.8, 20.3, 25.9)),  # core
    ((-30.5, -21.0, 0.0), (30.5, 21.0, 6.1)),  # planks
    ((-30.5, -21.0, 6.5), (30.5, 21.0, 12.6)),
    ((-30.5, -21.0, 13.0), (30.5, 21.0, 19.1)),
    ((-30.5, -21.0, 19.5), (30.5, 21.0, 25.6)),
    ((-30.5, -21.0, 26.0), (30.5, 21.0, 40.0)),  # lid
    ((-21.0, -21.9, 0.0), (-15.0, 21.9, 40.9)),  # left strap and its rivets
    ((-19.5, -22.84, 4.5), (-16.5, -20.96, 7.5)),
    ((-19.5, 20.96, 4.5), (-16.5, 22.84, 7.5)),
    ((-19.5, -22.84, 17.5), (-16.5, -20.96, 20.5)),
    ((-19.5, 20.96, 17.5), (-16.5, 22.84, 20.5)),
    ((-19.5, -12.27, 38.38), (-16.5, -9.26, 40.4)),
    ((-19.5, 9.26, 38.38), (-16.5, 12.27, 40.4)),
    ((15.0, -21.9, 0.0), (21.0, 21.9, 40.9)),  # right strap and its rivets
    ((16.5, -22.84, 4.5), (19.5, -20.96, 7.5)),
    ((16.5, 20.96, 4.5), (19.5, 22.84, 7.5)),
    ((16.5, -22.84, 17.5), (19.5, -20.96, 20.5)),
    ((16.5, 20.96, 17.5), (19.5, 22.84, 20.5)),
    ((16.5, -12.27, 38.38), (19.5, -9.26, 40.4)),
    ((16.5, 9.26, 38.38), (19.5, 12.27, 40.4)),
    ((-5.0, -23.4, 19.0), (5.0, -20.4, 29.5)),  # lock
    ((-2.06, -24.62, 20.94), (2.06, -22.38, 25.06)),  # knob
]


def steps_of(recording: dict):
    for step in recording["steps"]:
        yield step, np.frombuffer(base64.b64decode(step["states"]), "<i2")


def test_the_recording_fits(tmp_path, monkeypatch):
    recording = example.recording()
    vertices, triangles = example.mesh()
    body = bodies(vertices, triangles)
    assert body.max() + 1 == len(BODIES)
    for number, (low, high) in enumerate(BODIES):
        corners = vertices[triangles[body == number].ravel()]
        assert [*corners.min(0), *corners.max(0)] == pytest.approx([*low, *high], abs=0.01), f"body {number} changed: record again"
    assert recording["format"] == 1 and recording["model"] == "sonnet"
    assert recording["triangles"] == hashlib.sha1(triangles.astype("<i4").tobytes()).hexdigest()
    assert len(recording["steps"]) == 3
    for step, states in steps_of(recording):
        assert len(states) == len(triangles)
        used = set(states.tolist()) - {-1}
        for tokens in step["trees"].values():
            used |= {t for t in tokens if t < codec.SPLIT}
        assert used <= {0, *(int(i) for i in step["palette"])}
        assert {int(i) for i in step["trees"]} == set(np.flatnonzero(states == -1).tolist())
    assert os.path.getsize(example.RECORDING) <= 1_000_000
    from check_text import WRONG

    assert not WRONG["an em or en dash"].search(Path(example.RECORDING).read_text(encoding="utf-8"))
    wrong = tmp_path / "chest.json"
    wrong.write_text(json.dumps({**recording, "triangles": "0" * 40}), encoding="utf-8")
    monkeypatch.setattr(example, "RECORDING", str(wrong))
    with pytest.raises(PaintError, match="The example is damaged"):
        example.recording()


def test_every_step_paints_something():
    """What is seen on the model, so a step that only loads other filaments counts too."""
    before = ([None] * len(example.mesh()[1]), {})
    for step, states in steps_of(example.recording()):
        seen = {int(i): colour for i, colour in step["palette"].items()}
        trees = {i: [seen.get(t, t) if t < codec.SPLIT else t for t in tokens] for i, tokens in step["trees"].items()}
        now = ([seen.get(s) for s in states.tolist()], trees)
        assert now != before, step["say"]
        before = now


def test_the_site(tmp_path):
    out = tmp_path / "site"
    subprocess.run([sys.executable, str(ROOT / "tools/build_site.py"), str(out)], check=True)
    named = []
    for name in ("index.html", "demo.js", "scene.js"):
        text = (out / name).read_text(encoding="utf-8")
        for address in re.findall(r"""https?://[^\s"'`)<]+""", text):
            assert address in ("https://github.com/waldo1001/waldo.PaintPilot#install-and-start", "https://github.com/waldo1001/waldo.PaintPilot#readme")
        named += re.findall(r"""["'`](\./[^"'`]+)["'`]""", text) + re.findall(r'(?:src|href)="(?!https:|data:|#)([^"]+)"', text)
    assert "./steps.json" in named and "./chest.mesh" in named and "./step-${n}.paint" in named
    for name in named:
        for n in range(4):
            assert (out / name.replace("${n}", str(n))).is_file(), name
    for name in ("three/three.module.js", "three/three.core.js", "three/OrbitControls.js", "three/LICENSE"):
        assert (out / name).is_file(), name
    steps = json.loads((out / "steps.json").read_text(encoding="utf-8"))
    assert [sorted(s) for s in steps] == [["answer", "doing", "palette", "say", "seconds", "tools"]] * 3
    vertices, triangles = example.mesh()
    assert len((out / "chest.mesh").read_bytes()) == 8 + len(vertices) * 12 + len(triangles) * 12
    assert np.frombuffer((out / "step-0.paint").read_bytes(), "<i2", len(triangles), 16).max() == 0


def test_same_bytes(tmp_path):
    session = Session()
    session.open(write_project3(tmp_path / "a.3mf", [cube(cells=2)]))
    client = TestClient(web.build(session), base_url="http://127.0.0.1:8737")
    camera = {"azimuth": 0, "elevation": 0, "target": [180, 180, 10], "scale": 20, "width": 640, "height": 480}
    client.post("/api/op", json={"op": "brush", "camera": camera, "points": [[320, 240]], "color": 3, "radius": 3})
    assert len(session.paint.leaves().root) > 10
    assert client.get("/api/mesh").content == packing.mesh_bytes(session.mesh)
    assert client.get("/api/paint").content == packing.paint_bytes(session.version, session.paint.states, session.paint.leaves())


# ---------------------------------------------------------------- the recording tool, with a stand-in for Claude Code

# Paints one rivet-sized part over the tools of the app, as Claude Code would, and answers.
AGENT = """#!{python}
# coding: utf-8
import json, sys
import anyio
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
told = json.loads(sys.stdin.buffer.readline())
text = told["message"]["content"][-1]["text"]
address = json.load(open(sys.argv[sys.argv.index("--mcp-config") + 1], encoding="utf-8"))["mcpServers"]["paintpilot"]["url"]
def say(x): sys.stdout.write(json.dumps(x) + "\\n"), sys.stdout.flush()
if "ghost" in text and {fails}: sys.exit("not signed in")
colour = 2 if "brown" in text else 5 if "black" in text else 4
part = 1 if "brown" in text else 2 if "black" in text else 3
async def paint():
    async with streamable_http_client(address) as streams, ClientSession(streams[0], streams[1]) as client:
        await client.initialize()
        for name in ("fill_parts", "fill_parts"):
            say({{"type": "assistant", "message": {{"content": [{{"type": "tool_use", "name": "mcp__paintpilot__" + name, "input": {{}}}}]}}}})
        done = await client.call_tool("fill_parts", {{"fills": [{{"thing": "piece", "parts": [part], "color": colour}}]}})
        assert not done.is_error, done.content
anyio.run(paint)
say({{"type": "result", "result": "Painted.", "is_error": False}})
"""


def record(tmp_path, fails: bool):
    program = tmp_path / "claude"
    script = AGENT.format(python=sys.executable, fails=fails)
    if os.name == "nt":
        (tmp_path / "agent.py").write_text(script, encoding="utf-8")
        program = tmp_path / "claude.cmd"
        program.write_text(f'@"{sys.executable}" "{tmp_path / "agent.py"}" %*\n', encoding="utf-8")
    else:
        program.write_text(script, encoding="utf-8")
        program.chmod(0o755)
    out = tmp_path / "out" / "chest.json"
    out.parent.mkdir()
    env = {**os.environ, "PAINTPILOT_DATA": str(tmp_path / "not-used"), "PAINTPILOT_SLICER": str(tmp_path / "no-slicer")}
    done = subprocess.run([sys.executable, str(ROOT / "tools/record_example.py"), "--claude", str(program), "--out", str(out)],
                          env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=300)
    assert not (tmp_path / "not-used").exists()  # it has a data folder of its own
    return done, out


def test_the_recorder_writes_what_was_painted(tmp_path, monkeypatch):
    done, out = record(tmp_path, fails=False)
    assert done.returncode == 0, done.stdout + done.stderr
    monkeypatch.setattr(example, "RECORDING", str(out))
    recording = example.recording()
    assert [s["say"] for s in recording["steps"]] == [
        "Make the box brown and the lid dark red. The straps and the lock are gold.",
        "The rivets should be black.",
        "Now make it a ghost chest: pale green wood and a dark blue lid. You may change the filaments.",
    ]
    assert [s["answer"] for s in recording["steps"]] == ["Painted."] * 3
    assert [s["tools"] for s in recording["steps"]] == [2, 2, 2]
    assert [s["doing"] for s in recording["steps"]] == [["Painting"]] * 3
    painted = [set(states.tolist()) for _, states in steps_of(recording)]
    assert {0, 2} <= painted[0] and {2, 5} <= painted[1] and {2, 4, 5} <= painted[2]
    assert recording["steps"][0]["colors"] == list(example.COLORS) and recording["steps"][0]["mixes"] == []
    assert recording["steps"][0]["palette"] == {str(i + 1): c for i, c in enumerate(example.COLORS)}


def test_a_failed_answer_writes_nothing(tmp_path):
    done, out = record(tmp_path, fails=True)
    assert done.returncode != 0 and "not signed in" in done.stdout + done.stderr
    assert os.listdir(out.parent) == []


def test_the_recorder_asks_for_an_existing_folder_first(tmp_path):
    out = tmp_path / "missing" / "chest.json"
    done = subprocess.run([sys.executable, str(ROOT / "tools/record_example.py"), "--claude", str(tmp_path / "no-claude"), "--out", str(out)],
                          capture_output=True, encoding="utf-8", errors="replace", timeout=300)
    assert done.returncode != 0 and f"There is no folder {out.parent}" in done.stderr
    assert "> " not in done.stdout  # no sentence was sent


# ------------------------------------------------------------ the example in the app (spec 0037)


def test_ready_makes_it_once():
    path = example.ready()
    assert path == example.place() and Path(path).name == "Treasure chest.3mf" and Path(path).parent.name == "example"
    first = Path(path).read_bytes(), os.stat(path).st_mtime_ns
    assert example.ready() == path
    assert (Path(path).read_bytes(), os.stat(path).st_mtime_ns) == first


def test_a_damaged_example():
    path = Path(example.ready())
    aside = path.with_name("Treasure chest.3mf.damaged")
    for broken in (b"not a zip", b"broken again"):  # the second one replaces the first
        path.write_bytes(broken)
        example.ready()
        assert aside.read_bytes() == broken
        assert project3.read(str(path)).parts[0].paint == {}


def test_put_paint_that_does_not_fit(tmp_path):
    session = opened(tmp_path)
    before = session.paint.states.copy(), session.operations, list(session.palette.colors), session.version
    with pytest.raises(PaintError, match="That paint does not fit this model."):
        session.put_paint("x", np.zeros(3, np.int16), {}, ["#000000"] * 5, [])
    assert np.array_equal(session.paint.states, before[0])
    assert (session.operations, session.palette.colors, session.version) == before[1:]
