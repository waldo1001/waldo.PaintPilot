import json
import zipfile

import pytest
from conftest import cube

from paintpilot import project3
from paintpilot.palette import Palette, blend

COLORS = ["#FF0000", "#FFFF00", "#0000FF", "#FFFFFF", "#000000"]


def test_mix_numbers_start_after_the_toolheads():
    p = Palette(COLORS, [], [])
    assert p.define_mix([(1, 1), (2, 1)]) == 6
    assert p.define_mix([(1, 1), (2, 1), (3, 1)]) == 7
    ratios = [c["ratio"] for c in p.mixes[1]["components"]]
    assert ratios == [0.33, 0.33, 0.34]


def test_red_and_yellow_look_orange():
    r, g, b = (int(blend(["#FF0000", "#FFFF00"], [1, 1])[i : i + 2], 16) for i in (1, 3, 5))
    assert r > 230 and 20 < g < 160 and b < 40


@pytest.mark.parametrize("bad", [[(1, 1)], [(1, 1), (1, 1)], [(1, 1), (6, 1)], [(1, 0), (2, 1)], [(1, 1), (2, 1), (3, 1), (4, 1)]])
def test_bad_mixes_are_refused(bad):
    with pytest.raises(ValueError):
        Palette(COLORS, [], []).define_mix(bad)


def test_mix_is_saved_and_paintable(open_mesh):
    s = open_mesh(cube())
    mix = s.define_mix([(1, 1), (2, 1)])
    s.fill_all(mix["id"])
    path = s.save()["saved"]
    again = project3.read(path)
    assert again.mixes == [{"id": 6, "kind": "fullspectrum", "components": [{"extruder": 1, "ratio": 0.5}, {"extruder": 2, "ratio": 0.5}]}]
    assert set(again.parts[0].paint.values()) == {"3C"}
    with zipfile.ZipFile(path) as z:
        config = json.loads(z.read(project3.PROJECT))["config_containers"][0]["configuration"]
    assert config["print_settings"] == {"layer_height": 0.2}


def test_remove_mixes():
    p = Palette(COLORS, [], [])
    for pair in ([1, 2], [1, 3], [1, 4]):
        p.define_mix([(t, 1) for t in pair])
    p.remove_mixes([7, 99])
    assert [m["id"] for m in p.mixes] == [6, 8]
