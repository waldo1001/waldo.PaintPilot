"""Small generated meshes. No model files are kept in the repo."""

import json
import os
import threading
import time
import zipfile

# Before OpenMP is loaded: its threads (numba's on Linux and Windows) sleep while they wait, and do not spin. With one
# test worker per core, spinning threads of the workers held the cores that others needed, and tests of a second took
# over a minute on a CI runner.
os.environ.setdefault("OMP_WAIT_POLICY", "PASSIVE")

import numpy as np
import pytest

from paintpilot import project3
from paintpilot.session import Session

MMU, XL = "Prusa MK4S MMU3 0.4", "Prusa XL 2T 0.4, 0.4"
FAKE_COLORS = ["#FF0000", "#FFFF00", "#0000FF", "#FFFFFF", "#000000"]
JOB_ENDS_WITHIN = 120  # seconds; a busy machine that compiles takes long


def cube(size=20.0, cells=1):
    """Cube on the bed, every face a grid of cells x cells squares. Returns welded vertices, triangles."""
    points, triangles = {}, []

    def index(p):
        return points.setdefault(tuple(np.round(p, 9)), len(points))

    for axis in range(3):
        for side in (0, 1):
            u, v = (axis + 1) % 3, (axis + 2) % 3
            for i in range(cells):
                for j in range(cells):
                    corners = []
                    for a, b in ((0, 0), (1, 0), (1, 1), (0, 1)):
                        p = np.zeros(3)
                        p[axis], p[u], p[v] = side * size, (i + a) * size / cells, (j + b) * size / cells
                        corners.append(index(p - [size / 2, size / 2, 0]))
                    if not side:
                        corners.reverse()
                    triangles += [corners[:3], [corners[0], corners[2], corners[3]]]
    return np.array(list(points)), np.array(triangles, np.int32)


def sphere(radius=20.0, level=4):
    t = (1 + 5**0.5) / 2
    v = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
         (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6),
         (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10),
         (8, 6, 7), (9, 8, 1)]
    points = [np.array(p) / np.linalg.norm(p) for p in v]
    cache = {}

    def middle(a, b):
        key = min(a, b), max(a, b)
        if key not in cache:
            p = points[a] + points[b]
            points.append(p / np.linalg.norm(p))
            cache[key] = len(points) - 1
        return cache[key]

    for _ in range(level):
        g = []
        for a, b, c in f:
            ab, bc, ca = middle(a, b), middle(b, c), middle(c, a)
            g += [(a, ab, ca), (ab, b, bc), (bc, c, ca), (ab, bc, ca)]
        f = g
    return np.array(points) * radius + [0, 0, radius], np.array(f, np.int32)


def mesh_xml(object_id, vertices, triangles, paint=None):
    rows = "".join(f'<vertex x="{a:.9g}" y="{b:.9g}" z="{c:.9g}"/>\n' for a, b, c in vertices)
    marks = {i: f' slic3rpe:mmu_segmentation="{s}"' for i, s in (paint or {}).items()}
    faces = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"{marks.get(i, "")}/>\n' for i, (a, b, c) in enumerate(triangles))
    return f'<object id="{object_id}" type="model"><mesh><vertices>\n{rows}</vertices><triangles>\n{faces}</triangles></mesh></object>'


NAMESPACES = 'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:slic3rpe="http://schemas.slic3r.org/3mf/2017/06"'


def write_project3(path, parts, transform="1 0 0 0 1 0 0 0 1 180 180 0", facets=None, inline=None):
    """A project laid out like PrusaSlicer 3.0.0-beta1 writes it. ``parts`` are (vertices, triangles)."""
    xml, volumes, components = "", [], ""
    for i, (v, t) in enumerate(parts):
        xml += mesh_xml(10 + i, v, t, inline)
        volumes.append({"id": 20 + i, "type": "ModelPart"})
        xml += f'<object id="{20 + i}" name="part{i}"><components><component objectid="{10 + i}"/></components></object>'
        components += f'<component objectid="{20 + i}" transform="1 0 0 0 1 0 0 0 1 {60 * i} 0 0"/>'
    model = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" {NAMESPACES}>'
        f'<metadata name="Application">{project3.TESTED_WITH}</metadata><resources>{xml}'
        f'<object id="30" name="thing"><components>{components}</components></object></resources>'
        f'<build><item objectid="30" transform="{transform}"/></build></model>'
    )
    project = {
        "objects": [{"id": 30, "volumes": volumes, "object_settings": {"extruder": 0}}],
        "project": {"id": "test", "version": 1},
        "config_containers": [{
            "beds": [],
            "preset": {"hw_config": {"config_name": "Test 5T"}, "materials": [{"name": "PLA"}] * 5},
            "configuration": {"project_settings": {"extruder_colour": FAKE_COLORS}, "print_settings": {"layer_height": 0.2}},
        }],
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("3D/3dmodel.model", model)
        z.writestr("Metadata/PrusaSlicer3_project.json", json.dumps(project))
        z.writestr("Metadata/thumbnail.png", b"not really a picture" * 50)
        if facets:
            z.writestr("Metadata/Slic3r_facets_annotation.json", json.dumps(facets))
    return str(path)


def write_project2(path, vertices, triangles, paint, colors=("#112233", "#445566", "#778899")):
    model = (
        f'<?xml version="1.0"?><model unit="millimeter" {NAMESPACES}><metadata name="slic3rpe:MmPaintingVersion">1</metadata>'
        f'<resources>{mesh_xml(1, vertices, triangles, paint)}</resources><build><item objectid="1"/></build></model>'
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("3D/3dmodel.model", model)
        z.writestr("Metadata/Slic3r_PE.config", "; extruder_colour = " + ";".join(colors) + "\n")
        z.writestr(
            "Metadata/Slic3r_PE_model.config",
            f'<config><object id="1"><volume firstid="0" lastid="{len(triangles) - 1}">'
            '<metadata type="volume" key="name" value="old"/><metadata type="volume" key="volume_type" value="ModelPart"/>'
            "</volume></object></config>",
        )
    return str(path)


@pytest.fixture
def open_mesh(tmp_path):
    def make(*parts, **options):
        session = Session()
        session.open(write_project3(tmp_path / "model.3mf", parts, **options))
        return session

    return make


@pytest.fixture(autouse=True)
def quiet(request, monkeypatch, tmp_path):
    """Tests do not start PrusaSlicer for mix colours, and leave the user's list of recent projects alone."""
    from paintpilot import library, memory, mixing, web

    monkeypatch.setattr(library, "FOLDER", tmp_path / "data")
    monkeypatch.setattr(memory, "FOLDER", tmp_path / "data/projects")
    monkeypatch.setattr(web, "RECENT", tmp_path / "recent.json")
    if "slicer" not in request.keywords:
        monkeypatch.setattr(mixing.slicer, "available", lambda: False)
        monkeypatch.setattr(mixing.slicer, "available2", lambda: False)
        monkeypatch.setattr(mixing, "_known", {})


@pytest.fixture(autouse=True)
def jobs_end(quiet):
    """A job of the chat that is still painting or checking must not run into the next test: there is one lock per
    session, and numba's workqueue layer aborts Python when two threads are in it. Set up before the fixtures of a
    test, so it waits after they have stopped their chats; after ``quiet``, so the job still has its test folders."""
    before = set(threading.enumerate())
    yield
    deadline = time.monotonic() + JOB_ENDS_WITHIN
    for thread in set(threading.enumerate()) - before:
        if thread.name.startswith("paintpilot-job"):
            thread.join(max(0, deadline - time.monotonic()))
            if thread.is_alive():
                pytest.fail(f"{thread.name} of this test was still working after {JOB_ENDS_WITHIN} s")


@pytest.fixture
def some_printers(monkeypatch, tmp_path):
    """What PrusaSlicer answers, for three printers."""
    from paintpilot import printers

    def query(*asked):
        if asked == ("--query-printer-models",):
            profiles = [(MMU, 1), (XL, 2), ("Prusa MINI & MINI+ 0.4", 1)]
            return {"printer_models": [{"technology": "FFF", "variants": [{"printer_profiles": [{"name": n, "extruders_cnt": c}]}]} for n, c in profiles]
                    + [{"technology": "SLA", "name": "SL1"}]}
        if asked[-1] == XL:
            return {"print_profiles": [{"name": h, "tool_print_profiles": [f"{h} {k} @XL 0.4" for k in ("SPEED", "STRUCTURAL")] * 2,
                                        "filament_profiles": ["Generic PETG@XL 0.4", "Generic PLA@XL 0.4"]} for h in ("0.10mm", "0.20mm")]}
        return {"print_profiles": [{"name": f"{h} SPEED @MK4S 0.4", "tool_print_profiles": ["no tool"], "filament_profiles": ["Acme PLA@MK4S 0.4", "Generic PLA@MK4S 0.4"]}
                                   for h in ("0.10mm", "0.20mm")]}

    monkeypatch.setattr(printers, "_query", query)
    monkeypatch.setattr(printers, "LAST_USED", tmp_path / "last.json")
    for cached in (printers.printers, printers.settings):
        cached.cache_clear()
    yield printers
    for cached in (printers.printers, printers.settings):
        cached.cache_clear()
