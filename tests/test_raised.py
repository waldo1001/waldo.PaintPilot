import numpy as np
import pytest
from conftest import cube

from paintpilot.session import PaintError

RINGS = [(-6, -5, 1.6), (0, -5, 1.3), (6, -5, 1.6), (-6, 4, 1.3), (0, 4, 1.8), (6, 4, 1.3)]


def barnacles(scale=1.0, cells=130, size=20.0):
    """Rings with a pit in the middle, on a plate with a weave like cloth."""
    v, t = cube(size, cells)
    v = v.copy()
    top = v[:, 2] > v[:, 2].max() - 1e-6
    x, y = v[:, 0].copy(), v[:, 1].copy()
    up = 0.04 * np.sin(x * 9) * np.sin(y * 9) + 0.8 * np.sin(x / 5)
    for a, b, radius in RINGS:
        far = np.hypot(x - a, y - b) / radius
        up += np.where(far < 1, 0.9 * np.sqrt(np.maximum(1 - far**2, 0)) - 0.9 * np.clip(1 - far / 0.45, 0, 1), 0)
    v[:, 2] += np.where(top, up, 0)
    return v * scale, t


@pytest.mark.parametrize("scale", [1.0, 0.3])
def test_rings_on_cloth_are_found_with_their_pit(open_mesh, scale):
    s = open_mesh(barnacles(scale))
    raised, c, a = s._parts("raised"), s.mesh.centers / scale, s.mesh.areas
    middle = (s.mesh.bounds[0] + s.mesh.bounds[1])[:2] / 2 / scale
    numbers = set()
    for x, y, radius in RINGS:
        true = (np.hypot(c[:, 0] - middle[0] - x, c[:, 1] - middle[1] - y) < radius) & (c[:, 2] > 10)
        number = np.bincount(raised[true]).argmax()
        assert number
        mine = raised == number
        assert a[mine & true].sum() / a[mine | true].sum() > 0.7
        numbers.add(number)
    assert len(numbers) == len(RINGS)


def test_painting_a_raised_detail_leaves_the_surface(open_mesh):
    s = open_mesh(barnacles())
    raised = s._parts("raised")
    s.fill_parts({1: 2}, "raised")
    assert (s.paint.states[raised == 1] == 2).all() and (s.paint.states[raised != 1] == 0).all()


def test_nothing_raised_on_a_cube(open_mesh):
    s = open_mesh(cube(cells=20))
    assert not s._parts("raised").any()
    with pytest.raises(PaintError, match="no raised"):
        s.fill_parts({1: 2}, "raised")


def test_pointing_at_a_thing_paints_up_to_its_edge(open_mesh):
    s = open_mesh(barnacles())
    view = s.look("top")
    camera, raised = s.frame(view).camera, s._parts("raised")
    number = raised[raised > 0].min()
    mine = raised == number
    x, y, _ = camera.project(s.mesh.centers[mine].mean(0)[None])[0]
    radius = np.sqrt(s.mesh.areas[mine].sum() / np.pi) * camera.scale
    result = s.fill_things(view, [(x + radius / 5, y, radius * 0.85), (5, 5, 10)], 3)
    assert result["things"] == 1 and result["nothing_found_at"] == [[5, 5]]
    painted = s.paint.states == 3
    assert (painted & mine).sum() > 0.85 * (painted | mine).sum()
    s.undo()
    assert not s.paint.states.any()
