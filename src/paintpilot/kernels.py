"""Compiled loops over triangles. No paint policy here, only geometry and token rewriting.

Split tree geometry, for a triangle whose corners are rotated to start at the special side
(a, b, c), with midpoints of its edges:
  1 side:  (a, b, bc) (bc, c, a)
  2 sides: (a, ab, ac) (ab, b, ac) (b, c, ac)
  3 sides: (a, ab, ca) (ab, b, bc) (bc, c, ca) (ab, bc, ca)
"""

from __future__ import annotations

import numpy as np
from numba import njit, prange

SPLIT = 256
SPHERE, CIRCLE, POLYGON = 0, 1, 2
UNIT = 1 << 20  # barycentric coordinates of split corners are exact multiples of 1 / UNIT


@njit(cache=True)
def children(sides, special, tri, out):
    """Corners of all children of ``tri`` (3, d) into ``out`` (4, 3, d)."""
    for k in range(tri.shape[1]):
        a, b, c = tri[special, k], tri[(special + 1) % 3, k], tri[(special + 2) % 3, k]
        if sides == 1:
            m = (b + c) / 2
            out[0, 0, k], out[0, 1, k], out[0, 2, k] = a, b, m
            out[1, 0, k], out[1, 1, k], out[1, 2, k] = m, c, a
        elif sides == 2:
            m, n = (a + b) / 2, (a + c) / 2
            out[0, 0, k], out[0, 1, k], out[0, 2, k] = a, m, n
            out[1, 0, k], out[1, 1, k], out[1, 2, k] = m, b, n
            out[2, 0, k], out[2, 1, k], out[2, 2, k] = b, c, n
        else:
            ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
            out[0, 0, k], out[0, 1, k], out[0, 2, k] = a, ab, ca
            out[1, 0, k], out[1, 1, k], out[1, 2, k] = ab, b, bc
            out[2, 0, k], out[2, 1, k], out[2, 2, k] = bc, c, ca
            out[3, 0, k], out[3, 1, k], out[3, 2, k] = ab, bc, ca


@njit(cache=True)
def leaf_geometry(tokens, offsets):
    """Leaves of all trees: tree index, state, token position, corners as (weight v1, weight v2)."""
    total = 0
    for t in tokens:
        total += t < SPLIT
    tree = np.empty(total, np.int32)
    state = np.empty(total, np.int16)
    where = np.empty(total, np.int64)
    bary = np.empty((total, 3, 2), np.float64)
    stack = np.empty((128, 3, 2), np.float64)
    kids = np.empty((4, 3, 2), np.float64)
    n = 0
    for i in range(len(offsets) - 1):
        stack[0] = np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]])
        top = 1
        for p in range(offsets[i], offsets[i + 1]):
            top -= 1
            t = tokens[p]
            if t < SPLIT:
                tree[n], state[n], where[n], bary[n] = i, t, p, stack[top]
                n += 1
            else:
                sides = t & 3
                children(sides, (t >> 2) & 3, stack[top].copy(), kids)
                for k in range(sides + 1):
                    stack[top] = kids[k]
                    top += 1
    return tree, state, where, bary


@njit(cache=True)
def edge_neighbors(order, key, owner, tris):
    """Pair half edges with the same key. ``order`` sorts ``key``; owner = 3 * triangle + edge."""
    nb = np.full((len(tris), 3), -1, np.int32)
    i, n = 0, len(order)
    while i < n:
        j = i + 1
        while j < n and key[order[j]] == key[order[i]]:
            j += 1
        for a in range(i, j):
            ha = owner[order[a]]
            if nb[ha // 3, ha % 3] >= 0:
                continue
            for strict in (True, False):
                for b in range(a + 1, j):
                    hb = owner[order[b]]
                    if nb[hb // 3, hb % 3] >= 0 or ha // 3 == hb // 3:
                        continue
                    opposite = tris[ha // 3, ha % 3] != tris[hb // 3, hb % 3]
                    if strict and not opposite:
                        continue
                    nb[ha // 3, ha % 3] = hb // 3
                    nb[hb // 3, hb % 3] = ha // 3
                    break
                if nb[ha // 3, ha % 3] >= 0:
                    break
        i = j
    return nb


# ---------------------------------------------------------------- rasteriser


@njit(cache=True)
def _raster_one(x0, y0, z0, x1, y1, z1, x2, y2, z2, ident, ids, depth):
    h, w = ids.shape
    area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
    if area == 0.0:
        return
    lo_x = max(int(np.ceil(min(x0, x1, x2) - 0.5)), 0)
    hi_x = min(int(np.floor(max(x0, x1, x2) - 0.5)), w - 1)
    lo_y = max(int(np.ceil(min(y0, y1, y2) - 0.5)), 0)
    hi_y = min(int(np.floor(max(y0, y1, y2) - 0.5)), h - 1)
    inv = 1.0 / area
    for y in range(lo_y, hi_y + 1):
        py = y + 0.5
        for x in range(lo_x, hi_x + 1):
            px = x + 0.5
            b = ((px - x0) * (y2 - y0) - (x2 - x0) * (py - y0)) * inv
            c = ((x1 - x0) * (py - y0) - (px - x0) * (y1 - y0)) * inv
            a = 1.0 - b - c
            if a < -1e-7 or b < -1e-7 or c < -1e-7:
                continue
            z = a * z0 + b * z1 + c * z2
            if z < depth[y, x]:
                depth[y, x] = z
                ids[y, x] = ident


@njit(cache=True)
def raster_indexed(screen, tris, skip, ids, depth):
    for i in range(len(tris)):
        if skip[i]:
            continue
        a, b, c = tris[i, 0], tris[i, 1], tris[i, 2]
        _raster_one(
            screen[a, 0], screen[a, 1], screen[a, 2], screen[b, 0], screen[b, 1], screen[b, 2],
            screen[c, 0], screen[c, 1], screen[c, 2], i, ids, depth,
        )


@njit(cache=True)
def raster_corners(corners, first_id, ids, depth):
    for i in range(len(corners)):
        t = corners[i]
        _raster_one(
            t[0, 0], t[0, 1], t[0, 2], t[1, 0], t[1, 1], t[1, 2], t[2, 0], t[2, 1], t[2, 2],
            first_id + i, ids, depth,
        )


@njit(cache=True, parallel=True)
def occlusion(depth, step, scale):
    """Darkening of creases: how much nearer the surroundings are, 0 (open) to 1."""
    h, w = depth.shape
    out = np.zeros((h, w), np.float32)
    for y in prange(h):
        for x in range(w):
            z = depth[y, x]
            if not np.isfinite(z):
                continue
            total = 0.0
            for r in (1, 3, 7):
                d = r * step
                for dx, dy in ((d, 0), (-d, 0), (0, d), (0, -d), (d, d), (-d, -d), (d, -d), (-d, d)):
                    xx, yy = x + dx, y + dy
                    if 0 <= xx < w and 0 <= yy < h and np.isfinite(depth[yy, xx]):
                        rise = (z - depth[yy, xx]) / (scale * d)
                        if rise > 0.35:
                            total += min(rise - 0.35, 1.0)
            out[y, x] = min(total / 14.0, 1.0)
    return out


# ---------------------------------------------------------------- fills


@njit(cache=True)
def smart_fill(seeds, nb, normals, areas, cos_limit, gap_area, centers, focus, max_distance):
    """Spread over original triangles while the angle to the current triangle stays small."""
    n = len(nb)
    selected = np.zeros(n, np.bool_)
    queued = np.zeros(n, np.bool_)
    queue = np.empty(n, np.int32)
    head = tail = 0
    limit2 = max_distance * max_distance
    for s in seeds:
        if not queued[s]:
            queued[s] = True
            queue[tail] = s
            tail += 1
    gaps = []
    while head < tail:
        cur = queue[head]
        head += 1
        selected[cur] = True
        for j in range(3):
            o = nb[cur, j]
            if o < 0 or queued[o]:
                continue
            if max_distance > 0:
                best = np.inf
                for f in range(len(focus)):
                    d2 = 0.0
                    for k in range(3):
                        d2 += (centers[o, k] - focus[f, k]) ** 2
                    best = min(best, d2)
                if best > limit2:
                    continue
            dot = normals[cur, 0] * normals[o, 0] + normals[cur, 1] * normals[o, 1] + normals[cur, 2] * normals[o, 2]
            if min(max(dot, 0.0), 1.0) >= cos_limit:
                queued[o] = True
                queue[tail] = o
                tail += 1
            elif areas[o] <= gap_area:
                gaps.append(o)
    seen = np.zeros(n, np.bool_)
    for start in gaps:
        if selected[start] or seen[start]:
            continue
        area = 0.0
        island = [start]
        seen[start] = True
        k = 0
        while k < len(island) and area <= gap_area:
            cur = island[k]
            k += 1
            area += areas[cur]
            for j in range(3):
                o = nb[cur, j]
                if o >= 0 and not selected[o] and not seen[o]:
                    seen[o] = True
                    island.append(o)
        if area <= gap_area:
            for t in island:
                selected[t] = True
        else:
            for t in island:
                seen[t] = False
    return selected


@njit(cache=True)
def split_links(leaf_tree, bary, roots, tree_of, nb, tris):
    """Neighbour pairs (node, node) that involve a leaf of a split triangle.

    Nodes 0..n-1 are original triangles, n + k is leaf k. Leaves touch when their edges overlap
    over a length, so different subdivision on both sides of an edge is handled.
    """
    n = len(nb)
    q = np.empty(bary.shape, np.int64)
    for i in range(len(bary)):
        for c in range(3):
            q[i, c, 0] = int(round(bary[i, c, 0] * UNIT))
            q[i, c, 1] = int(round(bary[i, c, 1] * UNIT))
    first = np.zeros(len(roots) + 1, np.int64)
    for t in leaf_tree:
        first[t + 1] += 1
    first = np.cumsum(first)
    pairs = []

    # inside one tree
    for r in range(len(roots)):
        for i in range(first[r], first[r + 1]):
            for j in range(i + 1, first[r + 1]):
                done = False
                for a in range(3):
                    ax, ay = q[i, a]
                    bx, by = q[i, (a + 1) % 3]
                    dx, dy = bx - ax, by - ay
                    for b in range(3):
                        cx, cy = q[j, b]
                        ex, ey = q[j, (b + 1) % 3]
                        if dx * (cy - ay) != dy * (cx - ax) or dx * (ey - ay) != dy * (ex - ax):
                            continue
                        t0 = dx * (cx - ax) + dy * (cy - ay)
                        t1 = dx * (ex - ax) + dy * (ey - ay)
                        if min(max(t0, t1), dx * dx + dy * dy) > max(min(t0, t1), 0):
                            pairs.append((n + i, n + j))
                            done = True
                            break
                    if done:
                        break

    # pieces of each tree along the three edges of its original triangle
    count = 3 * len(roots)
    side_first = np.zeros(count + 1, np.int64)
    piece_side, piece_leaf, piece_lo, piece_hi = [0], [0], [0], [0]
    for i in range(len(q)):
        for a in range(3):
            u0, v0 = q[i, a]
            u1, v1 = q[i, (a + 1) % 3]
            for e in range(3):
                if e == 0 and v0 == 0 and v1 == 0:
                    lo, hi = u0, u1
                elif e == 1 and u0 + v0 == UNIT and u1 + v1 == UNIT:
                    lo, hi = v0, v1
                elif e == 2 and u0 == 0 and u1 == 0:
                    lo, hi = UNIT - v0, UNIT - v1
                else:
                    continue
                piece_side.append(3 * leaf_tree[i] + e)
                piece_leaf.append(i)
                piece_lo.append(min(lo, hi))
                piece_hi.append(max(lo, hi))
    for k in range(1, len(piece_side)):
        side_first[piece_side[k] + 1] += 1
    side_first = np.cumsum(side_first)
    fill = side_first.copy()
    slot = np.empty(len(piece_side), np.int64)
    for k in range(1, len(piece_side)):
        slot[fill[piece_side[k]]] = k
        fill[piece_side[k]] += 1

    for r in range(len(roots)):
        root = roots[r]
        for e in range(3):
            other = nb[root, e]
            if other < 0:
                continue
            o = tree_of[other]
            if o < 0:
                for s in range(side_first[3 * r + e], side_first[3 * r + e + 1]):
                    pairs.append((n + piece_leaf[slot[s]], np.int64(other)))
                continue
            if o < r:
                continue
            f = 0
            for k in range(3):
                if nb[other, k] == root:
                    f = k
            same_way = tris[root, e] == tris[other, f]
            for s in range(side_first[3 * r + e], side_first[3 * r + e + 1]):
                ks = slot[s]
                lo, hi = piece_lo[ks], piece_hi[ks]
                if not same_way:
                    lo, hi = UNIT - hi, UNIT - lo
                for t in range(side_first[3 * o + f], side_first[3 * o + f + 1]):
                    kt = slot[t]
                    if min(hi, piece_hi[kt]) > max(lo, piece_lo[kt]):
                        pairs.append((n + piece_leaf[ks], n + piece_leaf[kt]))
    out = np.empty((len(pairs), 2), np.int64)
    for i in range(len(pairs)):
        out[i, 0], out[i, 1] = pairs[i]
    return out


@njit(cache=True)
def bucket_fill(seed, nb, states, leaf_state, leaf_root, normals, link_first, link_to, cos_limit):
    """Spread over leaves (split or whole) that have the state of the seed."""
    n = len(nb)
    selected = np.zeros(n + len(leaf_state), np.bool_)
    want = states[seed] if seed < n else leaf_state[seed - n]
    stack = [seed]
    selected[seed] = True
    while stack:
        cur = stack.pop()
        root = cur if cur < n else leaf_root[cur - n]
        extra = link_first[cur + 1] - link_first[cur]
        for j in range(3 + extra):
            if j < 3:
                if cur >= n:
                    continue
                o = np.int64(nb[cur, j])
                if o < 0 or states[o] < 0:
                    continue
            else:
                o = link_to[link_first[cur] + j - 3]
            if selected[o]:
                continue
            if (states[o] if o < n else leaf_state[o - n]) != want:
                continue
            other = o if o < n else leaf_root[o - n]
            dot = 0.0
            for k in range(3):
                dot += normals[root, k] * normals[other, k]
            if other == root or min(max(dot, 0.0), 1.0) >= cos_limit:
                selected[o] = True
                stack.append(o)
    return selected


@njit(cache=True)
def islands(nb, states, leaf_state, areas, leaf_area, link_first, link_to, color, max_area):
    """Nodes of other colours in connected areas up to max_area that only border on ``color``."""
    n = len(nb)
    total = n + len(leaf_state)
    selected = np.zeros(total, np.bool_)
    seen = np.zeros(total, np.bool_)
    queue = np.empty(total, np.int64)
    for s in range(total):
        if seen[s] or (s < n and (states[s] < 0 or states[s] == color)) or (s >= n and leaf_state[s - n] == color):
            continue
        seen[s] = True
        queue[0] = s
        head, tail, area, borders = 0, 1, 0.0, False
        while head < tail:
            cur = queue[head]
            head += 1
            area += areas[cur] if cur < n else leaf_area[cur - n]
            for j in range(3 + link_first[cur + 1] - link_first[cur]):
                if j < 3:
                    if cur >= n:
                        continue
                    o = np.int64(nb[cur, j])
                    if o < 0 or states[o] < 0:
                        continue
                else:
                    o = link_to[link_first[cur] + j - 3]
                if (states[o] if o < n else leaf_state[o - n]) == color:
                    borders = True
                elif not seen[o]:
                    seen[o] = True
                    queue[tail] = o
                    tail += 1
        if borders and area <= max_area:
            for k in range(tail):
                selected[queue[k]] = True
    return selected


@njit(cache=True)
def components(nb, normals, cos_limit):
    """Label of the smart fill region of every triangle (the fill rule is symmetric)."""
    label = np.full(len(nb), -1, np.int32)
    queue = np.empty(len(nb), np.int32)
    count = 0
    for s in range(len(nb)):
        if label[s] >= 0:
            continue
        label[s] = count
        queue[0] = s
        head, tail = 0, 1
        while head < tail:
            cur = queue[head]
            head += 1
            for j in range(3):
                o = nb[cur, j]
                if o < 0 or label[o] >= 0:
                    continue
                dot = 0.0
                for k in range(3):
                    dot += normals[cur, k] * normals[o, k]
                if dot >= cos_limit:
                    label[o] = count
                    queue[tail] = o
                    tail += 1
        count += 1
    return label


# ---------------------------------------------------------------- cursors


@njit(cache=True)
def _segment_distance2(p, a, b, dims):
    ab = ap = 0.0
    for k in range(dims):
        ab += (b[k] - a[k]) ** 2
        ap += (p[k] - a[k]) * (b[k] - a[k])
    t = 0.0 if ab == 0 else min(max(ap / ab, 0.0), 1.0)
    d = 0.0
    for k in range(dims):
        d += (a[k] + t * (b[k] - a[k]) - p[k]) ** 2
    return d


@njit(cache=True)
def _in_triangle_2d(px, py, t):
    s0 = (t[1, 0] - t[0, 0]) * (py - t[0, 1]) - (t[1, 1] - t[0, 1]) * (px - t[0, 0])
    s1 = (t[2, 0] - t[1, 0]) * (py - t[1, 1]) - (t[2, 1] - t[1, 1]) * (px - t[1, 0])
    s2 = (t[0, 0] - t[2, 0]) * (py - t[2, 1]) - (t[0, 1] - t[2, 1]) * (px - t[2, 0])
    return (s0 >= 0 and s1 >= 0 and s2 >= 0) or (s0 <= 0 and s1 <= 0 and s2 <= 0)


@njit(cache=True)
def _distance2(p, t, dims):
    """Squared distance of a point to a triangle, in the plane (dims 2) or in space (dims 3)."""
    if dims == 2:
        if _in_triangle_2d(p[0], p[1], t):
            return 0.0
    else:
        u, v = t[1] - t[0], t[2] - t[0]
        nx = u[1] * v[2] - u[2] * v[1]
        ny = u[2] * v[0] - u[0] * v[2]
        nz = u[0] * v[1] - u[1] * v[0]
        nn = nx * nx + ny * ny + nz * nz
        if nn > 0:
            w = p - t[0]
            b = ((w[1] * v[2] - w[2] * v[1]) * nx + (w[2] * v[0] - w[0] * v[2]) * ny + (w[0] * v[1] - w[1] * v[0]) * nz) / nn
            c = ((u[1] * w[2] - u[2] * w[1]) * nx + (u[2] * w[0] - u[0] * w[2]) * ny + (u[0] * w[1] - u[1] * w[0]) * nz) / nn
            if b >= 0 and c >= 0 and b + c <= 1:
                h = w[0] * nx + w[1] * ny + w[2] * nz
                return h * h / nn
    return min(
        _segment_distance2(p, t[0], t[1], dims),
        _segment_distance2(p, t[1], t[2], dims),
        _segment_distance2(p, t[2], t[0], dims),
    )


@njit(cache=True)
def _in_polygon(x, y, poly):
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        if (poly[i, 1] > y) != (poly[j, 1] > y):
            if x < (poly[j, 0] - poly[i, 0]) * (y - poly[i, 1]) / (poly[j, 1] - poly[i, 1]) + poly[i, 0]:
                inside = not inside
        j = i
    return inside


@njit(cache=True)
def _cross(ax, ay, bx, by, cx, cy):
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


@njit(cache=True)
def _outline_crosses(t, poly):
    lo_x, hi_x = min(t[0, 0], t[1, 0], t[2, 0]), max(t[0, 0], t[1, 0], t[2, 0])
    lo_y, hi_y = min(t[0, 1], t[1, 1], t[2, 1]), max(t[0, 1], t[1, 1], t[2, 1])
    j = len(poly) - 1
    for i in range(len(poly)):
        ax, ay, bx, by = poly[j, 0], poly[j, 1], poly[i, 0], poly[i, 1]
        j = i
        if max(ax, bx) < lo_x or min(ax, bx) > hi_x or max(ay, by) < lo_y or min(ay, by) > hi_y:
            continue
        if _in_triangle_2d(ax, ay, t):
            return True
        for k in range(3):
            cx, cy, dx, dy = t[k, 0], t[k, 1], t[(k + 1) % 3, 0], t[(k + 1) % 3, 1]
            if (_cross(ax, ay, bx, by, cx, cy) > 0) != (_cross(ax, ay, bx, by, dx, dy) > 0) and (
                _cross(cx, cy, dx, dy, ax, ay) > 0
            ) != (_cross(cx, cy, dx, dy, bx, by) > 0):
                return True
    return False


@njit(cache=True)
def cover(kind, center, radius2, poly, t):
    """How a cursor covers a triangle: 0 not, 1 partly, 2 completely."""
    if kind == POLYGON:
        if _outline_crosses(t, poly):
            return 1
        # Not crossed: all in or all out. The centre decides, a corner may lie on the outline.
        x, y = (t[0, 0] + t[1, 0] + t[2, 0]) / 3, (t[0, 1] + t[1, 1] + t[2, 1]) / 3
        return 2 if _in_polygon(x, y, poly) else 0
    dims = 3 if kind == SPHERE else 2
    inside = 0
    for i in range(3):
        d = 0.0
        for k in range(dims):
            d += (t[i, k] - center[k]) ** 2
        inside += d <= radius2
    if inside == 3:
        return 2
    if inside:
        return 1
    return 1 if _distance2(center, t, dims) <= radius2 else 0


@njit(cache=True)
def _point_inside(kind, center, radius2, poly, x, y, z):
    if kind == POLYGON:
        return _in_polygon(x, y, poly)
    d = (x - center[0]) ** 2 + (y - center[1]) ** 2
    if kind == SPHERE:
        d += (z - center[2]) ** 2
    return d <= radius2


@njit(cache=True)
def touched_by_cursor(seed, nb, points, tris, facing, kind, center, radius2, poly):
    """Connected triangles under the cursor, starting at the hit triangle."""
    seen = {np.int64(seed)}
    todo = [np.int64(seed)]
    out = []
    t = np.empty((3, 3), np.float64)
    while todo:
        cur = todo.pop()
        for i in range(3):
            t[i] = points[tris[cur, i]]
        if cover(kind, center, radius2, poly, t) == 0:
            continue
        out.append(cur)
        for j in range(3):
            o = np.int64(nb[cur, j])
            if o >= 0 and o not in seen and (kind == SPHERE or facing[o]):
                seen.add(o)
                todo.append(o)
    return np.array(out, np.int64) if out else np.empty(0, np.int64)


@njit(cache=True)
def visible_in_box(points, tris, normals, forward, depth, scale, box):
    """Triangles in a screen box that can be seen. ``points`` and ``box`` are in buffer pixels."""
    h, w = depth.shape
    out = []
    for i in range(len(tris)):
        slope = -(normals[i, 0] * forward[0] + normals[i, 1] * forward[1] + normals[i, 2] * forward[2])
        if slope <= 0.02:
            continue
        a, b, c = points[tris[i, 0]], points[tris[i, 1]], points[tris[i, 2]]
        if (max(a[0], b[0], c[0]) < box[0] or min(a[0], b[0], c[0]) > box[2]
                or max(a[1], b[1], c[1]) < box[1] or min(a[1], b[1], c[1]) > box[3]):
            continue
        tolerance = 1.5 / scale / max(slope, 0.2)
        found = False
        for s in range(4):
            wa, wb = (1 / 3, 1 / 3) if s == 0 else ((0.8, 0.1) if s == 1 else ((0.1, 0.8) if s == 2 else (0.1, 0.1)))
            p = a * wa + b * wb + c * (1 - wa - wb)
            x, y = int(p[0]), int(p[1])
            for yy in range(max(y - 1, 0), min(y + 2, h)):
                for xx in range(max(x - 1, 0), min(x + 2, w)):
                    if abs(depth[yy, xx] - p[2]) <= tolerance:
                        found = True
            if found:
                break
        if found:
            out.append(i)
    return np.array(out, np.int64) if out else np.empty(0, np.int64)


@njit(cache=True)
def covered(roots, points, tris, kind, center, radius2, poly):
    """The triangles of ``roots`` that a cursor touches."""
    keep = np.zeros(len(roots), np.bool_)
    t = np.empty((3, 3), np.float64)
    for i in range(len(roots)):
        for c in range(3):
            t[c] = points[tris[roots[i], c]]
        keep[i] = cover(kind, center, radius2, poly, t) > 0
    return roots[keep]


@njit(cache=True)
def pocket(start, nb, visible, centers, limit):
    """Hidden triangles connected to ``start`` through hidden surface, up to a path length."""
    n = len(nb)
    best = np.full(n, np.inf)
    waiting = np.zeros(n, np.bool_)
    queue = []
    for s in start:
        best[s] = 0.0
        waiting[s] = True
        queue.append(np.int64(s))
    out = []
    head = 0
    while head < len(queue):
        cur = queue[head]
        head += 1
        waiting[cur] = False
        for j in range(3):
            o = np.int64(nb[cur, j])
            if o < 0 or visible[o]:
                continue
            step = 0.0
            for k in range(3):
                step += (centers[cur, k] - centers[o, k]) ** 2
            length = best[cur] + np.sqrt(step)
            if length > limit or length >= best[o]:
                continue
            if best[o] == np.inf:
                out.append(o)
            best[o] = length
            if not waiting[o]:
                waiting[o] = True
                queue.append(o)
    return np.array(out, np.int64) if out else np.empty(0, np.int64)


# ---------------------------------------------------------------- token rewriting


@njit(cache=True)
def _skip(tokens, pos):
    need = 1
    while need:
        t = tokens[pos]
        need += (t & 3) if t >= SPLIT else -1
        pos += 1
    return pos


@njit(cache=True)
def _repaint(tokens, pos, old, out, end, new, over):
    """Copy a subtree (or the leaf ``old`` when pos < 0) with paintable leaves set to new."""
    if pos < 0:
        out[end] = new if over[old] else old
        return pos, end + 1
    stop = _skip(tokens, pos)
    start = end
    uniform = True
    for p in range(pos, stop):
        t = tokens[p]
        out[end] = t if t >= SPLIT or not over[t] else new
        uniform &= t >= SPLIT or out[end] == new
        end += 1
    if uniform:
        out[start] = new
        end = start + 1
    return stop, end


@njit("Tuple((i8,i8))(i2[::1],i8,i8,f8[:,::1],i8,i2[::1],i8,i8,f8[::1],f8,f8[:,::1],f8,i8,b1[::1])", cache=True)
def _paint(tokens, pos, old, tri, level, out, end, kind, center, radius2, poly, limit2, new, over):
    """Rewrite one node. pos is its place in ``tokens``, or -1 for a virtual leaf ``old``."""
    if end + 64 > len(out):
        raise MemoryError("too many split triangles in one operation")
    if pos >= 0 and tokens[pos] < SPLIT:
        old = np.int64(tokens[pos])
    leaf = pos < 0 or tokens[pos] < SPLIT
    how = cover(kind, center, radius2, poly, tri)
    if how == 0 or (leaf and (old == new or not over[old])):
        if pos < 0:
            out[end] = old
            return pos, end + 1
        stop = _skip(tokens, pos)
        for p in range(pos, stop):
            out[end] = tokens[p]
            end += 1
        return stop, end
    if how == 2:
        return _repaint(tokens, pos, old, out, end, new, over)

    if leaf:
        sides, special, keep = 0, 0, 0
        for i in range(3):  # side i lies opposite corner i
            d = 0.0
            for k in range(3):
                d += (tri[(i + 1) % 3, k] - tri[(i + 2) % 3, k]) ** 2
            if d > limit2:
                sides += 1
                special = i
            else:
                keep = i
        if sides == 0 or level >= 14:
            x = (tri[0, 0] + tri[1, 0] + tri[2, 0]) / 3
            y = (tri[0, 1] + tri[1, 1] + tri[2, 1]) / 3
            z = (tri[0, 2] + tri[1, 2] + tri[2, 2]) / 3
            out[end] = new if _point_inside(kind, center, radius2, poly, x, y, z) else old
            return (pos + 1 if pos >= 0 else pos), end + 1
        special = keep if sides == 2 else (0 if sides == 3 else special)
        token = SPLIT | special << 2 | sides
    else:
        token = np.int64(tokens[pos])
        sides, special = token & 3, (token >> 2) & 3

    kids = np.empty((4, 3, 3), np.float64)
    children(sides, special, tri, kids)
    start = end
    out[end] = token
    end += 1
    cursor = np.int64(-1) if leaf else pos + 1
    for k in range(sides, -1, -1):
        cursor, end = _paint(tokens, cursor, old, kids[k].copy(), level + 1, out, end,
                             kind, center, radius2, poly, limit2, new, over)
    if end - start == sides + 2:  # all children are leaves
        same = True
        for p in range(start + 2, end):
            same &= out[p] == out[start + 1]
        if same:
            out[start] = out[start + 1]
            end = start + 1
    if leaf:
        cursor = pos + 1 if pos >= 0 else pos
    return cursor, end


@njit(cache=True)
def paint_roots(roots, points, tris, states, tree_of, tokens, offsets, kind, center, radius2, poly, limit, new, over):
    """Apply a cursor to original triangles. Returns tokens and offsets per root."""
    room = 1 << 16
    out = np.empty(room, np.int16)
    ends = np.zeros(len(roots) + 1, np.int64)
    scratch = np.empty(1 << 20, np.int16)
    tri = np.empty((3, 3), np.float64)
    total = 0
    for i in range(len(roots)):
        r = roots[i]
        for c in range(3):
            tri[c] = points[tris[r, c]]
        t = tree_of[r]
        pos = np.int64(-1) if t < 0 else np.int64(offsets[t])
        old = np.int64(0) if t >= 0 else np.int64(states[r])
        _, n = _paint(tokens, pos, old, tri, 0, scratch, 0, kind, center, radius2, poly, limit * limit, new, over)
        while total + n > room:
            room *= 2
            bigger = np.empty(room, np.int16)
            bigger[:total] = out[:total]
            out = bigger
        out[total : total + n] = scratch[:n]
        total += n
        ends[i + 1] = total
    return out[:total], ends


@njit(cache=True)
def collapse(tokens):
    """Merge split nodes whose children all have the same state."""
    n = len(tokens)
    out = np.empty(n, np.int16)
    starts = np.empty(n + 1, np.int64)
    left = np.empty(n + 1, np.int64)
    depth = end = 0
    for t in tokens:
        out[end] = t
        if t >= SPLIT:
            starts[depth], left[depth] = end, (t & 3) + 1
            depth += 1
            end += 1
            continue
        end += 1
        while depth:
            left[depth - 1] -= 1
            if left[depth - 1]:
                break
            depth -= 1
            s = starts[depth]
            sides = out[s] & 3
            if end - s == sides + 2:
                same = True
                for p in range(s + 2, end):
                    same &= out[p] == out[s + 1]
                if same:
                    out[s] = out[s + 1]
                    end = s + 1
    return out[:end].copy()
