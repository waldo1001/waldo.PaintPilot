import numpy as np
import pytest
import scenes

from paintpilot import mesh as meshes
from paintpilot.parts import Parts


@pytest.fixture
def streaked(open_mesh):
    """Feathers with a band, a quill and vanes in two colours; the vanes of the first one are streaked."""
    raw, truth = scenes.make("feathers")
    s = open_mesh(raw)
    color = np.where(truth == 0, 1, np.where(truth > 10, 3, 2))
    c = s.mesh.centers
    waves = np.sin(9 * c[:, 1] + 3 * np.sin(4 * c[:, 0])) + 0.8 * np.sin(7 * c[:, 0]) > 0.4
    vane = truth == 1
    color[vane & waves] = 4
    s._commit("all", -1, [s.paint.fill_change(color == k, k) for k in (1, 2, 3, 4)])
    return s, truth, color


def test_only_the_streaked_feather_is_recognised(streaked):
    s, truth, _ = streaked
    found, a = s._streaked(), s.mesh.areas
    assert a[found & (truth == 1)].sum() > 0.7 * a[truth == 1].sum()
    assert a[found & ~np.isin(truth, (1, 11))].sum() < 0.05 * a.sum()


def test_bands_and_beads_are_no_streaks(open_mesh):
    raw, truth = scenes.make("feathers")
    s = open_mesh(raw)
    y = s.mesh.centers[:, 1]
    color = 1 + (y > y.min() + 10) + (y > y.min() + 15)
    s._commit("bands", -1, [s.paint.fill_change(color == k, k) for k in (1, 2, 3)])
    assert not s._streaked().any()
    raw, truth = scenes.make("medallion")
    s = open_mesh(raw)
    kind = np.where(truth == 0, 1, np.where(truth < 20, 2, np.where(truth < 50, 3, 4)))
    s._commit("beads", -1, [s.paint.fill_change(kind == k, k) for k in (1, 2, 3, 4)])
    assert s.mesh.areas[s._streaked()].sum() < 0.05 * s.mesh.areas.sum()


@pytest.mark.parametrize("tool", ["clean_up", "clean_up_color", "smooth_edges", "snap_to_parts"])
def test_tools_that_clean_up_leave_streaks_alone(streaked, tool):
    s, _, _ = streaked
    mask, before = s._streaked().copy(), s.paint.states.copy()
    {"clean_up": lambda: s.clean_up(max_area=5), "clean_up_color": lambda: s.clean_up(2, 5),
     "smooth_edges": lambda: s.smooth_edges(0.5), "snap_to_parts": lambda: s.snap_to_parts(share=0.55)}[tool]()
    assert (s.paint.states[mask] == before[mask]).all()
    assert not set(s.paint.trees) & set(np.flatnonzero(mask).tolist())


def test_checks_do_not_report_streaks(streaked):
    s, _, _ = streaked
    labels, mask = s._parts("medium"), s._streaked()
    inside = set(np.unique(labels[mask]).tolist())
    assert not inside & {r["part"] for r in s.half_painted(limit=12, max_area=1e9)["parts"]}
    assert not inside & {r["part"] for r in s.odd_parts(limit=12)["parts"]}


def test_streaks_can_still_be_painted_over(streaked):
    s, _, _ = streaked
    part = int(np.bincount(s._parts("coarse")[s._streaked()]).argmax())
    s.fill_parts({part: 5}, "coarse")
    assert (s.paint.states[s._parts("coarse") == part] == 5).all()


@pytest.mark.parametrize("scale", [0.2, 3])
def test_a_small_print_has_the_same_parts(scale):
    (v, t), _ = scenes.make("medallion")
    a, b = Parts(meshes.build(v, t)), Parts(meshes.build(v * scale, t))
    for groove in (0.08, 0.2, 0.4):
        x, y = a.labels(groove), b.labels(groove)
        assert abs(int(x.max()) - int(y.max())) <= 2
        pairs = np.bincount(np.unique(x.astype(np.int64) * (int(y.max()) + 1) + y) // (int(y.max()) + 1))
        assert (pairs == 1).mean() > 0.97
