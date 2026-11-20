"""Largest-remainder rounding: turn decimals into whole numbers that keep an exact total."""

import math
from collections.abc import Sequence


def largest_remainder(values: Sequence[float], total: int) -> list[int]:
    """Round `values` to non-negative integers that sum exactly to `total`.

    Values are first scaled so they sum to `total`. Each gets its floor, then the
    leftover units go to the largest fractional remainders. Ties go to the earlier
    value, so the result is deterministic.

    Raises:
        ValueError: if total < 0, any value is negative, or all values are 0 while total > 0.
    """
    if total < 0:
        raise ValueError("total must be >= 0")
    if any(v < 0 for v in values):
        raise ValueError("values must be >= 0")
    if not values:
        if total:
            raise ValueError("cannot distribute a positive total over no values")
        return []
    value_sum = sum(values)
    if value_sum == 0:
        if total:
            raise ValueError("cannot distribute a positive total over all-zero values")
        return [0] * len(values)

    scaled = [v * total / value_sum for v in values]
    floors = [math.floor(s) for s in scaled]
    leftover = total - sum(floors)
    by_remainder = sorted(range(len(values)), key=lambda i: (-(scaled[i] - floors[i]), i))
    for i in by_remainder[:leftover]:
        floors[i] += 1
    return floors
