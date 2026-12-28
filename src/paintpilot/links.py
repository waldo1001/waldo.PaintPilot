"""Which parts belong together although they do not touch: a rope that runs on under a ring, a strap under a bead."""

from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

STEPS = (0.5, 1, 1.5, 2, 3, 4, 6, 8)  # how far ahead to look for the other side, in mm
SHARE = 0.1  # of the outline of one of the two that must run on into the other
TOUCH = 0.05  # parts that share more of their outline than this are neighbours, with a real groove between them


def continuations(mesh, labels: np.ndarray, smallest: float = 1.0) -> list[tuple[int, int]]:
    """Pairs of parts whose surfaces run on into each other across a gap. Good for hints, not for blind painting."""
    nb, tris, points, n = mesh.neighbors, mesh.triangles, mesh.vertices, len(mesh.neighbors)
    first, second, corner = np.repeat(np.arange(n), 3), nb.reshape(-1), np.tile([0, 1, 2], n)
    size = np.bincount(labels, weights=mesh.areas)
    keep = (second >= 0) & (labels[first] != labels[np.maximum(second, 0)]) & (size[labels[first]] >= smallest)
    first, second, corner = first[keep], second[keep], corner[keep]
    if not len(first):
        return []
    a, b = points[tris[first, corner]], points[tris[first, (corner + 1) % 3]]
    middle, length = (a + b) / 2, np.linalg.norm(b - a, axis=1)

    # The surface direction near the outline, averaged inside the part only: the groove itself bends.
    normal = mesh.normals * mesh.areas[:, None]
    for _ in range(4):
        total = normal.copy()
        for k in range(3):
            same = (nb[:, k] >= 0) & (labels[np.maximum(nb[:, k], 0)] == labels)
            total[same] += normal[nb[same, k]]
        normal = total
    up = normal[first]
    up /= np.linalg.norm(up, axis=1)[:, None] + 1e-12
    out = middle - mesh.centers[first]
    out -= (out * up).sum(1)[:, None] * up
    out /= np.linalg.norm(out, axis=1)[:, None] + 1e-12

    own = labels[first].astype(np.int64)
    count = len(size)
    outline = np.bincount(own, weights=length, minlength=count)
    shared, back = np.unique(own * count + labels[second], return_inverse=True)
    shared = dict(zip(shared.tolist(), np.bincount(back, weights=length).tolist()))
    reach = np.minimum(np.sqrt(size[own]), 0.15 * np.linalg.norm(np.ptp(points, axis=0)))
    tree = cKDTree(middle)
    met = []
    for step in STEPS:
        _, near = tree.query(middle + out * step, k=8, distance_upper_bound=0.35 * step + 0.2, workers=-1)
        for column in near.T:
            here = np.flatnonzero(column < len(middle))
            there = column[here]
            way = middle[there] - middle[here]
            far = np.linalg.norm(way, axis=1) + 1e-9
            good = (
                (own[there] != own[here]) & (far < reach[here])
                & (np.abs((way * up[here]).sum(1)) < 0.35 * far) & (np.abs((way * up[there]).sum(1)) < 0.35 * far)
                & ((up[here] * up[there]).sum(1) > 0.85) & ((out[here] * out[there]).sum(1) < -0.7)
                & ((way * out[here]).sum(1) > 0.85 * far)
            )
            met.append(np.stack([own[here[good]] * count + own[there[good]], here[good]], 1))
    met = np.unique(np.concatenate(met), axis=0)
    pairs, back = np.unique(met[:, 0], return_inverse=True)
    run = dict(zip(pairs.tolist(), np.bincount(back, weights=length[met[:, 1]]).tolist() if len(pairs) else []))
    found = []
    for key, there in run.items():
        i, j = divmod(key, count)
        if i > j or j * count + i not in run:
            continue
        if shared.get(key, 0.0) > TOUCH * min(outline[i], outline[j]):
            continue
        if max(there / outline[i], run[j * count + i] / outline[j]) >= SHARE:
            found.append((i, j))
    return found
