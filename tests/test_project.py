import json
import os
import zipfile

import numpy as np
import pytest
from conftest import cube, sphere, write_project2, write_project3

from paintpilot import project2, project3
from paintpilot.session import PaintError, Session


def raw(path):
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        return {n: z.read(n) for n in z.namelist()}


def test_only_the_paint_changes(tmp_path):
    supports = {"id": 20, "supportedFacets": [{"triangle": 3, "dividing": "4"}], "supportedFacetsVersion": 1}
    source = write_project3(tmp_path / "a.3mf", [cube()], facets=[supports])
    target = str(tmp_path / "b.3mf")
    project3.write(source, target, {20: ({0: "8", 5: "48883"}, 1)})
    before, after = raw(source), raw(target)
    for name in before:
        if name != project3.FACETS:
            assert before[name] == after[name], name
    entry = json.loads(after[project3.FACETS])[0]
    assert entry["supportedFacets"] == supports["supportedFacets"] and entry["supportedFacetsVersion"] == 1
    assert entry["mmSegmentationFacets"] == [{"triangle": 0, "dividing": "8"}, {"triangle": 5, "dividing": "48883"}]
    assert entry["mmSegmentationFacetsVersion"] == 1
    assert project3.read(target).parts[0].paint == {0: "8", 5: "48883"}


def test_old_inline_paint_is_removed_on_save(tmp_path):
    source = write_project3(tmp_path / "a.3mf", [cube()], inline={1: "8"})
    project3.write(source, source, {20: ({2: "4"}, 1)})
    model = raw(source)["3D/3dmodel.model"]
    assert b"mmu_segmentation=" not in model
    assert np.array_equal(project3.read(source).parts[0].triangles, cube()[1])


def test_clearing_all_paint_removes_the_file(tmp_path):
    source = write_project3(tmp_path / "a.3mf", [cube()], facets=[{"id": 20, "mmSegmentationFacets": [{"triangle": 1, "dividing": "4"}]}])
    project3.write(source, source, {20: ({}, 1)})
    assert project3.FACETS not in raw(source)


def test_transforms_and_separate_mesh_files(tmp_path):
    v, t = cube()
    source = write_project3(tmp_path / "a.3mf", [(v, t)], transform="0 2 0 -2 0 0 0 0 2 100 50 0")
    s = Session()
    info = s.open(source)
    assert info["size_mm"] == [40, 40, 40]
    assert np.allclose(s.mesh.bounds[0], [80, 30, 0])
    # the production extension keeps meshes in files of their own
    entries = raw(source)
    model = entries["3D/3dmodel.model"].decode()
    start, end = model.index('<object id="10"'), model.index('<object id="20"')
    mesh = model[start:end]
    head = model[: model.index("<metadata")]
    entries["3D/3dmodel.model"] = (model[:start] + model[end:]).replace(
        '<component objectid="10"', '<component xmlns:p="http://p" p:path="/3D/Objects/mesh_1.model" objectid="10"').encode()
    entries["3D/Objects/mesh_1.model"] = f"{head}<resources>{mesh}</resources><build/></model>".encode()
    other = tmp_path / "split.3mf"
    with zipfile.ZipFile(other, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)
    assert np.array_equal(project3.read(str(other)).parts[0].triangles, t)


def test_two_parts_keep_their_own_paint(tmp_path):
    source = write_project3(tmp_path / "a.3mf", [cube(), sphere(level=2)])
    s = Session()
    s.open(source)
    s.fill_all(3, part=2)
    s.save()
    parts = project3.read(source).parts
    assert parts[0].paint == {}
    assert len(parts[1].paint) == 320 and set(parts[1].paint.values()) == {"0C"}


@pytest.mark.parametrize("entry, text", [
    (project3.FACETS, "[" * 200_000), (project3.PROJECT, '{"a":' * 200_000), (project3.PROJECT, '{"objects": ['), (project3.FACETS, b"\xff\xfe["),
    (project3.MODEL, "<model><resources>"),
])
def test_a_damaged_file_is_called_damaged(tmp_path, entry, text):
    good, bad = write_project3(tmp_path / "a.3mf", [cube()], facets=[{"id": 20}]), tmp_path / "b.3mf"
    with zipfile.ZipFile(bad, "w") as z:
        for name, data in raw(good).items():
            z.writestr(name, text if name == entry else data)
    with pytest.raises(project3.ProjectError, match="b.3mf is damaged"):
        Session().open(str(bad))


def test_a_file_with_broken_bytes_is_called_damaged(tmp_path):
    path = write_project3(tmp_path / "a.3mf", [cube()])
    data = bytearray(open(path, "rb").read())
    data[100:140] = bytes(40)
    (tmp_path / "a.3mf").write_bytes(data)
    with pytest.raises(project3.ProjectError, match="is damaged"):
        Session().open(path)


def test_v2_projects_are_refused_with_a_hint(tmp_path):
    old = write_project2(tmp_path / "old.3mf", *cube(), {0: "8"})
    with pytest.raises(project3.ProjectError, match="import_v2_paint"):
        project3.read(old)


def test_import_of_v2_paint(tmp_path):
    v, t = sphere(level=2)
    paint = {0: "48883", 7: "8", 300: "0C"}
    old = write_project2(tmp_path / "old.3mf", v, t, paint)
    assert project2.read_v2(old).parts[0].paint == paint
    s = Session()
    # another place and size in the new project must not matter
    s.open(write_project3(tmp_path / "new.3mf", [(v * 1.5 + 4, t)]))
    s.fill_all(5)
    s.import_v2(old)
    s.save()
    new = project3.read(str(tmp_path / "new.3mf"))
    assert new.parts[0].paint == paint
    assert new.colors[:3] == ["#112233", "#445566", "#778899"]


def test_import_refuses_another_triangle_order(tmp_path):
    v, t = sphere(level=2)
    old = write_project2(tmp_path / "old.3mf", v, t, {0: "8"})
    s = Session()
    s.open(write_project3(tmp_path / "new.3mf", [(v, t[::-1])]))
    with pytest.raises(PaintError, match="another place or order"):
        s.import_v2(old)


def test_save_guards_a_project_changed_elsewhere_and_keeps_a_backup(tmp_path):
    path = write_project3(tmp_path / "a.3mf", [cube()])
    original = open(path, "rb").read()
    s = Session()
    s.open(path)
    s.fill_all(2)
    backup = s.save()["backup_of_previous_file"]
    assert open(backup, "rb").read() == original
    os.utime(path, ns=(1, 1))
    with pytest.raises(PaintError, match="changed by another program"):
        s.save()


def test_empty_dropbox_placeholder_is_explained(tmp_path):
    (tmp_path / "x.3mf").touch()
    with pytest.raises(PaintError, match="offline"):
        Session().open(str(tmp_path / "x.3mf"))


def test_settings_without_a_toolhead_name_nothing(tmp_path):
    path = write_project3(tmp_path / "a.3mf", [cube(cells=2)])
    with zipfile.ZipFile(path) as z:
        entries = {name: z.read(name) for name in z.namelist()}
    told = json.loads(entries[project3.PROJECT])
    told["objects"][0]["object_settings"] = {"extruder": 0, "perimeter_extruder": "6"}
    told["config_containers"][0]["configuration"]["macro_overrides"] = None
    with zipfile.ZipFile(path, "w") as z:
        for name, data in entries.items():
            z.writestr(name, json.dumps(told) if name == project3.PROJECT else data)
    assert project3.read(path).named == []
