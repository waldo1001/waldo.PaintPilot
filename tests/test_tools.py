import json
import os
import re
import sys
import tomllib
import zipfile
from pathlib import Path

import numpy as np
import pytest
from conftest import cube, write_project3
from test_cases import BACK, FRONT, a_case, a_chat, an_open_chat, flaw_and_repair, say, stroke

from paintpilot import project3
from paintpilot.session import Session

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import case
import check_specs
import check_text
import release_notes
import scenes

from paintpilot import cases, views_of_spots

SECTIONS = "".join(f"## {s}\n\ntext\n\n" for s in check_specs.SECTIONS)


def spec(folder, number, status="approved", approved="2026-01-01, in chat", depends="[]", body=SECTIONS):
    (folder / f"{number:04}-x.md").write_text(f"---\nissue: {number}\ntitle: A thing\nstatus: {status}\napproved: {approved}\ndepends: {depends}\n---\n\n{body}", encoding="utf-8")


def test_a_complete_spec_passes_and_a_hole_is_named(tmp_path):
    spec(tmp_path, 1)
    assert check_specs.problems(check_specs.specs(tmp_path)) == []
    spec(tmp_path, 2, approved="", depends="[9]", body=SECTIONS.replace("## 7. Tests\n", ""))
    told = " ".join(check_specs.problems(check_specs.specs(tmp_path)))
    assert "'approved' must say" in told and "'7. Tests' is missing" in told and "depends on 9" in told


@pytest.mark.parametrize("title, fine", [
    ("spec 0001: open files everywhere", True), ("spec 0002: not approved yet", False), ("spec 0009: no such spec", False),
    ("fix: the belt stays brown", True), ("release: v0.1.0", True), ("chore(deps): bump x", True), ("feat: something new", False), ("Update stuff", False),
])
def test_titles(tmp_path, title, fine):
    spec(tmp_path, 1)
    spec(tmp_path, 2, status="draft", approved="")
    assert (check_specs.title_problem(title, check_specs.specs(tmp_path)) is None) == fine


def test_the_queue_waits_for_what_a_spec_depends_on(tmp_path):
    spec(tmp_path, 1)
    spec(tmp_path, 2, depends="[1]")
    assert check_specs.queue(check_specs.specs(tmp_path)) == ["0001 A thing"]
    spec(tmp_path, 1, status="built")
    assert check_specs.queue(check_specs.specs(tmp_path)) == ["0002 A thing"]


def test_what_may_not_be_public():
    assert check_text.wrong("a.md", "fine - really") == []
    for text in ("a \u2014 b", "see /Users/" + "somebody/x", "gh" + "p_" + "a" * 30):
        assert check_text.wrong("a.md", text)
    assert check_text.wrong("skull.stl", None) and check_text.wrong("render.png", None) and not check_text.wrong("docs/images/page.png", None)


def test_release_notes():
    text = "# New\n\n## Unreleased\n\n## 0.2.0 (2026-01-02)\n\n- Two\n\n## 0.1.0 (2026-01-01)\n\n- One\n"
    assert release_notes.notes("v0.2.0", "0.2.0", text) == "- Two" and release_notes.notes("v0.1.0", "0.1.0", text) == "- One"
    for wrong in (("v0.3.0", "0.2.0"), ("v0.4.0", "0.4.0")):
        with pytest.raises(SystemExit):
            release_notes.notes(*wrong, text)


def test_the_click_file_fits_the_release():
    root = Path(check_specs.__file__).parent.parent
    data = (root / "PaintPilot.bat").read_bytes()
    assert data.isascii() and data.count(b"\n") == data.count(b"\r\n") > 40  # Windows loses its way in a file with other line ends
    version = re.search(r'PAINTPILOT_PACKAGE=https://[^"]+/download/v([^/"]+)/paintpilot-\1-py3-none-any\.whl"', data.decode())[1]
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert f"/releases/download/v{version}/PaintPilot.bat)" in readme and "\nuvx paintpilot app\n" in readme


ROOT = Path(__file__).parent.parent


def test_the_release_goes_to_pypi_first():
    text = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    jobs = dict(re.findall(r"^  ([\w-]+):\n((?:    .*\n|\n)+)", text.split("\njobs:\n")[1], re.M))
    assert "    needs: try\n" in jobs.get("pypi", "") and "    needs: pypi\n" in jobs["publish"]
    assert text.count("id-token: write") == 1 and "id-token: write" in jobs["pypi"]
    assert re.search(r"uses: pypa/gh-action-pypi-publish@[0-9a-f]{40}\b", jobs["pypi"])


def test_the_text_on_pypi():
    readme = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["readme"]
    assert readme == "docs/PYPI.md"
    links = re.findall(r"\]\(([^)]*)\)", (ROOT / readme).read_text(encoding="utf-8"))
    assert links and all(link.startswith("https://") for link in links)


def three_mixes(s):
    return [s.define_mix([(1, 1), (t, 1)])["id"] for t in (2, 3, 4)]


def kept(s):
    return [(m["id"], m["components"]) for m in s.palette.mixes]


def test_unused_mixes_are_removed(open_mesh):
    s = open_mesh(cube(cells=3))
    first, second, third = three_mixes(s)
    s.height_band(6, 12, third)
    states = s.paint.states.copy()
    out = s.remove_unused_mixes()
    assert out["removed"] == [first, second] and out["left"] == 1
    assert [m["id"] for m in s.palette.mixes] == [third]
    np.testing.assert_array_equal(s.paint.states, states)


def test_undo_brings_the_mixes_back(open_mesh):
    s = open_mesh(cube(cells=3))
    third = three_mixes(s)[2]
    s.height_band(6, 12, third)
    before = kept(s)
    s.remove_unused_mixes()
    s.undo()
    assert sorted(kept(s)) == before
    s.redo()
    assert [m["id"] for m in s.palette.mixes] == [third]


def test_nothing_to_remove_adds_no_step(open_mesh):
    s = open_mesh(cube(cells=3))

    def nothing():
        before = s.operations, len(s.done), s.version, kept(s)
        out = s.remove_unused_mixes()
        assert out["removed"] == [] and out["note"] == "Every mix in the list is used."
        assert (s.operations, len(s.done), s.version, kept(s)) == before
        return out["left"]

    assert nothing() == 0
    for low, mix in zip((0, 6, 12), three_mixes(s)):
        s.height_band(low, low + 6, mix)
    assert nothing() == 3


def test_a_mix_on_a_split_triangle_stays(open_mesh):
    s = open_mesh(cube(cells=3))
    mix = s.define_mix([(1, 1), (2, 1)])["id"]
    s.brush(s.look("front"), [(500, 500)], mix, 1.0)
    assert not (s.paint.states == mix).any() and (s.paint.leaves().state == mix).any()  # only pieces
    assert mix not in s.unused_mixes()
    assert s.remove_unused_mixes()["removed"] == []


def test_the_project_keeps_the_mixes_that_are_left(open_mesh, tmp_path):
    s = open_mesh(cube(cells=3))
    third = three_mixes(s)[2]
    s.height_band(6, 12, third)
    s.save()
    s.remove_unused_mixes()
    path = s.save(str(tmp_path / "left.3mf"))["saved"]
    assert [m["id"] for m in project3.read(path).mixes] == [third]
    again = Session()
    again.open(path)
    assert [m["id"] for m in again.palette.mixes] == [third]
    np.testing.assert_array_equal(again.paint.states, s.paint.states)
    assert again.paint.trees.keys() == s.paint.trees.keys()


def scored(case_file, tmp_path, *arguments):
    out = tmp_path / "scores.json"
    assert case.main([str(case_file), "--json", str(out), *arguments]) == 0
    return json.loads(out.read_text(encoding="utf-8"))


def an_idea(folder, monkeypatch, name, body):
    """A module with one check, as somebody with a new idea writes it. Every test takes another name: Python keeps modules."""
    (folder / f"{name}.py").write_text("import numpy as np\n\n\ndef check(session):\n" + body, encoding="utf-8")
    monkeypatch.chdir(folder)
    monkeypatch.setattr(sys, "path", list(sys.path))
    return f"{name}:check"


def lists(triangles, color=None):
    return f"    return [{{'triangles': np.array({[int(t) for t in triangles]}), 'color': {color}}}]\n"


def test_a_case_is_scored(tmp_path, capsys):
    one = a_case(tmp_path)
    before = one.case.read_bytes()
    out = scored(one.case, tmp_path)
    assert out["case"] == {"name": "boat.3mf", "triangles": len(one.session.paint.states)}
    assert out["start"] == 3 and out["end"] is None and out["marks"] == {"counting": 1, "all": 1}
    stroke = float(one.session.mesh.areas[[one.spot["triangle"], one.spot["triangle"] + 1]].sum())
    assert out["repaired_mm2"] == pytest.approx(stroke, abs=0.01)
    assert [row["name"] for row in out["checks"]] == ["half_painted", "odd_parts", "islands", "tour", "after_message"]
    columns = {"places", "listed_mm2", "marks", "agree_mm2", "other_mm2", "kept_mm2", "repaired_percent", "seconds"}
    assert all(columns <= set(row) for row in out["checks"])
    assert one.case.read_bytes() == before
    told = capsys.readouterr().out
    assert "boat.3mf" in told and "half_painted" in told and "after_message" in told


def test_an_exact_check_scores_full(tmp_path, monkeypatch):
    one = a_case(tmp_path)
    middle = [one.spot["triangle"], one.spot["triangle"] + 1]
    idea = an_idea(tmp_path, monkeypatch, "exact_idea", lists(middle, 2))
    out = scored(one.case, tmp_path, "--try", idea)
    (row,) = out["checks"]
    assert row["name"] == idea and row["marks"] == {"found": 1, "of": 1}
    assert row["agree_mm2"] == pytest.approx(out["repaired_mm2"]) and row["other_mm2"] == 0 and row["kept_mm2"] == 0
    assert row["repaired_percent"] == 100


def test_a_check_beside_it_scores_nothing(tmp_path, monkeypatch):
    one = a_case(tmp_path)
    back = np.flatnonzero(one.session.mesh.normals[:, 1] > 0.9)
    idea = an_idea(tmp_path, monkeypatch, "beside_idea", lists(back, 2))
    (row,) = scored(one.case, tmp_path, "--try", idea)["checks"]
    assert row["marks"] == {"found": 0, "of": 1} and row["agree_mm2"] == 0 and row["repaired_percent"] == 0
    assert row["kept_mm2"] == pytest.approx(float(one.session.mesh.areas[back].sum()), abs=0.01)


def test_a_mark_close_by_counts(tmp_path, monkeypatch):
    one = a_case(tmp_path, cells=60)  # small triangles: the middle of the next one is within 0.3 mm of a click
    mesh, marked = one.session.mesh, one.spot["triangle"]
    near = [n for n in mesh.neighbors[marked] if np.linalg.norm(mesh.centers[n] - one.spot["point"]) <= 0.3]
    assert near
    idea = an_idea(tmp_path, monkeypatch, "near_idea", lists(near[:1]))
    (row,) = scored(one.case, tmp_path, "--try", idea)["checks"]
    assert row["marks"] == {"found": 1, "of": 1}
    (row,) = scored(one.case, tmp_path, "--try", idea, "--near", "0")["checks"]
    assert row["marks"] == {"found": 0, "of": 1}


def test_a_mark_that_is_not_there_does_not_count(tmp_path):
    one = a_chat(tmp_path)
    next(m for m in one.talk.messages if m.get("spots"))["spots"] = [{**one.spot, "color": 4}]
    saved = cases.save(one.session, one.talk)
    out = scored(cases.folder() / saved["case"], tmp_path, "--check", "islands")
    assert out["marks"] == {"counting": 0, "all": 1} and out["checks"][0]["marks"] == {"found": 0, "of": 0}


def test_a_check_that_paints_stops_the_tool(tmp_path, monkeypatch):
    one = a_case(tmp_path)
    idea = an_idea(tmp_path, monkeypatch, "painting_idea", "    session.fill_all(4)\n    return []\n")
    with pytest.raises(SystemExit) as stop:
        case.main([str(one.case), "--try", idea])
    assert str(stop.value) == f"The check {idea} changed the paint."


def rewritten(case_file, out, **members):
    with zipfile.ZipFile(case_file) as old, zipfile.ZipFile(out, "w") as new:
        for name in old.namelist():
            new.writestr(name, members.get(name.replace(".", "_"), old.read(name)))
    return out


def test_another_format_is_refused(tmp_path):
    one = a_case(tmp_path)
    with zipfile.ZipFile(one.case) as z:
        told = json.loads(z.read("case.json"))
    other = rewritten(one.case, tmp_path / "other.zip", case_json=json.dumps({**told, "format": 2}))
    with pytest.raises(SystemExit) as stop:
        case.main([str(other)])
    assert str(stop.value) == "This case was made by another version of PaintPilot."


def test_a_history_that_does_not_fit_is_refused(tmp_path):
    one = a_case(tmp_path)
    write_project3(tmp_path / "another.3mf", [cube(cells=2)])
    other = rewritten(one.case, tmp_path / "other.zip", project_3mf=(tmp_path / "another.3mf").read_bytes())
    with pytest.raises(SystemExit) as stop:
        case.main([str(other)])
    assert str(stop.value) == "The history does not fit the project in this case."


def a_case_that_lost(tmp_path, number):
    """A chat of which the message with this id cannot be taken back any more: it has no ``before``."""
    one = a_chat(tmp_path)  # messages 1 and 3, the spot is in 3
    flaw_and_repair(one.session, one.talk, "and again")  # message 5
    next(m for m in one.talk.messages if m["id"] == number)["before"] = None
    return cases.folder() / cases.save(one.session, one.talk)["case"]


LOST = "The history does not fit the project in this case."


def test_a_start_without_its_paint_is_refused(tmp_path):
    case_file = a_case_that_lost(tmp_path, 3)
    with pytest.raises(SystemExit) as stop:
        case.main([str(case_file), "--check", "islands"])
    assert str(stop.value) == LOST


def test_an_end_without_its_paint_is_refused(tmp_path):
    case_file = a_case_that_lost(tmp_path, 5)
    with pytest.raises(SystemExit) as stop:
        case.main([str(case_file), "--check", "islands", "--end", "5"])
    assert str(stop.value) == LOST


def test_after_message_without_the_paint_of_the_message_before_is_refused(tmp_path):
    case_file = a_case_that_lost(tmp_path, 1)
    for arguments in ([], ["--check", "after_message"]):
        with pytest.raises(SystemExit) as stop:
            case.main([str(case_file), *arguments])
        assert str(stop.value) == LOST
    assert case.main([str(case_file), "--check", "islands"]) == 0


def test_start_and_end_choose_the_range(tmp_path):
    one = an_open_chat(tmp_path)
    say(one.talk, "paint it yellow")
    views = [stroke(one.session, 3, camera) for camera in (FRONT, BACK)]  # two wrong spots, both there from the start
    one.session.save()
    for text, camera, view in (("this one", FRONT, views[0]), ("and that one", BACK, views[1])):  # messages 3 and 5
        say(one.talk, text, [views_of_spots.mark(one.session, camera, 320, 240)])
        one.session.bucket_fill(view, 320, 240, 2)
        one.session.save()
    case_file = cases.folder() / cases.save(one.session, one.talk)["case"]
    middle = one.session.pick(one.session.see(FRONT), 320, 240)["triangle"]
    front = float(one.session.mesh.areas[[middle, middle + 1]].sum())
    whole = scored(case_file, tmp_path, "--check", "islands")
    assert whole["start"] == 3 and whole["marks"] == {"counting": 2, "all": 2}
    assert whole["repaired_mm2"] == pytest.approx(2 * front, abs=0.01)
    first = scored(case_file, tmp_path, "--check", "islands", "--end", "5")
    assert first["end"] == 5 and first["marks"] == {"counting": 1, "all": 1}
    assert first["repaired_mm2"] == pytest.approx(front, abs=0.01)
    later = scored(case_file, tmp_path, "--check", "islands", "--start", "5")
    assert later["start"] == 5 and later["marks"] == {"counting": 1, "all": 1}
    assert later["repaired_mm2"] == pytest.approx(front, abs=0.01)
    for wrong in (["--end", "3"], ["--start", "99"], ["--end", "2"]):
        with pytest.raises(SystemExit) as stop:
            case.main([str(case_file), *wrong])
        assert str(stop.value) == f"There is no such message: {wrong[1]}"


def part_half(session, detail="medium"):
    """A part of a few mm2 with one half in another colour."""
    labels = session._parts(detail)
    size = np.bincount(labels, weights=session.mesh.areas)
    part = int(next(p for p in np.argsort(-size) if p and size[p] <= 40))
    mine = labels == part
    x = session.mesh.centers[:, 0]
    session._commit("all", -1, [session.paint.fill_change(np.ones(len(labels), bool), 1)])
    session._commit("half", -1, [session.paint.fill_change(mine & (x > np.median(x[mine])), 2)])


def test_half_painted_of_the_tool_is_the_tool_of_the_ai(open_mesh):
    session = open_mesh(scenes.make("medallion")[0])
    part_half(session)
    places = case.CHECKS["half_painted"](session)
    rows = [(d, row) for d in ("medium", "fine") for row in session.half_painted(detail=d, limit=9)["parts"]]
    assert rows and len(places) == len(rows)
    for (detail, row), place in zip(rows, places):
        labels = session._parts(detail)
        mine = np.flatnonzero((labels == row["part"]) & (case.colours(session) != row["main_color"]))
        assert np.array_equal(np.sort(place["triangles"]), mine) and place["color"] == row["main_color"]
        assert len(mine)


def test_islands_of_the_tool_are_the_patches(open_mesh):
    session = open_mesh(scenes.make("medallion")[0])
    session.fill_all(1)
    view = session.see(FRONT.__class__(0, 90, tuple(session.mesh.centers.mean(0)), 20, 640, 480))
    session.brush(view, [(320, 240)], 2, 1.0)
    found = session.patches(max_area=20.0, limit=1)["found"]
    places = case.CHECKS["islands"](session)
    assert found and len(places) == found and all(p["color"] is None for p in places)


def test_the_tour_of_the_tool_is_the_tour_of_inspect(open_mesh):
    session = open_mesh(cube(cells=3))
    places = case.CHECKS["tour"](session)
    assert case.count(places) == session.inspect()["stops"] and len(places) == 1 and places[0]["color"] is None


# Widths of the squares of the cube of the islands, in mm. The squares of one even grid are all as large and none
# is below 5 mm2, so the grid lines are moved. Every island gets another size.
WIDTHS = (1.5, 1.8, 2.1, 2.4, 2.7, 3.0, 3.3, 3.6, 4.0, 4.4, 5.2, 6.0)


def islands_cube():
    """``cube(40, cells=12)`` with the grid lines of ``WIDTHS`` and the squares that are islands: 15, 3 of them
    below 5 mm2. Returns vertices, triangles and one mask of triangles per island."""
    vertices, triangles = cube(40.0, cells=12)
    low = np.array([-20.0, -20.0, 0.0])
    lines = np.concatenate([[0.0], np.cumsum(WIDTHS)])
    step = np.rint((vertices - low) * 12 / 40).astype(int)
    vertices = lines[step] + low
    centers = step[triangles].mean(1)  # in cells

    def square(axis, side, i, cells):
        u, v = (axis + 1) % 3, (axis + 2) % 3
        inside = (centers[:, axis] == side * 12)
        for at in (u, v):
            inside &= (centers[:, at] > i) & (centers[:, at] < i + cells)
        return inside

    islands = [square(2, 1, i, 1) for i in range(0, 12, 2)] + [square(2, 0, i, 1) for i in range(1, 12, 2)]
    islands += [square(0, 1, i, 2) for i in (2, 6, 9)]
    return vertices, triangles, islands


@pytest.fixture
def speckled(open_mesh):
    vertices, triangles, islands = islands_cube()
    session = open_mesh((vertices, triangles))
    session._commit("all", -1, [session.paint.fill_change(np.ones(len(triangles), bool), 1)])
    session._commit("islands", -1, [session.paint.fill_change(np.any(islands, axis=0), 2)])
    assert sum(float(session.mesh.areas[i].sum()) < 5 for i in islands) == 3
    return session


def without_view(rows):
    return [{k: v for k, v in row.items() if k != "view"} for row in rows]


def test_patches_go_on(speckled):
    first = speckled.patches(max_area=150, limit=12)
    second = speckled.patches(max_area=150, limit=12, go_on=True)
    assert [r["patch"] for r in first["patches"]] == list(range(1, 13))
    assert [r["patch"] for r in second["patches"]] == [13, 14, 15]
    sizes = [r["area_mm2"] for r in first["patches"] + second["patches"]]
    assert all(a > b for a, b in zip(sizes, sizes[1:]))
    assert first["found"] == second["found"] == 15 and first["total_mm2"] == second["total_mm2"]
    assert (first["left"], second["left"]) == (3, 0)


def test_a_repair_between_two_pages_skips_nothing(speckled):
    first = speckled.patches(max_area=150, limit=12)
    for row in first["patches"][:2]:
        speckled.bucket_fill(row["view"], row["x"], row["y"], 1)
    second = speckled.patches(max_area=150, limit=12, go_on=True)
    assert [r["patch"] for r in second["patches"]] == [13, 14, 15]
    assert [r["area_mm2"] for r in second["patches"]] == [4.41, 3.24, 2.25]
    assert second["found"] == 13 and second["left"] == 0


def test_patches_from_a_smallest_size(speckled):
    found = speckled.patches(max_area=150, min_area=5, limit=12)
    assert found["found"] == 12 and all(r["area_mm2"] >= 5 for r in found["patches"])


def test_after_the_last_page_there_is_nothing(speckled):
    speckled.patches(max_area=150, limit=12)
    speckled.patches(max_area=150, limit=12, go_on=True)
    found = speckled.patches(max_area=150, limit=12, go_on=True)
    assert found["patches"] == [] and "image" not in found and found["found"] == 15 and found["left"] == 0


def test_without_go_on_the_list_starts_again(speckled):
    first = speckled.patches(max_area=150, limit=12)
    again = speckled.patches(max_area=150, limit=12)
    assert without_view(first["patches"]) == without_view(again["patches"])
    assert [r["patch"] for r in again["patches"]] == list(range(1, 13)) and again["left"] == 3


def top_squares(session, colors):
    """On the top of a cube of 40 mm with 12 squares a side: paint the squares (column, row, columns, rows) with a colour."""
    mesh = session.mesh
    top = mesh.normals[:, 2] > 0.9
    column, row = (np.floor((mesh.centers[:, k] - mesh.bounds[0][k]) / (40 / 12)).astype(int) for k in (0, 1))
    changes = []
    for (c, r, wide, high), color in colors:
        mask = top & (column >= c) & (column < c + wide) & (row >= r) & (row < r + high)
        changes.append(session.paint.fill_change(mask, color))
    for change in changes:
        session._commit("squares", -1, [change])


@pytest.fixture
def plain_top(open_mesh):
    session = open_mesh(cube(40, cells=12))
    session.fill_all(1)
    return session


def test_areas_of_the_same_size_are_all_shown(plain_top):
    top_squares(plain_top, [((c, r, 1, 1), 2) for c in range(0, 12, 2) for r in range(0, 12, 2)])
    pages = [plain_top.patches(max_area=150, limit=12, go_on=i > 0) for i in range(3)]
    assert [p["left"] for p in pages] == [24, 12, 0]
    assert [r["patch"] for p in pages for r in p["patches"]] == list(range(1, 37))


def test_a_joined_area_is_shown(plain_top):
    top_squares(plain_top, [((0, 0, 3, 2), 2), ((3, 0, 1, 1), 3), ((6, 0, 2, 2), 2), ((6, 6, 2, 1), 2)])
    first = plain_top.patches(max_area=150, limit=2)["patches"]
    plain_top.bucket_fill(first[0]["view"], first[0]["x"], first[0]["y"], 3)
    second = plain_top.patches(max_area=150, limit=2, go_on=True)["patches"]
    assert [(r["color"], r["area_mm2"]) for r in second] == [(3, 77.78), (2, 22.22)]


def test_patches_without_new_arguments_are_as_before(speckled):
    plain = speckled.patches(max_area=150)
    more = speckled.patches(max_area=150, limit=12)
    assert len(plain["patches"]) == 9 and len(more["patches"]) > 9 and plain["left"] == 6
    assert without_view(plain["patches"]) == without_view(more["patches"][:9])


def with_settings(path, change):
    """Write what ``change`` does to the settings into the project file, as PrusaSlicer would have saved it."""
    with zipfile.ZipFile(path) as z:
        entries = {name: z.read(name) for name in z.namelist()}
    told = json.loads(entries[project3.PROJECT])
    change(told["objects"][0], told["config_containers"][0]["configuration"])
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name, json.dumps(told) if name == project3.PROJECT else data)
    return path


def toolhead_project(tmp_path, change):
    s = Session()
    s.open(with_settings(write_project3(tmp_path / "a.3mf", [cube(cells=3)]), change))
    return s


TOOLHEAD_PLACES = {
    "object extruder": lambda thing, configuration: thing["object_settings"].update(extruder=6),
    "object perimeters": lambda thing, configuration: thing["object_settings"].update(perimeter_extruder=6),
    "part": lambda thing, configuration: thing["volumes"][0].update(volume_settings={"extruder": 6}),
    "modifier": lambda thing, configuration: thing["volumes"].append({"id": 99, "type": "ParameterModifier", "volume_settings": {"extruder": 6}}),
    "height range": lambda thing, configuration: thing.update(ranges=[{"configuration": {"extruder": 6}}]),
    "print settings": lambda thing, configuration: configuration["print_settings"].update(perimeter_extruder=6),
    "print mode": lambda thing, configuration: configuration.update(macro_overrides={"draft": {"overrides": {"perimeter_extruder": 6}}}),
}


@pytest.mark.parametrize("place", TOOLHEAD_PLACES)
def test_a_mix_that_is_a_toolhead_stays(tmp_path, place):
    s = toolhead_project(tmp_path, TOOLHEAD_PLACES[place])
    assert [s.define_mix([(1, 1), (t, 1)])["id"] for t in (2, 3)] == [6, 7]
    assert s.project.named == [6]
    out = s.remove_unused_mixes()
    assert out["removed"] == [7] and out["left"] == 1
    assert out["kept_as_toolhead"] == [6] and "the user first chooses another toolhead there" in out["why_kept"]
    before = s.operations, len(s.done), s.version
    again = s.remove_unused_mixes()
    assert again["removed"] == [] and again["kept_as_toolhead"] == [6] and "why_kept" in again
    assert (s.operations, len(s.done), s.version) == before


def test_a_painted_toolhead_mix_needs_no_reason(tmp_path):
    s = toolhead_project(tmp_path, TOOLHEAD_PLACES["object extruder"])
    s.define_mix([(1, 1), (2, 1)])
    s.fill_all(6)
    out = s.remove_unused_mixes()
    assert out["removed"] == [] and "kept_as_toolhead" not in out and "why_kept" not in out
    assert s.toolhead_mixes() == []


def test_a_toolhead_that_another_program_chose_is_seen_when_saving(open_mesh):
    s = open_mesh(cube(cells=3))
    assert [s.define_mix([(1, 1), (t, 1)])["id"] for t in (2, 3)] == [6, 7]
    s.save()

    def outside(toolhead):
        """Another program changes the toolhead of the object, and the paint is saved over the newer file."""
        with_settings(s.project.path, lambda thing, configuration: thing["object_settings"].update(extruder=toolhead))
        later = s.stamp + 10_000_000_000  # a file system with coarse times must see a newer file too
        os.utime(s.project.path, ns=(later, later))
        s.save(overwrite_newer=True)

    outside(6)
    out = s.remove_unused_mixes()
    assert out["removed"] == [7] and out["kept_as_toolhead"] == [6]
    outside(1)
    assert s.toolhead_mixes() == [] and s.remove_unused_mixes()["removed"] == [6]
