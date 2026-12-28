"""Recognise streaking: two or more colours on purpose in ragged streaks along the texture inside one part, such as a
feather painted with smart fill at a low angle. Those colours are no mistakes, so tools that clean up leave them alone."""

from __future__ import annotations

import numpy as np

from . import smooth

SECOND = 0.12  # the second colour covers at least this share of the part
RAGGED = 12.0  # length of the colour borders inside the part, over the square root of its area; a band has 1 to 3
PURE = 0.85  # when the fine parts have one colour for more than this, it is a group of small objects
PATCHES = 20  # separate patches of colour in the part


def find(mesh, paint, fine: np.ndarray, medium: np.ndarray, coarse: np.ndarray) -> np.ndarray:
    """True for every triangle in a streaked part."""
    sure, second = _streaked(mesh, paint, medium)
    if not sure.any():
        return sure
    size = np.maximum(np.bincount(medium, weights=mesh.areas), 1e-12)
    right = np.bincount(medium, weights=mesh.areas * _main_share(mesh, paint, fine)[fine])
    sure &= (right / size)[medium] < PURE
    # The rest of the same feather: smaller parts with a second colour, in a coarse part that is largely streaked.
    wide, _ = _streaked(mesh, paint, coarse)
    size = np.bincount(coarse, weights=mesh.areas)
    share = np.bincount(coarse, weights=mesh.areas * sure) / np.maximum(size, 1e-12)
    return sure | (wide & (share[coarse] > 0.25) & (second > 0.03))


def _main_share(mesh, paint, labels):
    """Share of its most common colour, per part."""
    leaves = paint.leaves()
    whole = np.flatnonzero(paint.states >= 0)
    part = np.concatenate([labels[whole], labels[leaves.root]]).astype(np.int64)
    color = np.concatenate([paint.states[whole], leaves.state]).astype(np.int64)
    many = int(color.max()) + 1
    held = np.bincount(
        part * many + color, weights=np.concatenate([mesh.areas[whole], leaves.area]), minlength=(int(labels.max()) + 1) * many
    ).reshape(-1, many)
    return held.max(1) / np.maximum(held.sum(1), 1e-12)


def _streaked(mesh, paint, labels):
    """Per triangle: is its part streaked, and the share of the second colour of the part."""
    n, parts = len(mesh.areas), int(labels.max()) + 1
    leaves = paint.leaves()
    size = np.bincount(labels, weights=mesh.areas, minlength=parts)
    patch, count, _ = smooth.patches(mesh.neighbors, paint.states, leaves.state, *paint.links())
    whole = np.flatnonzero(paint.states >= 0)
    root = np.concatenate([whole, leaves.root])
    color = np.concatenate([paint.states[whole], leaves.state]).astype(np.int64)
    area = np.concatenate([mesh.areas[whole], leaves.area])
    many = int(color.max()) + 1
    held = np.bincount(labels[root].astype(np.int64) * many + color, weights=area, minlength=parts * many).reshape(parts, many)
    second = np.sort(held, 1)[:, -2] / np.maximum(size, 1e-12) if many > 1 else np.zeros(parts)
    pairs = np.unique(labels[root].astype(np.int64) * count + np.concatenate([patch[whole], patch[n:]]))
    patches = np.bincount(pairs // count, minlength=parts)
    # Borders between triangles by their main colour: good enough for a length.
    main = paint.states.astype(np.int64)
    order = np.argsort(leaves.area, kind="stable")
    main[leaves.root[order]] = leaves.state[order]
    first, second_, corner = np.repeat(np.arange(n), 3), mesh.neighbors.reshape(-1), np.tile([0, 1, 2], n)
    keep = second_ > first
    keep &= (main[first] != main[np.maximum(second_, 0)]) & (labels[first] == labels[np.maximum(second_, 0)])
    first, corner = first[keep], corner[keep]
    a, b = mesh.vertices[mesh.triangles[first, corner]], mesh.vertices[mesh.triangles[first, (corner + 1) % 3]]
    border = np.bincount(labels[first], weights=np.linalg.norm(b - a, axis=1), minlength=parts)
    ragged = border / np.sqrt(np.maximum(size, 1e-12))
    return ((second > SECOND) & (ragged > RAGGED) & (patches > PATCHES))[labels], second[labels]
