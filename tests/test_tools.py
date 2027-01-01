import json
import re
import sys
import tomllib
import zipfile
from pathlib import Path

import numpy as np
import pytest
from conftest import cube, write_project3
from test_cases import BACK, FRONT, a_case, a_chat, an_open_chat, flaw_and_repair, say, stroke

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
    address = re.search(r'PAINTPILOT_PACKAGE=(https://[^"]+)"', data.decode())[1]
    assert f"uvx --from {address} paintpilot app" in (root / "README.md").read_text(encoding="utf-8")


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


def test_patches_go_on_with_skip(speckled):
    first = speckled.patches(max_area=150, limit=12)
    second = speckled.patches(max_area=150, limit=12, skip=12)
    assert [r["patch"] for r in first["patches"]] == list(range(1, 13))
    assert [r["patch"] for r in second["patches"]] == [13, 14, 15]
    sizes = [r["area_mm2"] for r in first["patches"] + second["patches"]]
    assert all(a > b for a, b in zip(sizes, sizes[1:]))
    assert first["found"] == second["found"] == 15 and first["total_mm2"] == second["total_mm2"]
    assert first["skipped"] == 0 and second["skipped"] == 12


def test_patches_from_a_smallest_size(speckled):
    found = speckled.patches(max_area=150, min_area=5, limit=12)
    assert found["found"] == 12 and all(r["area_mm2"] >= 5 for r in found["patches"])


def test_a_skip_past_the_end_is_empty(speckled):
    found = speckled.patches(max_area=150, skip=40)
    assert found["patches"] == [] and "image" not in found and found["found"] == 15 and found["skipped"] == 40


def test_patches_without_new_arguments_are_as_before(speckled):
    plain = speckled.patches()
    more = speckled.patches(limit=12)
    assert len(plain["patches"]) == 9 and len(more["patches"]) > 9 and plain["skipped"] == 0
    assert without_view(plain["patches"]) == without_view(more["patches"][:9])
