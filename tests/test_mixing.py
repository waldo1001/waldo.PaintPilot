import os

import numpy as np
import pytest
from conftest import cube

from paintpilot import mixing, slicer

LOADED = ["#FFFF80", "#FFC6AA", "#804040", "#0000FF", "#10F8D5"]


def test_a_loaded_colour_needs_no_mix():
    best = mixing.match(LOADED, "#804040")["options"][0]
    assert best["parts"] == [{"toolhead": 3, "ratio": 1.0}] and best["fit"] == "same"


def test_a_colour_out_of_reach_is_called_so():
    found = mixing.match(LOADED, "#101010")
    assert found["options"][0]["fit"] == "another colour" and "lighter" in found["options"][0]["compared_with_wanted"]


def test_a_wrong_tint_counts_more_than_wrong_lightness():
    brown, lighter, purple = mixing.lab(["#3B2415", "#6A4A38", "#402050"])
    assert mixing.distance(purple, brown) > mixing.distance(lighter, brown) * 0.9
    assert "bluer" in mixing.difference(purple, brown)


def test_options_look_different_and_shares_are_whole():
    options = mixing.match(LOADED, "#7FCFB0", 5)["options"]
    assert len({o["color"] for o in options}) == 5
    assert all(abs(sum(p["ratio"] for p in o["parts"]) - 1) < 1e-9 for o in options)


def test_existing_mix_is_named_and_advice_is_given(open_mesh):
    s = open_mesh(cube())  # red, yellow, blue, white, black
    best = s.match_color("#E08000")["options"][0]
    number = s.define_mix([(p["toolhead"], p["ratio"]) for p in best["parts"]])["id"]
    assert s.match_color("#E08000")["options"][0]["palette_number"] == number
    for tool in range(1, 6):
        s.set_toolhead_color(tool, "#FFFFFF")
    told = s.match_color("#FF0000")
    assert "advice" in told and set(told["use_of_toolheads_percent"]) == {1, 2, 3, 4, 5}


def test_the_project_to_ask_with_is_made_on_the_disk_where_it_stays(monkeypatch, tmp_path):
    monkeypatch.setenv("PAINTPILOT_SLICER_DATA", str(tmp_path / "settings"))
    monkeypatch.setattr(slicer, "create_project", lambda mesh, made: open(made, "wb").close())
    move = os.replace

    def only_here(source, target):  # Windows and Linux cannot move a file to another disk
        if not str(source).startswith(slicer.settings_folder()):
            raise OSError(18, "Invalid cross-device link")
        move(source, target)

    monkeypatch.setattr(os, "replace", only_here)
    assert os.path.exists(mixing._tiny_project()) and os.listdir(slicer.settings_folder()) == ["mixing.3mf"]


@pytest.mark.slicer
@pytest.mark.skipif(not slicer.available(), reason="PrusaSlicer 3.0 is not installed")
def test_prusaslicer_tells_its_own_colours():
    red_yellow = [(1, 0.5), (2, 0.5)]
    colors = ["#FF0000", "#FFFF00", "#0000FF", "#FFFFFF", "#000000"]
    assert mixing.look_up(colors, [red_yellow])
    assert mixing.color_of(colors, red_yellow) == "#E34D00"  # read from a project saved by 3.0.0-beta1


def test_the_best_plain_filament_is_always_named():
    found = mixing.match(LOADED, "#7FCFB0", 1)
    assert len(found["options"]) == 1 and len(found["options"][0]["parts"]) > 1  # the best one is a mix
    off = mixing.distance(mixing.lab(LOADED), mixing.lab(["#7FCFB0"])[0])
    plain = found["plain"]
    assert plain["toolhead"] == int(np.argmin(off)) + 1 and plain["color"] == LOADED[plain["toolhead"] - 1]
    assert plain["distance"] == round(float(off.min()), 1)
    assert set(plain) == {"toolhead", "color", "distance", "fit", "compared_with_wanted"}
