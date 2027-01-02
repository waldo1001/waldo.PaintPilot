"""Find the parts a model is built from: beads, ropes, straps, feathers.

A part bulges outwards and ends in an inward groove. So: measure how hollow the surface is, let regions
grow from the bulges until they meet in the grooves (a watershed), then join neighbours again as long
as the groove between them is shallow. A low ``groove`` keeps small parts apart, a high one gives whole objects.
"""

from __future__ import annotations

import heapq

import numpy as np
from numba import njit, prange

NECK = 0.3
SMALLEST = 4  # triangles of average size; smaller regions always join a neighbour. Not in mm2: a small print has the same parts


@njit(cache=True, parallel=True)
def hollow(points, tris, nb, normals, areas, centers, rounds):
    """Hollowness per triangle in 1/mm (positive in grooves, negative on bulges), averaged over some rings."""
    n = len(nb)
    bend = np.zeros(n)
    size = areas.copy()
    for t in prange(n):
        total = 0.0
        for j in range(3):
            o = nb[t, j]
            if o < 0:
                continue
            a, b = tris[t, j], tris[t, (j + 1) % 3]
            length = dot = side = 0.0
            for k in range(3):
                length += (points[a, k] - points[b, k]) ** 2
                dot += normals[t, k] * normals[o, k]
                side += (centers[o, k] - centers[t, k]) * normals[t, k]
            angle = np.arccos(min(max(dot, -1.0), 1.0))
            total += 0.5 * np.sqrt(length) * (angle if side > 0 else -angle)
        bend[t] = total
    for _ in range(rounds):
        b2 = np.empty(n)
        s2 = np.empty(n)
        for t in prange(n):
            b, s = bend[t], size[t]
            for j in range(3):
                o = nb[t, j]
                if o >= 0:
                    b += bend[o]
                    s += size[o]
            b2[t] = b / 4
            s2[t] = s / 4
        bend, size = b2, s2
    return bend / np.maximum(size, 1e-9)


@njit(cache=True)
def watershed(nb, height, order):
    """Label every triangle with the bulge it belongs to: flood from low to high."""
    label = np.full(len(nb), -1, np.int32)
    count = 0
    for t in order:
        best, low = -1, np.inf
        for j in range(3):
            o = nb[t, j]
            if o >= 0 and label[o] >= 0 and height[o] < low:
                low = height[o]
                best = label[o]
        if best < 0:
            best = count
            count += 1
        label[t] = best
    return label, count


@njit(cache=True)
def borders(nb, tris, points, height, label):
    """Per edge between two regions: both labels, length and length times groove depth."""
    n = 0
    for t in range(len(nb)):
        for j in range(3):
            o = nb[t, j]
            n += o > t and label[o] != label[t]
    a = np.empty(n, np.int64)
    b = np.empty(n, np.int64)
    length = np.empty(n)
    depth = np.empty(n)
    k = 0
    for t in range(len(nb)):
        for j in range(3):
            o = nb[t, j]
            if o > t and label[o] != label[t]:
                p, q = tris[t, j], tris[t, (j + 1) % 3]
                d = 0.0
                for i in range(3):
                    d += (points[p, i] - points[q, i]) ** 2
                a[k], b[k] = min(label[t], label[o]), max(label[t], label[o])
                length[k] = np.sqrt(d)
                depth[k] = length[k] * max(height[t], height[o])
                k += 1
    return a, b, length, depth


class Parts:
    """The whole joining order, so that any ``groove`` can be asked for afterwards."""

    def __init__(self, mesh, rounds: tuple[int, int] = (3, 8)) -> None:
        # Times the usual triangle size, so that the scale and the fineness of the mesh matter less.
        usual = np.sqrt(2 * mesh.areas.sum() / len(mesh.areas))
        # Two scales: the narrow one keeps a thread apart from the bead it ends in, the wide one ignores texture.
        self.height = usual * np.maximum(*(
            hollow(mesh.vertices, mesh.triangles, mesh.neighbors, mesh.normals, mesh.areas, mesh.centers, r) for r in rounds
        ))
        self.base, count = watershed(mesh.neighbors, self.height, np.argsort(self.height, kind="stable"))
        a, b, length, depth = borders(mesh.neighbors, mesh.triangles, mesh.vertices, self.height, self.base)
        key, back = np.unique(a * count + b, return_inverse=True)
        length = np.bincount(back, weights=length, minlength=len(key))
        depth = np.bincount(back, weights=depth, minlength=len(key))
        size = np.bincount(self.base, weights=mesh.areas, minlength=count)
        self.count = count
        self.joins = self._join(key // count, key % count, length, depth, size, SMALLEST * mesh.areas.mean())

    @staticmethod
    def _join(a, b, length, depth, size, smallest):
        """Join the pair with the shallowest groove, again and again. Returns (depth, kept, joined) rows."""
        near: list[dict | None] = [{} for _ in size]
        size = size.tolist()
        heap = []

        def cost(i, j, l, d):
            small = min(size[i], size[j])
            # Tiny regions are noise: they join first, over their longest border.
            if small < smallest:
                return -1e3 - l
            # A narrow neck between two bodies counts for more than a long shallow fold.
            return d / l * (np.sqrt(4 * np.pi * small) / l) ** NECK if d > 0 else d / l

        for i, j, l, d in zip(a.tolist(), b.tolist(), length.tolist(), depth.tolist()):
            l = max(l, 1e-9)
            # The third value is the region named first in an entry of this pair that is on the heap with its current cost.
            near[i][j] = near[j][i] = (l, d, i)
            heap.append((cost(i, j, l, d), i, j, l))
        heapq.heapify(heap)
        rows = []
        level = -np.inf
        while heap:
            c, i, j, l = heapq.heappop(heap)
            if near[i] is None or near[j] is None or near[i].get(j, (None,))[0] != l or c != cost(i, j, *near[i][j][:2]):
                continue
            if len(near[i]) < len(near[j]):
                i, j = j, i
            level = max(level, c)
            rows.append((level, i, j))
            before = size[i]
            size[i] += size[j]
            del near[i][j]
            gone = near[j]
            for k, (l2, d2, _) in gone.items():
                if k == i:
                    continue
                l1, d1, _ = near[i].get(k, (0.0, 0.0, i))
                near[i][k] = near[k][i] = (l1 + l2, d1 + d2, i)
                del near[k][j]
            near[j] = None
            for k, (l1, d1, first) in near[i].items():
                # Nothing to push when the border is as it was, the smaller of the two sizes too (so the cost is the same),
                # and the entry on the heap does not come after the new one: at equal cost the two numbers decide.
                # Without this a large flat face takes minutes: it has hundreds of neighbours and grows again and again.
                if k not in gone and size[k] <= before and first <= i:
                    continue
                near[i][k] = near[k][i] = (l1, d1, i)
                heapq.heappush(heap, (cost(i, k, l1, d1), i, k, l1))
        return rows

    def labels(self, groove: float) -> np.ndarray:
        """Part number per triangle; grooves shallower than ``groove`` do not count."""
        parent = np.arange(self.count)
        for level, kept, joined in self.joins:
            if level > groove:
                break
            parent[joined] = kept
        while True:
            up = parent[parent]
            if (up == parent).all():
                break
            parent = up
        return np.unique(parent[self.base], return_inverse=True)[1].astype(np.int32)
