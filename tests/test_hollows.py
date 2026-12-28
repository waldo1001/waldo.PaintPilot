import numpy as np
import pytest
from conftest import cube
from test_parts import beads

from paintpilot.hollows import openness
from paintpilot.session import PaintError


def pitted(cells=80, size=20.0, pits=((-4.5, 3.0), (4.5, 3.0)), deep=5.0):
    """A block with round pits in its top."""
    v, t = cube(size, cells)
    v = v.copy()
    middle = (v.min(0) + v.max(0)) / 2
    top = v[:, 2] > v[:, 2].max() - 1e-6
    for x, radius in pits:
        far = np.hypot(v[:, 0] - middle[0] - x, v[:, 1] - middle[1])
        v[:, 2] -= np.where(top, deep * np.clip((radius - far) / 0.6, 0, 1), 0)
    return v, t


def pit_of(s, x, radius):
    c = s.mesh.centers - (s.mesh.bounds[0] + s.mesh.bounds[1]) / 2
    return (np.hypot(c[:, 0] - x, c[:, 1]) < radius) & (c[:, 2] > 0)


def test_open_sky_on_a_cube(open_mesh):
    assert openness(open_mesh(cube(cells=6)).mesh).min() > 0.95


@pytest.mark.parametrize("scale", [1, 3])
def test_pits_are_holes_up_to_the_rim(open_mesh, scale):
    v, t = pitted()
    s = open_mesh((v * scale, t))
    holes = s._parts("holes")
    assert holes.max() == 2
    for x in (-4.5, 4.5):
        inside, wide = pit_of(s, x * scale, 2.2 * scale), pit_of(s, x * scale, 3.8 * scale)
        number = np.bincount(holes[inside]).argmax()
        assert number > 0 and (holes[inside] == number).mean() > 0.99
        assert not (holes[~wide] == number).any()


@pytest.mark.parametrize("mesh", [cube(cells=6), beads()])
def test_no_holes_in_a_cube_or_between_beads(open_mesh, mesh):
    s = open_mesh(mesh)
    assert not s._parts("holes").any()
    assert s.show_parts(s.look("front"), "holes")["parts"] == []
    with pytest.raises(PaintError, match="no holes"):
        s.fill_parts({1: 2}, "holes")


def test_a_crack_in_the_rim_is_no_part_of_the_hole(open_mesh):
    v, t = pitted(cells=120, pits=((0.0, 4.0),))
    middle = (v.min(0) + v.max(0)) / 2
    crack = (np.abs(v[:, 1] - middle[1]) < 0.1) & (v[:, 0] > middle[0] + 3.4) & (v[:, 0] < middle[0] + 8)
    v[crack & (v[:, 2] > v[:, 2].max() - 1e-6), 2] -= 0.8  # one of 1.5 mm is deep enough to count as part of this hole
    s = open_mesh((v, t))
    holes = s._parts("holes")
    assert holes.max() == 1
    assert not holes[~pit_of(s, 0, 5.2)].any()


def test_a_hole_is_painted_whole_from_any_view(open_mesh):
    s = open_mesh(pitted())
    s.fill_all(1)
    view = s.look("front", 30, 50)
    rows = s.show_parts(view, "holes")["parts"]
    assert len(rows) == 2
    s.fill_parts({rows[0][0]: 3}, "holes")
    assert "note" in s.fill_parts({rows[0][0]: 3, rows[1][0]: 1}, "holes", preview=True)
    mine = s._parts("holes") == rows[0][0]
    assert (s.paint.states[mine] == 3).all() and (s.paint.states[~mine] == 1).all()
    # The surface outside holes is no part: never listed, never painted.
    s.fill_parts_inside(view, [(0, 0), (999, 0), (999, 999), (0, 999)], 2, "holes")
    assert (s.paint.states[s._parts("holes") == 0] == 1).all()
    assert 0 not in [r["part"] for r in s.half_painted("holes", max_area=1e9)["parts"]]


def test_clean_up_of_the_whole_model_keeps_beads_with_their_own_colour(open_mesh):
    s = open_mesh(beads(radius=0.8, around=24, along=12))
    parts = s._parts("fine")
    small = np.bincount(parts, weights=s.mesh.areas)[1:]
    s.fill_all(1)
    s.fill_parts({2: 2}, "fine")
    speck = np.flatnonzero(parts == 1)[:3]
    s._commit("speck", 4, [s.paint.fill_change(np.isin(np.arange(len(parts)), speck), 4)])
    s.clean_up(max_area=float(small.max()) * 1.1)
    assert (s.paint.states[parts == 2] == 2).all()
    assert (s.paint.states[parts != 2] == 1).all()


def test_snap_keeps_the_rim_of_a_hole(open_mesh):
    s = open_mesh(pitted())
    s.fill_all(1)
    s.fill_parts({1: 4, 2: 4}, "holes")
    before = s.paint.states.copy()
    s.snap_to_parts(max_part=1e9)
    assert (s.paint.states == before).all()


def test_the_side_on_the_bed_does_not_count(open_mesh):
    s = open_mesh(cube(cells=6))
    assert s._sight()[s.mesh.normals[:, 2] < -0.99].max() < 0.01
    assert s._sight()[s.mesh.normals[:, 2] > 0.99].min() > 0.9
