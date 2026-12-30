import re
import sys
import tomllib
from pathlib import Path

import pytest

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
