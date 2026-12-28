"""Close-up views that together show all of the surface that can be seen, so that no side is forgotten."""

from __future__ import annotations

import numpy as np
from numba import njit, prange

from .hollows import axes
from .kernels import _raster_one

SLANT = 0.4  # surface seen at a flatter angle than this (cosine) does not count as looked at


def angles() -> list[tuple[int, int]]:
    """(azimuth, elevation) of the viewing directions."""
    out = [(a, e) for e in (0, 35, -35) for a in range(0, 360, 30)]
    return out + [(a, e) for e in (65, -65) for a in range(0, 360, 60)] + [(0, 88), (0, -88)]


@njit(cache=True, parallel=True)
def _visible(points, tris, normals, centers, toward, sides, ups, pixels, slant):
    """For every direction and triangle: is it in sight and not at a flat angle?"""
    n = len(tris)
    low, high = np.empty(3), np.empty(3)
    for k in range(3):
        low[k], high[k] = points[:, k].min(), points[:, k].max()
    radius = np.sqrt(((high - low) ** 2).sum()) / 2
    middle = (low + high) / 2
    scale = pixels / (2 * radius)
    out = np.zeros((len(toward), n), np.bool_)
    groups = 6
    for g in prange(groups):
        for d in range(g, len(toward), groups):
            screen = np.empty((len(points), 3))
            for i in range(len(points)):
                x = y = z = 0.0
                for k in range(3):
                    p = points[i, k] - middle[k]
                    x += p * sides[d, k]
                    y += p * ups[d, k]
                    z -= p * toward[d, k]
                screen[i, 0], screen[i, 1], screen[i, 2] = (x + radius) * scale, (y + radius) * scale, z
            depth = np.full((pixels, pixels), np.inf, np.float32)
            ids = np.empty((pixels, pixels), np.int32)
            for i in range(n):
                a, b, c = tris[i, 0], tris[i, 1], tris[i, 2]
                _raster_one(
                    screen[a, 0], screen[a, 1], screen[a, 2], screen[b, 0], screen[b, 1], screen[b, 2],
                    screen[c, 0], screen[c, 1], screen[c, 2], i, ids, depth,
                )
            for i in range(n):
                cos = 0.0
                for k in range(3):
                    cos += normals[i, k] * toward[d, k]
                if cos <= slant:
                    continue
                a, b, c = tris[i, 0], tris[i, 1], tris[i, 2]
                col = min(max(int((screen[a, 0] + screen[b, 0] + screen[c, 0]) / 3), 0), pixels - 1)
                row = min(max(int((screen[a, 1] + screen[b, 1] + screen[c, 1]) / 3), 0), pixels - 1)
                z = (screen[a, 2] + screen[b, 2] + screen[c, 2]) / 3
                out[d, i] = z <= depth[row, col] + 1.5 / scale / cos
    return out


def plan(mesh, width: float, enough: float = 0.97, smallest: float = 3.0) -> tuple[list[dict], np.ndarray]:
    """Views of ``width`` mm, best first, until ``enough`` of the visible surface was in one of them.

    Returns the views and per triangle the number of the first view that shows it (-1: in none of them)."""
    where = angles()
    a, e = np.radians(np.array(where, float)).T
    toward = np.stack([np.sin(a) * np.cos(e), -np.cos(a) * np.cos(e), np.sin(e)], 1)
    sides, ups = axes(toward)
    seen = _visible(mesh.vertices, mesh.triangles, mesh.normals, mesh.centers, toward, sides, ups, 1100, SLANT)
    # What stands on the bed is not looked at.
    low = mesh.bounds[0][2]
    seen[:, (mesh.normals[:, 2] < -0.99) & (mesh.centers[:, 2] < low + 0.05)] = False
    reachable = seen.any(0)
    total = float(mesh.areas[reachable].sum())
    first = np.full(len(mesh.triangles), -1, np.int32)
    # Tiles per direction, on four grids that are half a tile apart, a little smaller than the picture.
    tile = 0.92 * width
    tiles = []
    for d in range(len(where)):
        mine = np.flatnonzero(seen[d]).astype(np.int32)
        u, v = mesh.centers[mine] @ sides[d], mesh.centers[mine] @ ups[d]
        for shift in ((0, 0), (0.5, 0), (0, 0.5), (0.5, 0.5)):
            i, j = np.floor(u / tile + shift[0]).astype(np.int64), np.floor(v / tile + shift[1]).astype(np.int64)
            key = (i - i.min()) * (np.ptp(j) + 1) + j - j.min() if len(i) else i
            order = np.argsort(key, kind="stable")
            for group in np.split(order, np.flatnonzero(np.diff(key[order])) + 1) if len(order) else []:
                tiles.append((d, mine[group], ((i[group[0]] + 0.5 - shift[0]) * tile, (j[group[0]] + 0.5 - shift[1]) * tile)))
    gain = np.array([mesh.areas[t[1]].sum() for t in tiles])
    done, out = 0.0, []
    while done < enough * total:
        # The gain only shrinks, so look again at the best one until it stays the best.
        while True:
            k = int(gain.argmax())
            now = float(mesh.areas[tiles[k][1][first[tiles[k][1]] < 0]].sum())
            fresh = now >= gain[k] - 1e-9
            gain[k] = now
            if fresh:
                break
        if gain[k] < smallest:
            break
        d, group, (u, v) = tiles[k]
        new = group[first[group] < 0]
        first[new] = len(out)
        done += gain[k]
        depth = float((mesh.centers[new] @ toward[d]).mean())
        out.append({
            "azimuth": where[d][0], "elevation": where[d][1], "center": sides[d] * u + ups[d] * v + toward[d] * depth,
            "covered": done / total,
        })
        gain[k] = 0
    return out, first
