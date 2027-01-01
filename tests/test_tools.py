import re
import sys
import tomllib
from pathlib import Path

import numpy as np
import pytest
from conftest import cube

from paintpilot import project3
from paintpilot.session import Session

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import check_specs
import check_text
import release_notes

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
