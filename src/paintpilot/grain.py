"""Paint streaks along the relief: folds of a coat, barbs of a feather, strands of hair.

Every triangle gets a direction, the one in which the surface bends least at the width of a streak. Noise is averaged along
the lines that follow it, so high values lie in long, thin shapes. The highest values get the colour, up to its share.
Pieces between small bends, what smart fill takes at a low angle, get one value: that puts the borders on the relief."""

from __future__ import annotations

import numpy as np
from numba import njit, prange

from . import kernels

PIECE_ANGLE = 5.0  # degrees; what works by hand on sculpted feathers


def plan(mesh, inside: np.ndarray, shares: list[float], width: float, length: float, place: str = "anywhere", seed: int = 1) -> np.ndarray:
    """Per triangle the index of its colour, or -1 to leave it. ``shares`` are parts of the surface that is ``inside``."""
    ids = np.flatnonzero(inside)
    where = np.full(len(inside), -1, np.int64)
    where[ids] = np.arange(len(ids))
    near = mesh.neighbors[ids]
    near = np.where(near >= 0, where[np.maximum(near, 0)], -1)
    area, centers = mesh.areas[ids], mesh.centers[ids]
    corners = mesh.vertices[mesh.triangles[ids]]
    normals = mesh.normals[ids]
    # One round of averaging moves a value about one step; steps add up as a random walk.
    step = float(np.sqrt(np.median(area)))
    rounds = lambda reach: int(np.clip(2 * (reach / step) ** 2, 1, 600))  # noqa: E731
    calm = _average(near, area, normals, rounds(width / 2))
    calm /= np.maximum(np.linalg.norm(calm, axis=1, keepdims=True), 1e-12)
    way = _directions(near, centers, normals, _average(near, area, _bending(near, centers, calm), rounds(width)))
    pieces = kernels.components(near, normals, np.cos(np.radians(PIECE_ANGLE)))
    size = np.bincount(pieces, weights=area)
    small = size[pieces] < width * length / 2  # a flat plate is one piece: that must not get one colour
    hollow = _hollow(near, centers, normals, area, rounds(width)) if place != "anywhere" else None
    chance = np.random.default_rng(seed)
    out = np.full(len(ids), -1, np.int64)
    left = np.ones(len(ids), bool)
    total = area.sum()
    for index, share in enumerate(shares):
        noise = _average(near, area, chance.standard_normal((len(ids), 1)), rounds(width / 3))
        value = _along(near, corners, centers, normals, way, noise[:, 0], length / 2, step)
        value = (value - value.mean()) / max(value.std(), 1e-12)
        if hollow is not None:
            value += 1.5 * (hollow if place == "hollows" else -hollow)
        mean = np.bincount(pieces, weights=area * value) / np.maximum(size, 1e-12)
        value = np.where(small, mean[pieces], value)
        mine = np.flatnonzero(left)
        order = mine[np.argsort(-value[mine], kind="stable")]
        taken = order[np.cumsum(area[order]) <= share * total * (1 + 1e-9)]
        out[taken] = index
        left[taken] = False
    for _ in range(3):  # specks do not print well, and look like mistakes
        _absorb(near, area, out, width * width / 2)
    whole = np.full(len(inside), -1, np.int64)
    whole[ids] = out
    return whole


@njit(cache=True)
def _absorb(near, area, color, least):
    """Patches smaller than ``least`` mm2 take the colour that they touch most."""
    seen = np.zeros(len(near), np.bool_)
    queue = np.empty(len(near), np.int64)
    votes = np.zeros(int(color.max()) + 2, np.int64)
    for s in range(len(near)):
        if seen[s]:
            continue
        seen[s] = True
        queue[0] = s
        head, tail, size = 0, 1, 0.0
        votes[:] = 0
        while head < tail:
            i = queue[head]
            head += 1
            size += area[i]
            for j in range(3):
                o = near[i, j]
                if o < 0:
                    continue
                if color[o] != color[s]:
                    votes[color[o] + 1] += 1
                elif not seen[o]:
                    seen[o] = True
                    queue[tail] = o
                    tail += 1
        if size < least and votes.max() > 0:
            color[queue[:tail]] = votes.argmax() - 1


@njit(cache=True, parallel=True)
def _average(near, area, values, rounds):
    now = values.astype(np.float64).copy()
    then = now.copy()
    for _ in range(rounds):
        for i in prange(len(near)):
            for k in range(now.shape[1]):
                weight, total = 0.0, 0.0
                for j in range(3):
                    o = near[i, j]
                    if o >= 0:
                        weight += area[o]
                        total += area[o] * now[o, k]
                then[i, k] = 0.5 * now[i, k] + 0.5 * total / weight if weight > 0 else now[i, k]
        now, then = then, now
    return now


@njit(cache=True, parallel=True)
def _bending(near, centers, calm):
    """How fast the surface turns, per direction: a symmetric 3 x 3 matrix as six numbers."""
    out = np.zeros((len(near), 6))
    for i in prange(len(near)):
        for j in range(3):
            o = near[i, j]
            if o < 0:
                continue
            e0, e1, e2 = centers[o, 0] - centers[i, 0], centers[o, 1] - centers[i, 1], centers[o, 2] - centers[i, 2]
            far = e0 * e0 + e1 * e1 + e2 * e2
            if far < 1e-12:
                continue
            turn = (calm[o, 0] - calm[i, 0]) ** 2 + (calm[o, 1] - calm[i, 1]) ** 2 + (calm[o, 2] - calm[i, 2]) ** 2
            w = turn / (far * far)
            out[i, 0] += w * e0 * e0
            out[i, 1] += w * e1 * e1
            out[i, 2] += w * e2 * e2
            out[i, 3] += w * e0 * e1
            out[i, 4] += w * e0 * e2
            out[i, 5] += w * e1 * e2
    return out


@njit(cache=True, parallel=True)
def _directions(near, centers, normals, bend):
    """In the plane of each triangle, the direction with the least bending."""
    out = np.zeros((len(near), 3))
    for i in prange(len(near)):
        n = normals[i]
        a = np.array([0.0, 0.0, 1.0]) if abs(n[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        u = np.cross(n, a)
        u /= max(np.sqrt((u * u).sum()), 1e-12)
        v = np.cross(n, u)
        m = bend[i]
        mu = np.array([m[0] * u[0] + m[3] * u[1] + m[4] * u[2], m[3] * u[0] + m[1] * u[1] + m[5] * u[2], m[4] * u[0] + m[5] * u[1] + m[2] * u[2]])
        mv = np.array([m[0] * v[0] + m[3] * v[1] + m[4] * v[2], m[3] * v[0] + m[1] * v[1] + m[5] * v[2], m[4] * v[0] + m[5] * v[1] + m[2] * v[2]])
        uu, uv, vv = (mu * u).sum(), (mu * v).sum(), (mv * v).sum()
        most = 0.5 * np.arctan2(2 * uv, uu - vv)  # the angle of the most bending; the streak runs across it
        out[i] = -np.sin(most) * u + np.cos(most) * v
    return out


def _hollow(near, centers, normals, area, rounds):
    """Positive in folds and grooves, negative on ridges, about 1 in size."""
    calm = _average(near, area, centers, rounds)
    deep = ((calm - centers) * normals).sum(1)
    deep = _average(near, area, deep[:, None], max(rounds // 8, 1))[:, 0]
    return np.clip(deep / max(np.sqrt(np.average(deep**2, weights=area)), 1e-12), -2, 2)


@njit(cache=True, parallel=True)
def _along(near, corners, centers, normals, way, noise, reach, step):
    """The mean of the noise along the line through each triangle, ``reach`` mm to both sides."""
    out = np.zeros(len(near))
    for i in prange(len(near)):
        total, weight = noise[i] * step, step
        for side in (-1.0, 1.0):
            at, enter = np.int64(i), -1
            p0, p1, p2 = centers[i, 0], centers[i, 1], centers[i, 2]
            d0, d1, d2 = side * way[i, 0], side * way[i, 1], side * way[i, 2]
            gone = 0.0
            for _ in range(4000):
                n = normals[at]
                # Leave through the edge that the line meets first.
                best, leave = np.inf, -1
                for j in range(3):
                    if j == enter:
                        continue
                    a, b = corners[at, j], corners[at, (j + 1) % 3]
                    e0, e1, e2 = b[0] - a[0], b[1] - a[1], b[2] - a[2]
                    o0, o1, o2 = e1 * n[2] - e2 * n[1], e2 * n[0] - e0 * n[2], e0 * n[1] - e1 * n[0]
                    speed = d0 * o0 + d1 * o1 + d2 * o2
                    if speed <= 1e-12:
                        continue
                    t = max(((a[0] - p0) * o0 + (a[1] - p1) * o1 + (a[2] - p2) * o2) / speed, 0.0)
                    if t < best:
                        best, leave = t, j
                if leave < 0:
                    break
                best = min(best, reach - gone)
                total += noise[at] * best
                weight += best
                gone += best
                o = near[at, leave]
                if gone >= reach or o < 0:
                    break
                p0, p1, p2 = p0 + best * d0, p1 + best * d1, p2 + best * d2
                enter = -1
                for j in range(3):
                    if near[o, j] == at:
                        enter = j
                same = d0 * way[o, 0] + d1 * way[o, 1] + d2 * way[o, 2]
                sign = 1.0 if same >= 0 else -1.0
                d0, d1, d2 = sign * way[o, 0], sign * way[o, 1], sign * way[o, 2]
                at = o
        out[i] = total / weight
    return out
