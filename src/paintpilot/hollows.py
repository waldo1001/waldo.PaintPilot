"""Find holes: eye sockets, nostrils, mouths, cups. A hole is where the surface sees little open sky, and it ends
at its rim, the raised edge around it."""

from __future__ import annotations

import numpy as np
from numba import njit, prange

from .kernels import _raster_one


def directions(count: int) -> np.ndarray:
    """Evenly spread over the sphere."""
    k = np.arange(count) + 0.5
    z, turn = 1 - 2 * k / count, np.pi * (1 + 5**0.5) * k
    r = np.sqrt(1 - z * z)
    return np.stack([r * np.cos(turn), r * np.sin(turn), z], 1)


def axes(toward: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Two directions across each of ``toward``."""
    pole = np.where(np.abs(toward[:, 2:]) < 0.9, [[0.0, 0.0, 1.0]], [[1.0, 0.0, 0.0]])
    side = np.cross(pole, toward)
    side /= np.linalg.norm(side, axis=1)[:, None]
    return side, np.cross(toward, side)


@njit(cache=True, parallel=True)
def _look(points, tris, normals, centers, toward, sides, ups, pixels):
    # No numpy sums in here: with parallel=True each would start its own threads, which takes minutes.
    n = len(tris)
    low, high = np.empty(3), np.empty(3)
    for k in range(3):
        low[k], high[k] = points[:, k].min(), points[:, k].max()
    radius = np.sqrt(((high - low) ** 2).sum()) / 2
    middle = (low + high) / 2
    scale = pixels / (2 * radius)
    groups = 8
    seen = np.zeros((groups, n), np.float32)
    sky = np.zeros((groups, n), np.float32)
    for g in prange(groups):
        for d in range(g, len(toward), groups):
            f = toward[d]
            side, up = sides[d], ups[d]
            screen = np.empty((len(points), 3))
            for i in range(len(points)):
                x = y = z = 0.0
                for k in range(3):
                    p = points[i, k] - middle[k]
                    x += p * side[k]
                    y += p * up[k]
                    z -= p * f[k]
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
                    cos += normals[i, k] * f[k]
                if cos <= 0.05:
                    continue
                x = y = z = 0.0
                for k in range(3):
                    p = centers[i, k] - middle[k]
                    x += p * side[k]
                    y += p * up[k]
                    z -= p * f[k]
                col = min(max(int((x + radius) * scale), 0), pixels - 1)
                row = min(max(int((y + radius) * scale), 0), pixels - 1)
                sky[g, i] += cos
                # A pixel covers sloping surface: allow for the depth it spans.
                if z <= depth[row, col] + 2.0 / scale * min(1.0 / cos, 6.0):
                    seen[g, i] += cos
    return seen, sky


@njit(cache=True, parallel=True)
def spread(nb, areas, values, rounds):
    """Average over neighbouring triangles, area weighted."""
    n = len(nb)
    v = values * areas
    s = areas.copy()
    for _ in range(rounds):
        v2, s2 = np.empty(n), np.empty(n)
        for t in prange(n):
            a, b = v[t], s[t]
            for j in range(3):
                o = nb[t, j]
                if o >= 0:
                    a += v[o]
                    b += s[o]
            v2[t], s2[t] = a / 4, b / 4
        v, s = v2, s2
    return v / np.maximum(s, 1e-12)


def openness(mesh, count: int = 192, pixels: int = 500) -> np.ndarray:
    """Share of the sky each triangle sees, weighted by angle: 1 on a bulge, near 0 deep inside a hole."""
    toward = directions(count)
    seen, sky = _look(mesh.vertices, mesh.triangles, mesh.normals, mesh.centers, toward, *axes(toward), pixels)
    return seen.sum(0) / np.maximum(sky.sum(0), 1e-6)


LEVELS = np.round(np.arange(0.2, 0.841, 0.04), 2)
SMALLEST = 5.0  # mm2
LARGEST = 0.5  # share of the model
ROUND = 0.6  # surface of the hole over that of a disc with the same rim; gaps between feathers are long and thin
DEEP = 0.2  # how much less sky the hole sees than its rim
NARROW = 0.08  # offshoots narrower than twice this share of the hole's size are cracks, not hole
FLAT = 0.5  # the walls of a hole face all ways: their normals add up to less than this share


@njit(cache=True)
def _grow(first, second, value, levels):
    """Connected areas below each level: per level the area number of every triangle, -1 above it."""
    n = len(value)
    parent = np.arange(n)

    def top(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    out = np.full((len(levels), n), -1, np.int32)
    order = np.argsort(np.maximum(value[first], value[second]))
    k = 0
    for i, level in enumerate(levels):
        while k < len(order):
            a, b = first[order[k]], second[order[k]]
            if max(value[a], value[b]) >= level:
                break
            a, b = top(a), top(b)
            if a != b:
                parent[b] = a
            k += 1
        for t in range(n):
            if value[t] < level:
                out[i, t] = top(t)
    return out


@njit(cache=True, parallel=True)
def _far(points, others):
    """Distance of every point to the nearest of ``others``."""
    out = np.empty(len(points))
    for i in prange(len(points)):
        best = np.inf
        for j in range(len(others)):
            d = 0.0
            for k in range(3):
                d += (points[i, k] - others[j, k]) ** 2
            best = min(best, d)
        out[i] = np.sqrt(best)
    return out


def _edge(mesh, mask):
    """Triangles of the mask with a neighbour outside it."""
    return mask & ((mesh.neighbors >= 0) & ~mask[np.maximum(mesh.neighbors, 0)]).any(1)


def _without_cracks(mesh, mask):
    """Shrink from the rim and grow back: what is too narrow does not return."""
    width = NARROW * np.sqrt(mesh.areas[mask].sum())
    inside = np.flatnonzero(mask)
    core = np.zeros(len(mask), np.bool_)
    core[inside] = _far(mesh.centers[inside], mesh.centers[_edge(mesh, mask)]) > width
    if not core.any():
        return mask
    out = core.copy()
    rest = np.flatnonzero(mask & ~core)
    out[rest] = _far(mesh.centers[rest], mesh.centers[_edge(mesh, core)]) < 1.25 * width
    return out


def find(mesh) -> np.ndarray:
    """Number of the hole per triangle, 0 outside holes.

    Raise the openness level step by step. The dark area inside a hole grows up to the rim and stays compact; one
    step further it spills over the rim and becomes large and ragged. The best level just before that is the hole."""
    n = len(mesh.triangles)
    sky = spread(mesh.neighbors, mesh.areas, openness(mesh), 12)
    first = np.repeat(np.arange(n), 3)
    second = mesh.neighbors.reshape(-1)
    corner = np.tile([0, 1, 2], n)
    keep = second > first
    first, second, corner = first[keep], second[keep], corner[keep]
    tris, points = mesh.triangles, mesh.vertices
    length = np.linalg.norm(points[tris[first, corner]] - points[tris[first, (corner + 1) % 3]], axis=1)
    levels = _grow(first, second, sky, LEVELS)
    total = mesh.areas.sum()
    found = []
    for i, group in enumerate(levels):
        inside = group >= 0
        size = np.bincount(group[inside], weights=mesh.areas[inside], minlength=n)
        dark = np.bincount(group[inside], weights=(mesh.areas * sky)[inside], minlength=n)
        rim = np.zeros(n)
        a, b = group[first], group[second]
        cut = a != b
        for side in (a, b):
            mine = cut & (side >= 0)
            rim += np.bincount(side[mine], weights=length[mine], minlength=n)
        some = np.flatnonzero((size >= SMALLEST) & (size <= LARGEST * total) & (rim > 0))
        compact = 4 * np.pi * size[some] / rim[some] ** 2
        deep = LEVELS[i] - dark[some] / size[some]
        facing = np.stack([
            np.bincount(group[inside], weights=(mesh.areas * mesh.normals[:, k])[inside], minlength=n)[some] for k in range(3)
        ], 1)
        flat = np.linalg.norm(facing, axis=1) / size[some]
        for g, c, d, f in zip(some, compact, deep, flat):
            if c >= ROUND and d >= DEEP and f <= FLAT:
                found.append((min(c, 1.5) * d, i, g))
    holes = np.zeros(n, np.int32)
    count = 0
    for _, i, g in sorted(found, reverse=True):
        mine = levels[i] == g
        if not holes[mine].any():
            count += 1
            holes[_without_cracks(mesh, mine) & (holes == 0)] = count
    return holes
