"""Paint state of a mesh, and changes to it.

An operation never edits the state directly. It returns a ``Change`` (new content for some
triangles) that can be previewed, applied and reverted.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import codec, kernels, smooth
from .codec import SPLIT
from .mesh import Mesh

ALL_STATES = np.ones(256, np.bool_)
WHOLE = -1  # marks a split triangle in ``PaintState.states``


@dataclass
class Leaves:
    """All leaves of split triangles, flattened."""

    root: np.ndarray
    state: np.ndarray
    token: np.ndarray
    tree: np.ndarray
    bary: np.ndarray
    corners: np.ndarray  # world
    area: np.ndarray


@dataclass
class Change:
    triangles: np.ndarray
    states: np.ndarray  # -1 where the new content is a tree
    trees: dict[int, np.ndarray]

    def __len__(self) -> int:
        return len(self.triangles)


class PaintState:
    def __init__(self, mesh: Mesh):
        self.mesh = mesh
        self.states = np.zeros(len(mesh.triangles), np.int16)
        self.trees: dict[int, np.ndarray] = {}
        self._flat = None
        self._leaves: Leaves | None = None
        self._links = None

    # ------------------------------------------------------------ strings

    def load(self, strings: dict[int, str], first: int = 0) -> None:
        for index, text in strings.items():
            tokens = codec.decode(text)
            if len(tokens) == 1:
                self.states[first + index] = tokens[0]
            else:
                self.states[first + index] = WHOLE
                self.trees[first + index] = tokens
        self._changed()

    def strings(self, first: int, count: int) -> tuple[dict[int, str], int]:
        """Paint strings of a range of triangles, and the painting version they need."""
        part = self.states[first : first + count]
        text = codec.LEAF_TEXT
        out = {int(i): text[part[i]] for i in np.flatnonzero(part > 0)}
        top = int(part.max(initial=0))
        for index, tokens in self.trees.items():
            if first <= index < first + count:
                out[index - first] = codec.encode(tokens)
                top = max(top, int(tokens[tokens < SPLIT].max()))
        return out, codec.required_version([top])

    # ------------------------------------------------------------ flattened views

    def _changed(self) -> None:
        self._flat = self._leaves = self._links = None

    def flat(self):
        """roots, tree index per triangle, tokens, offsets"""
        if self._flat is None:
            roots = np.array(sorted(self.trees), np.int64)
            tree_of = np.full(len(self.states), -1, np.int64)
            tree_of[roots] = np.arange(len(roots))
            pieces = [self.trees[int(r)] for r in roots]
            offsets = np.zeros(len(roots) + 1, np.int64)
            offsets[1:] = np.cumsum([len(p) for p in pieces]) if pieces else []
            tokens = np.concatenate(pieces) if pieces else np.empty(0, np.int16)
            self._flat = roots, tree_of, tokens.astype(np.int16), offsets
        return self._flat

    def leaves(self) -> Leaves:
        if self._leaves is None:
            roots, _, tokens, offsets = self.flat()
            tree, state, token, bary = kernels.leaf_geometry(tokens, offsets)
            root = roots[tree] if len(roots) else np.empty(0, np.int64)
            t = self.mesh.triangles[root]
            a, b, c = (self.mesh.vertices[t[:, i]][:, None, :] for i in range(3))
            u, v = bary[:, :, 0:1], bary[:, :, 1:2]
            corners = a * (1 - u - v) + b * u + c * v
            share = np.abs(
                (bary[:, 1, 0] - bary[:, 0, 0]) * (bary[:, 2, 1] - bary[:, 0, 1])
                - (bary[:, 2, 0] - bary[:, 0, 0]) * (bary[:, 1, 1] - bary[:, 0, 1])
            )
            self._leaves = Leaves(root, state, token, tree, bary, corners, share * self.mesh.areas[root])
        return self._leaves

    def links(self):
        """Neighbour lists for nodes at split triangles, as (first, to)."""
        if self._links is None:
            roots, tree_of, _, _ = self.flat()
            leaves = self.leaves()
            pairs = kernels.split_links(
                leaves.tree, leaves.bary, roots, tree_of, self.mesh.neighbors, self.mesh.triangles
            )
            both = np.concatenate([pairs, pairs[:, ::-1]])
            both = both[np.argsort(both[:, 0], kind="stable")]
            first = np.zeros(len(self.states) + len(leaves.root) + 1, np.int64)
            np.add.at(first, both[:, 0] + 1, 1)
            self._links = np.cumsum(first), both[:, 1].copy()
        return self._links

    # ------------------------------------------------------------ changes

    def fill_change(self, selected: np.ndarray, new: int, over: np.ndarray = ALL_STATES) -> Change:
        """Set selected nodes to ``new``. Nodes: original triangles, then optionally the leaves."""
        n = len(self.states)
        whole = selected[:n]
        hit = np.flatnonzero(whole & (self.states >= 0) & (self.states != new))
        hit = hit[over[self.states[hit]]]
        trees: dict[int, np.ndarray] = {}
        extra: list[int] = []
        extra_states: list[int] = []
        _, tree_of, _, _ = self.flat()
        for root in np.flatnonzero(whole & (self.states == WHOLE)):
            old = self.trees[int(root)]
            tokens = old.copy()
            leaf = tokens < SPLIT
            tokens[leaf & over[np.where(leaf, tokens, 0)]] = new
            self._record(int(root), old, tokens, extra, extra_states, trees)
        if len(selected) > n:
            leaves = self.leaves()
            _, _, _, offsets = self.flat()
            chosen = np.flatnonzero(selected[n:])
            chosen = chosen[over[leaves.state[chosen]]]
            order = np.argsort(leaves.tree[chosen], kind="stable")
            chosen = chosen[order]
            for group in np.split(chosen, np.flatnonzero(np.diff(leaves.tree[chosen])) + 1) if len(chosen) else []:
                root = int(leaves.root[group[0]])
                old = self.trees[root]
                tokens = old.copy()
                tokens[leaves.token[group] - offsets[leaves.tree[group[0]]]] = new
                self._record(root, old, tokens, extra, extra_states, trees)
        return Change(
            np.concatenate([hit, np.array(extra, np.int64)]),
            np.concatenate([np.full(len(hit), new, np.int16), np.array(extra_states, np.int16)]),
            trees,
        )

    @staticmethod
    def _record(root, old, tokens, roots, states, trees) -> None:
        if np.array_equal(old, tokens):
            return
        tokens = kernels.collapse(tokens)
        roots.append(root)
        if len(tokens) == 1:
            states.append(int(tokens[0]))
        else:
            states.append(WHOLE)
            trees[root] = tokens

    def cursor_change(
        self, roots, points, kind, center, radius, poly, limit, new, over: np.ndarray = ALL_STATES
    ) -> Change:
        """Paint with a cursor. ``points`` are all vertices in the space of the cursor."""
        roots = np.asarray(roots, np.int64)
        _, tree_of, tokens, offsets = self.flat()
        out, ends = kernels.paint_roots(
            roots, points, self.mesh.triangles, self.states, tree_of, tokens, offsets,
            kind, np.asarray(center, np.float64), float(radius) ** 2, poly, float(limit), int(new), over,
        )
        return self._content_change(roots, out, ends)

    def smooth_change(self, radius: float, allowed: np.ndarray = ALL_STATES) -> Change:
        """Even out the borders between the allowed colours."""
        roots, out, ends = smooth.smooth(self, radius, allowed)
        return self._content_change(roots, out, ends)

    def _content_change(self, roots, out, ends) -> Change:
        """The change that gives each root its tokens ``out[ends[i]:ends[i + 1]]``."""
        changed: list[int] = []
        states: list[int] = []
        trees: dict[int, np.ndarray] = {}
        if not len(roots):
            return Change(np.empty(0, np.int64), np.empty(0, np.int16), trees)
        single = np.diff(ends) == 1
        values = out[ends[:-1]]
        same = single & (values == self.states[roots])
        for i in np.flatnonzero(~same):
            root = int(roots[i])
            piece = kernels.collapse(out[ends[i] : ends[i + 1]])
            if len(piece) == 1:
                if piece[0] == self.states[root]:
                    continue
                changed.append(root)
                states.append(int(piece[0]))
            elif root not in self.trees or not np.array_equal(self.trees[root], piece):
                changed.append(root)
                states.append(WHOLE)
                trees[root] = piece
        return Change(np.array(changed, np.int64), np.array(states, np.int16), trees)

    def apply(self, change: Change) -> Change:
        """Apply a change and return the one that undoes it."""
        t = change.triangles
        inverse = Change(t, self.states[t].copy(), {int(i): self.trees[int(i)] for i in t if int(i) in self.trees})
        had_trees = bool(inverse.trees)
        for i in inverse.trees:
            del self.trees[i]
        self.states[t] = change.states
        self.trees.update(change.trees)
        if had_trees or change.trees:
            self._changed()
        return inverse

    # ------------------------------------------------------------ measurements

    def stats(self) -> dict[int, dict]:
        """Area, triangle count and height range per state, in world millimetres."""
        out: dict[int, dict] = {}
        z = self.mesh.vertices[:, 2]
        t = self.mesh.triangles
        leaves = self.leaves()
        for state in np.union1d(np.unique(self.states[self.states >= 0]), np.unique(leaves.state)):
            whole = self.states == state
            part = leaves.state == state
            heights = np.concatenate([z[t[whole]].reshape(-1), leaves.corners[part][:, :, 2].reshape(-1)])
            out[int(state)] = {
                "area_mm2": float(self.mesh.areas[whole].sum() + leaves.area[part].sum()),
                "facets": int(whole.sum() + part.sum()),
                "z_min": float(heights.min()),
                "z_max": float(heights.max()),
            }
        return out
