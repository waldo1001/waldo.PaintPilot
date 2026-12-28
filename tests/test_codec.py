import random

import numpy as np
import pytest

from paintpilot import codec


def random_tree(rng, depth):
    """Tokens of a random tree, in file order (node, then children last to first)."""
    if depth == 0 or rng.random() < 0.4:
        return [rng.choice([0, 1, 2, 3, 5, 16, 17, 18, 40, 255])]
    sides = rng.randint(1, 3)
    special = 0 if sides == 3 else rng.randint(0, 2)
    out = [codec.split_token(sides, special)]
    for _ in range(sides + 1):
        out += random_tree(rng, depth - 1)
    return out


@pytest.mark.parametrize(
    "state,text",
    [(1, "4"), (2, "8"), (3, "0C"), (4, "1C"), (5, "2C"), (6, "3C"), (16, "DC"), (17, "00EC"), (18, "01EC"), (255, "EEEC")],
)
def test_whole_triangle_strings(state, text):
    assert codec.encode([state]) == text
    assert codec.decode(text).tolist() == [state]


def test_example_from_the_brief():
    # 3 sides split; children 3, 2, 1 = extruder 2; child 0 = extruder 1
    assert codec.decode("48883").tolist() == [codec.split_token(3, 0), 2, 2, 2, 1]
    assert codec.encode([codec.split_token(3, 0), 2, 2, 2, 1]) == "48883"


def test_random_trees_round_trip():
    rng = random.Random(7)
    for _ in range(3000):
        tokens = random_tree(rng, 6)
        text = codec.encode(tokens)
        assert codec.decode(text).tolist() == tokens
        assert codec.encode(codec.decode(text)) == text


@pytest.mark.parametrize("bad", ["", "3", "8883", "44", "C", "EC", "FC", "zz", "F"])
def test_corrupt_strings_are_refused(bad):
    with pytest.raises(ValueError):
        codec.decode(bad)


def test_version_is_the_minimum_needed():
    assert codec.required_version([4, 16]) == 1
    assert codec.required_version([4, 17]) == 2


def test_tokens_are_compact():
    assert codec.decode("48883").dtype == np.int16
