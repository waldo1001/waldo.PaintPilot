import numpy as np
import pytest

from paintpilot.errors import PaintError


@pytest.fixture
def cloth(open_mesh):
    """A sheet with folds that run along y."""
    x, y = np.meshgrid(np.linspace(0, 40, 161), np.linspace(0, 40, 161), indexing="ij")
    points = np.stack([x, y, 1.2 * np.sin(x * 2 * np.pi / 8)], 2).reshape(-1, 3)
    i = np.arange(161 * 161).reshape(161, 161)
    a, b, c, d = (q.ravel() for q in (i[:-1, :-1], i[1:, :-1], i[1:, 1:], i[:-1, 1:]))
    s = open_mesh((points, np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])))
    s.fill_all(3)
    return s


def borders(s, color):
    """Length of the borders of a colour along the folds and across them."""
    a, b = np.repeat(np.arange(len(s.mesh.neighbors)), 3), s.mesh.neighbors.ravel()
    corner = np.tile([0, 1, 2], len(s.mesh.neighbors))
    cut = (b >= 0) & ((s.paint.states[a] == color) != (s.paint.states[np.maximum(b, 0)] == color))
    t, v = s.mesh.triangles, s.mesh.vertices
    edge = np.abs(v[t[a[cut], corner[cut]]] - v[t[a[cut], (corner[cut] + 1) % 3]]).sum(0)
    return edge[1], edge[0]


def test_streaks_run_along_the_folds_and_get_their_share(cloth):
    out = cloth.streak([1, 2], [0.25, 0.1], [3], 2, 20)
    area = lambda c: cloth.mesh.areas[cloth.paint.states == c].sum() / cloth.mesh.areas.sum()  # noqa: E731
    assert area(1) == pytest.approx(0.25, abs=0.04) and area(2) == pytest.approx(0.1, abs=0.04)
    assert out["shares"][1] == pytest.approx(area(1), abs=0.001)
    along, across = borders(cloth, 1)
    assert along > 2 * across


def test_hollows_and_ridges(cloth):
    z = cloth.mesh.centers[:, 2]
    for place, sign in (("hollows", -1), ("ridges", 1)):
        cloth.streak([1], [0.25], [3], 2, 20, place)
        assert sign * z[cloth.paint.states == 1].mean() > 0.4
        cloth.undo()


def test_only_the_wanted_surface_and_one_undo(cloth):
    cloth.paint.apply(cloth.paint.fill_change(cloth.mesh.centers[:, 0] < cloth.mesh.bounds[0][0] + 10, 4))
    before = cloth.paint.states.copy()
    cloth.streak([1], [0.3], [3], 2, 20, ground=2)
    assert (cloth.paint.states[before == 4] == 4).all() and set(np.unique(cloth.paint.states)) == {1, 2, 4}
    cloth.undo()
    assert (cloth.paint.states == before).all()


def test_the_check_and_clean_up_leave_them_alone(cloth):
    step = cloth.operations
    colors, mixes = list(cloth.palette.colors), list(cloth.palette.mixes)
    cloth.streak([1], [0.2], [3], 1, 10)
    painted = cloth.paint.states.copy()
    out = cloth.check(step, colors, mixes)
    cloth.clean_up(max_area=5)
    cloth.smooth_edges(0.5)
    assert (cloth.paint.states[painted == 1] == 1).all() and out["repaired"] == 0 and not out["doubts"]
    cloth.fill_all(2)
    assert not cloth._made_streaks().any()


def test_wrong_requests(cloth):
    for wrong in (([1], [0.2, 0.1], [3]), ([1], [1.0], [3]), ([1], [0.2], []), ([1], [0.2], [4]), ([1, 1], [0.1, 0.1], [3])):
        with pytest.raises(PaintError):
            cloth.streak(*wrong, 2, 20)


def test_streaks_are_still_known_after_closing_the_app(cloth, tmp_path, monkeypatch):
    from paintpilot import memory
    from paintpilot.session import Session

    monkeypatch.setattr(memory, "FOLDER", tmp_path / "memory")
    cloth.streak([1], [0.2], [3], 1, 10)
    memory.write(cloth)
    again = Session()
    again.open(cloth.project.path)
    memory.recall(again)
    assert again._made_streaks().any() and (again._made_streaks() == cloth._made_streaks()).all()
