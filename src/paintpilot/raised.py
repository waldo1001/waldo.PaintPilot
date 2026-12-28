"""Find raised details on a surface: barnacles, warts, buttons, rivets, ornaments.

``parts`` joins these with the surface below when the groove at their foot is shallow or the surface is textured, like
cloth. So measure how far each spot stands above the smoothed surface, at several scales, and lower the level step by
step: a detail grows down to its foot. The best level is where its outline is round and lies in a groove."""

from __future__ import annotations

import numpy as np

from .hollows import _grow, spread

SCALES = (20, 80, 320, 1280)  # rounds of smoothing; four times as many reach twice as far
LEVELS = 24
SMALLEST = 25  # triangles of average size
LARGEST = 0.02  # share of the model
ROUND = 0.3  # surface over that of a disc with the same outline
FIT = 0.3  # overlap over union of an outline and the spot somebody points at
CLOSE = 0.9  # outlines with this share of the best overlap are as good
GROOVE = 0.05  # how hollow the foot is, in the measure of ``parts``


def height(mesh, rounds: int) -> np.ndarray:
    """How far each triangle stands above the surface averaged over its surroundings."""
    def smooth(values):
        return np.stack([spread(mesh.neighbors, mesh.areas, values[:, k].copy(), rounds) for k in range(3)], 1)

    up = smooth(mesh.normals)
    up /= np.maximum(np.linalg.norm(up, axis=1), 1e-9)[:, None]
    return spread(mesh.neighbors, mesh.areas, ((mesh.centers - smooth(mesh.centers)) * up).sum(1), 1)


def _with_pits(high, low, first, second, areas):
    """Add to each raised area the low areas that it surrounds completely, such as the hole in a ring."""
    n = len(high)
    raised, pit = high >= 0, low >= 0
    size = np.bincount(high[raised], weights=areas[raised], minlength=n)
    room = np.bincount(low[pit], weights=areas[pit], minlength=n)
    below = np.concatenate([low[first], low[second]])
    above = np.concatenate([high[second], high[first]])
    touch = (below >= 0) & (above >= 0)
    least, most = np.full(n, n), np.full(n, -1)
    np.minimum.at(least, below[touch], above[touch])
    np.maximum.at(most, below[touch], above[touch])
    inside = (least == most) & (most >= 0)
    inside[inside] = room[inside] < size[most[inside]]
    add = pit & inside[np.maximum(low, 0)]
    out = high.copy()
    out[add] = most[low[add]]
    return out


class Candidates:
    """Every outline that could be a raised detail, at all scales and levels; many overlap."""

    def __init__(self, found, count: int) -> None:
        self.worth = np.array([f[0] for f in found])
        self.sure = np.array([f[1] for f in found], np.bool_)
        self.start = np.concatenate([[0], np.cumsum([len(f[2]) for f in found])]).astype(np.int64)
        self.members = np.concatenate([f[2] for f in found]) if found else np.empty(0, np.int64)
        # The other way round: which candidates hold a triangle.
        order = np.argsort(self.members, kind="stable")
        self.holders = np.repeat(np.arange(len(found)), np.diff(self.start))[order]
        self.first = np.searchsorted(self.members[order], np.arange(count + 1))

    def __getitem__(self, i: int) -> np.ndarray:
        return self.members[self.start[i] : self.start[i + 1]]

    def around(self, triangles: np.ndarray) -> np.ndarray:
        """Candidates that hold at least one of the triangles."""
        spans = [self.holders[self.first[t] : self.first[t + 1]] for t in triangles]
        return np.unique(np.concatenate(spans)) if spans else np.empty(0, np.int64)


def candidates(mesh, groove: np.ndarray) -> Candidates:
    """``groove`` is Parts.height."""
    n, areas = len(mesh.triangles), mesh.areas
    first, corner = np.repeat(np.arange(n), 3), np.tile([0, 1, 2], n)
    second = mesh.neighbors.reshape(-1)
    keep = second > first
    first, second, corner = first[keep], second[keep], corner[keep]
    tris, points = mesh.triangles, mesh.vertices
    length = np.linalg.norm(points[tris[first, corner]] - points[tris[first, (corner + 1) % 3]], axis=1)
    depth = length * np.maximum(groove[first], groove[second])
    found = []
    for rounds in SCALES:
        up = height(mesh, rounds)
        levels = np.unique(np.quantile(up, np.linspace(0.35, 0.99, LEVELS)))
        raised, below = _grow(first, second, -up, -levels[::-1])[::-1], _grow(first, second, up, levels)
        for high, low in zip(raised, below):
            group = _with_pits(high, low, first, second, areas)
            some = group >= 0
            size = np.bincount(group[some], weights=areas[some], minlength=n)
            rim, foot = np.zeros(n), np.zeros(n)
            a, b = group[first], group[second]
            for side in (a, b):
                mine = (a != b) & (side >= 0)
                rim += np.bincount(side[mine], weights=length[mine], minlength=n)
                foot += np.bincount(side[mine], weights=depth[mine], minlength=n)
            good = (size > SMALLEST * areas.mean()) & (size < LARGEST * areas.sum()) & (rim > 0)
            shape, deep = np.zeros(n), np.zeros(n)
            shape[good] = 4 * np.pi * size[good] / rim[good] ** 2
            deep[good] = foot[good] / rim[good]
            good &= (shape > 0.6 * ROUND) & (deep > 0)
            mine = np.flatnonzero(some & good[np.maximum(group, 0)])
            if not len(mine):
                continue
            mine = mine[np.argsort(group[mine], kind="stable")]
            numbers, start = np.unique(group[mine], return_index=True)
            for g, members in zip(numbers, np.split(mine, start[1:])):
                # Slightly in favour of the larger one: a warty ball, not its warts.
                worth = min(shape[g], 1) * deep[g] * (size[g] / areas.mean()) ** 0.3
                found.append((worth, shape[g] > ROUND and deep[g] > GROOVE, members))
    return Candidates(found, n)


def find(options: Candidates, n: int) -> np.ndarray:
    """Number of the raised detail per triangle, 0 on the surface between them: the best outlines that do not overlap."""
    out = np.zeros(n, np.int32)
    count = 0
    for i in np.argsort(-options.worth, kind="stable"):
        members = options[i]
        if options.sure[i] and not out[members].any():
            count += 1
            out[members] = count
    return out


def under(mesh, options: Candidates, others: list[np.ndarray], spots, toward: np.ndarray) -> list[np.ndarray | None]:
    """The things somebody points at: per spot (point, radius in mm), seen along ``toward``, the triangles of the outline
    that fits it best, or None. ``others`` are part numbers per triangle; those parts compete with the raised details."""
    facing = mesh.areas * (mesh.normals @ toward < 0)  # what the pointer can see of it
    sizes = [np.bincount(labels, weights=facing) for labels in others]
    spot = np.zeros(len(facing), np.bool_)
    out = []
    for point, radius in spots:
        off = mesh.centers - point
        along = off @ toward
        near = np.flatnonzero(((off**2).sum(1) - along**2 < radius**2) & (np.abs(along) < 1.5 * radius) & (facing > 0))
        size = facing[near].sum()
        spot[near] = True
        fits = []  # overlap over union, how clear the groove at the foot is, which one
        for i in options.around(near).tolist():
            members = options[i]
            both = facing[members][spot[members]].sum()
            fits.append((both / (size + facing[members].sum() - both), options.worth[i], (None, i)))
        for k, labels in enumerate(others):
            held = np.bincount(labels[near], weights=facing[near])
            for part in np.flatnonzero(held).tolist():
                fits.append((held[part] / (size + sizes[k][part] - held[part]), 0.0, (k, part)))
        spot[near] = False
        top = max((fit[0] for fit in fits), default=0)
        if top < FIT:
            out.append(None)
            continue
        # Of the outlines that fit about as well, the one with the clearest groove.
        kind, number = max((fit for fit in fits if fit[0] > CLOSE * top), key=lambda fit: fit[1])[2]
        out.append(options[number] if kind is None else np.flatnonzero(others[kind] == number))
    return out
