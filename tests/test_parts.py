import heapq
from types import SimpleNamespace

import numpy as np
import pytest
import scenes
from conftest import cube
from skimage.measure import marching_cubes

from paintpilot import parts, tour
from paintpilot.links import continuations
from paintpilot.parts import NECK, Parts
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
    assert s.care() == {"looked": 0.0, "left": None, "close_ups": out["stops"], "bare": 100.0}
    assert "image" in s.inspect()
    assert isinstance(s.care()["left"], int)


def test_close_ups_count_what_is_new(string):
    string.inspect()
    shown = string.care()["close_ups"]
    assert shown > 0
    string.inspect(start=0)
    assert string.care()["close_ups"] == shown


def test_care_and_repainted(open_mesh):
    s = open_mesh(cube())
    before = {**s.moment(), "operation": s.operations}
    assert s.care() == {"looked": 0.0, "left": None, "close_ups": 0, "bare": pytest.approx(100.0, abs=0.1)}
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


def tucked(voxel=0.22, joint=0.12):
    """A box of 30 x 20 x 6 mm with a flat strap of 6 x 1.5 mm across it, on a foot at each end. Between the feet,
    14 mm, the strap stands 1.2 mm clear, so its underside only sees the box. It runs 1 mm from an edge of the box:
    from there a part of the underside can be seen."""
    items = [scenes.box((0, 0, 3), (15, 10, 3)), scenes.box((0, 6, 7.95), (10, 3, 0.75))]
    items += [scenes.box((x, 6, 6.6), (1.5, 3, 0.9)) for x in (-8.5, 8.5)]
    axes = [np.arange(a, b, voxel) for a, b in ((-17, 17), (-12, 12), (-1.5, 10.5))]
    grid = np.stack(np.meshgrid(*axes, indexing="ij"), -1)
    field = -joint * np.log(sum(np.exp(-np.clip(f(grid), -3, 3) / joint) for f in items))
    points, triangles, _, _ = marching_cubes(field, 0.0, spacing=(voxel,) * 3)
    points = points + [a[0] for a in axes]
    triangles = triangles[:, ::-1] if scenes._inward(points, triangles) else triangles
    return points, triangles.astype(np.int32)


@pytest.fixture
def strap(open_mesh):
    """The tucked strap in colour 1, and the triangles of its underside."""
    s = open_mesh(tucked())
    s.fill_all(1)
    under = (s.mesh.normals[:, 2] < -0.9) & (s.mesh.centers[:, 2] - s.mesh.bounds[0][2] > 6.9)
    return s, np.flatnonzero(under)


def paint_under(s, triangles):
    chosen = np.zeros(len(s.mesh.triangles), np.bool_)
    chosen[triangles] = True
    s._commit("under", 2, [s.paint.fill_change(chosen, 2)])


def test_a_hidden_back_in_another_colour_is_listed(strap):
    s, under = strap
    paint_under(s, under)
    labels = s._parts("medium")
    part = int(np.bincount(labels[under], weights=s.mesh.areas[under]).argmax())
    out = s.half_painted()
    rows = [r for r in out["parts"] if r.get("hidden_side")]
    assert [r["part"] for r in rows] == [part]
    assert rows[0]["by_area_percent"] < 90 and rows[0]["main_color_percent"] >= 97
    assert (rows[0]["main_color"], rows[0]["other_color"]) == (1, 2)
    size = s.mesh.areas[labels == part].sum()
    assert out["found"] == 1 and out["wrong_mm2"] == pytest.approx(s.mesh.areas[under[labels[under] == part]].sum(), abs=0.2)
    assert size <= 400
    on = s.half_painted(go_on=True)
    assert on["parts"] == [] and on["found"] == 1 and on["left"] == 0


@pytest.fixture
def medallion(open_mesh):
    session = open_mesh(scenes.make("medallion")[0])
    session.fill_all(1)
    return session


def to_the_end(call, first):
    """The rows of ``first`` and of every page after it."""
    rows, out = list(first["parts"]), first
    while out["left"]:
        out = call(go_on=True)
        assert out["parts"]
        rows += out["parts"]
    return rows


def paint_triangles(session, mask, color):
    session._commit("odd", color, [session.paint.fill_change(mask, color)])


def test_half_painted_goes_on_after_a_repair(medallion):
    s = medallion
    labels = s._parts("fine")
    x, mask = s.mesh.centers[:, 0], np.zeros(len(labels), bool)
    for part in range(1, labels.max() + 1):
        mine = labels == part
        if s.mesh.areas[mine].sum() > 3:
            mask |= mine & (x > np.quantile(x[mine], 0.6))
    paint_triangles(s, mask, 2)

    def call(**more):
        return s.half_painted("fine", 1e9, limit=12, **more)

    first = call()
    s.fill_parts({r["part"]: 1 for r in first["parts"][:4]}, "fine")
    shown = [r["part"] for r in to_the_end(call, first)]
    assert len(shown) == len(set(shown))
    fresh = {r["part"] for r in to_the_end(call, call())}
    assert fresh and fresh <= set(shown)


def test_odd_parts_go_on_after_a_repair(medallion):
    s = medallion
    labels = s._parts("fine")
    chosen = set()
    for i, j in continuations(s.mesh, labels):
        if i and j and not {i, j} & chosen:
            chosen.add(min(i, j))
    paint_triangles(s, np.isin(labels, list(chosen)), 2)

    def call(**more):
        return s.odd_parts("fine", 12, **more)

    def keys(rows):
        return [(r["part"], r["other"], r["reason"]) for r in rows]

    first = call()
    s.fill_parts({r["part"] if r["color"] == 2 else r["other"]: 1 for r in first["parts"][:4]}, "fine")
    shown = keys(to_the_end(call, first))
    assert len(shown) == len(set(shown))
    fresh = set(keys(to_the_end(call, call())))
    assert fresh and fresh <= set(shown)


def test_a_small_hidden_spot_is_not_listed(strap):
    s, under = strap
    far = np.linalg.norm(s.mesh.centers[under] - s.mesh.centers[under].mean(0), axis=1)
    near = under[np.argsort(far)]
    near = near[np.cumsum(s.mesh.areas[near]) < 1.8]
    assert 1.0 < s.mesh.areas[near].sum() < 2.0
    paint_under(s, near)
    assert not [r for r in s.half_painted()["parts"] if r.get("hidden_side")]


def test_parts_that_were_listed_stay_listed(string):
    s = string
    s.fill_all(1)
    half = (bead_of(s) == 2) & (s.mesh.centers[:, 1] > s.mesh.centers[:, 1].mean())
    s._commit("half", 2, [s.paint.fill_change(half, 2)])
    out = s.half_painted(max_area=1000)
    assert out["found"] == 1
    row = out["parts"][0]
    assert (row["main_color"], row["other_color"]) in ((1, 2), (2, 1))
    assert "hidden_side" not in row and 40 <= row["by_area_percent"] <= 60


def test_bands_stay_out(string):
    string.band_parts([[1]], [1, 2], [0.55, 1.0], start="bottom")
    out = string.half_painted(max_area=1e6)
    assert out["found"] == 0 and out["parts"] == []


def aim_at(s, triangles, **roots):
    areas = s.mesh.areas[triangles]
    facing = (s.mesh.normals[triangles] * areas[:, None]).sum(0)
    return s._aim(s.mesh.centers[triangles], areas, facing, **roots)


def test_the_view_comes_from_the_direction_that_shows_it(strap):
    s, under = strap
    straight, _, _, seen = aim_at(s, under)
    assert not seen and s.cameras[straight].elevation < -89
    direction, share = tour.best_direction(s._sights(), s.mesh, under, s.mesh.areas[under])
    assert share > 0
    views_before = set(s.cameras)
    view, x, y, seen = aim_at(s, under, roots=under)
    camera = s.cameras[view]
    assert camera.elevation > -89 and set(s.cameras) - views_before == {view}
    assert np.allclose(-camera.axes()[2], tour.all_directions()[direction], atol=1e-6)
    hit = s.pick(view, x, y)
    assert seen and hit["hit"] and hit["triangle"] in under


def test_a_place_in_plain_sight_keeps_its_view(string):
    s = string
    front = np.flatnonzero((bead_of(s) == 2) & (s.mesh.normals[:, 1] < -0.7))
    plain, _, _, seen = aim_at(s, front)
    view, _, _, _ = aim_at(s, front, roots=front)
    assert seen
    assert (s.cameras[view].azimuth, s.cameras[view].elevation) == (s.cameras[plain].azimuth, s.cameras[plain].elevation)


def join_as_before(a, b, length, depth, size, smallest):
    """``Parts._join`` as it was before issue 113, unchanged: it pushes every neighbour of the kept region again."""
    near: list[dict | None] = [{} for _ in size]
    size = size.tolist()
    heap = []

    def cost(i, j, l, d):
        small = min(size[i], size[j])
        # Tiny regions are noise: they join first, over their longest border.
        if small < smallest:
            return -1e3 - l
        # A narrow neck between two bodies counts for more than a long shallow fold.
        return d / l * (np.sqrt(4 * np.pi * small) / l) ** NECK if d > 0 else d / l

    for i, j, l, d in zip(a.tolist(), b.tolist(), length.tolist(), depth.tolist()):
        l = max(l, 1e-9)
        near[i][j] = near[j][i] = (l, d)
        heap.append((cost(i, j, l, d), i, j, l))
    heapq.heapify(heap)
    rows = []
    level = -np.inf
    while heap:
        c, i, j, l = heapq.heappop(heap)
        if near[i] is None or near[j] is None or near[i].get(j, (None,))[0] != l or c != cost(i, j, *near[i][j]):
            continue
        if len(near[i]) < len(near[j]):
            i, j = j, i
        level = max(level, c)
        rows.append((level, i, j))
        size[i] += size[j]
        del near[i][j]
        for k, (l2, d2) in near[j].items():
            if k == i:
                continue
            l1, d1 = near[i].get(k, (0.0, 0.0))
            near[i][k] = near[k][i] = (l1 + l2, d1 + d2)
            del near[k][j]
        near[j] = None
        for k, (l1, d1) in near[i].items():
            heapq.heappush(heap, (cost(i, k, l1, d1), i, k, l1))
    return rows


def graph(rng, real):
    """Regions and their borders as ``Parts._join`` gets them. Unless ``real``, few values, so that many costs are equal."""
    count = int(rng.integers(2, 40))
    a, b = np.nonzero(np.triu(rng.random((count, count)) < rng.choice([0.05, 0.15, 0.4, 1.0]), 1))
    if real:
        length, depth = rng.random(len(a)) * 10, rng.normal(0, 3, len(a))
        return a, b, length, depth, rng.random(count) * 10, 3.0
    length = rng.choice([1.0, 2.0, 3.0], len(a))
    depth = rng.choice([-2.0, -1.0, 0.0, 0.0, 1.0, 2.0], len(a))
    size = rng.choice([1.0, 2.0, 3.0, 8.0], count, p=rng.dirichlet([1, 1, 1, 1]))
    return a, b, length, depth, size, float(rng.choice([0.0, 2.0, 3.0, 10.0]))


@pytest.mark.parametrize("real", [False, True])
def test_the_joining_order_is_the_same_as_before_on_random_graphs(real):
    rng = np.random.default_rng(113)
    for n in range(3000):
        g = graph(rng, real)
        assert Parts._join(*g) == join_as_before(*g), f"graph {n}"


@pytest.mark.parametrize("model", [*scenes.SCENES, "cube"])
def test_the_joining_order_is_the_same_as_before_on_a_model(open_mesh, monkeypatch, model):
    seen = []
    join = Parts._join

    def both(*g):
        seen.append((join(*g), join_as_before(*g)))
        return seen[-1][0]

    monkeypatch.setattr(Parts, "_join", staticmethod(both))
    s = open_mesh(cube(cells=24) if model == "cube" else scenes.make(model, voxel=0.4)[0])
    s._parts("medium")
    (new, before), = seen
    assert len(new) > 10 and new == before


def test_a_large_flat_grid_puts_few_entries_on_the_heap(open_mesh, monkeypatch):
    """Issue 113: after every join all neighbours went on the heap again, millions of times with an unchanged cost."""
    count = {"borders": 0, "pushed": 0}

    def heapify(heap):
        count["borders"] += len(heap)
        heapq.heapify(heap)

    def heappush(heap, entry):
        count["pushed"] += 1
        heapq.heappush(heap, entry)

    monkeypatch.setattr(parts, "heapq", SimpleNamespace(heapify=heapify, heappush=heappush, heappop=heapq.heappop))
    open_mesh(cube(cells=40))._parts("medium")
    print(count)
    assert count["borders"] > 1000 and count["pushed"] < 4 * count["borders"]
