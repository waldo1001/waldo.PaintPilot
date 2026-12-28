"""Smooth the borders between colours, independent of how the mesh is cut into triangles.

Every spot near a border takes the colour that holds most of the surface within a small radius,
counting only surface that faces about the same way. So a border along a sculpted crease stays on
the crease, and a jagged border over a smooth area becomes an even line. Triangles are split where
the new border runs through them.
"""

from __future__ import annotations

import numpy as np
from numba import njit

from .kernels import SPLIT, children

SAME_WAY = 0.7  # least dot product of two normals that count as one surface
MAX_LEVEL = 10


@njit(cache=True)
def _cell(x, y, z, size, mask):
    i, j, k = int(np.floor(x / size)), int(np.floor(y / size)), int(np.floor(z / size))
    return ((i * 73856093) ^ (j * 19349663) ^ (k * 83492791)) & mask


@njit(cache=True)
def _grid(points, size):
    """Hashed grid: order of the points by bucket and the first place of each bucket."""
    mask = 1
    while mask < 2 * len(points) + 2:
        mask *= 2
    mask -= 1
    first = np.zeros(mask + 2, np.int64)
    bucket = np.empty(len(points), np.int64)
    for i in range(len(points)):
        bucket[i] = _cell(points[i, 0], points[i, 1], points[i, 2], size, mask)
        first[bucket[i] + 1] += 1
    first = np.cumsum(first)
    fill = first.copy()
    order = np.empty(len(points), np.int64)
    for i in range(len(points)):
        order[fill[bucket[i]]] = i
        fill[bucket[i]] += 1
    return order, first


@njit(cache=True)
def _near(p, reach, points, order, first, size):
    r2 = reach * reach
    steps = int(np.ceil(reach / size))
    if (2 * steps + 1) ** 3 > len(points):
        for i in range(len(points)):
            if (points[i, 0] - p[0]) ** 2 + (points[i, 1] - p[1]) ** 2 + (points[i, 2] - p[2]) ** 2 <= r2:
                return True
        return False
    mask = len(first) - 2
    for a in range(-steps, steps + 1):
        for b in range(-steps, steps + 1):
            for c in range(-steps, steps + 1):
                h = _cell(p[0] + a * size, p[1] + b * size, p[2] + c * size, size, mask)
                for s in range(first[h], first[h + 1]):
                    i = order[s]
                    if (points[i, 0] - p[0]) ** 2 + (points[i, 1] - p[1]) ** 2 + (points[i, 2] - p[2]) ** 2 <= r2:
                        return True
    return False


@njit(cache=True)
def _middle(t):
    c = np.empty(3, np.float64)
    for k in range(3):
        c[k] = (t[0, k] + t[1, k] + t[2, k]) / 3
    r = 0.0
    for i in range(3):
        r = max(r, (t[i, 0] - c[0]) ** 2 + (t[i, 1] - c[1]) ** 2 + (t[i, 2] - c[2]) ** 2)
    return c, np.sqrt(r)


@njit(cache=True)
def _division(t, limit2):
    """Sides to split and the special side, as PrusaSlicer's tree wants them; 0 sides when small."""
    sides, special, keep = 0, 0, 0
    for i in range(3):  # side i lies opposite corner i
        d = 0.0
        for k in range(3):
            d += (t[(i + 1) % 3, k] - t[(i + 2) % 3, k]) ** 2
        if d > limit2:
            sides, special = sides + 1, i
        else:
            keep = i
    return sides, (keep if sides == 2 else (0 if sides == 3 else special))


@njit(cache=True)
def border_points(nb, states, tris, vertices, leaf_state, leaf_corners, link_first, link_to, allowed, step):
    """Points along all edges where two of the allowed colours meet."""
    n = len(nb)
    out = [np.zeros(3, np.float64)]

    def _line(a, b, out):
        length = np.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)
        count = max(int(np.ceil(length / step)), 1)
        for k in range(count):
            out.append(a + (b - a) * ((k + 0.5) / count))

    for i in range(n):
        if states[i] < 0 or not allowed[states[i]]:
            continue
        for j in range(3):
            o = nb[i, j]
            if o > i and states[o] >= 0 and states[o] != states[i] and allowed[states[o]]:
                _line(vertices[tris[i, j]], vertices[tris[i, (j + 1) % 3]], out)
    for i in range(len(leaf_state)):
        if not allowed[leaf_state[i]]:
            continue
        for s in range(link_first[n + i], link_first[n + i + 1]):
            o = link_to[s]
            other = states[o] if o < n else leaf_state[o - n]
            if other != leaf_state[i] and allowed[other]:
                for j in range(3):
                    _line(leaf_corners[i, j], leaf_corners[i, (j + 1) % 3], out)
                break
    points = np.empty((len(out) - 1, 3), np.float64)
    for i in range(1, len(out)):
        points[i - 1] = out[i]
    return points


@njit(cache=True)
def samples(corners, state, normals, allowed, radius, border, order, first):
    """Cut the surface near a border in small pieces: centre, area, colour and normal of each."""
    where, what = [np.zeros(7, np.float64)], [np.int16(0)]
    stack = np.empty((128, 3, 3), np.float64)
    kids = np.empty((4, 3, 3), np.float64)
    fine = (radius * 0.5) ** 2
    for i in range(len(corners)):
        if state[i] < 0 or not allowed[state[i]]:
            continue
        stack[0] = corners[i]
        top = 1
        while top:
            top -= 1
            t = stack[top].copy()
            c, r = _middle(t)
            if not _near(c, 2 * radius + r, border, order, first, radius):
                continue
            sides, special = _division(t, fine)
            if sides and top < 100:
                children(sides, special, t, kids)
                for k in range(sides + 1):
                    stack[top] = kids[k]
                    top += 1
                continue
            u, v = t[1] - t[0], t[2] - t[0]
            x, y, z = u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]
            row = np.empty(7, np.float64)
            row[:3] = c
            row[3] = np.sqrt(x * x + y * y + z * z) / 2
            row[4:] = normals[i]
            where.append(row)
            what.append(np.int16(state[i]))
    rows = np.empty((len(where) - 1, 7), np.float64)
    colors = np.empty(len(where) - 1, np.int16)
    for i in range(1, len(where)):
        rows[i - 1], colors[i - 1] = where[i], what[i]
    return rows, colors


@njit(cache=True)
def _vote(p, normal, old, radius, rows, colors, order, first, tally):
    mask = len(first) - 2
    used = [old]
    tally[old] = 0.0
    r2 = radius * radius
    seen = np.empty(27, np.int64)
    count = 0
    for a in range(-1, 2):
        for b in range(-1, 2):
            for c in range(-1, 2):
                h = _cell(p[0] + a * radius, p[1] + b * radius, p[2] + c * radius, radius, mask)
                known = False
                for k in range(count):
                    known |= seen[k] == h
                if known:  # two cells in one bucket must not count twice
                    continue
                seen[count] = h
                count += 1
                for s in range(first[h], first[h + 1]):
                    q = rows[order[s]]
                    d = (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2 + (q[2] - p[2]) ** 2
                    if d >= r2 or q[4] * normal[0] + q[5] * normal[1] + q[6] * normal[2] < SAME_WAY:
                        continue
                    color = np.int64(colors[order[s]])
                    if color not in used:
                        used.append(color)
                        tally[color] = 0.0
                    tally[color] += q[3] * (1 - d / r2) ** 2
    best, most = old, tally[old] * 1.02
    for color in used:
        if tally[color] > most:
            best, most = color, tally[color]
    return best


@njit(cache=True)
def smooth_roots(
    roots, tris, vertices, normals, states, tree_of, tokens, offsets, allowed, radius, limit,
    border, border_order, border_first, rows, colors, order, first,
):
    """New content of the original triangles in ``roots``. Returns tokens and offsets per root."""
    out = [np.int16(0)]
    ends = np.zeros(len(roots) + 1, np.int64)
    stack = np.empty((160, 3, 3), np.float64)
    virtual = np.empty(160, np.int64)
    level = np.empty(160, np.int64)
    kids = np.empty((4, 3, 3), np.float64)
    tally = np.zeros(256, np.float64)
    limit2 = limit * limit
    for i in range(len(roots)):
        r = roots[i]
        normal = normals[r]
        for k in range(3):
            stack[0, k] = vertices[tris[r, k]]
        virtual[0] = -1 if tree_of[r] >= 0 else states[r]
        level[0] = 0
        place = offsets[tree_of[r]] if tree_of[r] >= 0 else 0
        top = 1
        while top:
            top -= 1
            t, old, depth = stack[top].copy(), virtual[top], level[top]
            sides = special = 0
            below = np.int64(-1)
            if old < 0:  # a node that exists already; the tokens are in the order of this walk
                token = tokens[place]
                place += 1
                if token >= SPLIT:
                    sides, special = token & 3, (token >> 2) & 3
                else:
                    old = np.int64(token)
            if sides == 0:
                color = old
                if allowed[old]:
                    c, size = _middle(t)
                    if _near(c, radius + size, border, border_order, border_first, radius):
                        color = _vote(c, normal, old, radius, rows, colors, order, first, tally)
                        sides, special = _division(t, limit2)
                        if depth >= MAX_LEVEL:
                            sides = 0
                        if sides and size < radius / 2:
                            same = True
                            for k in range(3):
                                same &= _vote(t[k], normal, old, radius, rows, colors, order, first, tally) == color
                            if same:
                                sides = 0
                if sides == 0:
                    out.append(np.int16(color))
                    continue
                below = old
            out.append(np.int16(SPLIT | special << 2 | sides))
            children(sides, special, t, kids)
            for k in range(sides + 1):
                stack[top], virtual[top], level[top] = kids[k], below, depth + 1
                top += 1
        ends[i + 1] = len(out) - 1
    result = np.empty(len(out) - 1, np.int16)
    for i in range(1, len(out)):
        result[i - 1] = out[i]
    return result, ends


@njit(cache=True)
def patches(nb, states, leaf_state, link_first, link_to):
    """Label of the connected one-colour area of every node, and pairs (label, colour next to it)."""
    n = len(nb)
    total = n + len(leaf_state)
    label = np.full(total, -1, np.int64)
    queue = np.empty(total, np.int64)
    around = [(np.int64(-1), np.int64(-1))]
    count = 0
    for s in range(total):
        if label[s] >= 0 or (s < n and states[s] < 0):
            continue
        color = states[s] if s < n else leaf_state[s - n]
        label[s] = count
        queue[0] = s
        head, tail = 0, 1
        while head < tail:
            cur = queue[head]
            head += 1
            for j in range(3 + link_first[cur + 1] - link_first[cur]):
                if j < 3:
                    if cur >= n:
                        continue
                    o = np.int64(nb[cur, j])
                    if o < 0 or states[o] < 0:
                        continue
                else:
                    o = link_to[link_first[cur] + j - 3]
                other = states[o] if o < n else leaf_state[o - n]
                if other != color:
                    around.append((np.int64(count), np.int64(other)))
                elif label[o] < 0:
                    label[o] = count
                    queue[tail] = o
                    tail += 1
        count += 1
    pairs = np.empty((len(around) - 1, 2), np.int64)
    for i in range(1, len(around)):
        pairs[i - 1, 0], pairs[i - 1, 1] = around[i]
    return label, count, pairs


def smooth(paint, radius: float, allowed: np.ndarray):
    """Roots near a border with their new content, as (roots, tokens, ends)."""
    mesh = paint.mesh
    leaves = paint.leaves()
    link_first, link_to = paint.links()
    corners = np.ascontiguousarray(leaves.corners, np.float64).reshape(-1, 3, 3)
    border = border_points(
        mesh.neighbors, paint.states, mesh.triangles, mesh.vertices, leaves.state, corners, link_first, link_to,
        allowed, radius / 2,
    )
    if not len(border):
        return np.empty(0, np.int64), np.empty(0, np.int16), np.zeros(1, np.int64)
    border_order, border_first = _grid(border, radius)
    # Only triangles whose box comes near the border can matter.
    a, b, c = (mesh.vertices[mesh.triangles[:, i]] for i in range(3))
    size = np.sqrt(np.max([((p - mesh.centers) ** 2).sum(1) for p in (a, b, c)], axis=0))
    close = _mask(mesh.centers, size + 2 * radius, border, border_order, border_first, radius)
    whole = np.flatnonzero(close & (paint.states >= 0))
    part = np.flatnonzero(close[leaves.root]) if len(leaves.root) else np.empty(0, np.int64)
    surface = np.concatenate([mesh.vertices[mesh.triangles[whole]], corners[part]])
    state = np.concatenate([paint.states[whole], leaves.state[part]]).astype(np.int16)
    normals = np.concatenate([mesh.normals[whole], mesh.normals[leaves.root[part]]])
    rows, colors = samples(surface, state, normals, allowed, radius, border, border_order, border_first)
    order, first = _grid(rows[:, :3].copy(), radius)
    roots = np.flatnonzero(close)
    _, tree_of, tokens, offsets = paint.flat()
    out, ends = smooth_roots(
        roots, mesh.triangles, mesh.vertices, mesh.normals, paint.states, tree_of, tokens, offsets, allowed, radius,
        float(np.clip(radius / 5, 0.05, 0.12)), border, border_order, border_first, rows, colors, order, first,
    )
    return roots, out, ends


@njit(cache=True)
def _mask(centers, reach, border, order, first, size):
    out = np.zeros(len(centers), np.bool_)
    for i in range(len(centers)):
        out[i] = _near(centers[i], reach[i], border, order, first, size)
    return out
