"""Generated models in sculpt style (rounded joints, surface texture) with the true object of every triangle known.

Every scene is a list of (object number, distance function). They only serve to measure how well objects are
recognised, so they cover different kinds of models and no real one.
"""

import numpy as np
from skimage.measure import marching_cubes


def ball(c, r):
    return lambda p: np.linalg.norm(p - np.array(c), axis=-1) - r


def egg(c, radii, turn=0.0):
    """Ellipsoid turned about the vertical axis (approximate distance)."""
    m = np.array([[np.cos(turn), np.sin(turn), 0], [-np.sin(turn), np.cos(turn), 0], [0, 0, 1]])

    def f(p):
        q = (p - np.array(c)) @ m.T / np.array(radii)
        k = np.linalg.norm(q, axis=-1)
        return k * (k - 1) / np.maximum(np.linalg.norm(q / np.array(radii), axis=-1), 1e-9)

    return f


def rod(a, b, r):
    a, b = np.array(a, float), np.array(b, float)

    def f(p):
        t = np.clip((p - a) @ (b - a) / ((b - a) @ (b - a)), 0, 1)
        return np.linalg.norm(p - a - t[..., None] * (b - a), axis=-1) - r

    return f


def ring(c, axis, big, small):
    axis = np.array(axis, float) / np.linalg.norm(axis)

    def f(p):
        q = p - np.array(c)
        h = q @ axis
        out = np.linalg.norm(q - h[..., None] * axis, axis=-1) - big
        return np.hypot(out, h) - small

    return f


def box(c, half, edge=0.2):
    def f(p):
        q = np.abs(p - np.array(c)) - np.array(half) + edge
        return np.linalg.norm(np.maximum(q, 0), axis=-1) + np.minimum(q.max(-1), 0) - edge

    return f


def drum(c, r, half, edge=0.3):
    def f(p):
        q = p - np.array(c)
        a, b = np.hypot(q[..., 0], q[..., 1]) - r + edge, np.abs(q[..., 2]) - half + edge
        return np.hypot(np.maximum(a, 0), np.maximum(b, 0)) + np.minimum(np.maximum(a, b), 0) - edge

    return f


def around(n, r, z=0.0, start=0.0):
    t = start + 2 * np.pi * np.arange(n) / n
    return np.stack([r * np.cos(t), r * np.sin(t), np.full(n, z)], 1), t


def rope():
    """A drum with a rope around it, and rings wound around the rope."""
    items = [(0, drum((0, 0, 0), 12, 5)), (1, ring((0, 0, 1), (0, 0, 1), 12.4, 1.3))]
    where, turn = around(11, 12.4, 1)
    for i, (c, t) in enumerate(zip(where, turn)):
        items.append((2 + i, ring(c, (-np.sin(t), np.cos(t), 0.25 * (-1) ** i), 1.35, 0.5)))
    return items


def medallion():
    """A disc with a rim of long beads, an inner circle of round beads and threads between the two."""
    items = [(0, drum((0, 0, 0), 12, 0.8))]
    where, _ = around(16, 12, 0.6)
    for i in range(16):
        a, b = where[i], where[(i + 1) % 16]
        items.append((1 + i, rod(a + 0.2 * (b - a), b - 0.2 * (b - a), 1.0)))
    where, _ = around(20, 6, 0.8)
    items += [(20 + i, ball(c, 1.05)) for i, c in enumerate(where)]
    a, _ = around(24, 6.2, 1.0)
    b, _ = around(24, 11.8, 1.0, 0.25)
    items += [(50 + i, rod(a[i], b[(i * 5 + i % 3) % 24 if i % 4 == 0 else i], 0.3)) for i in range(24)]
    return items


def feathers():
    """Overlapping feathers, each with a quill of its own colour, tucked under a band."""
    items = [(0, box((0, -1, 0), (13, 1.6, 1.6), 0.6))]
    for i, x in enumerate(np.linspace(-10, 10, 6)):
        z = 0.7 * (i % 2)
        items.append((1 + i, egg((x, 8, z), (2.6, 9, 0.8))))
        items.append((11 + i, rod((x, 0, z + 0.7), (x, 15, z + 0.4), 0.4)))
    return items


def head():
    """A head with a strap, beads on the strap, and ears."""
    items = [(0, egg((0, 0, 0), (8, 9, 10))), (1, ring((0, 0, 3), (0, 0, 1), 8.3, 1.0))]
    where, _ = around(9, 9.2, 3, 0.2)
    items += [(2 + i, ball(c, 1.3)) for i, c in enumerate(where)]
    items += [(20, egg((8.3, 0, -2), (1, 2, 3))), (21, egg((-8.3, 0, -2), (1, 2, 3)))]
    return items


def housing():
    """A technical part: plate, block, bolts, pipe with clamps."""
    items = [(0, box((0, 0, 0), (13, 9, 1.2))), (1, box((-5, 0, 2.6), (4, 5, 2)))]
    items += [(2 + i, drum((x, y, 1.4), 1.1, 0.8)) for i, (x, y) in enumerate([(-11, -7), (11, -7), (11, 7), (-11, 7)])]
    items.append((10, rod((6, -8, 2.2), (6, 8, 2.2), 1.3)))
    items += [(11 + i, ring((6, y, 2.2), (0, 1, 0), 1.35, 0.45)) for i, y in enumerate((-4, 0, 4))]
    return items


SCENES = {"rope": rope, "medallion": medallion, "feathers": feathers, "head": head, "housing": housing}


def make(name, voxel=0.22, joint=0.12, texture=0.03, seed=1):
    """(points, triangles), true object per triangle."""
    items = SCENES[name]()
    low, high = np.full(3, -17.0), np.full(3, 17.0)
    if name == "feathers":
        low[1], high[1] = -5, 20
    axes = [np.arange(a, b, voxel) for a, b in zip(low, high)]
    grid = np.stack(np.meshgrid(*axes, indexing="ij"), -1)
    grid = grid[:, :, np.abs(axes[2]) < 12]
    start = np.array([axes[0][0], axes[1][0], axes[2][np.abs(axes[2]) < 12][0]])
    total = np.zeros(grid.shape[:3])
    for _, f in items:
        total += np.exp(-np.clip(f(grid), -3, 3) / joint)
    field = -joint * np.log(total)
    rng = np.random.default_rng(seed)
    for _ in range(6):
        field += texture / 2 * np.sin(grid @ rng.normal(0, 2.5, 3) + rng.uniform(0, 6))
    points, tris, _, _ = marching_cubes(field, 0.0, spacing=(voxel,) * 3)
    points = points + start
    tris = tris[:, ::-1] if _inward(points, tris) else tris
    middle = points[tris].mean(1)
    nearest = np.stack([f(middle) for _, f in items], 1).argmin(1)
    return (points, tris.astype(np.int32)), np.array([n for n, _ in items])[nearest]


def _inward(points, tris):
    a, b, c = (points[tris[:, k]] for k in range(3))
    return np.einsum("ij,ij->i", a, np.cross(b, c)).sum() < 0


def score(labels, truth, areas):
    """Share of the surface in a part that mostly belongs to another object, and parts needed per object."""
    n = int(truth.max()) + 1
    key, back = np.unique(labels.astype(np.int64) * n + truth, return_inverse=True)
    held = np.bincount(back, weights=areas)
    part, obj = key // n, key % n
    best = np.zeros(int(labels.max()) + 1)
    np.maximum.at(best, part, held)
    owner = held >= best[part]
    size = np.bincount(truth, weights=areas, minlength=n)
    pieces = np.bincount(obj[owner & (held > 0.02 * size[obj])], minlength=n)
    return 1 - best.sum() / areas.sum(), float(pieces[size > 0].mean())
