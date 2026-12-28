import math

import numpy as np
import pytest
from conftest import cube, sphere
from test_paint import area_of, pixel_of, snapshot

from paintpilot.session import PaintError


def wrong_area(session, inside, color):
    """Painted surface that differs from the ideal shape ``inside(points)``, by sampling every node."""
    s, leaves = session, session.paint.leaves()
    whole = np.flatnonzero(s.paint.states >= 0)
    corners = np.concatenate([s.mesh.vertices[s.mesh.triangles[whole]], leaves.corners.reshape(-1, 3, 3)])
    state = np.concatenate([s.paint.states[whole], leaves.state])
    area = np.concatenate([s.mesh.areas[whole], leaves.area])
    wrong = 0.0
    grid = [(i + 1 / 3, j + 1 / 3) for i in range(8) for j in range(8 - i)]
    for u, v in grid:
        u, v = u / 8, v / 8
        p = corners[:, 0] * (1 - u - v) + corners[:, 1] * u + corners[:, 2] * v
        wrong += area[inside(p) != (state == color)].sum()
    return wrong / len(grid)


def paint_whole_triangles(session, inside, color, other=1):
    session.fill_all(other)
    change = session.paint.fill_change(inside(session.mesh.centers), color)
    session._commit("test", color, [change])


def test_jagged_disc_becomes_round(open_mesh):
    s = open_mesh(cube(cells=40))  # triangles of 0.5 mm
    disc = lambda p: (p[:, 1] < 170.001) & ((p[:, 0] - 180) ** 2 + (p[:, 2] - 10) ** 2 < 25)
    paint_whole_triangles(s, disc, 2)
    before = wrong_area(s, disc, 2)
    result = s.smooth_edges(0.8)
    after = wrong_area(s, disc, 2)
    print("wrong area", before, after)
    perimeter = 2 * math.pi * 5
    assert before / perimeter > 0.08 and after / perimeter < 0.05  # mean distance to the ideal line in mm
    assert area_of(s, 2) == pytest.approx(math.pi * 25, rel=0.03)
    assert sum(c["area_mm2"] for c in s.stats()["colors"]) == pytest.approx(2400, abs=0.01)
    assert result["operation"] == 3


def test_jagged_border_on_a_curved_surface(open_mesh):
    s = open_mesh(sphere(level=5))
    cap = lambda p: p[:, 2] > 28
    paint_whole_triangles(s, cap, 3)
    before = wrong_area(s, cap, 3)
    s.smooth_edges(1.5)
    after = wrong_area(s, cap, 3)
    print("wrong area", before, after)
    assert after < before * 0.5


def test_border_on_a_sharp_edge_does_not_move(open_mesh):
    s = open_mesh(cube(cells=20))
    s.fill_all(1)
    view = s.look("front")
    s.smart_fill(view, [(500, 500)], 2)
    before = snapshot(s)
    assert "note" in s.smooth_edges(1.0)
    assert snapshot(s) == before


def test_clean_brush_border_stays_in_place(open_mesh):
    s = open_mesh(cube(cells=1))  # two huge triangles per side, the disc lives in the split trees
    s.fill_all(1)
    view = s.look("front")
    s.brush(view, [(500, 500)], 3, radius=5)
    s.smooth_edges(0.5)
    disc = lambda p: (p[:, 1] < 170.001) & ((p[:, 0] - 180) ** 2 + (p[:, 2] - 10) ** 2 < 25)
    assert area_of(s, 3) == pytest.approx(math.pi * 25, rel=0.02)
    assert wrong_area(s, disc, 3) < 1.5


def test_three_colours_and_protected_colours(open_mesh):
    s = open_mesh(cube(cells=30))
    s.fill_all(1)
    view = s.look("front")
    s.brush(view, [(400, 500)], 2, radius=4)
    s.brush(view, [(600, 500)], 3, radius=4)
    s.brush(view, [(500, 800)], 4, radius=2)
    kept = area_of(s, 4)
    four = {k: v for k, v in snapshot(s).items() if s.mesh.centers[k][2] < 5.5 and s.mesh.centers[k][1] < 170.01}
    s.smooth_edges(0.6, colors=[1, 2, 3])
    assert area_of(s, 4) == pytest.approx(kept, abs=1e-6)
    now = snapshot(s)
    assert all(now[k] == v for k, v in four.items())
    assert {c["color"] for c in s.stats()["colors"]} == {1, 2, 3, 4}


def test_undo_preview_and_errors(open_mesh):
    s = open_mesh(cube(cells=20))
    paint_whole_triangles(s, lambda p: p[:, 0] + p[:, 2] * 0.3 > 184, 2)
    before = snapshot(s)
    view = s.look("front")
    assert s.smooth_edges(0.8, preview=True, view=view)["image"].size == (1000, 1000)
    assert snapshot(s) == before
    s.smooth_edges(0.8)
    after = snapshot(s)
    assert after != before
    s.undo()
    assert snapshot(s) == before
    s.redo()
    assert snapshot(s) == after
    with pytest.raises(PaintError, match="radius"):
        s.smooth_edges(9)
    with pytest.raises(PaintError, match="two colours"):
        s.smooth_edges(0.5, colors=[2])


def test_nothing_to_smooth(open_mesh):
    s = open_mesh(cube(cells=2))
    assert "note" in s.smooth_edges(0.5)


def test_patches_are_found_and_can_be_repaired(open_mesh):
    s = open_mesh(cube(cells=6))
    s.fill_all(1)
    back = s.look("back")
    s.brush(back, [(300, 300)], 0, radius=1)
    s.brush(back, [(700, 700)], 2, radius=5)  # large, wanted
    found = s.patches(max_area=20)
    assert found["found"] == 1 and found["image"].size == (400, 400)
    spot = found["patches"][0]
    assert spot["color"] == 0 and spot["mostly_next_to"] == 1 and spot["visible"]
    assert spot["area_mm2"] == pytest.approx(math.pi, rel=0.05)
    s.bucket_fill(spot["view"], spot["x"], spot["y"], spot["mostly_next_to"])
    assert area_of(s, 0) == 0 and s.patches(max_area=20)["found"] == 0
    assert s.patches(color=2, max_area=100)["found"] == 1


def test_lasso_from_far_away_is_still_fine(open_mesh):
    s = open_mesh(cube(cells=2))
    view = s.look("front", zoom=0.1)
    a, b, c = (pixel_of(s, view, p) for p in ((174, 170, 4), (186, 170, 5), (180, 170, 16)))
    s.lasso(view, [a, b, c], 2)
    leaves = s.paint.leaves()
    edge = np.linalg.norm(leaves.corners - np.roll(leaves.corners, 1, axis=1), axis=2)
    assert edge[leaves.state == 2].min() <= 0.2


def test_snap_to_parts_finishes_small_parts_only(open_mesh):
    v, t = cube(cells=6)
    s = open_mesh((v, t), (v * 0.15 + [0, 0, 1], t))  # cubes of 2400 mm2 and of 54 mm2
    s.fill_all(1)
    small = np.arange(len(t), 2 * len(t))
    mostly = np.zeros(2 * len(t), bool)
    mostly[small[: int(len(small) * 0.7)]] = True
    big = np.flatnonzero(s.mesh.normals[: len(t), 1] < -0.9)
    mostly[big[: int(len(big) * 0.7)]] = True
    s._commit("test", 2, [s.paint.fill_change(mostly, 2)])
    before = snapshot(s)
    result = s.snap_to_parts(share=0.6)
    assert result["parts"] == 1
    assert (s.paint.states[small] == 2).all()
    assert (s.paint.states[big] == 2).sum() == int(len(big) * 0.7)  # too large, untouched
    s.undo()
    assert snapshot(s) == before
    assert "note" in s.snap_to_parts(share=0.8)
    assert "note" in s.snap_to_parts(colors=[1])


def test_snap_cleans_a_thread_and_leaves_beads(open_mesh):
    """Paint of the bead that runs onto the thread goes away; no bead changes colour."""
    import scenes

    raw, truth = scenes.make("medallion")
    s = open_mesh(raw)
    want = np.where(truth == 0, 1, np.where(truth < 20, 2, np.where(truth < 50, 3, 1)))
    # The rim colour spills a little inwards, as a lasso drawn by eye does.
    spill = (truth >= 50) & (np.hypot(*(s.mesh.centers[:, :2] - s.mesh.centers[:, :2].mean(0)).T) > 10.2)
    now = np.where(spill, 2, want)
    s._commit("all", -1, [s.paint.fill_change(now == c, c) for c in (1, 2, 3)])
    s.snap_to_parts()
    still = s.mesh.areas[spill & (s.paint.states == 2)].sum()
    assert still < 0.6 * s.mesh.areas[spill].sum()
    for bead in [*range(1, 17), *range(20, 40)]:
        mine = truth == bead
        assert (s.mesh.areas * (s.paint.states == want))[mine].sum() > 0.8 * s.mesh.areas[mine].sum(), bead
