"""A project file with unexpected content says that it is damaged (issue 19)."""

import copy
import json
import re
import zipfile

import pytest
from conftest import cube, write_project3
from starlette.testclient import TestClient

from paintpilot import project3, web
from paintpilot.errors import PaintError
from paintpilot.session import Session

DAMAGED = r"is damaged and cannot be read \(\w+\)\. Is there a copy\?"


def _paint(triangle=0, dividing="4", **entry):
    return {"id": 20, project3.PAINT_KEY: [{"triangle": triangle, "dividing": dividing}], **entry}


def _rewrite(path, name, change):
    """The same project with one archive entry changed; ``change`` gets its bytes and returns new ones, or None to drop it."""
    with zipfile.ZipFile(path) as z:
        entries = {i: z.read(i) for i in z.namelist()}
    entries[name] = change(entries.get(name))
    with zipfile.ZipFile(path, "w") as z:
        for entry, data in entries.items():
            if data is not None:
                z.writestr(entry, data)
    return path


def _settings(change):
    def rewrite(data):
        project = json.loads(data)
        out = change(project)
        return json.dumps(project if out is None else out)

    return project3.PROJECT, rewrite


def _replace(path, value):
    """Put ``value`` at ``path`` in the project settings."""

    def change(project):
        at = project
        for key in path[:-1]:
            at = at[key]
        at[path[-1]] = copy.deepcopy(value)

    return _settings(change)


def _facets(value):
    return project3.FACETS, lambda _: json.dumps(value)


def _model(old, new):
    def rewrite(data):
        assert old.encode() in data
        return data.replace(old.encode(), new.encode(), 1)

    return project3.MODEL, rewrite


def _first_vertex(x):
    """The x of the first vertex."""

    def rewrite(data):
        out, found = re.subn(rb'(<vertex x=")[^"]*', rb"\g<1>" + x.encode(), data, count=1)
        assert found
        return out

    return project3.MODEL, rewrite


ITEM = 'transform="1 0 0 0 1 0 0 0 1 180 180 0"'
FIRST = ["config_containers", 0]
CONFIGURATION = [*FIRST, "configuration"]
COLOURS = [*CONFIGURATION, "project_settings", "extruder_colour"]
VOLUME = ["objects", 0, "volumes", 0]
MIXES = [*FIRST, "virtual_extruders"]
BLEND = {"id": 6, "components": [{"extruder": 1, "ratio": 0.5}, {"extruder": 2, "ratio": 0.5}]}

CASES = {
    "no model": (project3.MODEL, lambda _: None),
    "model object without id": _model('<object id="30" name="thing">', '<object name="thing">'),
    "project is a list": (project3.PROJECT, lambda _: "[]"),
    "project is a number": (project3.PROJECT, lambda _: "5"),
    "project is null": (project3.PROJECT, lambda _: "null"),
    "objects is a number": _replace(["objects"], 5),
    "object is a list": _replace(["objects", 0], []),
    "object without id": _settings(lambda p: p["objects"][0].pop("id") and None),
    "object id is text": _replace(["objects", 0, "id"], "thing"),
    "volumes is a number": _replace(["objects", 0, "volumes"], 5),
    "volume without id": _replace(VOLUME, {"type": "ModelPart"}),
    "volume id is text": _replace([*VOLUME, "id"], "20"),
    "object settings is a list": _replace(["objects", 0, "object_settings"], []),
    "toolhead of a part is text": _replace(["objects", 0, "object_settings"], {"extruder": "2"}),
    "containers is an object": _replace(["config_containers"], {"a": 1}),
    "container is a list": _replace(FIRST, []),
    "configuration is a list": _replace(CONFIGURATION, []),
    "preset is a list": _replace([*FIRST, "preset"], []),
    "materials are text": _replace([*FIRST, "preset", "materials"], ["PLA"]),
    "colours are a number": _replace(COLOURS, 5),
    "colour is a number": _replace([*COLOURS, 0], 5),
    "colour is a word": _replace([*COLOURS, 0], "red"),
    "mixes are a number": _replace(MIXES, 5),
    "mix is a number": _replace(MIXES, [5]),
    "mix without id": _replace(MIXES, [{"components": BLEND["components"]}]),
    "mix id is text": _replace(MIXES, [{**BLEND, "id": "6"}]),
    "mix without components": _replace(MIXES, [{"id": 6}]),
    "mix of a missing toolhead": _replace(MIXES, [{**BLEND, "components": [{"extruder": 99, "ratio": 1}]}]),
    "facets is an object": _facets({"a": 1}),
    "facets is empty text": _facets(""),
    "facets entry is text": _facets(["a"]),
    "facets entry is a number": _facets([5]),
    "facets entry without id": _facets([{project3.PAINT_KEY: []}]),
    "facets entry id is text": _facets([_paint(id="20")]),
    "paint is a number": _facets([{"id": 20, project3.PAINT_KEY: 5}]),
    "painting version is text": _facets([_paint(**{project3.VERSION_KEY: "2"})]),
    "triangle is text": _facets([_paint(triangle="0")]),
    "triangle is a fraction": _facets([_paint(triangle=0.5)]),
    "paint string is a number": _facets([_paint(dividing=5)]),
    "paint string is a list": _facets([_paint(dividing=[])]),
    "paint string is not hexadecimal": _facets([_paint(dividing="zz")]),
    "wrong length matrix": _model('transform="1 0 0 0 1 0 0 0 1 0 0 0"', 'transform="1 0 0"'),
    "component without object id": _model('<component objectid="10"/>', "<component/>"),
    "component of a missing object": _model('<component objectid="20"', '<component objectid="99"'),
    "vertex is not a number": _first_vertex("nan"),
    "vertex is infinite": _first_vertex("inf"),
    "vertex is huge": _first_vertex("1e300"),
    "transform overflows": _model(ITEM, 'transform="1e300 0 0 0 1e300 0 0 0 1e300 0 0 0"'),
    "transform is not a number": _model(ITEM, 'transform="1 0 0 0 1 0 0 0 1 nan 0 0"'),
    "component of a missing file": _model('<component objectid="10"/>', '<component objectid="10" path="/3D/Objects/gone.model"/>'),
}


@pytest.mark.parametrize("case", CASES)
def test_unexpected_content_says_damaged(tmp_path, case):
    session = Session()
    session.open(write_project3(tmp_path / "good.3mf", [cube()]))
    before = session.project, session.palette, session.paint, session.opened
    broken = _rewrite(write_project3(tmp_path / "bad.3mf", [cube()]), *CASES[case])
    with pytest.raises(ValueError, match=DAMAGED):
        session.open(broken)
    assert (session.project, session.palette, session.paint, session.opened) == before


# Offset in a central directory record of the zip, and the byte put there.
ZIP_BYTES = {"unknown compression": (10, 99), "marked as encrypted": (8, 1)}


@pytest.mark.parametrize("case", ZIP_BYTES)
def test_a_changed_zip_directory_says_damaged(tmp_path, case):
    session = Session()
    session.open(write_project3(tmp_path / "good.3mf", [cube()]))
    before = session.project, session.palette, session.paint, session.opened
    broken = tmp_path / "bad.3mf"
    write_project3(broken, [cube()])
    data = bytearray(broken.read_bytes())
    record = data.rindex(project3.PROJECT.encode()) - 46  # the name follows 46 bytes of the record
    assert data[record : record + 4] == b"PK\x01\x02"
    offset, value = ZIP_BYTES[case]
    data[record + offset] = value
    broken.write_bytes(data)
    with pytest.raises(ValueError, match=DAMAGED):
        session.open(str(broken))
    assert (session.project, session.palette, session.paint, session.opened) == before


@pytest.mark.parametrize("case", ["project is a list", "no model", "colour is a number", "paint string is a number", "vertex is not a number"])
def test_the_page_is_told_that_the_file_is_damaged(tmp_path, case):
    broken = _rewrite(write_project3(tmp_path / "bad.3mf", [cube()]), *CASES[case])
    client = TestClient(web.build(Session(), None), base_url="http://127.0.0.1:8737", raise_server_exceptions=False)
    answer = client.post("/api/op", json={"op": "open", "path": broken})
    assert answer.status_code == 400
    assert "is damaged and cannot be read" in answer.json()["error"]


@pytest.mark.parametrize(
    "change, message",
    [
        (_facets([_paint(**{project3.VERSION_KEY: 3})]), "Painting version 3 is newer"),
        (_facets([_paint(triangle=99)]), "does not fit its mesh"),
        (_replace(["config_containers"], []), "has no printer configuration"),
        (_replace(["objects"], []), "has no model parts to paint"),
        ((project3.PROJECT, lambda _: None), "is not a PrusaSlicer 3.0 project"),
        ((project3.MODEL, lambda d: re.sub(rb"<triangles>.*</triangles>", b"<triangles></triangles>", d, flags=re.S)), "has no model parts to paint"),
    ],
)
def test_the_specific_messages_stay(tmp_path, change, message):
    broken = _rewrite(write_project3(tmp_path / "bad.3mf", [cube()]), *change)
    with pytest.raises(ValueError, match=message) as told:
        Session().open(broken)
    assert "damaged" not in str(told.value)


def test_a_missing_file_is_not_called_damaged(tmp_path):
    with pytest.raises(FileNotFoundError):
        project3.read(str(tmp_path / "gone.3mf"))
    with pytest.raises(PaintError, match="does not exist"):
        Session().open(str(tmp_path / "gone.3mf"))


def test_settings_left_empty_still_open(tmp_path):
    path = _rewrite(write_project3(tmp_path / "a.3mf", [cube()]), *_replace(["objects", 0, "object_settings"], {"extruder": None}))
    assert Session().open(path)["parts"][0]["prints_unpainted_with_toolhead"] == 1
