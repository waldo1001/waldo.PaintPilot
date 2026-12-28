"""A small print with every colour mix of a project, to see the real colours before the big print."""

from __future__ import annotations

import os
import tempfile

import numpy as np

from . import printers
from .errors import PaintError

WIDE, DEEP, HIGH, GAP = 12.0, 6.0, 14.0, 4.0


def blocks(count: int) -> tuple[np.ndarray, np.ndarray]:
    """Standing blocks in rows of ten. Mixes are layers on top of each other, so only standing walls show them.
    The first block is higher, so that you can see where to start counting."""
    points, faces = [], []
    for k in range(count):
        x, y = (k % 10) * (WIDE + GAP), -(k // 10) * (DEEP + 10)
        z = HIGH + (4 if k == 0 else 0)
        first = len(points)
        points += [(x + a * WIDE, y + b * DEEP, c * z) for c in (0, 1) for b in (0, 1) for a in (0, 1)]
        faces += [[first + i for i in f] for f in (
            (0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4), (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5))]
    return np.array(points), np.array(faces)


def make(session, target: str | None = None) -> dict:
    """Write the strip as a project of its own, next to the open one. That stays open."""
    from .session import Session

    with session.lock:
        session._need_project()
        used = {row["color"] for row in session.stats()["colors"]}
        mixes = [m for m in sorted(session.palette.mixes, key=lambda m: m["id"]) if m["id"] in used and m.get("kind", "fullspectrum") == "fullspectrum"]
        colors, shown = list(session.palette.colors), {e["id"]: e["color"] for e in session.palette.entries()}
        stem = session.project.path[:-4] + "-colour-test"
    if not mixes:
        raise PaintError("There is no colour mix in this paint, so there is nothing to test.")
    if target is None:
        target, n = stem + ".3mf", 2
        while os.path.exists(target):
            target, n = f"{stem}-{n}.3mf", n + 1
    points, faces = blocks(len(mixes))
    with tempfile.TemporaryDirectory() as folder:
        mesh = os.path.join(folder, "colour test.obj")
        with open(mesh, "w") as f:
            f.writelines(f"v {a:g} {b:g} {c:g}\n" for a, b, c in points)
            f.writelines(f"f {a + 1} {b + 1} {c + 1}\n" for a, b, c in faces)
        printers.same_as(mesh, target, session.project.path)
    test = Session()
    test.open(target)
    if test.palette.tools < len(colors):
        os.unlink(target)
        raise PaintError("PrusaSlicer made the colour test for another printer.")
    for tool, color in enumerate(colors, 1):
        test.set_toolhead_color(tool, color)
    order = _blocks_of(test.mesh, len(mixes))
    rows = []
    for k, mix in enumerate(mixes):
        number = test.define_mix([(c["extruder"], c["ratio"]) for c in mix["components"]])["id"]
        change = test.paint.fill_change(order == k, number)
        test._commit(f"block {k + 1}", number, [change])
        rows.append({"block": k + 1, "color": shown[mix["id"]], "mix": [[c["extruder"], round(100 * c["ratio"])] for c in mix["components"]]})
    test.save()
    backup = target[:-4] + ".before-paintpilot.3mf"
    if os.path.exists(backup):  # the empty strip
        os.unlink(backup)
    return {"file": target, "blocks": rows}


def _blocks_of(mesh, count: int) -> np.ndarray:
    """Block number of every triangle, from the order in which they were written."""
    if len(mesh.triangles) != 12 * count:
        raise PaintError("PrusaSlicer changed the blocks of the test strip.")
    return np.arange(len(mesh.triangles)) // 12
