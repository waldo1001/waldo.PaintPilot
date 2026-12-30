"""The example: a treasure chest made by code, and the recording of a real chat that painted it.

No model is kept in the repository. ``mesh`` makes the chest, always the same; ``chest.json`` holds the paint only.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import zipfile
from pathlib import Path

import numpy as np

from . import library, project3
from .errors import PaintError

COLORS = ("#FFFFFF", "#7A4A2A", "#8A1C1C", "#D9A520", "#1A1A1A")
RECORDING = str(Path(__file__).parent / "chest.json")
NOT_PRINTABLE = "The example has no printer settings. Open a model of your own to print."

# Millimetres. The front is towards -y, as in the views.
WIDE, DEEP = 30.5, 21.0  # half of the width and of the depth of the box
PLANK, GAP = 6.1, 0.4
LID_FROM, SHOULDER, ARCH = 26.0, 29.0, 11.0  # bottom of the lid, where it starts to curve, how high the curve is


def _block(xs, ys, zs, shape) -> tuple[np.ndarray, np.ndarray]:
    """A closed surface: the outside of a grid with these lines, each corner put where ``shape`` says.
    ``shape`` must not mirror, so that the normals point outwards."""
    axes = [np.asarray(a, np.float64) for a in (xs, ys, zs)]
    points: dict[tuple, int] = {}
    triangles = []
    for axis in range(3):
        u, v = (axis + 1) % 3, (axis + 2) % 3
        for side in (0, len(axes[axis]) - 1):
            for i in range(len(axes[u]) - 1):
                for j in range(len(axes[v]) - 1):
                    corners = []
                    for a, b in ((0, 0), (1, 0), (1, 1), (0, 1)):
                        at = [0, 0, 0]
                        at[axis], at[u], at[v] = side, i + a, j + b
                        corners.append(points.setdefault(tuple(at), len(points)))
                    if not side:
                        corners.reverse()
                    triangles += [corners[:3], [corners[0], corners[2], corners[3]]]
    grid = np.array([[axes[k][at[k]] for k in range(3)] for at in points])
    return shape(grid), np.array(triangles, np.int32)


def _box(low, high, cells, round_by: float):
    """A box with rounded edges."""
    low, size = np.array(low, np.float64), np.array(high, np.float64) - low
    lines = [[0.0, *np.linspace(round_by, s - round_by, n + 1), s] for s, n in zip(size, cells)]

    def shape(p):
        inside = np.clip(p, round_by, size - round_by)
        off = p - inside
        far = np.linalg.norm(off, axis=1, keepdims=True)
        return low + inside + round_by * off / np.where(far > 0, far, 1)

    return _block(*lines, shape)


def _knob(center, across, up, out, radius: float, height: float, cells: int = 3):
    """A flattened ball, its flat direction along ``out``. (across, up, out) is right handed."""
    frame = np.array([across, up, out], np.float64)

    def shape(p):
        d = np.tan((2 * p - 1) * np.pi / 4)  # even triangles on the ball
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        return np.array(center, np.float64) + (d * [radius, radius, height]) @ frame

    line = np.linspace(0, 1, cells + 1)
    return _block(line, line, line, shape)


def _lid():
    def shape(p):
        u, v, w = p.T
        angle = v * np.pi
        top = SHOULDER + ARCH * np.sin(angle)
        return np.stack([(2 * u - 1) * WIDE, -DEEP * np.cos(angle), LID_FROM + (top - LID_FROM) * w], 1)

    return _block(np.linspace(0, 1, 15), np.linspace(0, 1, 25), np.linspace(0, 1, 4), shape)


def _strap_line() -> tuple[np.ndarray, np.ndarray]:
    """The way of a strap seen from the side, up the front, over the lid and down the back: points and outward directions."""
    up = np.linspace(0, SHOULDER, 17)[:-1]
    angle = np.linspace(0, np.pi, 31)
    points = [[-DEEP, z] for z in up] + [[-DEEP * np.cos(a), SHOULDER + ARCH * np.sin(a)] for a in angle] + [[DEEP, z] for z in up[::-1]]
    out = [[-1, 0]] * len(up) + [[-np.cos(a) / DEEP, np.sin(a) / ARCH] for a in angle] + [[1, 0]] * len(up)
    out = np.array(out, np.float64)
    return np.array(points), out / np.linalg.norm(out, axis=1, keepdims=True)


def _strap(x: float):
    line, out = _strap_line()

    def shape(p):
        u, v, w = p.T
        at = v.astype(int)
        off = -0.5 + 1.4 * w  # half a millimetre into the wood, 0.9 on top of it
        yz = line[at] + out[at] * off[:, None]
        return np.column_stack([x - 3 + 6 * u, yz])

    return _block([0, 0.5, 1], np.arange(len(line)), [0, 1], shape)


def _rivets(x: float):
    front, back, right, up = (0, -1, 0), (0, 1, 0), (1, 0, 0), (0, 0, 1)
    for z in (6.0, 19.0):
        yield _knob((x, -DEEP - 0.9, z), right, up, front, 1.6, 1.0)
        yield _knob((x, DEEP + 0.9, z), (-1, 0, 0), up, back, 1.6, 1.0)
    for angle in (np.pi / 3, 2 * np.pi / 3):
        out = np.array([0, -np.cos(angle) / DEEP, np.sin(angle) / ARCH])
        out /= np.linalg.norm(out)
        on = np.array([x, -DEEP * np.cos(angle), SHOULDER + ARCH * np.sin(angle)]) + 0.9 * out
        yield _knob(on, right, np.cross(out, right), out, 1.6, 1.0)


def mesh() -> tuple[np.ndarray, np.ndarray]:
    """Corners and triangles of the chest: closed bodies that overlap."""
    bodies = [_box((-WIDE + 0.7, -DEEP + 0.7, 0.2), (WIDE - 0.7, DEEP - 0.7, LID_FROM - 0.1), (6, 5, 6), 0.3)]
    for i in range(4):
        z = i * (PLANK + GAP)
        bodies.append(_box((-WIDE, -DEEP, z), (WIDE, DEEP, z + PLANK), (12, 8, 1), 0.7))
    bodies.append(_lid())
    for x in (-18.0, 18.0):
        bodies.append(_strap(x))
        bodies += _rivets(x)
    bodies.append(_box((-5, -DEEP - 2.4, 19), (5, -DEEP + 0.6, 29.5), (6, 2, 6), 0.8))  # the lock
    bodies.append(_knob((0, -DEEP - 2.5, 23), (1, 0, 0), (0, 0, 1), (0, -1, 0), 2.2, 1.2))
    vertices, triangles, first = [], [], 0
    for v, t in bodies:
        vertices.append(v)
        triangles.append(t + first)
        first += len(v)
    return np.concatenate(vertices), np.concatenate(triangles).astype(np.int32)


def project(path: str) -> None:
    """Write the unpainted project of the chest, without PrusaSlicer. It has no printer settings."""
    vertices, triangles = mesh()
    rows = "".join(f'<vertex x="{a:.9g}" y="{b:.9g}" z="{c:.9g}"/>\n' for a, b, c in vertices)
    faces = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>\n' for a, b, c in triangles)
    model = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
        f'<metadata name="Application">{project3.TESTED_WITH}</metadata><resources>'
        f'<object id="1" type="model"><mesh><vertices>\n{rows}</vertices><triangles>\n{faces}</triangles></mesh></object>'
        '<object id="2" name="Treasure chest"><components><component objectid="1"/></components></object>'
        '<object id="3" name="Treasure chest"><components><component objectid="2"/></components></object>'
        '</resources><build><item objectid="3"/></build></model>'
    )
    settings = {
        "objects": [{"id": 3, "volumes": [{"id": 2, "type": "ModelPart"}], "object_settings": {"extruder": 0}}],
        "project": {"id": "paintpilot-example", "version": 1},
        "config_containers": [{
            "beds": [],
            "preset": {"hw_config": {"config_name": "Example, 5 filaments"}, "materials": [{"name": "PLA"}] * len(COLORS)},
            "configuration": {"project_settings": {"extruder_colour": list(COLORS)}},
        }],
    }
    handle, temporary = tempfile.mkstemp(suffix=".3mf", dir=os.path.dirname(os.path.abspath(path)))
    os.close(handle)
    try:
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(project3.MODEL, model)
            z.writestr(project3.PROJECT, json.dumps(settings))
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def fingerprint(triangles: np.ndarray) -> str:
    return hashlib.sha1(triangles.astype("<i4").tobytes()).hexdigest()


def recording() -> dict:
    """What ``tools/record_example.py`` wrote: the chat, and the whole paint after every message."""
    try:
        kept = json.loads(Path(RECORDING).read_text(encoding="utf-8"))
        fits = kept["triangles"] == fingerprint(mesh()[1])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise PaintError("The example is damaged.") from error
    if not fits:
        raise PaintError("The example is damaged.")
    return kept


# ------------------------------------------------------------ the example in the app


def place() -> str:
    return os.path.abspath(library.FOLDER / "example" / "Treasure chest.3mf")


def ready() -> str:
    """The example project, made when it is not there. One that cannot be read is put aside, not deleted."""
    path = place()
    if os.path.exists(path):
        try:
            project3.read(path)
            return path
        except Exception:  # whatever is wrong with it
            os.replace(path, path + ".damaged")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    project(path)
    return path


def is_open(session) -> bool:
    try:
        return session.project is not None and os.path.samefile(session.project.path, place())
    except OSError:
        return False


def not_for_printing(session) -> None:
    """Before anything that needs printer settings: the example has none."""
    if is_open(session):
        raise PaintError(NOT_PRINTABLE)
