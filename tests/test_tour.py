"""The close-ups of colour borders that are hard to reach, on the made-up head painted per object."""

import numpy as np
import pytest
import scenes

from paintpilot import tour
from paintpilot.hollows import axes


@pytest.fixture
def bare(open_mesh):
    raw, truth = scenes.make("head")
    return open_mesh(raw), truth


@pytest.fixture
def head(bare):
    session, truth = bare
    color = truth % 5 + 1
    session._commit("all", -1, [session.paint.fill_change(color == c, c) for c in range(1, 6)])
    return session


def show_all(session):
    out = session.inspect()
    while out["left"]:
        out = session.inspect()
    return out


def test_one_colour_has_no_extra_close_ups(bare):
    session, _ = bare
    session.inspect()
    assert len(session.tour[1]) == session.tour_fixed


def test_extra_close_ups_show_borders_that_were_not_seen(head):
    head.inspect()
    _, stops, first = head.tour
    near = head._near_border()
    extras = [i for i, stop in enumerate(stops) if stop.get("extra")]
    assert extras and extras[0] == head.tour_fixed
    for i in extras:
        assert head.mesh.areas[(first == i) & near].sum() >= tour.SMALLEST_EXTRA


def test_the_first_part_of_the_tour_is_unchanged(head):
    head.inspect()
    width, stops, first = head.tour
    before, seen = tour.plan(head.mesh, width)
    assert head.tour_fixed == len(before)
    for now, then in zip(stops, before):
        assert (now["azimuth"], now["elevation"], now["covered"]) == (then["azimuth"], then["elevation"], then["covered"])
        assert np.array_equal(now["center"], then["center"])
    assert np.array_equal(np.where(first < head.tour_fixed, first, -1), seen)


def test_near_a_border_nearly_all_is_shown(head):
    head.inspect()
    _, _, first = head.tour
    wanted = head._near_border() & tour.can_be_seen(head._sights(), len(first))
    areas = head.mesh.areas
    assert areas[wanted & (first >= 0)].sum() >= 0.98 * areas[wanted].sum()


def test_what_a_direction_sees_is_the_same_at_both_slants(bare):
    mesh = bare[0].mesh
    table = tour.sights(mesh)
    toward = tour.all_directions()
    assert toward.shape == (242, 3) and table.shape == (242, (len(mesh.triangles) + 7) // 8)
    sides, ups = axes(toward)
    bed = (mesh.normals[:, 2] < -0.99) & (mesh.centers[:, 2] < mesh.bounds[0][2] + 0.05)
    for d in (0, 49, 50, 241):
        one = slice(d, d + 1)
        seen = tour._visible(mesh.vertices, mesh.triangles, mesh.normals, mesh.centers, toward[one], sides[one], ups[one], 1100, 0.4)[0]
        assert np.array_equal(tour.seen_from(table, mesh, d, 0.4), seen & ~bed)


def test_the_percentage_counts_what_can_be_seen(head):
    out = show_all(head)
    _, _, first = head.tour
    visible = tour.can_be_seen(head._sights(), len(first))
    areas = head.mesh.areas
    share = 100 * areas[np.isin(first, list(head.toured)) & visible].sum() / areas[visible].sum()
    assert out["looked_at_percent"] <= 100 and out["looked_at_percent"] == round(float(share), 1)


def test_a_new_tour_plans_the_extras_again(head):
    show_all(head)
    assert any(stop.get("extra") for stop in head.tour[1])
    head.fill_all(2)
    head.begin_tour()
    head.inspect()
    assert not any(stop.get("extra") for stop in head.tour[1])
    assert head.tour[2].max() < head.tour_fixed


def test_a_tour_that_starts_by_itself_plans_the_extras_again(head):
    show_all(head)
    head.fill_all(2)
    out = head.inspect()  # all was shown and painted since: a new tour, without begin_tour
    assert not any(stop.get("extra") for stop in head.tour[1])
    assert out["stops"] == head.tour_fixed and out["left"] == out["stops"] - len(out["views"])


def test_a_repair_in_a_tour_keeps_the_stops(head):
    head.inspect()
    stops = head.tour[1]
    count = len(stops)
    head.fill_all(2)
    head.inspect()
    assert head.tour[1] is stops and len(stops) == count


def test_an_extra_close_up_has_its_surface_inside_the_picture(open_mesh):
    raw, truth = scenes.make("medallion")
    session = open_mesh(raw)
    color = truth % 5 + 1
    session._commit("all", -1, [session.paint.fill_change(color == c, c) for c in range(1, 6)])
    session.inspect(width_mm=5)
    _, stops, first = session.tour
    near = session._near_border()
    rows = []
    for start in range(session.tour_fixed, len(stops), 9):
        rows += session.inspect(start=start)["views"]
    assert rows
    short = []
    for row in rows:
        camera = session.cameras[row["view"]]
        mine = np.flatnonzero((first == row["stop"]) & near)
        x, y = camera.project(session.mesh.centers[mine])[:, :2].T
        inside = mine[(x >= 0) & (x <= camera.width) & (y >= 0) & (y <= camera.height)]
        area = float(session.mesh.areas[inside].sum())
        if area < tour.SMALLEST_EXTRA:
            short.append((row["stop"], row["azimuth"], row["elevation"], round(area, 3)))
    assert not short


def test_the_angles_of_the_answer_have_one_decimal(head):
    head.inspect()
    stops = head.tour[1]
    rows = head.inspect(start=head.tour_fixed)["views"]
    for row in rows:
        stop = stops[row["stop"]]
        assert (row["azimuth"], row["elevation"]) == (round(stop["azimuth"], 1), round(stop["elevation"], 1))
    assert any((stops[r["stop"]]["azimuth"], stops[r["stop"]]["elevation"]) != (r["azimuth"], r["elevation"]) for r in rows)  # the stop keeps its own


def test_the_best_direction_sees_the_most(bare):
    session, truth = bare
    mesh, table = session.mesh, session._sights()
    ear = np.flatnonzero(truth == 20)
    direction, share = tour.best_direction(table, mesh, ear, mesh.areas[ear])
    shares = [mesh.areas[ear][tour.seen_from(table, mesh, d, tour.SEE_SLANT)[ear]].sum() / mesh.areas[ear].sum()
              for d in range(len(tour.all_directions()))]
    assert 0 < share == pytest.approx(max(shares))
    assert direction == int(np.argmax(shares))  # the lowest number wins a tie
