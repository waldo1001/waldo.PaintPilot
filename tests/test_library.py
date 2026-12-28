"""The user's filaments and looks, the print report, and the colour test."""

import numpy as np
import pytest
from conftest import cube

from paintpilot import library, slicer, strip


def test_own_filaments(open_mesh):
    library.add_filament("Galaxy Black", "#222222")
    library.add_filament("Lipstick Red", "#cc1122")
    assert [f["name"] for f in library.add_filament("galaxy black", "#26262B")] == ["galaxy black", "Lipstick Red"]
    assert library.nearest("#DD0000", 1)[0]["name"] == "Lipstick Red"
    assert "Lipstick Red" in str(open_mesh(cube()).match_color("#D01020"))
    assert [f["name"] for f in library.remove_filament("Lipstick Red")] == ["galaxy black"]
    for name, color in ((" ", "#000000"), ("a", "red-ish")):
        with pytest.raises(ValueError):
            library.add_filament(name, color)


def test_a_look_goes_to_another_model(open_mesh):
    first = open_mesh(cube(cells=2))
    first.set_toolhead_color(1, "#123456")
    first.define_mix([(1, 0.5), (3, 0.5)])  # not used, so not part of the look
    mix = first.define_mix([(1, 0.7), (2, 0.3)])["id"]
    first.fill_all(mix)
    first.name_thing("block", "medium", [1])
    assert library.save_look(first, "Kit: one") == ["Kit: one"]

    second = open_mesh(cube())
    assert second.palette.colors[0] != "#123456"
    told, pictures = library.use_look(second, "Kit: one")
    assert second.palette.colors == first.palette.colors and len(second.palette.mixes) == 1 and len(pictures) == 2
    number = second.palette.mixes[0]["id"]
    assert f"block: colour {number}" in told and set(second.paint.states) == {0}
    library.use_look(second, "Kit: one")
    assert len(second.palette.mixes) == 1  # the mix is there already
    assert library.remove_look("Kit: one") == []
    with pytest.raises(ValueError, match="no look"):
        library.use_look(second, "Kit: one")


GCODE = """; generated
G1 X1 Y1 E5
;TYPE:External perimeter
G1 X2 E5 ; note
T1
;TYPE:Wipe tower
G1 X3 E4
G1 E-1
;TYPE:Infill
G1 X4 E7
T1
T0
G1 X5 E10
; filament used [g] = 20.00, 10.00, 0.00
; filament cost = 0.50, 0.25, 0.00
; estimated printing time (normal mode) = 1h 2m 3s
"""


def test_the_print_report(monkeypatch):
    monkeypatch.setattr(slicer, "run", lambda arguments, target, limit: open(target, "w").write(GCODE))
    told = slicer.print_report("x.3mf")
    assert (told["time"], told["grams"], told["changes"], told["cost"]) == ("1h 2m 3s", 30.0, 2, 0.75)
    assert [t["tower_grams"] for t in told["toolheads"]] == [0, 3.0, 0] and told["tower_grams"] == 3.0
    assert [t["changes"] for t in told["toolheads"]] == [1, 1, 0]


def test_the_blocks_of_the_colour_test_are_closed():
    points, faces = strip.blocks(12)
    assert len(points) == 96 and len(faces) == 144
    edges = np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), axis=1)
    assert (np.unique(edges, axis=0, return_counts=True)[1] == 2).all()
    a, b, c = (points[faces[:, i]] for i in range(3))
    volume = np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6
    assert volume == pytest.approx(12 * 12 * 6 * 14 + 12 * 6 * 4)


def test_no_mix_no_colour_test(open_mesh):
    session = open_mesh(cube())
    session.fill_all(2)
    with pytest.raises(ValueError, match="no colour mix"):
        strip.make(session)
