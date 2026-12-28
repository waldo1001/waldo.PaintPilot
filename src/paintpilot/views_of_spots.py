"""What the agent gets to see and read about a spot the user marked on the model."""

from __future__ import annotations

import numpy as np
from PIL import Image

from . import view as views
from .errors import PaintError
from .session import Session

SIZE = 800
LEVELS = ("coarse", "medium", "fine", "finest", "raised", "holes")


def mark(session: Session, camera: views.Camera, x: float, y: float) -> dict:
    """The place on the model under a click."""
    with session.lock:
        name = session.see(camera)
        try:
            found = session.pick(name, x, y)
        finally:
            session.cameras.pop(name, None)
            session.frames.pop(name, None)
        if not found["hit"]:
            raise PaintError("That is beside the model.")
        return {"point": found["point_mm"], "normal": found["normal"], "triangle": found["triangle"], "color": found["color"],
                "azimuth": camera.azimuth, "elevation": camera.elevation, "scale": camera.scale}


def describe(session: Session, spot: dict, number: int) -> tuple[str, list[Image.Image]]:
    point = tuple(float(v) for v in spot["point"])
    triangle = int(spot["triangle"])
    if not 0 <= triangle < len(session.mesh.triangles):
        raise PaintError("That spot is not on this model.")
    low, high = session.mesh.bounds
    whole = SIZE * 0.94 / float(np.linalg.norm(high - low))
    wide = float(np.clip(spot["scale"], whole, SIZE / 25))  # at least 25 mm around the spot
    pictures, names = [], []
    for scale in (wide, max(wide * 4, SIZE / 40)):
        name = session.see(views.Camera(float(spot["azimuth"]), float(spot["elevation"]), point, scale, SIZE, SIZE))
        names.append(name)
        pictures.append(views.draw_marks(session.picture(name), [(SIZE / 2, SIZE / 2, f"spot {number}")]))
    parts = []
    for level in LEVELS:
        part = int(session._parts(level)[triangle])
        if part:
            size = float(session.mesh.areas[session._parts(level) == part].sum())
            parts.append(f"{level} {part} ({size:.1f} mm2)")
    color = int(spot["color"])
    entry = next((e for e in session.palette.entries() if e["id"] == color), None)
    told = (f"Spot {number}: he marked the point at pixel ({SIZE // 2}, {SIZE // 2}) of view {names[0]}, and of view {names[1]}, which is closer. "
            f"The {2 * number - 1}. and {2 * number}. picture show them, {SIZE} pixels wide. Colour there: {color}"
            f"{' ' + entry['color'] if entry else ' (unpainted)'}. Parts under it, by detail: {', '.join(parts)}.")
    return told, pictures
