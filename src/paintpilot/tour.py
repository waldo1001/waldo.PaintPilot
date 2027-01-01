"""Close-up views that together show all of the surface that can be seen, so that no side is forgotten."""

from __future__ import annotations

import numpy as np
from numba import njit, prange

from .hollows import axes, directions
from .kernels import _raster_one

SLANT = 0.4  # surface seen at a flatter angle than this (cosine) does not count as looked at
DENSE = 192  # more directions, for borders that the first 50 do not reach
FAR_SLANT = 0.05  # a flatter angle than this is not in sight at all
SEE_SLANT = 0.2  # a flatter angle than this shows too little of a place for a view of it
GROUP = 48  # directions that are looked at in one go, so that the table of all of them stays small
NEAR_BORDER = 1.0  # mm; surface this near to a colour border gets extra close-ups
SMALLEST_EXTRA = 1.0  # mm2; an extra close-up that adds less is not made


def angles() -> list[tuple[int, int]]:
    """(azimuth, elevation) of the viewing directions."""
    out = [(a, e) for e in (0, 35, -35) for a in range(0, 360, 30)]
    return out + [(a, e) for e in (65, -65) for a in range(0, 360, 60)] + [(0, 88), (0, -88)]


def _toward(where) -> np.ndarray:
    """The viewing directions of (azimuth, elevation) pairs as unit vectors."""
    a, e = np.radians(np.array(where, float)).T
    return np.stack([np.sin(a) * np.cos(e), -np.cos(a) * np.cos(e), np.sin(e)], 1)


def all_directions() -> np.ndarray:
    """The 50 directions of the tour, then DENSE more that are spread evenly."""
    return np.concatenate([_toward(angles()), directions(DENSE)])


def _bed(mesh) -> np.ndarray:
    """What stands on the bed is not looked at."""
    return (mesh.normals[:, 2] < -0.99) & (mesh.centers[:, 2] < mesh.bounds[0][2] + 0.05)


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


def _tiles(mesh, d: int, mine: np.ndarray, side: np.ndarray, up: np.ndarray, tile: float) -> list[tuple]:
    """(direction, triangles, middle, shift) of the tiles of one direction, on four grids half a tile apart."""
    out = []
    u, v = mesh.centers[mine] @ side, mesh.centers[mine] @ up
    for shift in ((0, 0), (0.5, 0), (0, 0.5), (0.5, 0.5)):
        i, j = np.floor(u / tile + shift[0]).astype(np.int64), np.floor(v / tile + shift[1]).astype(np.int64)
        key = (i - i.min()) * (np.ptp(j) + 1) + j - j.min() if len(i) else i
        order = np.argsort(key, kind="stable")
        for group in np.split(order, np.flatnonzero(np.diff(key[order])) + 1) if len(order) else []:
            middle = ((i[group[0]] + 0.5 - shift[0]) * tile, (j[group[0]] + 0.5 - shift[1]) * tile)
            out.append((d, mine[group], middle, shift))
    return out


def _best(mesh, tiles: list[tuple], gain: np.ndarray, first: np.ndarray) -> int:
    """The tile that shows the most surface that no view shows yet."""
    # The gain only shrinks, so look again at the best one until it stays the best.
    while True:
        k = int(gain.argmax())
        now = float(mesh.areas[tiles[k][1][first[tiles[k][1]] < 0]].sum())
        fresh = now >= gain[k] - 1e-9
        gain[k] = now
        if fresh:
            return k


def plan(mesh, width: float, enough: float = 0.97, smallest: float = 3.0) -> tuple[list[dict], np.ndarray]:
    """Views of ``width`` mm, best first, until ``enough`` of the visible surface was in one of them.

    Returns the views and per triangle the number of the first view that shows it (-1: in none of them)."""
    where = angles()
    toward = _toward(where)
    sides, ups = axes(toward)
    seen = _visible(mesh.vertices, mesh.triangles, mesh.normals, mesh.centers, toward, sides, ups, 1100, SLANT)
    seen[:, _bed(mesh)] = False
    reachable = seen.any(0)
    total = float(mesh.areas[reachable].sum())
    first = np.full(len(mesh.triangles), -1, np.int32)
    # Tiles per direction, a little smaller than the picture.
    tiles = []
    for d in range(len(where)):
        tiles += _tiles(mesh, d, np.flatnonzero(seen[d]).astype(np.int32), sides[d], ups[d], 0.92 * width)
    gain = np.array([mesh.areas[t[1]].sum() for t in tiles])
    done, out = 0.0, []
    while done < enough * total:
        k = _best(mesh, tiles, gain, first)
        if gain[k] < smallest:
            break
        d, group, (u, v), _ = tiles[k]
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


def sights(mesh) -> np.ndarray:
    """What every direction of ``all_directions`` sees: one bit per direction and triangle."""
    toward = all_directions()
    sides, ups = axes(toward)
    bed = _bed(mesh)
    rows = []
    for at in range(0, len(toward), GROUP):
        some = slice(at, at + GROUP)
        seen = _visible(mesh.vertices, mesh.triangles, mesh.normals, mesh.centers, toward[some], sides[some], ups[some], 1100, FAR_SLANT)
        seen[:, bed] = False
        rows.append(np.packbits(seen, axis=1))
    return np.concatenate(rows)


def seen_from(table: np.ndarray, mesh, direction: int, slant: float) -> np.ndarray:
    """Per triangle: does this direction see it at an angle above ``slant``?"""
    bits = np.unpackbits(table[direction], count=len(mesh.triangles)).astype(np.bool_)
    return bits & (mesh.normals @ all_directions()[direction] > slant)


def best_direction(table: np.ndarray, mesh, triangles: np.ndarray, weights: np.ndarray) -> tuple[int, float]:
    """The direction of ``all_directions`` that sees the largest weighed share of ``triangles``, and that share.
    ``(-1, 0.0)`` when none sees any of them. The lowest number wins a tie."""
    toward, normals = all_directions(), mesh.normals[triangles]
    # The bits of these triangles only, as ``seen_from`` reads them: unpacking all of a large model 242 times is slow.
    byte, bit = triangles >> 3, (128 >> (triangles & 7)).astype(np.uint8)
    seen = np.array([weights[((table[d, byte] & bit) != 0) & (normals @ toward[d] > SEE_SLANT)].sum() for d in range(len(toward))])
    best = int(seen.argmax())
    return (best, float(seen[best] / weights.sum())) if seen[best] > 0 else (-1, 0.0)


def can_be_seen(table: np.ndarray, count: int) -> np.ndarray:
    """Per triangle: does any direction see it?"""
    return np.unpackbits(np.bitwise_or.reduce(table, 0), count=count).astype(np.bool_)


def extra(mesh, width: float, first: np.ndarray, stops: list[dict], table: np.ndarray, near: np.ndarray) -> list[dict]:
    """More close-ups, for surface ``near`` a colour border that none of ``stops`` shows. They are added to ``stops``
    and ``first`` is filled in place. Returns the added ones."""
    toward = all_directions()
    # Across the picture as the camera of the stop has it, so that a tile lies inside it. Not ``hollows.axes``: that
    # turns the tiles of a steep direction against the picture.
    turn = np.arctan2(toward[:, 0], -toward[:, 1])
    sides = np.stack([np.cos(turn), np.sin(turn), np.zeros(len(toward))], 1)
    ups = np.cross(toward, sides)
    tile = 0.92 * width
    before = len(stops)
    for round_ in (range(len(angles())), range(len(angles()), len(toward))):
        tiles = []
        for d in round_:
            mine = np.flatnonzero(seen_from(table, mesh, d, SLANT) & (first < 0) & near).astype(np.int32)
            tiles += _tiles(mesh, d, mine, sides[d], ups[d], tile)
        if not tiles:
            continue
        gain = np.array([mesh.areas[t[1]].sum() for t in tiles])
        while True:
            k = _best(mesh, tiles, gain, first)
            if gain[k] < SMALLEST_EXTRA:
                break
            d, group, (u, v), shift = tiles[k]
            new = group[first[group] < 0]
            depth = float((mesh.centers[new] @ toward[d]).mean())
            # Also what else this direction sees in the same tile: it is in the picture too.
            also = np.flatnonzero(seen_from(table, mesh, d, SLANT) & (first < 0))
            where = [np.floor(mesh.centers[also] @ axis / tile + s) for axis, s in zip((sides[d], ups[d]), shift)]
            mine = [np.floor(mesh.centers[new[0]] @ axis / tile + s) for axis, s in zip((sides[d], ups[d]), shift)]
            first[also[(where[0] == mine[0]) & (where[1] == mine[1])]] = len(stops)
            first[new] = len(stops)
            stops.append({
                "azimuth": float(np.degrees(turn[d])),
                "elevation": float(np.degrees(np.arcsin(np.clip(toward[d, 2], -1, 1)))),
                "center": sides[d] * u + ups[d] * v + toward[d] * depth, "extra": True,
            })
            gain[k] = 0
    return stops[before:]
