"""Tests for largest-remainder rounding."""

import random

import pytest

from telescore.engine.rounding import largest_remainder


def test_exact_values_unchanged() -> None:
    assert largest_remainder([2.0, 3.0, 5.0], 10) == [2, 3, 5]


def test_leftover_goes_to_largest_remainders() -> None:
    assert largest_remainder([1.4, 1.6, 2.0], 5) == [1, 2, 2]
    assert largest_remainder([0.6, 0.3, 0.1], 1) == [1, 0, 0]


def test_ties_go_to_earlier_value() -> None:
    assert largest_remainder([0.5, 0.5], 1) == [1, 0]


def test_values_are_scaled_to_total() -> None:
    assert largest_remainder([1, 1, 2], 100) == [25, 25, 50]


@pytest.mark.parametrize("trial", range(200))
def test_always_sums_to_total(trial: int) -> None:
    rng = random.Random(trial)
    values = [rng.random() * rng.choice([0, 1, 3]) for _ in range(rng.randint(1, 20))]
    if sum(values) == 0:
        values[0] = 1.0
    total = rng.randint(0, 60)
    result = largest_remainder(values, total)
    assert sum(result) == total
    assert all(r >= 0 for r in result)


def test_zero_total_and_empty() -> None:
    assert largest_remainder([0.0, 0.0], 0) == [0, 0]
    assert largest_remainder([], 0) == []


@pytest.mark.parametrize(("values", "total"), [([1.0], -1), ([-1.0, 2.0], 1), ([0.0, 0.0], 3), ([], 2)])
def test_invalid_inputs_raise(values: list[float], total: int) -> None:
    with pytest.raises(ValueError):
        largest_remainder(values, total)
