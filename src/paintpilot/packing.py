"""The mesh and its paint as the bytes that ``static/scene.js`` reads, for the app and for the demo page."""

from __future__ import annotations

import numpy as np


def mesh_bytes(mesh) -> bytes:
    head = np.array([len(mesh.vertices), len(mesh.triangles)], "<u4")
    return b"".join([head.tobytes(), mesh.vertices.astype("<f4").tobytes(), mesh.triangles.astype("<u4").tobytes()])


def paint_bytes(version: int, states: np.ndarray, leaves) -> bytes:
    """``states`` of the whole triangles, then the pieces of the split ones."""
    head = np.array([version, len(states), len(leaves.root), 0], "<u4")
    pad = b"\0" * (-2 * len(states) % 4)
    return b"".join([head.tobytes(), states.astype("<i2").tobytes(), pad,
                     leaves.corners.astype("<f4").tobytes(), leaves.state.astype("<i2").tobytes()])
