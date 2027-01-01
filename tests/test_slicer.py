"""Against the installed PrusaSlicer 3.0: our file loads, survives a save, and prints as painted.

Skipped when the slicer is absent. Deselect with ``-m "not slicer"``.
"""

import json
import re
import shutil
import zipfile

import anyio
import numpy as np
import pytest
from conftest import cube

from paintpilot import mcp_server, project3, slicer
from paintpilot.session import Session

pytestmark = [pytest.mark.slicer, pytest.mark.skipif(not slicer.available(), reason="PrusaSlicer 3.0 is not installed")]


def write_stl(path, vertices, triangles):
    record = np.zeros(len(triangles), np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    record["v"] = vertices[triangles]
    path.write_bytes(b"\0" * 80 + np.uint32(len(triangles)).tobytes() + record.tobytes())
    return str(path)


@pytest.fixture(scope="module")
def painted(tmp_path_factory):
    """A 20 mm cube: toolhead 1 below, 3 in the middle, a mix of 2 and 4 on top, a green spot of 5 in front."""
    folder = tmp_path_factory.mktemp("slicer")
    session = Session()
    session.create(write_stl(folder / "cube.stl", *cube(cells=3)), str(folder / "cube.3mf"), printer=slicer.XL5)
    mix = session.define_mix([(2, 0.5), (4, 0.5)])["id"]
    session.fill_all(1)
    session.height_band(6, 12, 3)
    session.height_band(12, 25, mix)
    front = session.look("front")
    session.brush(front, [(500, 500)], 5, 2.0)
    session.save()
    return folder, session, mix


def test_the_slicer_keeps_paint_and_mix_when_it_saves(painted):
    folder, session, mix = painted
    again = str(folder / "again.3mf")
    slicer.run([session.project.path, "--export-3mf"], again, 600)
    ours, theirs = project3.read(session.project.path), project3.read(again)
    assert theirs.parts[0].paint == ours.parts[0].paint and len(ours.parts[0].paint) > 20
    assert [m["id"] for m in theirs.mixes] == [mix]


def test_the_slicer_keeps_a_project_without_the_unused_mixes(painted, tmp_path):
    _, ours, mix = painted
    session = Session()
    session.open(shutil.copy(ours.project.path, tmp_path / "cube.3mf"))
    spare = [session.define_mix([(1, 0.5), (t, 0.5)])["id"] for t in (2, 3)]
    session.save()
    assert session.remove_unused_mixes()["removed"] == spare
    session.save()
    again = str(tmp_path / "again.3mf")
    slicer.run([session.project.path, "--export-3mf"], again, 600)
    saved, theirs = project3.read(session.project.path), project3.read(again)
    assert theirs.parts[0].paint == saved.parts[0].paint and len(saved.parts[0].paint) > 20
    assert [m["id"] for m in theirs.mixes] == [mix]


def test_the_slicer_accepts_what_is_left(tmp_path):
    session = Session()
    session.create(write_stl(tmp_path / "cube.stl", *cube(cells=3)), str(tmp_path / "cube.3mf"), printer=slicer.XL5)
    mix = session.define_mix([(2, 0.5), (4, 0.5)])["id"]
    session.save()
    path = session.project.path
    with zipfile.ZipFile(path) as z:
        entries = {name: z.read(name) for name in z.namelist()}
    told = json.loads(entries[project3.PROJECT])
    told["objects"][0].setdefault("object_settings", {})["extruder"] = mix
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name, json.dumps(told) if name == project3.PROJECT else data)
    again = Session()
    again.open(path)
    spare = again.define_mix([(1, 0.5), (3, 0.5)])["id"]
    assert again.remove_unused_mixes()["removed"] == [spare]
    again.save()
    assert set(slicer.slice_check(again.project.path)["tool_changes"]) == {2, 4}


def outer_walls(path):
    """(x, y, z, toolhead) of the middle of every outer wall move."""
    x = y = z = 0.0
    tool, kind, found = 1, "", []
    for line in open(path, errors="replace"):
        if line.startswith(";TYPE:"):
            kind = line[6:].strip()
        elif re.match(r"T\d", line):
            tool = int(line[1]) + 1
        elif line.startswith(("G0 ", "G1 ")):
            d = {k: float(v) for k, v in re.findall(r"([XYZE])(-?[\d.]+)", line)}
            nx, ny, z = d.get("X", x), d.get("Y", y), d.get("Z", z)
            if kind == "External perimeter" and d.get("E", 0) > 0 and np.hypot(nx - x, ny - y) > 0.5:
                found.append(((x + nx) / 2, (y + ny) / 2, z, tool))
            x, y = nx, ny
    return np.array(found)


def test_gcode_prints_the_painted_colours(painted):
    folder, session, mix = painted
    target = str(folder / "cube.gcode")
    result = slicer.slice_check(session.project.path, target)
    assert set(result["tool_changes"]) == {1, 2, 3, 4, 5}
    walls = outer_walls(target)
    low, high = session.mesh.bounds
    side = np.abs(walls[:, 0] - low[0]) < 0.4  # the left face, away from the spot on the front
    z, tool = walls[side, 2], walls[side, 3]
    assert set(tool[(z > 0.5) & (z < 5.5)]) == {1}
    assert set(tool[(z > 6.5) & (z < 11.5)]) == {3}
    top = (z > 12.5) & (z < 19.5)
    by_layer = [set(tool[top & (z == height)]) for height in np.unique(z[top])]
    assert len(by_layer) > 25 and all(len(tools) == 1 for tools in by_layer)
    order = [tools.pop() for tools in by_layer]
    assert set(order) == {2, 4} and 0.4 < order.count(2) / len(order) < 0.6
    assert max(len(run) for run in re.findall(r"2+|4+", "".join(str(int(t)) for t in order))) <= 2
    front = np.abs(walls[:, 1] - low[1]) < 0.4
    assert 5 in walls[front, 3]


def test_the_colour_change_is_in_its_own_toolhead(tmp_path):
    session = Session()
    session.create(write_stl(tmp_path / "cube.stl", *cube(cells=20)), str(tmp_path / "cube.3mf"), printer=slicer.XL5)
    number = session.add_color_change(4, "#1B1B1D", "later")["id"]
    session.fill_all(1)
    session.height_band(-1, 6, 4)
    session.height_band(13, 30, number)
    session.save()
    [change] = session.color_changes()
    result = slicer.slice_check(session.project.path)
    assert result["changes_of_colour"] == [{"toolhead": 4, "z": change["z"], "color": "#1B1B1D", "active": 4}]


def test_the_kept_file_has_the_change(tmp_path):
    session = Session()
    session.create(write_stl(tmp_path / "cube.stl", *cube(cells=20)), str(tmp_path / "cube.3mf"), printer=slicer.XL5)
    number = session.add_color_change(4, "#1B1B1D", "later")["id"]
    session.fill_all(1)
    session.height_band(-1, 6, 4)
    session.height_band(13, 30, number)
    session.save()
    [change] = session.color_changes()
    kept = tmp_path / "kept.gcode"
    report = slicer.print_report(session.project.path, str(kept))
    lines = kept.read_text(encoding="utf-8").splitlines()
    assert sum(line.startswith("M600") for line in lines) == 1
    assert report["changes_of_colour"] == [{"toolhead": 4, "z": change["z"], "color": "#1B1B1D", "active": 4}]


@pytest.mark.parametrize("dz", [-5.0, 0.0, 0.3])
def test_the_change_is_right_where_the_file_has_the_object(tmp_path, dz):
    """Sunk into the bed, on it, and floating a little: slice as PrusaSlicer's window does, without dropping it."""
    session = Session()
    session.create(write_stl(tmp_path / "cube.stl", *cube(cells=20)), str(tmp_path / "base.3mf"), printer=slicer.XL5)
    moved = str(tmp_path / "moved.3mf")
    with zipfile.ZipFile(session.project.path) as z, zipfile.ZipFile(moved, "w") as out:
        for name in z.namelist():
            data = z.read(name)
            if name == project3.MODEL:
                data = re.sub(rb'(<item [^>]*transform="(?:[^ "]+ ){11})([^ "]+)"',
                              lambda found: found[1] + str(float(found[2]) + dz).encode() + b'"', data)
            out.writestr(name, data)
    session.open(moved)
    assert session.mesh.vertices[:, 2].min() == pytest.approx(dz, abs=1e-4)
    number = session.add_color_change(4, "#1B1B1D", "later")["id"]
    session.fill_all(1)
    session.height_band(-9, dz + 9, 4)
    session.height_band(dz + 14, 40, number)
    session.save()
    [change] = session.color_changes()
    gcode = tmp_path / "check.gcode"
    for report in (slicer.slice_check(session.project.path, str(gcode)), slicer.print_report(session.project.path)):
        assert report["changes_of_colour"] == [{"toolhead": 4, "z": change["z"], "color": "#1B1B1D", "active": 4}]
    # The M600 alone does not show where the object is: a dropped one gets it at the same height, five millimetres off.
    top = max(float(line[3:]) for line in gcode.read_text(encoding="utf-8").splitlines() if line.startswith(";Z:"))
    assert top == pytest.approx(dz + 20, abs=0.2)


def test_slice_check_does_not_drop_a_model_under_its_colour_change(tmp_path):
    """Too high for the printer where the file has it. On the bed the change would come at another place of the model."""
    session = Session()
    session.create(write_stl(tmp_path / "cube.stl", *cube(250, cells=50)), str(tmp_path / "base.3mf"), printer=slicer.XL5)
    moved = str(tmp_path / "moved.3mf")
    with zipfile.ZipFile(session.project.path) as z, zipfile.ZipFile(moved, "w") as out:
        for name in z.namelist():
            data = z.read(name)
            if name == project3.MODEL:
                data = re.sub(rb'(<item [^>]*transform="(?:[^ "]+ ){11})([^ "]+)"',
                              lambda found: found[1] + str(float(found[2]) + 120).encode() + b'"', data)
            out.writestr(name, data)
    session.open(moved)
    number = session.add_color_change(4, "#1B1B1D", "later")["id"]
    session.fill_all(1)
    session.height_band(-9, 150, 4)
    session.height_band(170, 400, number)
    session.save()
    gcode = tmp_path / "check.gcode"
    server = mcp_server.build(session)
    for arguments in ({}, {"gcode_path": str(gcode)}):
        with pytest.raises(Exception, match="outside of the print volume"):
            anyio.run(server.call_tool, "slice_check", arguments)
    assert not gcode.exists()
