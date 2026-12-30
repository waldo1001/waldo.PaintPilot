import numpy as np
import pytest
import scenes

from paintpilot.errors import PaintError

WARNING = (
    'These streaks cover everything in that colour, on {} parts. "reached" lists the largest, by the numbers of show_parts with detail medium. '
    "Look at all sides with look_around. If anything has streaks that the user did not ask for: undo, then call streak again with things or parts."
)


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


@pytest.fixture
def scene(open_mesh):
    """A generated scene in one colour, with the true object of every triangle."""

    def make(name):
        mesh, truth = scenes.make(name)
        s = open_mesh(mesh)
        s.fill_all(3)
        return s, truth

    return make


def mostly(s, truth, *objects):
    """The parts of detail medium that are mostly these objects."""
    labels = s._parts("medium")
    size = np.bincount(labels, weights=s.mesh.areas)
    held = np.bincount(labels, weights=s.mesh.areas * np.isin(truth, objects), minlength=len(size))
    return [int(p) for p in np.flatnonzero(held > 0.5 * size) if p]


def outside(s, truth, *objects):
    """The share of the streaks that is not on these objects."""
    hit = s.paint.states == 1
    return s.mesh.areas[hit & ~np.isin(truth, objects)].sum() / s.mesh.areas[hit].sum()


def test_streaks_stay_on_the_thing(scene):
    s, truth = scene("housing")
    s.name_thing("big block", "medium", mostly(s, truth, 1))
    s.streak([1], [0.3], [3], 1.5, 12, things=["  Big   BLOCK "])
    assert outside(s, truth, 1) < 0.02
    s.undo()
    s.streak([1], [0.3], [3], 1.5, 12)
    assert outside(s, truth, 1) > 0.5


def test_things_and_parts_together(scene):
    s, truth = scene("feathers")
    first, second = mostly(s, truth, 1), mostly(s, truth, 4)
    s.name_thing("first feather", "medium", first)
    s.streak([1], [0.3], [3], 1.5, 12, things=["first feather"], parts=second)
    hit, labels = s.paint.states == 1, s._parts("medium")
    assert set(np.unique(labels[hit])) == set(first + second)


def test_a_warning_without_a_thing(scene):
    s, truth = scene("feathers")
    labels, a = s._parts("medium"), s.mesh.areas
    band = mostly(s, truth, 0)
    s.name_thing("zebra", "medium", band)
    s.name_thing("band", "medium", band)
    before = s.paint.states.copy()
    preview = s.streak([1], [0.3], [3], 1.5, 12, preview=True, things=[], parts=[])
    assert (s.paint.states == before).all()

    out = s.streak([1], [0.3], [3], 1.5, 12)
    hit = s.paint.states == 1
    held = np.bincount(labels[hit], weights=a[hit])
    reached = out["reached"]
    assert out["warning"] == WARNING.format(int((held > 0).sum())) == preview["warning"]
    assert preview["reached"] == reached and len(reached) == int((held > 0).sum()) <= 12
    assert [row["mm2"] for row in reached] == sorted((row["mm2"] for row in reached), reverse=True)
    assert all(row["mm2"] == round(float(held[row["part"]]), 1) for row in reached)
    assert sum(row["mm2"] for row in reached) == pytest.approx(a[hit].sum(), abs=0.05 * len(reached))
    for row in reached:
        assert row.get("thing") == ("band" if row["part"] in band else None)
    assert any("thing" in row for row in reached)
    s.undo()
    assert (s.paint.states == before).all()


def test_only_the_twelve_largest_are_listed(scene):
    s, _ = scene("housing")
    out = s.streak([1], [0.3], [3], 1.5, 12)
    assert len(out["reached"]) == 12 and out["warning"] == WARNING.format(13)


def test_no_warning_when_it_is_clear(scene, cloth):
    for out in (cloth.streak([1], [0.3], [3], 2, 20),):
        assert "warning" not in out and "reached" not in out
    s, truth = scene("feathers")
    first = mostly(s, truth, 1)
    s.name_thing("first feather", "medium", first)
    for wanted in ({"parts": first}, {"things": ["first feather"]}):
        out = s.streak([1], [0.3], [3], 1.5, 12, **wanted)
        assert out["operation"] and "warning" not in out and "reached" not in out
        s.undo()
    nothing = s.streak([3], [0.3], [3], 1.5, 12)  # the colour that is there: no operation, so nothing to undo
    assert "operation" not in nothing and "warning" not in nothing and "reached" not in nothing


def test_an_unknown_thing(scene):
    s, truth = scene("feathers")
    before = s.paint.states.copy()
    with pytest.raises(PaintError) as none:
        s.streak([1], [0.3], [3], 1.5, 12, things=["coat"])
    assert str(none.value) == 'There is nothing called "coat". Known: none yet. Use parts, or name it with name_thing first.'
    s.name_thing("tail", "medium", mostly(s, truth, 1))
    s.name_thing("band", "medium", mostly(s, truth, 0))
    with pytest.raises(PaintError) as unknown:
        s.streak([1], [0.3], [3], 1.5, 12, things=["tail", "coat"])
    assert str(unknown.value) == 'There is nothing called "coat". Known: band, tail. Use parts, or name it with name_thing first.'
    assert (s.paint.states == before).all()


def test_no_warning_for_parts_that_get_no_streaks(scene):
    s, _ = scene("feathers")
    s.fill_all(4)
    s.fill_parts({1: 3}, "medium")
    labels = s._parts("medium")
    view = s.look("front", 0, 90)
    for part in range(2, int(labels.max()) + 1):  # strokes of another colour split triangles on all other parts
        ids = np.flatnonzero(labels == part)
        top = s.mesh.centers[ids[s.mesh.centers[ids, 2].argmax()]]
        s.brush(view, [tuple(s.cameras[view].project(top[None])[0, :2])], 5, 1.0)
    assert (s.paint.states[labels > 1] < 0).any()
    for preview in (True, False):
        out = s.streak([1], [0.3], [3], 1.5, 12, preview=preview)
        assert out["changed_mm2"] > 0 and "warning" not in out and "reached" not in out
    assert set(np.unique(labels[s.paint.states == 1])) == {1}
