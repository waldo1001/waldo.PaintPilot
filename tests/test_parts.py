import numpy as np
import pytest
from conftest import cube

from paintpilot.session import PaintError


def beads(count=5, radius=5.0, around=48, along=24):
    """A string of beads as one closed surface, standing on the bed: grooves between the beads, no other bends."""
    pitch = radius * 1.6
    z = np.linspace(-radius, (count - 1) * pitch + radius, count * along + 1)
    r = np.sqrt(np.maximum(radius**2 - np.min((z[:, None] - pitch * np.arange(count)) ** 2, axis=1), 0))[1:-1]
    z = z[1:-1]
    a = np.arange(around) * 2 * np.pi / around
    ring = np.stack([np.outer(r, np.cos(a)), np.outer(r, np.sin(a)), np.repeat(z[:, None], around, 1)], 2).reshape(-1, 3)
    points = np.vstack([ring, [[0, 0, -radius], [0, 0, (count - 1) * pitch + radius]]]) + [0, 0, radius]
    t, m = [], len(z)
    for i in range(m - 1):
        for k in range(around):
            p, q = i * around + k, i * around + (k + 1) % around
            t += [(p, q, q + around), (p, q + around, p + around)]
    for k in range(around):
        q = (k + 1) % around
        t += [(m * around, q, k), (m * around + 1, (m - 1) * around + k, (m - 1) * around + q)]
    return points, np.array(t, np.int32)


@pytest.fixture
def string(open_mesh):
    return open_mesh(beads())


def bead_of(s):
    z = s.mesh.centers[:, 2] - s.mesh.bounds[0][2]
    return np.clip(np.round((z - 5) / 8), 0, 4).astype(int)


@pytest.mark.parametrize("detail", ["fine", "medium"])
def test_every_bead_is_one_part(string, detail):
    labels = string._parts(detail)
    truth = bead_of(string)
    areas = string.mesh.areas
    assert len(np.unique(labels)) == 5
    right = sum(np.bincount(labels[truth == b], weights=areas[truth == b]).max() for b in range(5))
    assert right / areas.sum() > 0.97


def test_a_cube_is_one_part(open_mesh):
    assert open_mesh(cube(cells=6))._parts("fine").max() == 1


def test_parts_do_not_depend_on_the_scale(open_mesh):
    v, t = beads()
    a = open_mesh((v, t))._parts("medium").copy()
    b = open_mesh((v * 3, t))._parts("medium")
    assert len(np.unique(a)) == len(np.unique(b)) == 5


def test_a_part_is_painted_all_round_with_the_same_number_in_every_view(string):
    s = string
    front, back = s.look("front"), s.look("back")
    a, b = s.show_parts(front), s.show_parts(back)
    assert len(a["parts"]) == 5 and {r[0] for r in a["parts"]} == {r[0] for r in b["parts"]}
    number, x, y = a["parts"][0][:3]
    s.fill_parts({number: 3})
    mine = s._parts("medium") == number
    assert (s.paint.states[mine] == 3).all() and (s.paint.states[~mine] == 0).all()
    assert s.pick(front, x, y)["color"] == 3
    assert {tuple(r[4:]) for r in s.show_parts(back)["parts"] if r[0] == number} == {(3, 100)}
    s.undo()
    assert not s.paint.states.any()


def test_alike_takes_the_three_middle_beads(string):
    s = string
    middle = int(np.bincount(s._parts("medium")[bead_of(s) == 2]).argmax())
    assert s.fill_parts({middle: 2}, alike=True)["parts"] >= 3
    truth = bead_of(s)
    for b in (1, 2, 3):
        assert (s.paint.states[truth == b] == 2).mean() > 0.9


def test_wrong_part_numbers_are_explained(string):
    with pytest.raises(PaintError, match="1 to 5"):
        string.fill_parts({9: 2})
    with pytest.raises(PaintError, match="rising"):
        string.band_parts([[1]], [1, 2], [0.5, 0.4])


def test_bands_follow_the_length_with_a_clean_cut(string):
    s = string
    s.band_parts([[1]], [1, 2, 3], [0.3, 0.6, 1.0], start="bottom")
    low = s.mesh.bounds[0][2]
    leaves = s.paint.leaves()
    z = np.concatenate([s.mesh.centers[:, 2], leaves.corners.mean(1)[:, 2]]) - low
    state = np.concatenate([s.paint.states, leaves.state])
    height = s.mesh.bounds[1][2] - low
    for color, a, b in ((1, 0, 0.3), (2, 0.3, 0.6), (3, 0.6, 1)):
        inside = (state >= 0) & (z > a * height + 0.3) & (z < b * height - 0.3)
        assert inside.any() and (state[inside] == color).all()
    s.undo()
    assert not s.paint.states.any()


def test_unpainted_rest_takes_the_colour_of_its_part(string):
    s = string
    truth = bead_of(s)
    left = s.mesh.centers[:, 0] < s.mesh.centers[:, 0].mean()
    changes = [s.paint.fill_change((truth == b) & left, 1 + b % 2) for b in range(4)]
    for c in changes:
        s._commit("half", -1, [c])
    s.finish_unpainted()
    assert (s.paint.states > 0).all()
    for b in range(4):
        assert (s.paint.states[truth == b] == 1 + b % 2).mean() > 0.95


def test_look_around_gives_usable_views(string):
    out = string.look_around()
    assert len(out["views"]) == 12 and out["image"].size == (1920, 1440)
    assert string.pick(out["views"][4]["view"], 500, 500)["hit"]


def test_a_rough_outline_paints_whole_parts(string):
    s = string
    view = s.look("front")
    x0, y0 = s.cameras[view].project(s.mesh.bounds[0][None])[0, :2]
    x1, y1 = s.cameras[view].project(s.mesh.bounds[1][None])[0, :2]
    middle = y0 + (y1 - y0) * 0.45  # inside the third bead, below its middle
    assert s.fill_parts_inside(view, [(x0 - 5, y0 + 5), (x1 + 5, y0 + 5), (x1 + 5, middle), (x0 - 5, middle)], 4)["parts"] == 2
    truth = bead_of(s)
    assert (s.paint.states[truth < 2] == 4).mean() > 0.95 and (s.paint.states[truth > 2] == 0).all()


def test_half_painted_parts_are_found_and_shown(string):
    s = string
    s.fill_all(1)
    truth = bead_of(s)
    behind = s.mesh.centers[:, 1] > s.mesh.bounds[1][1] - 2.5
    s._commit("spot", 2, [s.paint.fill_change((truth == 2) & behind, 2)])
    out = s.half_painted(max_area=1000)
    assert out["found"] == 1 and out["image"].size == (400, 400)
    row = out["parts"][0]
    assert (row["main_color"], row["other_color"], row["visible"]) == (1, 2, True)
    assert s.pick(row["view"], row["x"], row["y"])["color"] == 2
    s.fill_parts({row["part"]: 1})
    assert s.half_painted(max_area=1000)["found"] == 0


def test_bands_are_not_reported_as_half_painted(string):
    string.band_parts([[1]], [1, 2], [0.55, 1.0], start="bottom")
    assert string.half_painted(max_area=1e6)["found"] == 0


def test_a_new_tour_starts_at_zero(string):
    s = string
    out = s.inspect()
    while out["left"]:
        out = s.inspect()
    assert s.care()["looked"] > 90 and s.care()["left"] == 0
    assert "image" not in s.inspect()
    s.begin_tour()
    assert s.care() == {"looked": 0.0, "left": out["stops"], "bare": 100.0}
    assert "image" in s.inspect()


def test_care_and_repainted(open_mesh):
    s = open_mesh(cube())
    before = {**s.moment(), "operation": s.operations}
    assert s.care() == {"looked": 0.0, "left": None, "bare": pytest.approx(100.0, abs=0.1)}
    top = s.mesh.centers[:, 2] > s.mesh.bounds[1][2] - 0.01
    s._commit("top", 2, [s.paint.fill_change(top, 2)])
    assert s.care()["bare"] == pytest.approx(83.3, abs=0.1)
    assert s.repainted(**before) == pytest.approx(1 / 6, abs=0.001)
    s.fill_all(3)
    assert s.care()["bare"] == 0.0 and s.repainted(**before) == pytest.approx(1.0, abs=0.001)


def test_repainted_counts_area_not_triangles(open_mesh):
    vertices, triangles = cube()
    s = open_mesh((vertices * [1, 1, 3], triangles))  # the sides are three times as large as top and bottom
    before = {**s.moment(), "operation": s.operations}
    top = s.mesh.centers[:, 2] > s.mesh.bounds[1][2] - 0.01
    s._commit("top", 2, [s.paint.fill_change(top, 2)])
    assert top.sum() == 2 and s.repainted(**before) == pytest.approx(1 / 14, abs=0.001)  # not 2 of 12 triangles


def test_a_close_up_is_near(open_mesh):
    s = open_mesh(cube(60.0))
    assert s.inspect(width_mm=1000)["width_mm"] == 20.0
    assert s.inspect(width_mm=9)["width_mm"] == 9.0
    assert open_mesh(cube(250.0)).inspect(width_mm=1000)["width_mm"] == 50.0


def test_a_tour_keeps_its_width(open_mesh):
    s = open_mesh(cube(60.0))
    first = s.inspect(width_mm=9)
    then = s.inspect()
    assert then["stops"] == first["stops"] and then["width_mm"] == 9.0 and then["left"] < first["left"]
    assert s.inspect(start=0)["width_mm"] == 9.0 and s.care()["left"] == then["left"]
    s.begin_tour()
    assert s.inspect()["width_mm"] == 12.0


def test_the_default_width_is_kept_when_it_is_not_a_round_number(open_mesh):
    s = open_mesh(cube(263.7, cells=8))  # near is 52.74, told as 52.7
    first = s.inspect(width_mm=1000)
    assert first["width_mm"] == 52.7
    then = s.inspect()  # the same tour, also with the unrounded width
    assert then["stops"] == first["stops"] and then["left"] < first["left"]
    assert s.inspect(width_mm=1000)["left"] == max(then["left"] - 9, 0)


def test_the_width_of_the_answer_given_back_is_the_same_tour(open_mesh):
    s = open_mesh(cube(263.7, cells=8))  # near is 52.74, told as 52.7
    first = s.inspect(width_mm=1000)
    then = s.inspect(width_mm=first["width_mm"])
    assert then["stops"] == first["stops"] and then["left"] < first["left"] and then["looked_at_percent"] > first["looked_at_percent"]


def look_at_all(s):
    out = s.inspect()
    while out["left"]:
        out = s.inspect()
    return out


def test_a_second_check_after_painting(string):
    s = string
    before = look_at_all(s)
    s.fill_all(2)
    assert "image" in s.inspect(start=0)  # looking again at one is no new tour, and does not count as having seen the paint
    out = s.inspect()
    assert "image" in out and out["looked_at_percent"] < before["looked_at_percent"]
    before = look_at_all(s)
    s.undo()
    out = s.inspect()
    assert "image" in out and out["looked_at_percent"] < before["looked_at_percent"]


def test_no_second_check_without_painting(string):
    s = string
    look_at_all(s)
    out = s.inspect()
    assert "image" not in out and out["left"] == 0


def test_a_repair_in_a_message_does_not_start_again(string):
    s = string
    s.in_message = True
    look_at_all(s)
    s.fill_all(2)
    out = s.inspect()
    assert "image" not in out and out["left"] == 0
