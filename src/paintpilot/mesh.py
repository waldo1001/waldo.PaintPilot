"""Triangle mesh in world millimetres with what the paint tools need: normals, areas, neighbours."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import kernels


@dataclass
class Mesh:
    vertices: np.ndarray  # float64 (n, 3)
    triangles: np.ndarray  # int32 (m, 3), wound outwards
    normals: np.ndarray
    areas: np.ndarray
    centers: np.ndarray
    neighbors: np.ndarray  # neighbour across edge j = corners j, j + 1; -1 for none

    @property
    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        used = self.vertices[self.triangles.reshape(-1)]
        return used.min(0), used.max(0)


def build(vertices: np.ndarray, triangles: np.ndarray, mirrored: np.ndarray | None = None) -> Mesh:
    """``mirrored`` flags triangles of parts placed with a mirroring transform; their normals flip.

    The corner order itself never changes, the paint strings depend on it.
    """
    vertices = np.ascontiguousarray(vertices, np.float64)
    triangles = np.ascontiguousarray(triangles, np.int32)
    a, b, c = (vertices[triangles[:, i]] for i in range(3))
    cross = np.cross(b - a, c - a)
    length = np.linalg.norm(cross, axis=1)
    normals = cross / np.where(length > 0, length, 1)[:, None]
    if mirrored is not None:
        normals[mirrored] *= -1
    start = triangles.reshape(-1).astype(np.int64)
    end = np.roll(triangles, -1, axis=1).reshape(-1).astype(np.int64)
    key = np.minimum(start, end) * len(vertices) + np.maximum(start, end)
    order = np.argsort(key, kind="stable")
    neighbors = kernels.edge_neighbors(order, key, np.arange(len(key)), triangles)
    return Mesh(vertices, triangles, normals, length / 2, (a + b + c) / 3, neighbors)
