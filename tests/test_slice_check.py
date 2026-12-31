"""The tool ``slice_check`` of the AI: it keeps the object where its colour changes are, and writes new files only."""

import json
import os
from pathlib import Path

import anyio
import pytest
from test_color_changes import GCODE, change_at, custom, make, settings
from test_print_file import OUTSIDE, files, no_links, saved, slicing, too_high

from paintpilot import mcp_server, slicer


def call(session, **arguments) -> dict:
    """The tool, as the AI calls it."""
    return json.loads(anyio.run(mcp_server.build(session).call_tool, "slice_check", arguments).content[0].text)


def refusal(session, **arguments) -> str:
    with pytest.raises(Exception) as error:
        call(session, **arguments)
    return str(error.value)


def beside(session, name="check.gcode") -> str:
    return str(Path(session.project.path).parent / name)


def on_the_bed(runs) -> list[bool]:
    return ["--no-ensure-on-bed" not in arguments for arguments in runs]


# ------------------------------------------------------------ where the object is


def test_a_kept_file_is_never_sliced_on_the_bed(tmp_path, monkeypatch):
    session = make(tmp_path)  # no colour changes
    before = files(session)
    runs = too_high(monkeypatch)
    assert OUTSIDE in refusal(session, gcode_path=beside(session))
    assert on_the_bed(runs) == [False] and files(session) == before


@pytest.mark.parametrize("change", [
    None,  # one that PaintPilot works with
    [custom(change_at(5), change_at(10))],  # two on one toolhead
    [custom(change_at(10)), settings("print_settings", raft_layers=2)],
], ids=["a change", "two on a toolhead", "raft"])
def test_colour_changes_are_never_sliced_on_the_bed(tmp_path, monkeypatch, change):
    session = saved(tmp_path) if change is None else make(tmp_path, lambda container: [one(container) for one in change])
    before = files(session)
    runs = too_high(monkeypatch)
    assert OUTSIDE in refusal(session)
    assert on_the_bed(runs) == [False] and files(session) == before


def test_without_a_file_or_changes_it_still_slices_on_the_bed(tmp_path, monkeypatch):
    runs = too_high(monkeypatch)
    assert call(make(tmp_path))["gcode"] is None
    assert on_the_bed(runs) == [False, True]


# ------------------------------------------------------------ new files only


@pytest.mark.parametrize("links", ["links", "no links"])
def test_the_gcode_is_written_to_a_new_path(tmp_path, monkeypatch, links):
    session = make(tmp_path)
    before = files(session)
    if links == "no links":
        monkeypatch.setattr(os, "link", no_links)
    slicing(monkeypatch)
    assert call(session, gcode_path=beside(session))["gcode"] == beside(session)
    assert files(session) == {**before, "check.gcode": GCODE.encode()}


def taken(path) -> str:
    return f"{path} exists already"


@pytest.mark.parametrize("what", ["a file", "the project"])
def test_a_file_that_exists_is_refused(tmp_path, monkeypatch, what):
    session = make(tmp_path)
    path = beside(session, "mine.gcode") if what == "a file" else session.project.path
    if what == "a file":
        Path(path).write_bytes(b"mine")
    before = files(session)
    runs = slicing(monkeypatch)
    told = refusal(session, gcode_path=path)
    assert taken(path) in told and "another name" in told
    assert runs == [] and files(session) == before


def test_a_folder_is_refused(tmp_path, monkeypatch):
    session = make(tmp_path)
    Path(beside(session)).mkdir()
    runs = slicing(monkeypatch)
    assert taken(beside(session)) in refusal(session, gcode_path=beside(session))
    assert runs == [] and Path(beside(session)).is_dir()


def test_a_link_that_points_nowhere_is_refused(tmp_path, monkeypatch):
    session = make(tmp_path)
    nowhere = str(tmp_path / "nowhere")
    try:
        os.symlink(nowhere, beside(session))
    except OSError:
        pytest.skip("links cannot be made here")
    made = os.readlink(beside(session))  # not always as given: Windows puts \\?\ in front
    runs = slicing(monkeypatch)
    assert taken(beside(session)) in refusal(session, gcode_path=beside(session))
    assert runs == [] and os.readlink(beside(session)) == made and not os.path.exists(nowhere)


def test_a_failed_slice_leaves_no_file(tmp_path, monkeypatch):
    session = make(tmp_path)
    before = files(session)

    def fail():
        raise slicer.SlicerError("PrusaSlicer failed: no")

    slicing(monkeypatch, "half a fi", during=fail)  # the stand-in has written this much when it fails
    assert "PrusaSlicer failed: no" in refusal(session, gcode_path=beside(session))
    assert files(session) == before


@pytest.mark.parametrize("links", ["links", "no links"])
def test_a_file_that_appears_during_the_slicing_stays(tmp_path, monkeypatch, links):
    session = make(tmp_path)
    before = files(session)
    if links == "no links":
        monkeypatch.setattr(os, "link", no_links)
    slicing(monkeypatch, during=lambda: Path(beside(session)).write_bytes(b"theirs"))
    told = refusal(session, gcode_path=beside(session))
    assert taken(beside(session)) in told and "another name" in told
    assert files(session) == {**before, "check.gcode": b"theirs"}
