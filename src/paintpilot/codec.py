"""Paint strings of PrusaSlicer triangles <-> token arrays.

A token array is the split tree of one triangle in *file order*: a node, then its children from
the last to the first. Because the file stores trees in that same order, both directions are a
single linear pass.

Token values: 0..255 is a leaf with that state (0 = unpainted, else the 1-based extruder id, real
or virtual). A split node is ``SPLIT | special_side << 2 | sides`` with sides 1..3; it is followed
by ``sides + 1`` children.
"""

from __future__ import annotations

from typing import Iterable, Sequence

import numpy as np

SPLIT = 256
MAX_STATE = 255
_HEX = "0123456789ABCDEF"
_VALUE = {c: i for i, c in enumerate(_HEX)} | {c.lower(): i for i, c in enumerate(_HEX)}


def split_token(sides: int, special: int) -> int:
    return SPLIT | special << 2 | sides


def _leaf_text(state: int) -> str:
    """Hex text of a leaf, already in string order (the string is read right to left)."""
    if state < 0 or state > MAX_STATE:
        raise ValueError(f"state {state} is outside 0..{MAX_STATE}")
    if state < 3:
        return _HEX[state << 2]
    if state <= 16:
        return _HEX[state - 3] + "C"
    rest = state - 17
    return _HEX[rest >> 4] + _HEX[rest & 15] + "EC"


LEAF_TEXT = [_leaf_text(s) for s in range(MAX_STATE + 1)]
LEAF_STATE = {text: state for state, text in enumerate(LEAF_TEXT)}


def encode(tokens: Sequence[int]) -> str:
    parts = [LEAF_TEXT[t] if t < SPLIT else _HEX[t & 15] for t in map(int, tokens)]
    parts.reverse()
    return "".join(parts)


def decode(text: str) -> np.ndarray:
    whole = LEAF_STATE.get(text)
    if whole is not None:
        return np.array([whole], np.int16)
    out: list[int] = []
    open_nodes = 1
    pos = len(text)

    def nibble() -> int:
        nonlocal pos
        if pos == 0:
            raise ValueError(f"paint string {text[:40]!r} ends too early")
        pos -= 1
        try:
            return _VALUE[text[pos]]
        except KeyError:
            raise ValueError(f"paint string {text[:40]!r} is not hexadecimal") from None

    while open_nodes:
        value = nibble()
        sides = value & 3
        if sides:
            special = value >> 2
            if special > 2:
                raise ValueError(f"paint string {text[:40]!r} has special side 3")
            out.append(SPLIT | value)
            open_nodes += sides
            continue
        state = value >> 2
        if state == 3:
            more = nibble()
            if more == 15:
                raise ValueError(f"paint string {text[:40]!r} has an unknown state code")
            if more == 14:
                low = nibble()
                state = (low | nibble() << 4) + 17
                if state > MAX_STATE:
                    raise ValueError(f"state {state} is outside 0..{MAX_STATE}")
            else:
                state = more + 3
        out.append(state)
        open_nodes -= 1
    if pos:
        raise ValueError(f"paint string {text[:40]!r} has data after its tree")
    return np.array(out, np.int16)


def required_version(states: Iterable[int]) -> int:
    """Lowest painting version that can hold these states."""
    return 2 if max(states, default=0) > 16 else 1
