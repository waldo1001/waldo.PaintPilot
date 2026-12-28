"""Places that a painting job probably left unfinished, found by comparing the paint before and after it.

Two kinds of small one-colour areas are suspicious, both at the edge of what the job painted:
"missed": it still has a colour that the job replaced right beside it. "stray": the job painted it, but it lies loose
in another colour and is not a thing of its own.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numba import njit
from scipy.spatial import cKDTree

from . import smooth

NEAR = 1.5  # mm


@dataclass
class Place:
    kind: str  # missed or stray
    color: int
    beside: int  # the colour it probably should have
    area: float
    nodes: np.ndarray  # triangles, then leaves of split triangles
    roots: np.ndarray  # triangles
    centers: np.ndarray
    areas: np.ndarray
    thing: bool  # fills a part of the shape, so it may well be wanted


def _spread(old_states, old_leaves, roots_now, centers_now, n):
    """The colour every present node had before. For split triangles: of the old leaf nearest by."""
    out = np.where(roots_now >= 0, old_states[roots_now], 0).astype(np.int64)
    split = np.flatnonzero(out < 0)
    if len(split):
        order = np.argsort(old_leaves.root, kind="stable")
        first = np.searchsorted(old_leaves.root[order], roots_now[split], "left")
        last = np.searchsorted(old_leaves.root[order], roots_now[split], "right")
        middle = old_leaves.corners.reshape(-1, 3, 3).mean(1)
        for i, a, b in zip(split, first, last):
            mine = order[a:b]
            out[i] = old_leaves.state[mine[np.argmin(((middle[mine] - centers_now[i]) ** 2).sum(1))]]
    return out


def _sliver(centers, areas, usual: float) -> int:
    """2: much smaller than its kind. 1: long and narrow, or frayed. Neither is a shape somebody paints on purpose, but
    a thing that is half hidden can look like the second. 0: a normal shape."""
    size = areas.sum()
    if size < 0.25 * usual:
        return 2
    off = centers - (centers * areas[:, None]).sum(0) / size
    wide = np.sqrt(np.maximum(np.linalg.eigvalsh((off * areas[:, None]).T @ off / size), 1e-9))
    return int(wide[1] < 0.3 * wide[2] or size < 0.5 * 4 * np.pi * wide[1] * wide[2])


def find(session, old_states, old_leaves, max_area: float = 25.0, min_area: float = 0.02) -> list[Place]:
    """Suspicious places since the older paint, largest first."""
    mesh, paint = session.mesh, session.paint
    leaves, n = paint.leaves(), len(mesh.triangles)
    label, count, pairs = smooth.patches(mesh.neighbors, paint.states, leaves.state, *paint.links())
    root = np.concatenate([np.arange(n), leaves.root])
    state = np.concatenate([paint.states, leaves.state]).astype(np.int64)
    area = np.concatenate([mesh.areas, leaves.area])
    center = np.concatenate([mesh.centers, leaves.corners.reshape(-1, 3, 3).mean(1)])
    used = np.flatnonzero(label >= 0)
    was = np.full(len(root), -1, np.int64)
    was[used] = _spread(old_states, old_leaves, root[used], center[used], n)
    changed = (was != state) & (label >= 0)
    if not changed.any():
        return []
    lab, a = label[used], area[used]
    size = np.bincount(lab, weights=a, minlength=count)
    color = np.zeros(count, np.int64)
    color[lab] = state[used]
    share = np.bincount(lab, weights=a * changed[used], minlength=count) / np.maximum(size, 1e-12)
    small = (size <= max_area) & (size >= min_area)
    small[lab[session._streaked()[root[used]]]] = False
    small &= np.bincount(lab, weights=(a * session._sight()[root[used]]), minlength=count) > 0.05 * size  # nobody sees it

    # The colour around every small patch, by length of the border.
    pairs = pairs[small[pairs[:, 0]]]  # patch, colour next to it
    both, times = np.unique(pairs[:, 0] * 256 + pairs[:, 1], return_counts=True)
    around = np.full(count, -1, np.int64)
    order = np.argsort(times, kind="stable")
    around[both[order] // 256] = both[order] % 256

    # A patch that fills a part is probably a thing of its own.
    fills = np.zeros(count)
    for detail in ("fine", "raised"):
        parts = session._parts(detail)
        whole = np.bincount(parts, weights=mesh.areas)
        mine = np.flatnonzero(small[lab] & (parts[root[used]] > 0))
        held, back = np.unique(lab[mine] * len(whole) + parts[root[used]][mine], return_inverse=True)
        part = np.bincount(back, weights=a[mine]) / np.maximum(whole[held % len(whole)], 1e-12)
        np.maximum.at(fills, held // len(whole), part)

    order = np.argsort(lab, kind="stable")
    first = np.searchsorted(lab[order], np.arange(count + 1))
    trees: dict[int, tuple] = {}
    # How large the small patches of a colour usually are: suckers and barnacles come in numbers.
    usual = {int(c): float(np.median(size[small & (color == c) & (share > 0.7) & (size >= 0.1)])) for c in np.unique(color[small & (share > 0.7) & (size >= 0.1)])}
    out, sure = [], {}
    for k in np.flatnonzero(small & (around >= 0)):
        mine = used[order[first[k] : first[k + 1]]]
        c = int(color[k])
        if share[k] < 0.3:
            # Was the same colour painted over right beside it?
            if c not in trees:
                near = np.flatnonzero(changed & (was == c))
                trees[c] = (cKDTree(center[near]), near) if len(near) else None
            if trees[c] is None:
                continue
            tree, near = trees[c]
            close = near[np.unique(np.concatenate(tree.query_ball_point(center[mine], NEAR)).astype(np.int64))]
            if area[close].sum() < max(0.1, 0.3 * size[k]):
                continue
            kind, beside = "missed", int(np.bincount(state[close], weights=area[close]).argmax())
        elif share[k] > 0.7 and fills[k] < 0.5 and size[k] >= 0.1 and (sliver := _sliver(center[mine], area[mine], usual.get(c, 0.0))):
            sure[len(out)] = sliver
            kind, beside = "stray", int(around[k])
        else:
            continue
        out.append(Place(kind, c, beside, float(size[k]), mine, root[mine], center[mine], area[mine], fills[k] >= 0.5))
    order = sorted(range(len(out)), key=lambda i: (out[i].thing, -sure.get(i, 3), -out[i].area))  # the surest first
    return [out[i] for i in order]


@njit(cache=True)
def _border(nb, states, leaf_state, link_first, link_to):
    """Nodes that touch another colour."""
    n = len(nb)
    out = np.zeros(n + len(leaf_state), np.bool_)
    for i in range(len(out)):
        if i < n and states[i] < 0:
            continue
        color = states[i] if i < n else leaf_state[i - n]
        for j in range(3 + link_first[i + 1] - link_first[i]):
            if j < 3:
                if i >= n:
                    continue
                o = np.int64(nb[i, j])
                if o < 0 or states[o] < 0:
                    continue
            else:
                o = link_to[link_first[i] + j - 3]
            if (states[o] if o < n else leaf_state[o - n]) != color:
                out[i] = True
                break
    return out


def thin(session, width: float = 0.45, max_area: float = 10.0) -> list[Place]:
    """Loose painted details that are nowhere as wide as ``width`` mm: the nozzle cannot lay them down."""
    mesh, paint = session.mesh, session.paint
    leaves, n = paint.leaves(), len(mesh.triangles)
    links = paint.links()
    label, count, pairs = smooth.patches(mesh.neighbors, paint.states, leaves.state, *links)
    root = np.concatenate([np.arange(n), leaves.root])
    state = np.concatenate([paint.states, leaves.state]).astype(np.int64)
    area = np.concatenate([mesh.areas, leaves.area])
    center = np.concatenate([mesh.centers, leaves.corners.reshape(-1, 3, 3).mean(1)])
    used = np.flatnonzero(label >= 0)
    lab = label[used]
    size = np.bincount(lab, weights=area[used], minlength=count)
    color = np.zeros(count, np.int64)
    color[lab] = state[used]
    small = (size <= max_area) & (np.bincount(lab, weights=area[used] * session._sight()[root[used]], minlength=count) > 0.05 * size)
    small[lab[session._streaked()[root[used]]]] = False
    keep = small[pairs[:, 0]]
    both, times = np.unique(pairs[keep, 0] * 256 + pairs[keep, 1], return_counts=True)
    around = np.full(count, -1, np.int64)
    order = np.argsort(times, kind="stable")
    around[both[order] // 256] = both[order] % 256
    mine = used[small[lab]]
    border = np.flatnonzero(_border(mesh.neighbors, paint.states, leaves.state, *links))
    reach = np.zeros(count)
    for c in np.unique(state[mine]):
        other = border[state[border] != c]
        if len(other):
            nodes = mine[state[mine] == c]
            far, _ = cKDTree(center[other]).query(center[nodes])
            # From the middle of a triangle to the middle of the next one: take half of that next one off.
            np.maximum.at(reach, label[nodes], far)
    order = used[np.argsort(lab, kind="stable")]
    first = np.searchsorted(np.sort(lab), np.arange(count + 1))
    out = []
    for k in np.flatnonzero(small & (around >= 0) & (reach > 0)):
        nodes = order[first[k] : first[k + 1]]
        half = float(reach[k]) - 0.35 * float(np.sqrt(np.median(area[nodes])))
        if 2 * half < width:
            out.append(Place("thin", int(color[k]), int(around[k]), float(size[k]), nodes, root[nodes], center[nodes], area[nodes], False))
    return sorted(out, key=lambda p: -p.area)
