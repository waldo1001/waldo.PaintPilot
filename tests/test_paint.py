import math

import numpy as np
import pytest
from conftest import cube, sphere

from paintpilot import kernels, project3
from paintpilot.session import PaintError


def area_of(session, color):
    return next((c["area_mm2"] for c in session.stats()["colors"] if c["color"] == color), 0.0)


def snapshot(session):
    return session.paint.strings(0, len(session.mesh.triangles))[0]


def pixel_of(session, view, point):
    return tuple(session.cameras[view].project(np.array([point]))[0, :2])


def test_mesh_neighbours_of_a_closed_mesh():
    from paintpilot import mesh

    v, t = sphere(level=3)
    m = mesh.build(v, t)
    assert (m.neighbors >= 0).all()
    for i in (0, 17, 400):
        for j in range(3):
            assert i in m.neighbors[m.neighbors[i, j]]
            assert {t[i, j], t[i, (j + 1) % 3]} <= set(t[m.neighbors[i, j]])


def test_picture_pixel_maps_to_the_surface(open_mesh):
    s = open_mesh(sphere())
    view = s.look("front")
    # nearest point of the ball for a viewer in front, centre at (180, 180, 20)
    x, y = pixel_of(s, view, (180, 160, 20))
    hit = s.pick(view, x, y)
    assert hit["hit"] and np.allclose(hit["point_mm"], (180, 160, 20), atol=0.15)
    assert np.allclose(hit["normal"], (0, -1, 0), atol=0.1)
    assert not s.pick(view, 3, 3)["hit"]


@pytest.mark.parametrize("name,outward", [("front", (0, -1, 0)), ("back", (0, 1, 0)), ("right", (1, 0, 0)), ("left", (-1, 0, 0)), ("top", (0, 0, 1)), ("bottom", (0, 0, -1))])
def test_named_views_look_at_the_right_side(open_mesh, name, outward):
    s = open_mesh(cube())
    view = s.look(name)
    assert np.allclose(s.pick(view, 500, 500)["normal"], outward)


def test_smart_fill_stops_at_a_sharp_edge(open_mesh):
    s = open_mesh(cube(cells=4))
    view = s.look("front")
    result = s.smart_fill(view, [(500, 500)], 2)
    assert result["changed_mm2"] == pytest.approx(400)
    assert s.smart_fill(view, [(500, 500)], 3, angle=90)["changed_mm2"] == pytest.approx(2400)


def test_smart_fill_distance_limit(open_mesh):
    s = open_mesh(cube(cells=20))
    view = s.look("front")
    s.smart_fill(view, [(500, 500)], 2, max_distance=5)
    assert area_of(s, 2) == pytest.approx(math.pi * 25, rel=0.12)


@pytest.mark.parametrize("cells", [1, 7])
def test_brush_paints_a_disc_with_the_right_area(open_mesh, cells):
    s = open_mesh(cube(cells=cells))
    view = s.look("front")
    result = s.brush(view, [(500, 500)], 3, radius=4)
    assert result["changed_mm2"] == pytest.approx(math.pi * 16, rel=0.02)
    assert s.stats()["total_mm2"] == pytest.approx(2400)
    assert sum(c["area_mm2"] for c in s.stats()["colors"]) == pytest.approx(2400, abs=0.01)


def test_sphere_goes_round_a_corner_and_circle_does_not(open_mesh):
    s = open_mesh(cube(cells=3))
    view = s.look("front")
    edge = pixel_of(s, view, (189.9, 170, 10))
    s.brush(view, [edge], 2, radius=3, shape="sphere")
    side = s.look("right")
    assert s.pick(side, *pixel_of(s, side, (190, 171, 10)))["color"] == 2
    s.undo()
    s.brush(view, [edge], 2, radius=3, shape="circle")
    assert s.pick(side, *pixel_of(s, side, (190, 171, 10)))["color"] == 0
    assert area_of(s, 2) == pytest.approx(math.pi * 9 / 2, rel=0.06)


def test_erase_restores_the_plain_strings(open_mesh):
    s = open_mesh(cube(cells=2))
    view = s.look("front")
    s.brush(view, [(500, 500)], 3, radius=3)
    assert s.paint.trees
    s.brush(view, [(500, 500)], 0, radius=9)
    assert snapshot(s) == {}


def test_undo_redo_are_exact(open_mesh):
    s = open_mesh(cube(cells=5))
    view = s.look("front_right")
    states = [snapshot(s)]
    s.smart_fill(view, [(400, 600)], 2)
    states.append(snapshot(s))
    s.brush(view, [(380, 500), (520, 640)], 3, radius=2)
    states.append(snapshot(s))
    s.lasso(view, [(300, 300), (700, 420), (500, 700)], 4)
    states.append(snapshot(s))
    s.brush(view, [(450, 550)], 0, radius=5)
    states.append(snapshot(s))
    for expected in reversed(states[:-1]):
        s.undo()
        assert snapshot(s) == expected
    for expected in states[1:]:
        s.redo()
        assert snapshot(s) == expected


def test_preview_changes_nothing(open_mesh):
    s = open_mesh(cube(cells=5))
    view = s.look("front")
    s.brush(view, [(400, 400)], 3, radius=2)
    before, frame = snapshot(s), s.frame(view)
    out = s.brush(view, [(500, 500)], 2, radius=4, preview=True)
    assert out["preview"] and out["image"].size == (1000, 1000)
    pixels = np.array(out["image"])[495:505, 495:505].reshape(-1, 3)
    assert (pixels[:, 0] > 150).any() and (pixels[:, 1] < 110).any()  # magenta
    assert snapshot(s) == before and s.frame(view) is frame and len(s.done) == 1


def test_bucket_fill_follows_colour_through_split_triangles(open_mesh):
    s = open_mesh(cube(cells=3))
    view = s.look("front")
    s.brush(view, [(500, 500)], 3, radius=6)
    disc = area_of(s, 3)
    s.bucket_fill(view, 500, 500, 2)
    assert area_of(s, 2) == pytest.approx(disc) and area_of(s, 3) == 0
    # the outside is one region all around the cube, the disc stays
    s.bucket_fill(view, 60, 60, 4)
    assert area_of(s, 4) == pytest.approx(2400 - disc) and area_of(s, 0) == 0
    s.undo()
    s.bucket_fill(view, 60, 60, 4, angle=30)
    assert area_of(s, 4) == pytest.approx(400 - disc, abs=0.01)


def test_bucket_fill_does_not_cross_a_painted_ring(open_mesh):
    s = open_mesh(cube(cells=2))
    view = s.look("front")
    s.brush(view, [(500, 500)], 3, radius=6)
    s.brush(view, [(500, 500)], 0, radius=4)
    s.bucket_fill(view, 500, 500, 5)
    assert area_of(s, 5) == pytest.approx(math.pi * 16, rel=0.02)


def test_lasso_area_and_only_the_visible_side(open_mesh):
    s = open_mesh(cube(cells=3))
    view = s.look("front")
    scale = s.cameras[view].scale
    s.lasso(view, [(300, 300), (700, 300), (700, 600), (300, 600)], 5)
    assert area_of(s, 5) == pytest.approx(400 * 300 / scale**2, rel=0.01)
    back = s.look("back")
    assert s.pick(back, 500, 450)["color"] == 0


def test_lasso_does_not_paint_hidden_parts(open_mesh):
    v, t = cube(cells=2)
    s = open_mesh((v, t), (v * 0.5 + [-60, 40, 5], t))  # the small one stands behind the first
    view = s.look("front")
    s.lasso(view, [(0, 0), (999, 0), (999, 999), (0, 999)], 2)
    assert (s.paint.states[len(t):] == 0).all()
    assert area_of(s, 2) == pytest.approx(400, rel=0.01)


def test_lasso_pocket_reaches_hidden_surface(open_mesh):
    s = open_mesh(sphere(level=4))
    view = s.look("front")
    everything = [(0, 0), (999, 0), (999, 999), (0, 999)]
    total = s.stats()["total_mm2"]
    s.lasso(view, everything, 2)
    assert area_of(s, 2) == pytest.approx(total / 2, rel=0.08)
    s.lasso(view, everything, 3, pocket=10)
    assert total * 0.6 < area_of(s, 3) < total * 0.85
    s.lasso(view, everything, 4, pocket=100)
    assert area_of(s, 4) == pytest.approx(total)


def test_only_over_protects_other_colours(open_mesh):
    s = open_mesh(cube(cells=3))
    view = s.look("front")
    s.brush(view, [(500, 500)], 3, radius=5)
    kept = area_of(s, 3)
    s.smart_fill(view, [(100, 100)], 2, only_over=[0])
    s.brush(view, [(500, 500)], 4, radius=7, only_over=[2])
    s.lasso(view, [(0, 0), (999, 0), (999, 999), (0, 999)], 5, only_over=[4])
    assert area_of(s, 3) == pytest.approx(kept, abs=1e-3)
    assert area_of(s, 4) == 0 and area_of(s, 5) == pytest.approx(math.pi * 49 - kept, rel=0.03)


def test_height_band_is_cut_cleanly(open_mesh):
    s = open_mesh(cube())
    s.height_band(5, 9, 2)
    row = next(c for c in s.stats()["colors"] if c["color"] == 2)
    assert row["area_mm2"] == pytest.approx(4 * 20 * 4, rel=0.03)
    assert row["z_min"] == pytest.approx(5, abs=0.16) and row["z_max"] == pytest.approx(9, abs=0.16)


def test_split_links_agree_with_brute_force(open_mesh):
    s = open_mesh(sphere(level=1))
    view = s.look("front")
    s.brush(view, [(450, 500)], 3, radius=6)
    s.brush(view, [(520, 540)], 4, radius=3)
    leaves = s.paint.leaves()
    first, to = s.paint.links()
    n = len(s.mesh.triangles)
    # two leaves are linked exactly when their edges share a stretch: test by sampling points
    corners = leaves.corners
    rng = np.random.default_rng(1)
    pick = rng.choice(len(corners), 60, replace=False)

    def touches(i, j):
        for a in range(3):
            p, q = corners[i][a], corners[i][(a + 1) % 3]
            for b in range(3):
                r, t = corners[j][b], corners[j][(b + 1) % 3]
                inside = 0
                for w in np.linspace(0.0005, 0.9995, 1000):
                    x = p + (q - p) * w
                    d = t - r
                    u = np.dot(x - r, d) / np.dot(d, d)
                    inside += 0 < u < 1 and np.linalg.norm(r + u * d - x) < 1e-7
                if inside > 1:
                    return True
        return False

    near = {i: np.flatnonzero(np.linalg.norm(corners.mean(1) - corners[i].mean(0), axis=1) < 1.2)[:40] for i in pick}
    checked = linked = 0
    for i in pick[:25]:
        mine = set(to[first[n + i] : first[n + i + 1]] - n)
        for j in near[i]:
            if i != j:
                checked += 1
                linked += j in mine
                assert touches(i, j) == (j in mine)
    assert checked > 100 and linked > 20


def test_clean_up_takes_specks_and_leaves_large_areas(open_mesh):
    s = open_mesh(cube(cells=3))
    view = s.look("front")
    s.fill_all(1)
    s.brush(view, [(300, 300)], 2, radius=0.5)
    s.brush(view, [(700, 700)], 3, radius=3)
    s.clean_up(1, 2)
    assert area_of(s, 2) == 0 and area_of(s, 3) == pytest.approx(math.pi * 9, rel=0.03)


def test_regions_find_the_faces(open_mesh):
    s = open_mesh(cube(cells=4))
    view = s.look("front_right")
    found = s.regions(view)
    assert len(found["regions"]) == 3
    for row in found["regions"]:
        assert row["area_mm2"] == pytest.approx(400)
        s.smart_fill(view, [(row["x"], row["y"])], 2)
    assert area_of(s, 2) == pytest.approx(1200)


def test_fill_regions_paints_by_number(open_mesh):
    s = open_mesh(cube(cells=4))
    view = s.look("front_right")
    with pytest.raises(PaintError, match="show_regions"):
        s.fill_regions(view, {1: 2})
    s.regions(view)
    s.fill_regions(view, {1: 2, 2: 3, 3: 3})
    assert area_of(s, 2) == pytest.approx(400) and area_of(s, 3) == pytest.approx(800)
    assert s.log()[-1]["mm2"] == pytest.approx(1200)
    with pytest.raises(PaintError, match="numbered 1 to 3"):
        s.fill_regions(view, {4: 2})
    s.undo()
    assert snapshot(s) == {}


def test_mirrored_parts_still_face_outwards(open_mesh):
    s = open_mesh(cube(cells=2), transform="-1 0 0 0 1 0 0 0 1 100 100 0")
    view = s.look("front")
    assert np.allclose(s.pick(view, 500, 500)["normal"], (0, -1, 0))
    assert s.brush(view, [(500, 500)], 2, radius=3, shape="circle")["changed_mm2"] == pytest.approx(math.pi * 9, rel=0.03)


def test_clear_errors(open_mesh):
    s = open_mesh(cube())
    view = s.look("front")
    with pytest.raises(PaintError, match="no model"):
        s.smart_fill(view, [(1, 1)], 2)
    with pytest.raises(PaintError, match="palette"):
        s.smart_fill(view, [(500, 500)], 9)
    with pytest.raises(PaintError, match="no view"):
        s.smart_fill("v99", [(500, 500)], 2)


def test_saved_paint_reads_back_the_same(open_mesh):
    s = open_mesh(cube(cells=3))
    view = s.look("front")
    s.brush(view, [(300, 300), (600, 700)], 3, radius=2)
    expected = snapshot(s)
    path = s.save()["saved"]
    assert project3.read(path).parts[0].paint == expected


def test_collapse():
    three = 256 | 3
    assert kernels.collapse(np.array([three, 2, 2, three, 2, 2, 2, 2, 2], np.int16)).tolist() == [2]
    keep = [three, 2, 2, three, 2, 1, 2, 2, 2]
    assert kernels.collapse(np.array(keep, np.int16)).tolist() == keep
