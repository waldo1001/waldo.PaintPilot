"""Choosing the printer for a new project."""

import json

import pytest
from conftest import MMU, XL, cube

from paintpilot import mixing, slicer
from paintpilot.session import Session


def test_only_printers_that_change_filament(some_printers):
    assert some_printers.options()["printers"] == [{"name": MMU, "title": "Prusa MK4S MMU3, 0.4 mm"}, {"name": XL, "title": "Prusa XL 2T, 0.4 mm"}]
    with pytest.raises(ValueError, match="no printer"):
        some_printers.options("Prusa MINI & MINI+ 0.4")


def test_starts_with_the_last_choice(some_printers, monkeypatch):
    assert some_printers.options()["printer"] is None
    with pytest.raises(ValueError, match="which printer"):
        some_printers.create("a.stl", "a.3mf")
    some_printers.LAST_USED.write_text(json.dumps({"hw_config": {"config_name": XL}, "material_ids": ["Generic PETG"]}))
    told = some_printers.options()
    assert (told["printer"], told["layer"], told["filament"]) == (XL, "0.20mm SPEED", "Generic PETG")
    assert told["layers"] == ["0.10mm SPEED", "0.10mm STRUCTURAL", "0.20mm SPEED", "0.20mm STRUCTURAL"]

    made = []
    monkeypatch.setattr(slicer, "create_project", lambda *a: made.append(a))
    some_printers.create("a.stl", "a.3mf", XL, "0.10mm STRUCTURAL", "Generic PLA")
    assert made == [("a.stl", "a.3mf", XL, "0.10mm", "0.10mm STRUCTURAL @XL 0.4", "Generic PLA@XL 0.4", 1.0)]
    told = some_printers.options()
    assert (told["layer"], told["filament"]) == ("0.10mm STRUCTURAL", "Generic PLA")
    assert some_printers.options(MMU)["layer"] == "0.20mm SPEED"  # another printer has its own
    with pytest.raises(ValueError, match="has no"):
        some_printers.create("a.stl", "a.3mf", MMU, "0.10mm STRUCTURAL")


def test_mixes_of_more_than_five_filaments_are_asked_in_groups():
    recipes = [((a, 0.5), (b, 0.5)) for a in range(1, 9) for b in range(a + 1, 9)]
    groups = mixing._groups(recipes)
    assert sorted(i for _, rows in groups for i in rows) == list(range(len(recipes)))
    assert all(len(tools) <= 5 and all(t in tools for t, _ in recipes[i]) for tools, rows in groups for i in rows)


@pytest.mark.slicer
@pytest.mark.skipif(not slicer.available(), reason="PrusaSlicer 3.0 is not installed")
@pytest.mark.parametrize("wanted, tools", [("MK4S MMU3", 5), ("XL 2T", 2), ("INDX 8T", 8)])
def test_paint_a_mix_test_and_slice_for_other_printers(wanted, tools, tmp_path):
    from paintpilot import printers, strip

    points, faces = cube(20, 2)
    (tmp_path / "a.obj").write_text("".join(f"v {a} {b} {c}\n" for a, b, c in points) + "".join(f"f {a + 1} {b + 1} {c + 1}\n" for a, b, c in faces))
    session = Session()
    session.create(str(tmp_path / "a.obj"), str(tmp_path / "a.3mf"), printer=next(p for p in printers.printers() if wanted in p))
    assert session.palette.tools == tools
    mix = session.define_mix([(1, 0.5), (tools, 0.5)])["id"]
    assert mixing.look_up(session.palette.colors, session.palette.recipes())
    session.fill_all(mix)
    session.save()
    assert {t["toolhead"] for t in slicer.print_report(session.project.path)["toolheads"] if t["changes"]} == {1, tools}
    made = strip.make(session)
    test = Session()
    test.open(made["file"])
    assert test.palette.tools == tools and set(test.paint.states) == {tools + 1}
