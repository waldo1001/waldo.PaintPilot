"""More solid colours than toolheads: a colour change during the print (spec 0063)."""

import json
import os
import re
import zipfile
from pathlib import Path

import numpy as np
import pytest
from conftest import cube, write_project2, write_project3

from paintpilot import memory, project3
from paintpilot.errors import PaintError
from paintpilot.session import Session

BLACK, BROWN = "#1B1B1D", "#6B3F22"


def rewrite(path, change):
    """Edit the printer configuration of a project that is there already."""
    with zipfile.ZipFile(path) as z:
        entries = [(i.filename, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries:
            if name == project3.PROJECT:
                project = json.loads(data)
                change(project["config_containers"][0])
                data = json.dumps(project)
            z.writestr(name, data)


def make(tmp_path, change=lambda container: None, name="model.3mf", **options):
    path = write_project3(tmp_path / name, [cube(20, cells=20)], **options)
    rewrite(path, change)
    session = Session()
    session.open(path)
    return session


def settings(section, **values):
    def change(container):
        container["configuration"].setdefault(section, {}).update(values)

    return change


def custom(*items, mode=3):
    def change(container):
        container["beds"] = [{"custom_gcode": {"mode": mode, "gcodes": [{"gcode": g} for g in items]}}]

    return change


def pause(z):
    return {"type": 1, "print_z": z, "extruder": 1, "color": "", "extra": "look"}


def change_at(z, toolhead=4, color=BLACK):
    return {"type": 0, "print_z": z, "extruder": toolhead, "color": color, "extra": ""}


def written(path) -> list[dict]:
    """The custom G-code of the first bed of the file."""
    with zipfile.ZipFile(path) as z:
        beds = json.loads(z.read(project3.PROJECT))["config_containers"][0]["beds"]
    found = beds[0].get("custom_gcode") if beds else None
    return [] if not found else [row["gcode"] for row in found["gcodes"]]


def two_colours(session, toolhead=4, below=6.0, above=13.0, color=BLACK) -> int:
    """The toolhead prints its own colour below, and ``color`` above. Gives the number of the second colour."""
    number = session.add_color_change(toolhead, color, "later")["id"]
    session.height_band(-1, below, toolhead)
    session.height_band(above, 30, number)
    return number


def only(session, toolhead, low, high):
    session.height_band(low, high, toolhead)


def one(session) -> dict:
    [row] = session.color_changes()
    return row


def option(session, z_from, z_to, toolhead=4) -> dict:
    return next(row for row in session.color_change_options(z_from, z_to)["toolheads"] if row["toolhead"] == toolhead)


# ------------------------------------------------------------ what is possible


def test_a_toolhead_that_is_free_below_is_found(tmp_path):
    session = make(tmp_path)
    only(session, 4, 13, 30)
    row = option(session, 0, 6)
    assert row["extra"] == "first" and row["used_from"] == 13 and row["used_to"] == 20 and row["blocked_by"] == []


def test_a_toolhead_that_is_free_above_is_found(tmp_path):
    session = make(tmp_path)
    only(session, 4, -1, 6)
    assert option(session, 13, 20)["extra"] == "later"


def test_a_mix_is_in_the_way(tmp_path):
    session = make(tmp_path)
    only(session, 4, 13, 30)
    mix = session.define_mix([(2, 0.5), (4, 0.5)])["id"]
    session.height_band(3, 5, mix)
    row = option(session, 0, 6)
    assert row["extra"] is None
    assert [(b["color"], b["z_from"], b["z_to"]) for b in row["blocked_by"]] == [(mix, 3, 5)]
    assert row["blocked_by"][0]["mm2"] == pytest.approx(160)


def test_a_mix_above_the_change_counts_as_in_the_way(tmp_path):
    session = make(tmp_path)
    only(session, 4, -1, 6)
    mix = session.define_mix([(2, 0.5), (4, 0.5)])["id"]
    session.height_band(15, 17, mix)
    assert option(session, 13, 20)["extra"] is None
    number = session.add_color_change(4, BLACK, "later")["id"]
    result = session.height_band(13, 30, number, only_over=[0])
    assert result["color_change_trouble"] == [f"Toolhead 4 needs #FFFFFF up to 17.0 mm (mix {mix}) and {BLACK} from 13.0 mm. "
                                              "One colour must be finished before the other starts."]


# ------------------------------------------------------------ adding and removing


def test_adding_keeps_what_was_painted(tmp_path):
    session = make(tmp_path)
    only(session, 4, 13, 30)
    states = session.paint.states.copy()
    out = session.add_color_change(4, BLACK, "first")
    assert out["id"] == 4 and out["color"] == BLACK and out["mixes_that_change"] == []
    assert set(session.paint.states[states == 4]) == {252} and (session.paint.states[states != 4] != 4).all()
    later = next(e for e in session.info()["palette"] if e["kind"] == "later")
    assert later["id"] == 252 and later["color"] == "#FFFFFF" and later["toolhead"] == 4
    assert session.palette.colors[3] == BLACK and session.palette.tools == 5
    session.undo()
    assert np.array_equal(session.paint.states, states) and session.palette.colors[3] == "#FFFFFF" and not session.palette.later
    session.redo()
    assert set(session.paint.states[states == 4]) == {252} and session.palette.colors[3] == BLACK


def test_bare_surface_of_the_toolhead_moves_with_its_paint(tmp_path):
    session = make(tmp_path)
    only(session, 2, -1, 9)  # the rest is unpainted and prints with toolhead 1
    session.add_color_change(1, BLACK, "first")
    session.height_band(-1, 6, 1)
    assert set(session.paint.states) == {1, 2, 255} and one(session)["trouble"] == ""


def test_the_second_colour_is_removed_only_when_nothing_has_it(tmp_path):
    session = make(tmp_path)
    number = two_colours(session)
    with pytest.raises(PaintError, match=f"Repaint the areas in {BLACK} first."):
        session.remove_color_change(4)
    session.fill_all(1, only_over=[number])
    session.remove_color_change(4)
    assert not session.palette.later and not session.color_changes()
    session.undo()
    assert [r["toolhead"] for r in session.palette.later] == [4]


def test_what_cannot_be_added(tmp_path):
    session = make(tmp_path)
    with pytest.raises(PaintError, match="does not exist"):
        session.add_color_change(6, BLACK, "later")
    with pytest.raises(PaintError, match="'first'"):
        session.add_color_change(4, BLACK, "now")
    session.add_color_change(4, BLACK, "later")
    with pytest.raises(PaintError, match="already"):
        session.add_color_change(4, BROWN, "later")


def test_a_mix_never_takes_the_number_of_a_second_colour(tmp_path):
    session = make(tmp_path)
    session.palette.mixes = [{"id": i, "kind": "fullspectrum", "components": [{"extruder": 1, "ratio": 0.5}, {"extruder": 2, "ratio": 0.5}]}
                             for i in range(6, 251)]
    with pytest.raises(ValueError, match="no free number"):
        session.define_mix([(1, 0.5), (3, 0.5)])


# ------------------------------------------------------------ the height


@pytest.mark.parametrize("layer, first, below, above",
                         [(0.2, 0.2, 6, 13), (0.15, 0.2, 6, 13), (0.2, 0.25, 6, 13), (0.2, 0.2, 9, 10), (0.15, "75%", 6, 13)])
def test_the_change_is_on_a_layer(tmp_path, layer, first, below, above):
    percent, first = (True, float(first[:-1])) if isinstance(first, str) else (False, first)
    session = make(tmp_path, settings("print_settings", layer_height=layer, first_layer_height={"is_percent": percent, "value": first}))
    first = first * layer / 100 if percent else first
    two_colours(session, below=below, above=above)
    z = one(session)["z"]
    layers = (z - first) / layer
    assert abs(layers - round(layers)) < 1e-6 and below + layer - 1e-6 <= z <= above + 1e-6
    assert z == round(z, 6)


def test_the_first_layer_is_that_of_the_toolheads_that_print(tmp_path):
    """Measured: PrusaSlicer takes the tool settings, the lowest of the toolheads in use, and not the print settings."""
    heights = [{"is_percent": False, "value": v} for v in (0.25, 0.25, 0.25, 0.25, 0.1)]
    session = make(tmp_path, settings("toolprint_settings", first_layer_height=heights))
    two_colours(session)
    assert round((one(session)["z"] - 0.25) % 0.2, 6) in (0, 0.2)
    session = make(tmp_path, settings("toolprint_settings", first_layer_height=[{"is_percent": True, "value": 75.0}] * 5), name="percent.3mf")
    two_colours(session)
    assert round((one(session)["z"] - 0.15) % 0.2, 6) in (0, 0.2)


@pytest.mark.parametrize("dz", [5.05, -5.0])
def test_heights_are_those_of_the_file(tmp_path, dz):
    """PrusaSlicer's window slices an object where the file has it, floating or sunk into the bed."""
    session = make(tmp_path, transform=f"1 0 0 0 1 0 0 0 1 180 180 {dz}")
    number = session.add_color_change(4, BLACK, "later")["id"]
    session.height_band(-9, dz + 8, 4)
    session.height_band(dz + 13, 40, number)
    row = one(session)
    assert row["trouble"] == "" and dz + 8 < row["z"] <= dz + 13 + 1e-6


def test_what_is_below_the_bed_is_ignored(tmp_path):
    session = make(tmp_path, transform="1 0 0 0 1 0 0 0 1 180 180 -5")
    number = session.add_color_change(4, BLACK, "later")["id"]
    session.height_band(-9, -1, number)  # the second colour only under the bed: nothing to change for
    session.height_band(2, 40, 4)
    session.height_band(-9, 0, number)  # up to the bed from below: touching it is not printing on it
    assert one(session) == {"toolhead": 4, "z": None, "from": "#FFFFFF", "to": BLACK, "trouble": ""}
    [option] = [o for o in session.color_change_options(0, 1)["toolheads"] if o["toolhead"] == 3] 
    assert option["used_from"] is None or option["used_from"] >= 0


def test_two_changes_are_not_on_one_layer(tmp_path):
    session = make(tmp_path)
    third = session.add_color_change(3, BLACK, "later")["id"]
    fourth = session.add_color_change(4, BROWN, "later")["id"]
    x, z = session.mesh.centers[:, 0], session.mesh.centers[:, 2]
    for color, chosen in ((3, (x < 180) & (z < 6)), (third, (x < 180) & (z > 13)), (4, (x > 180) & (z < 6)), (fourth, (x > 180) & (z > 13))):
        session._commit("paint", color, [session.paint.fill_change(chosen, color)])
    heights = [row["z"] for row in session.color_changes()]
    assert heights == [9.4, 9.6]  # the same gap, two layers


def test_a_change_is_not_on_the_layer_of_other_custom_gcode(tmp_path):
    session = make(tmp_path, custom(pause(9.55)))
    two_colours(session)
    assert one(session)["z"] not in (9.55, 9.6) and one(session)["trouble"] == ""


def test_a_stored_height_stays_when_it_fits(tmp_path):
    session = make(tmp_path)
    two_colours(session)
    assert one(session)["z"] == 9.4  # nearest the middle of 6 and 13, and of two the lower
    session.save()
    session.fill_all(1, only_over=[252])
    session.height_band(18, 30, 252)
    assert one(session)["z"] == 9.4  # the middle is 12 now


def test_without_paint_in_the_second_colour_there_is_no_change(tmp_path):
    session = make(tmp_path)
    session.add_color_change(4, BLACK, "later")
    only(session, 4, -1, 6)
    assert one(session)["z"] is None and one(session)["trouble"] == ""
    session.save()
    assert written(session.project.path) == []


def test_without_paint_in_the_first_colour_nothing_is_saved(tmp_path):
    """The file would load the first colour and print the areas of the second colour with it."""
    session = make(tmp_path)
    number = session.add_color_change(4, BLACK, "later")["id"]
    session.height_band(13, 30, number)
    assert "Toolhead 4" in one(session)["trouble"]
    with pytest.raises(PaintError, match="Toolhead 4"):
        session.save()


# ------------------------------------------------------------ overlap


def test_overlap_is_refused_when_saving(tmp_path):
    session = make(tmp_path)
    number = two_colours(session)
    result = session.height_band(5, 15, 4)
    told = f"Toolhead 4 needs #FFFFFF up to 15.0 mm and {BLACK} from 15.0 mm. One colour must be finished before the other starts."
    assert result["color_change_trouble"] == [told] and one(session)["trouble"] == told and number == 252
    before = Path(session.project.path).read_bytes()
    with pytest.raises(PaintError, match="needs #FFFFFF up to 15.0 mm"):
        session.save()
    with pytest.raises(PaintError, match="needs #FFFFFF up to 15.0 mm"):
        session.write_copy(str(tmp_path / "copy.3mf"))
    assert Path(session.project.path).read_bytes() == before
    assert sorted(p.name for p in tmp_path.glob("*.3mf")) == ["model.3mf"]


# ------------------------------------------------------------ the file


def test_a_saved_change_opens_the_same(tmp_path):
    session = make(tmp_path)
    two_colours(session)
    session.brush(session.look("front"), [(500, 850)], 2, 2.0)  # split triangles
    session.save()
    entries, digest, strings = session.info()["palette"], session._digest(), session.paint.strings(0, len(session.mesh.triangles))
    assert written(session.project.path) == [change_at(9.4)]
    on_file = project3.read(session.project.path).parts[0].paint
    assert on_file and all(int(s) < 251 for s in np.concatenate([_leaves(v) for v in on_file.values()]))
    assert session.paint.strings(0, len(session.mesh.triangles)) == strings  # saving leaves the open paint alone
    again = Session()
    again.open(session.project.path)
    assert again._digest() == digest and again.info()["palette"] == entries and not again.project.warnings
    assert again.color_changes() == session.color_changes()


def _leaves(text):
    from paintpilot import codec

    tokens = codec.decode(text)
    return tokens[tokens < codec.SPLIT]


def test_a_mode_of_three_is_written(tmp_path):
    session = make(tmp_path)
    two_colours(session)
    session.save()
    with zipfile.ZipFile(session.project.path) as z:
        assert json.loads(z.read(project3.PROJECT))["config_containers"][0]["beds"][0]["custom_gcode"]["mode"] == 3


def test_other_custom_gcode_stays(tmp_path):
    session = make(tmp_path, custom(pause(5)))
    number = two_colours(session)
    session.save()
    assert [(g["type"], g["print_z"]) for g in written(session.project.path)] == [(1, 5), (0, 9.4)]
    session.fill_all(1, only_over=[number])
    session.remove_color_change(4)
    session.save()
    assert written(session.project.path) == [pause(5)]


def test_the_last_change_gone_leaves_no_custom_gcode(tmp_path):
    session = make(tmp_path)
    number = two_colours(session)
    session.save()
    session.fill_all(1, only_over=[number])
    session.remove_color_change(4)
    session.save()
    with zipfile.ZipFile(session.project.path) as z:
        assert json.loads(z.read(project3.PROJECT))["config_containers"][0]["beds"][0]["custom_gcode"] is None


def test_a_change_across_paint_from_elsewhere_opens(tmp_path):
    paint = [{"id": 20, "mmSegmentationFacets": [{"triangle": i, "dividing": "1C"} for i in range(4800)],
              "mmSegmentationFacetsVersion": 1}]  # all of it toolhead 4
    session = make(tmp_path, custom(change_at(9.6)), facets=paint)
    assert set(session.paint.states) == {4, 252}
    assert any("9.6" in w and "Toolhead 4" in w for w in session.project.warnings)
    assert one(session)["z"] == 9.6 and one(session)["trouble"] == ""
    session.save()
    assert written(session.project.path) == [change_at(9.6)]
    only(session, 1, 1, 2)  # now the paint of that toolhead is touched, and it still crosses
    assert "Toolhead 4" in one(session)["trouble"]
    session.undo()
    assert one(session)["trouble"] == ""


def test_a_change_of_an_unpainted_model_from_elsewhere_stays(tmp_path):
    session = make(tmp_path, custom(change_at(9.6, toolhead=1)))
    assert set(session.paint.states) == {0, 255}
    session.save()
    assert written(session.project.path) == [change_at(9.6, toolhead=1)]


def test_one_nozzle_says_why(tmp_path):
    def reason(change, name):
        session = make(tmp_path, change, name=name)
        told = session.color_change_options(0, 6)
        assert list(told) == ["reason"]
        with pytest.raises(PaintError, match=told["reason"][:30]):
            session.add_color_change(4, BLACK, "later")
        return session, told["reason"]

    assert reason(settings("printer_settings", single_extruder_multi_material=True), "a.3mf")[1] == (
        "This printer feeds one nozzle; colour changes are only supported with separate toolheads.")
    assert reason(settings("print_settings", raft_layers=2), "b.3mf")[1] == "Not with a raft."
    assert reason(settings("print_settings", complete_objects=True), "c.3mf")[1] == "Not when objects are printed one by one."
    unknown = "The project has colour changes that PaintPilot does not know. They stay as they are."
    session, told = reason(custom(change_at(4), change_at(8)), "d.3mf")
    assert told == unknown
    session.fill_all(2)
    session.save()
    assert written(session.project.path) == [change_at(4), change_at(8)]

    def two_beds(container):
        custom(change_at(4))(container)
        container["beds"] *= 2

    assert reason(two_beds, "e.3mf")[1] == "Not with more than one print bed."


# ------------------------------------------------------------ the memory and the rest


def test_the_memory_brings_the_second_colour_back(tmp_path):
    session = make(tmp_path)
    two_colours(session)
    memory.write(session)
    again = Session()
    again.open(session.project.path)
    assert memory.recall(again)["unsaved"]
    assert again._digest() == session._digest() and again.info()["palette"] == session.info()["palette"]
    again.undo(3)
    assert not again.palette.later and set(again.paint.states) == {0}


def test_an_old_memory_loads(tmp_path):
    session = make(tmp_path)
    other = ["#000000", *session.palette.colors[1:]]
    session.put_paint("recolour", np.full(len(session.paint.states), 2), {}, other, [])
    memory.write(session)
    kept = memory.place(session.project.path)
    with zipfile.ZipFile(kept) as z:
        entries = {i.filename: z.read(i.filename) for i in z.infolist()}
    head = json.loads(entries["project.json"])
    head.pop("later")
    head["first"].pop("later")
    for row in head["rows"]:
        row["palette"] = [side[:2] for side in row["palette"]]
    entries["project.json"] = json.dumps(head)
    with zipfile.ZipFile(kept, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)
    again = Session()
    again.open(session.project.path)
    assert memory.recall(again)["unsaved"] and again.palette.later == [] and again.palette.colors == other
    again.undo()
    assert set(again.paint.states) == {0} and again.palette.colors[0] == "#FF0000"
    again.restore(**again.first)


def test_taking_back_and_comparing_carry_the_second_colour(tmp_path):
    session = make(tmp_path)
    before = {**session.moment(), "operation": session.operations}
    two_colours(session)
    then = {**session.moment(), "operation": session.operations}
    session.check(**before)
    assert 252 in [e["id"] for e in session.as_it_was(**then)[2]]
    assert 252 not in [e["id"] for e in session.as_it_was(**before)[2]]
    session.restore(**before)
    assert not session.palette.later and set(session.paint.states) == {0}


def test_a_second_colour_is_no_mix(tmp_path):
    session = make(tmp_path)
    number = session.add_color_change(4, BLACK, "later")["id"]
    session.fill_all(number)
    assert session.large_mixes()["found"] == 0


def test_the_use_of_a_toolhead_counts_both_colours(tmp_path):
    session = make(tmp_path)
    two_colours(session)
    assert session.match_color("#00FF00")["use_of_toolheads_percent"][4] > 40


def test_a_look_is_saved_without_second_colours(tmp_path):
    from paintpilot import library

    session = make(tmp_path)
    two_colours(session)
    library.save_look(session, "Two")
    told, _ = library.use_look(make(tmp_path, name="other.3mf"), "Two")
    assert "252" not in told


def test_a_recording_takes_the_second_colour_away(tmp_path):
    session = make(tmp_path)
    two_colours(session)
    session.put_paint("x", np.zeros(len(session.paint.states)), {}, session.palette.colors, [])
    assert not session.palette.later
    session.undo()
    assert [r["toolhead"] for r in session.palette.later] == [4]


# ------------------------------------------------------------ the check of the G-code

GCODE = """;LAYER_CHANGE
;Z:0.2
T3
;LAYER_CHANGE
;Z:9.4
;COLOR_CHANGE,T3,#1B1B1D
M600
G1 E0.3 F1500
;Z:9.8
T0
"""


def test_the_report_tells_the_changes(monkeypatch, tmp_path):
    from paintpilot import slicer

    monkeypatch.setattr(slicer, "run", lambda arguments, output, timeout: Path(output).write_text(GCODE, encoding="utf-8"))
    wanted = [{"toolhead": 4, "z": 9.4, "color": BLACK, "active": 4}]
    assert slicer.print_report("x.3mf")["changes_of_colour"] == wanted
    assert slicer.slice_check("x.3mf")["changes_of_colour"] == wanted


@pytest.mark.parametrize("gcode, good", [
    (GCODE, True),
    (GCODE.replace("T3\n", "T0\n", 1), False),  # another toolhead is active
    (GCODE.replace(";Z:9.4", ";Z:9.6"), False),
    (GCODE.replace("M600", ""), False),
    (GCODE + ";COLOR_CHANGE,T3,#1B1B1D\nM600\n", False),
])
def test_the_print_check_says_whether_the_change_is_right(tmp_path, monkeypatch, gcode, good):
    from paintpilot import slicer, web

    monkeypatch.setattr(slicer, "run", lambda arguments, output, timeout: Path(output).write_text(gcode, encoding="utf-8"))
    session = make(tmp_path)
    two_colours(session)
    check = web.PrintCheck(session)
    check._run()
    assert check.error is None and check.result["changes_right"] is good


def faked(monkeypatch, gcode=GCODE):
    from paintpilot import slicer

    monkeypatch.setattr(slicer, "run", lambda arguments, output, timeout: Path(output).write_text(gcode, encoding="utf-8"))


def checked(session) -> dict:
    from paintpilot import web

    check = web.PrintCheck(session)
    check._run()
    assert check.error is None
    return check.result


def test_the_check_knows_whether_the_file_has_what_was_sliced(tmp_path, monkeypatch):
    faked(monkeypatch)
    session = make(tmp_path)
    two_colours(session)
    assert checked(session)["changes_saved"] is False
    session.save()
    assert checked(session)["changes_saved"] is True
    session.fill_all(1, only_over=[0])
    assert checked(session)["changes_saved"] is False
    session.undo()
    assert checked(session)["changes_saved"] is True
    rewrite(session.project.path, settings("print_settings", layer_height=0.15))  # by another program
    assert checked(session)["changes_saved"] is False


def test_a_height_that_moves_on_opening_needs_saving(tmp_path, monkeypatch):
    faked(monkeypatch)
    session = make(tmp_path)
    two_colours(session)
    session.save()
    path = session.project.path
    rewrite(path, settings("print_settings", layer_height=0.15))
    session = Session()
    session.open(path)
    z = one(session)["z"]
    assert z != 9.4 and written(path)[0]["print_z"] == 9.4
    assert session.unsaved()
    assert any("9.4 mm" in w and f"{z:g} mm" in w for w in session.project.warnings)
    assert checked(session)["changes_saved"] is False
    session.save()
    assert written(path)[0]["print_z"] == z and not session.unsaved() and checked(session)["changes_saved"] is True
    again = Session()
    again.open(path)
    assert not again.unsaved() and not any("colour change" in w for w in again.project.warnings)


# ------------------------------------------------------------ more beds, and settings of one object


def beds(count, *items):
    def change(container):
        container["beds"] = [{"position_x": 452.0 * i, "custom_gcode": None} for i in range(count)]
        if items:
            container["beds"][0]["custom_gcode"] = {"mode": 3, "gcodes": [{"gcode": g} for g in items]}

    return change


def test_more_than_one_bed_has_no_colour_changes(tmp_path):
    session = make(tmp_path, beds(2))
    reason = "Not with more than one print bed."
    assert session.color_change_options(0, 6) == {"reason": reason}
    with pytest.raises(PaintError, match=reason):
        session.add_color_change(4, BLACK, "later")
    before = json.loads(zipfile.ZipFile(session.project.path).read(project3.PROJECT))
    session.height_band(-1, 6, 4)
    session.save()
    assert json.loads(zipfile.ZipFile(session.project.path).read(project3.PROJECT)) == before
    Session().open(session.project.path)


def edit_object(path, change):
    """Edit what the project says about its object."""
    with zipfile.ZipFile(path) as z:
        entries = [(i.filename, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries:
            if name == project3.PROJECT:
                project = json.loads(data)
                change(project["objects"][0])
                data = json.dumps(project)
            z.writestr(name, data)


RAFT, LAYERS = "Not with a raft.", "Not with different layer heights in one print."


def ranged(**configuration):
    return lambda thing: thing.update(ranges=[{"zRange": [2, 5], "configuration": configuration}])


@pytest.mark.parametrize("change, reason", [
    (lambda o: o["object_settings"].update(raft_layers=3), RAFT),
    (lambda o: o["volumes"][0].update(volume_settings={"raft_layers": 2}), RAFT),
    (ranged(raft_layers=1), RAFT),
    (lambda o: o["object_settings"].update(layer_height=0.3), LAYERS),
    (lambda o: o["volumes"][0].update(volume_settings={"layer_height": 0.1}), LAYERS),
    (ranged(layer_height=0.1), LAYERS),
    (lambda o: o.update(layerHeightProfile=[[0, 0.2], [5, 0.2], [5, 0.1], [20, 0.1]]), LAYERS),
    (lambda o: o["object_settings"].update(layer_height=0.2, raft_layers=0), ""),
    (lambda o: o.update(layerHeightProfile=[[0, 0.2], [20, 0.2]]), ""),
])
def test_settings_of_one_object_count(tmp_path, change, reason):
    path = write_project3(tmp_path / "model.3mf", [cube(20, cells=20)])
    edit_object(path, change)
    session = Session()
    session.open(path)
    assert session.project.can_change == reason


# ------------------------------------------------------------ a file that changed


def touched(session, change):
    """Another program changes the project after PaintPilot opened it."""
    path = session.project.path
    rewrite(path, change)
    os.utime(path, ns=(session.stamp + 10**9, session.stamp + 10**9))


def test_saving_over_a_newer_file_uses_its_settings(tmp_path):
    session = make(tmp_path)
    two_colours(session)
    session.save()

    def change(container):
        settings("print_settings", layer_height=0.15)(container)
        container["beds"][0]["custom_gcode"]["gcodes"].append({"gcode": pause(9.5)})

    touched(session, change)
    session.fill_all(1, only_over=[0])
    session.save(overwrite_newer=True)
    stop, swap = sorted(written(session.project.path), key=lambda item: -item["type"])
    assert stop == pause(9.5)
    layers = (swap["print_z"] - 0.15) / 0.15  # the first layer is as high as the others when nothing else is set
    assert abs(layers - round(layers)) < 1e-6 and swap["print_z"] not in (9.4, 9.5)


def test_a_raft_that_came_since_opening_is_not_saved_over_in_silence(tmp_path):
    session = make(tmp_path)
    two_colours(session)
    session.save()
    touched(session, settings("print_settings", raft_layers=3))
    before = Path(session.project.path).read_bytes()
    session.fill_all(1, only_over=[0])
    with pytest.raises(PaintError, match=r"Not with a raft\. Repaint the areas in #1B1B1D first\."):
        session.save(overwrite_newer=True)
    assert Path(session.project.path).read_bytes() == before


# ------------------------------------------------------------ warnings and trouble that were missing


def test_a_change_from_elsewhere_under_a_mix_warns(tmp_path):
    session = make(tmp_path)
    mix = session.define_mix([(2, 0.5), (4, 0.5)])["id"]
    session.height_band(-1, 6, 4)
    session.height_band(13, 30, mix)
    session.save()
    path = session.project.path
    rewrite(path, custom(change_at(9.6)))
    session = Session()
    session.open(path)
    assert any("9.6" in w and "mix" in w for w in session.project.warnings)


@pytest.mark.parametrize("later", [settings("print_settings", raft_layers=3), beds(2, change_at(9.4))])
def test_a_change_that_cannot_be_shown_warns(tmp_path, later):
    session = make(tmp_path, custom(change_at(9.4)))
    path = session.project.path
    rewrite(path, later)
    session = Session()
    session.open(path)
    assert any("colour change" in w and "Not with" in w for w in session.project.warnings)


def test_a_variation_and_an_import_tell_the_trouble(tmp_path, monkeypatch):
    session = make(tmp_path)
    number = two_colours(session)
    session.propose([{"name": "a", "recolor": [{"over": 4, "to": number}]}, {"name": "b", "recolor": [{"over": number, "to": 4}]}])
    assert "nothing left" in session.pick_variation(0)["color_change_trouble"][0]
    old = write_project2(tmp_path / "old.3mf", *cube(20, cells=20), {i: "1C" for i in range(4800)})
    monkeypatch.setattr(session, "_trouble", lambda: ["trouble"])  # a 2.x project has no second colour that could make one
    assert session.import_v2(str(old))["color_change_trouble"] == ["trouble"]


def test_a_print_without_changes_says_nothing_about_them(tmp_path, monkeypatch):
    from paintpilot import slicer, web

    monkeypatch.setattr(slicer, "run", lambda arguments, output, timeout: Path(output).write_text(";Z:0.2\n", encoding="utf-8"))
    check = web.PrintCheck(make(tmp_path))
    check._run()
    assert "changes_right" not in check.result


def test_the_page_gets_the_changes(tmp_path):
    from starlette.testclient import TestClient

    from paintpilot import web

    session = make(tmp_path)
    two_colours(session)
    client = TestClient(web.build(session), base_url="http://127.0.0.1:8737")
    state = client.get("/api/state").json()
    assert state["changes"] == [{"toolhead": 4, "z": 9.4, "from": "#FFFFFF", "to": BLACK, "trouble": ""}]
    assert [e["z"] for e in state["palette"] if e["kind"] == "later"] == [9.4]


def test_the_page_tells_what_it_found_on_opening(tmp_path):
    """The page shows no other warnings, and without this a height that moved would go unnoticed."""
    from starlette.testclient import TestClient

    from paintpilot import web

    def notes(session):
        return TestClient(web.build(session), base_url="http://127.0.0.1:8737").get("/api/state").json()["change_notes"]

    session = make(tmp_path)
    two_colours(session)
    session.save()
    path = session.project.path
    rewrite(path, settings("print_settings", layer_height=0.15))
    session = Session()
    session.open(path)
    assert len(notes(session)) == 1 and "9.4 mm" in notes(session)[0]
    session.save()
    assert notes(session) == [] and not any("9.4 mm" in w for w in session.project.warnings)
    rewrite(path, settings("print_settings", raft_layers=3))
    session.open(path)
    assert any("Not with a raft." in note for note in notes(session))


# ------------------------------------------------------------ the flat bottom, copies, a moved model


def bottom(session) -> np.ndarray:
    return session.mesh.vertices[:, 2][session.mesh.triangles].max(1) <= 1e-3


def paint_bottom(session, number):
    session._commit("bottom", number, [session.paint.fill_change(bottom(session), number)])


def test_the_bottom_in_the_second_colour_is_printed_first(tmp_path):
    session = make(tmp_path)
    number = two_colours(session)
    paint_bottom(session, number)
    assert "from 0.0 mm" in one(session)["trouble"]
    with pytest.raises(PaintError):
        session.save()


def test_the_bottom_in_the_first_colour_counts(tmp_path):
    session = make(tmp_path)
    session.fill_all(2)
    number = session.add_color_change(4, BLACK, "later")["id"]
    paint_bottom(session, 4)
    session.height_band(13, 30, number)
    assert one(session)["trouble"] == "" and one(session)["z"] is not None


def test_loading_the_new_colour_first_moves_the_bottom_too(tmp_path):
    session = make(tmp_path)
    session.fill_all(4)
    session.add_color_change(4, BROWN, "first")
    assert set(session.paint.states) == {252}


def test_the_second_colour_stays_while_the_bottom_has_it(tmp_path):
    session = make(tmp_path)
    paint_bottom(session, session.add_color_change(4, BLACK, "later")["id"])
    with pytest.raises(PaintError, match="Repaint"):
        session.remove_color_change(4)


def test_paint_under_the_bed_moves_and_counts_too(tmp_path):
    session = make(tmp_path, transform="1 0 0 0 1 0 0 0 1 180 180 -5")
    session.fill_all(4)
    session.add_color_change(4, BROWN, "first")
    assert set(session.paint.states) == {252}
    under = session.mesh.vertices[:, 2][session.mesh.triangles].max(1) <= -1
    session._commit("over", 4, [session.paint.fill_change(~under, 4)])
    with pytest.raises(PaintError, match="Repaint"):
        session.remove_color_change(4)
    assert one(session)["trouble"] == "" and one(session)["z"] is None  # nothing prints in it


def edit_model(path, change):
    with zipfile.ZipFile(path) as z:
        entries = [(i.filename, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries:
            z.writestr(name, change(data.decode()).encode() if name == project3.MODEL else data)


def placed(*transforms):
    """The object once per transform."""
    items = "".join(f'<item objectid="30" transform="{t}"/>' for t in transforms)
    return lambda xml: re.sub(r'<item objectid="30" transform="[^"]*"/>', items, xml)


HERE = "1 0 0 0 1 0 0 0 1 100 180 0"


@pytest.mark.parametrize("copy, allowed", [
    ("1 0 0 0 1 0 0 0 1 200 180 0", True),
    ("0 1 0 -1 0 0 0 0 1 200 180 0", True),  # turned on the bed
    ("1 0 0 0 1 0 0 0 1 200 180 -5", False),
    ("1 0 0 0 1 0 0 0 2 200 180 0", False),  # taller
    ("1 0 0 0 0 1 0 -1 0 200 180 0", False),  # tipped over
])
def test_copies_must_be_at_the_same_height(tmp_path, copy, allowed):
    path = write_project3(tmp_path / "model.3mf", [cube(20, cells=20)])
    edit_model(path, placed(HERE, copy))
    session = Session()
    session.open(path)
    assert session.project.can_change == ("" if allowed else "Not with copies at different heights.")


def moved(session, transform):
    """Another program moves the object after PaintPilot opened the project."""
    path = session.project.path
    edit_model(path, placed(transform))
    os.utime(path, ns=(session.stamp + 10**9, session.stamp + 10**9))


def test_a_model_moved_since_opening_is_not_saved_over(tmp_path):
    session = make(tmp_path)
    two_colours(session)
    session.save()
    moved(session, "1 0 0 0 1 0 0 0 1 180 180 -5")
    before = Path(session.project.path).read_bytes()
    with pytest.raises(PaintError, match="Open the file again"):
        session.save(overwrite_newer=True)
    assert Path(session.project.path).read_bytes() == before


@pytest.mark.parametrize("colour, transform", [(False, "1 0 0 0 1 0 0 0 1 180 180 -5"), (True, "1 0 0 0 1 0 0 0 1 90 40 0")])
def test_a_move_that_changes_no_height_of_a_change_saves(tmp_path, colour, transform):
    session = make(tmp_path)
    if colour:
        two_colours(session)
    session.save()
    moved(session, transform)
    session.fill_all(1, only_over=[0])
    session.save(overwrite_newer=True)


def test_after_saving_over_a_moved_model_no_change_can_be_made_until_it_is_opened_again(tmp_path):
    """The open model still has the old place, so every height would be wrong."""
    session = make(tmp_path)
    two_colours(session)
    session.undo(3)
    session.save()
    moved(session, "1 0 0 0 1 0 0 0 1 180 180 -5")
    session.save(overwrite_newer=True)
    with pytest.raises(PaintError, match="Open the file again"):
        session.add_color_change(4, BLACK, "later")
    assert "Open the file again" in session.color_change_options(0, 6)["reason"]
    session.redo(3)  # the second colour comes back from the history
    with pytest.raises(PaintError, match="Open the file again"):
        session.save()
    session.open(session.project.path)
    session.add_color_change(4, BLACK, "later")
