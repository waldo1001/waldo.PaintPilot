"""The check after a job, versions to choose from, and names."""

import numpy as np
import pytest
from conftest import cube, sphere

from paintpilot import leftovers
from paintpilot.errors import PaintError


def patch_at(mesh, middle, radius):
    return np.linalg.norm(mesh.centers - middle, axis=1) < radius


def top(session):
    """A ball, with one place on its front."""
    mesh = session.mesh
    return mesh.centers[np.argmin(mesh.centers[:, 1])]


@pytest.fixture
def ball(open_mesh):
    session = open_mesh(sphere(level=5))
    session._commit("blue", 3, [session.paint.fill_change(np.ones(len(session.mesh.triangles), bool), 3)])
    return session


def paint(session, roots, color):
    return session._commit("by the agent", color, [session.paint.fill_change(roots, color)])


def test_a_bit_that_was_missed_gets_the_new_colour(ball):
    spot = patch_at(ball.mesh, top(ball), 1.5)
    before = ball.moment()
    paint(ball, ~spot, 2)
    found = ball.check(before["operation"], before["colors"], before["mixes"])
    assert found["repaired"] == 1 and found["repaired_mm2"] == pytest.approx(ball.mesh.areas[spot].sum(), abs=0.01)
    assert set(ball.paint.states) == {2}
    ball.undo()
    assert set(ball.paint.states[spot]) == {3}  # the repair is a step of its own
    ball.redo()
    assert ball.check(before["operation"], before["colors"], before["mixes"])["repaired"] == 0


def test_paint_that_was_there_before_is_no_miss(ball):
    spot, far = patch_at(ball.mesh, top(ball), 1.5), ball.mesh.centers[:, 1] > ball.mesh.centers[:, 1].mean() + 10
    paint(ball, spot, 1)
    before = ball.moment()
    paint(ball, far, 2)
    assert ball.check(before["operation"], before["colors"], before["mixes"])["repaired"] == 0
    assert set(ball.paint.states[spot]) == {1}


def test_a_loose_sliver_is_shown_and_not_changed(ball):
    middle, c = top(ball), ball.mesh.centers
    line = (np.abs(c[:, 2] - middle[2]) < 0.8) & (np.abs(c[:, 0] - middle[0]) < 6) & (c[:, 1] < middle[1] + 5)
    before = ball.moment()
    paint(ball, line, 2)
    found = ball.check(before["operation"], before["colors"], before["mixes"])
    assert found["repaired"] == 0 and len(found["doubts"]) == 1 and set(ball.paint.states[line]) == {2}
    doubt = found["doubts"][0]
    assert (doubt["kind"], doubt["color"], doubt["beside"]) == ("stray", 2, 3) and line[doubt["triangle"]]
    ball.fix_doubts([doubt])
    assert set(ball.paint.states) == {3}


def test_a_doubt_that_grew_or_was_repainted_is_left_alone(ball):
    middle, c = top(ball), ball.mesh.centers
    line = (np.abs(c[:, 2] - middle[2]) < 0.8) & (np.abs(c[:, 0] - middle[0]) < 6) & (c[:, 1] < middle[1] + 5)
    before = ball.moment()
    paint(ball, line, 2)
    doubt = ball.check(before["operation"], before["colors"], before["mixes"])["doubts"][0]
    paint(ball, line, 4)
    ball.fix_doubts([doubt])
    assert set(ball.paint.states[line]) == {4}
    paint(ball, c[:, 1] < middle[1] + 15, 2)
    ball.fix_doubts([doubt])
    assert set(ball.paint.states[line]) == {2}


def test_narrow_details(ball):
    view = ball.look("front")
    ball.brush(view, [(400, 500), (600, 500)], 2, 0.12)
    ball.brush(view, [(500, 250)], 1, 2)
    kinds = leftovers.thin(ball)
    assert [p.color for p in kinds] == [2]
    found = ball.thin_details()
    assert found["found"] == 1 and found["doubts"][0]["kind"] == "thin"
    ball.change_thin_details(widen=True)
    assert not leftovers.thin(ball)
    ball.undo()
    ball.change_thin_details()
    assert not (ball.paint.leaves().state == 2).any() and (ball.paint.states == 1).any()
    assert "no details" in ball.change_thin_details()["note"]


# ---------------------------------------------------------------- versions


def test_variations_do_not_touch_the_model_until_one_is_picked(ball):
    half = ball.mesh.centers[:, 0] > 180
    paint(ball, half, 2)
    states, steps, palette = ball.paint.states.copy(), len(ball.done), ball.palette.entries()
    shown = ball.propose([
        {"name": "Yellow gone", "recolor": [{"over": 2, "to": 4}]},
        {"name": "Mixed", "recolor": [{"over": 2, "to": "#FF8000"}]},
        {"name": "Other spool", "toolheads": {"2": "#00AA00"}},
    ])
    assert [s["name"] for s in shown["shown"]] == ["Yellow gone", "Mixed", "Other spool"] and shown["shown"][1]["wishes"]
    assert (ball.paint.states == states).all() and len(ball.done) == steps and ball.palette.entries() == palette
    assert set(ball.open_variations()[0]["states"][half]) == {4}

    ball.pick_variation(0)
    assert set(ball.paint.states[half]) == {4} and not ball.open_variations()
    ball.undo()
    assert (ball.paint.states == states).all()


def test_a_variation_with_another_filament(ball):
    ball.propose([{"name": "a", "toolheads": {"3": "#00AA00"}}, {"name": "b", "toolheads": {"3": "#AA0000"}}])
    ball.pick_variation(1)
    assert ball.palette.colors[2] == "#AA0000" and ball.unsaved()


def test_variations_vanish_when_the_paint_changes(ball):
    ball.propose([{"name": "a", "recolor": [{"over": 3, "to": 1}]}, {"name": "b", "recolor": [{"over": 3, "to": 2}]}])
    ball.fill_all(4)
    assert ball.open_variations() == []
    with pytest.raises(PaintError, match="not there any more"):
        ball.pick_variation(0)


def test_a_wrong_variation_leaves_nothing_behind(ball):
    states = ball.paint.states.copy()
    with pytest.raises(PaintError, match="not in the palette"):
        ball.propose([{"name": "a", "recolor": [{"over": 3, "to": 1}, {"over": 1, "to": 99}]}, {"name": "b"}])
    assert (ball.paint.states == states).all()
    with pytest.raises(PaintError, match="two to four"):
        ball.propose([{"name": "a"}])


# ---------------------------------------------------------------- names


@pytest.fixture
def blocks(open_mesh):
    """Two loose blocks: two parts at every detail."""
    session = open_mesh(cube(cells=6), cube(cells=6))
    first = session.mesh.centers[:, 0] < 210
    return session, first, session._parts("medium")


def test_painted_things_get_their_name(blocks):
    session, first, labels = blocks
    one, two = (int(np.bincount(labels[side]).argmax()) for side in (first, ~first))
    session.painted_things(session.fill_parts({one: 2, two: 4}, "medium"), [(" Left  Block", [one]), ("other", [two])])
    assert session.name_painted(0) == ["left block", "other"]
    things = {t["name"]: t for t in session.things()}
    assert things["left block"]["parts"] == [one] and things["left block"]["color"] == 2 and things["other"]["color"] == 4
    session.name_thing("other", "medium", [])
    assert list(session.names) == ["left block"]


def test_a_name_from_a_free_outline_needs_whole_parts(blocks):
    session, first, _ = blocks
    whole = session._commit("lasso", 2, [session.paint.fill_change(first, 2)])
    corner = session._commit("lasso", 3, [session.paint.fill_change(~first & (session.mesh.centers[:, 2] > 15), 3)])
    session.painted_things({"operation": whole.number}, [("block", None)])
    session.painted_things({"operation": corner.number}, [("cap", None)])
    assert session.name_painted(0) == ["block"]


def test_what_was_taken_back_gets_no_name(blocks):
    session, first, _ = blocks
    done = session._commit("lasso", 2, [session.paint.fill_change(first, 2)])
    session.painted_things({"operation": done.number}, [("block", None)])
    session.undo()
    assert session.name_painted(0) == [] and session.painted == {}
