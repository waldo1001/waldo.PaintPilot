"""How well are objects recognised, on generated models of different kinds? The limits are a little below what was
measured on 2026-12-28, so that a change that makes it worse fails."""

import numpy as np
import pytest
import scenes

from paintpilot import mesh as meshes
from paintpilot.links import continuations
from paintpilot.parts import Parts
from paintpilot.tour import plan


@pytest.fixture(scope="module", params=list(scenes.SCENES))
def scene(request):
    raw, truth = scenes.make(request.param)
    mesh = meshes.build(*raw)
    return request.param, mesh, truth, Parts(mesh)


# Share of the surface that is in a part of another object at detail fine.
LEAK = {"rope": 0.03, "medallion": 0.16, "feathers": 0.12, "head": 0.06, "housing": 0.02}


def test_little_surface_ends_up_in_a_part_of_another_object(scene):
    name, mesh, truth, parts = scene
    leak, _ = scenes.score(parts.labels(0.2), truth, mesh.areas)
    assert leak < LEAK[name], f"{leak:.3f}"


def test_parts_that_run_on_are_mostly_the_same_object(scene):
    name, mesh, truth, parts = scene
    labels = parts.labels(0.12)
    held = np.zeros((labels.max() + 1, truth.max() + 1))
    np.add.at(held, (labels, truth), mesh.areas)
    owner = held.argmax(1)
    pairs = continuations(mesh, labels)
    right = [owner[a] == owner[b] for a, b in pairs]
    if name == "rope":
        # Eleven rings cut the rope in eleven pieces.
        assert sum(owner[a] == owner[b] == 1 for a, b in pairs) >= 6
    assert not right or np.mean(right) >= 0.6, f"{sum(right)} of {len(right)}"


def test_the_tour_shows_nearly_everything_that_can_be_seen(scene):
    _, mesh, _, _ = scene
    stops, first = plan(mesh, 9.0, smallest=0.3)
    assert stops[-1]["covered"] >= 0.97
    assert len(stops) < 150
    # Check one stop against the geometry: what it claims lies inside its picture.
    from paintpilot.view import Camera

    stop = stops[0]
    camera = Camera(stop["azimuth"], stop["elevation"], tuple(stop["center"]), 1000 / 9.0, 1000, 1000)
    x, y = camera.project(mesh.centers[first == 0])[:, :2].T
    assert x.min() > -5 and x.max() < 1005 and y.min() > -5 and y.max() < 1005


def test_odd_parts_and_inspect_find_a_wrong_piece_of_rope(open_mesh):
    raw, truth = scenes.make("rope")
    s = open_mesh(raw)
    labels = s._parts("fine")
    held = np.zeros((labels.max() + 1, truth.max() + 1))
    np.add.at(held, (labels, truth), s.mesh.areas)
    owner = held.argmax(1)
    color = np.where(owner[labels] == 1, 2, np.where(owner[labels] == 0, 1, 3))
    s._commit("all", -1, [s.paint.fill_change(color == c, c) for c in (1, 2, 3)])
    before = {r["part"] for r in s.odd_parts("fine", limit=12)["parts"] if r["reason"] == "runs on into"}
    size = np.bincount(labels, weights=s.mesh.areas)
    pieces = [p for p in np.flatnonzero(owner == 1) if size[p] > 5]
    linked = {p for pair in continuations(s.mesh, labels) for p in pair}
    wrong = next(p for p in pieces if p in linked)
    s.fill_parts({int(wrong): 4}, "fine")
    found = s.odd_parts("fine", limit=12)["parts"]
    assert any(wrong in (r["part"], r["other"]) and r["reason"] == "runs on into" for r in found)
    assert wrong not in before

    out = s.inspect(width_mm=9)
    assert len(out["views"]) == 9 and out["image"].size == (1560, 1560)
    while out["left"]:
        now = s.inspect(width_mm=9)
        assert now["looked_at_percent"] > out["looked_at_percent"]
        out = now
    assert out["looked_at_percent"] >= 97
